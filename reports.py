"""Build portable reports from the stats warehouse or serve the report library."""

import argparse
import errno
import html
import http.client
import json
import math
import re
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template

import catalog
import providers
import series
import source_cli
import stats

BASE = Path(__file__).parent
ASSETS = BASE / "visualisations"
REPORTS = BASE / "reports"
RECIPES = BASE / "analyses"


def embedded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )


def query(metrics):
    # Keep only country-years with a complete observation for every indicator.
    tables, columns = [], []
    for i, metric in enumerate(metrics):
        column = metric["column"].replace('"', '""')
        columns.append(f't{i}."{column}"')
        tables.append(
            f'owid."{metric["slug"]}" t{i}' + (" USING (Code, Year)" if i else "")
        )
    return (
        "SELECT Code, t0.Entity, Year,\n       "
        + ",\n       ".join(columns)
        + "\nFROM "
        + "\nJOIN ".join(tables)
        + "\nWHERE regexp_full_match(Code, '[A-Z]{3}')\n  AND "
        + "\n  AND ".join(f"{col} IS NOT NULL" for col in columns)
        + "\nORDER BY t0.Entity, Year"
    )


def load(db, slug, refresh, offline, recipe=None):
    if recipe is None:
        recipe = json.loads((RECIPES / f"{slug}.json").read_text())
    known = catalog.metrics()
    metrics = [catalog.resolve_metric(item, known) for item in recipe["metrics"]]
    if not 1 <= len(metrics) <= 3:
        raise ValueError("The country trends template needs 1–3 metrics")
    selected = catalog.select_components(recipe.get("components"), len(metrics))
    sources = {}
    files = {}
    for metric in metrics:
        source = metric["slug"]
        if source not in sources:
            path, checked = stats.get(db, source, refresh, offline)
            metadata = json.loads(path.with_name("metadata.json").read_text())
            files[source] = (path, metadata)
            chart = metadata["chart"]
            sources[source] = dict(
                title=chart["title"],
                citation=chart.get("citation", ""),
                version=path.parent.name,
                checked=checked.isoformat(),
            )
        if not recipe.get("sql"):
            catalog.complete_metric(metric, *files[source])
    if not recipe.get("sql") and len(
        {(m["slug"], m["column"]) for m in metrics}
    ) != len(metrics):
        raise ValueError("Choose distinct metrics")
    sql = recipe.get("sql") or query(metrics)
    countries = {}
    for code, name, year, *values in db.execute(sql).fetchall():
        if (
            not isinstance(year, int)
            or len(values) != len(metrics)
            or not all(x is not None and math.isfinite(x) for x in values)
        ):
            raise ValueError(f"Expected annual numeric observations: {code} {year}")
        country = countries.setdefault(code, {"name": name, "rows": {}})
        if year in country["rows"]:
            raise ValueError(f"Duplicate observation: {code} {year}")
        country["rows"][year] = [float(x) for x in values]
    countries = {key: c for key, c in countries.items() if len(c["rows"]) >= 2}
    if not countries:
        raise ValueError(
            f"{slug}: no places with at least two shared years. Try fewer metrics."
        )
    country = recipe.get("country") or (
        "GBR"
        if "GBR" in countries
        else max(countries, key=lambda c: len(countries[c]["rows"]))
    )
    if country not in countries:
        raise ValueError(
            f"{country}: insufficient coverage. Try {', '.join(sorted(countries)[:8])} or omit --country."
        )
    years = sorted(countries[country]["rows"])
    start = recipe.get("start", min(years[:-1], key=lambda y: abs(y - 2000)))
    if start not in years[:-1]:
        raise ValueError(
            f"{country}: no usable baseline for {start}. Try --start {years[0]} or omit --start."
        )
    labels = ", ".join(m["label"] for m in metrics)
    recipe = dict(recipe)
    recipe.setdefault("title", slug.replace("-", " ").capitalize())
    recipe.setdefault("topic", "Exploration")
    recipe.setdefault("question", f"Compare changes over time: {labels}.")
    recipe.setdefault(
        "note", " · ".join(f"{m['label']}: {m['unit']}" for m in metrics if m["unit"])
    )
    return dict(
        recipe,
        metrics=metrics,
        components=selected,
        country=country,
        start=start,
        id=slug,
        sql=sql,
        countries=countries,
        sources=sources,
        generated=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def write_page(name, page):
    target = REPORTS / f"{name}.html"
    temp = target.with_suffix(".tmp")
    temp.write_text(page)
    temp.replace(target)
    print(target)


def render(report):
    country = report["countries"][report["country"]]
    years = range(report["start"], max(country["rows"]) + 1)
    baseline = country["rows"][report["start"]]
    summary = {k: report[k] for k in ("id", "title", "topic", "question", "generated")}
    summary.update(
        count=len(report["countries"]),
        name=country["name"],
        years=[years[0], years[-1]],
        preview=[
            [
                100 * n / base if base > 0 else None
                for n, base in zip(country["rows"][y], baseline)
            ]
            if y in country["rows"]
            else [None] * len(baseline)
            for y in years
        ],
    )
    render_template(report, summary, report.get("template", "report"))


def render_series(slug, result):
    recipe = result["recipe"]
    title = recipe.get("title", slug.replace("-", " ").capitalize())
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    first = result["series"][0]
    start, end = first["start"], first["end"]
    preview = [
        [v] for d, v in zip(first["dates"], first["values"]) if start <= d <= end
    ]
    summary = dict(
        id=slug,
        title=title,
        topic="Time series",
        generated=generated,
        question=recipe.get(
            "question", "Explore the evidence, definitions and changes over time."
        ),
        preview=preview,
        caption=f"{first['place']} · {first['name']} · {start}–{end}",
    )
    safe = {k: v for k, v in result.items() if k != "pins"}
    render_template(
        dict(
            safe,
            id=slug,
            title=title,
            question=summary["question"],
            generated=generated,
        ),
        summary,
        "series",
    )


def render_template(report, summary, template):
    vendor = ASSETS / "vendor"
    license_text = "\n".join(
        (vendor / f"echarts.{part}").read_text() for part in ["NOTICE", "LICENSE"]
    )
    if not re.fullmatch(r"[a-z0-9-]+", template):
        raise ValueError(f"Invalid template name: {template}")
    page = Template((ASSETS / f"{template}.html").read_text()).substitute(
        title=html.escape(report["title"]),
        summary=embedded(summary),
        data=embedded(report),
        style=(ASSETS / "style.css").read_text(),
        script=(ASSETS / f"{template}.js").read_text(),
        plugins=catalog.plugin_script(report.get("components", {})),
        chart=(vendor / "echarts.min.js").read_text(),
        license=html.escape(license_text),
    )
    write_page(report["id"], page)


def library():
    cards = []
    for file in sorted(REPORTS.glob("*.html")):
        if file.stem == "index":
            continue
        with file.open() as stream:
            for line in stream:
                if line.startswith('<script id="summary"'):
                    cards.append(json.loads(line.split(">", 1)[1].split("<", 1)[0]))
                    break
    page = Template((ASSETS / "library.html").read_text()).substitute(
        style=(ASSETS / "style.css").read_text(), cards=embedded(cards)
    )
    write_page("index", page)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        name = self.path.split("?", 1)[0]
        if name == "/":
            name = "/index.html"
        path = REPORTS / name[1:]
        if (
            not re.fullmatch(r"/[a-z0-9-]+\.html", name)
            or not path.is_file()
            or path.is_symlink()
        ):
            return self.send_error(404)
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def serve(args):
    name = args.slug or "index"
    if (
        not re.fullmatch(r"[a-z0-9-]+", name)
        or not (REPORTS / f"{name}.html").is_file()
    ):
        raise ValueError(
            f"No built report '{name}'. Try 'atlas list' or 'atlas build'."
        )
    if not 0 <= args.port <= 65535:
        raise ValueError("Port must be between 0 and 65535")
    host = "127.0.0.1"
    suffix = f"{name}.html" if args.slug else ""
    try:
        server = ThreadingHTTPServer((host, args.port), Handler)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        client = http.client.HTTPConnection(host, args.port, timeout=2)
        try:
            client.request("GET", "/")
            page = client.getresponse().read(1024)
        finally:
            client.close()
        if b"<title>Report library \xc2\xb7 Data Atlas</title>" not in page:
            raise ValueError(f"Port {args.port} is busy. Use --port to choose another.")
        server = None
    port = server.server_port if server else args.port
    url = f"http://{host}:{port}/{suffix}"
    print("Serving:" if server else "Already serving:", url, flush=True)
    if args.open:
        webbrowser.open(url)
    if server:
        with server:
            server.serve_forever()


def compare(args):
    recipe = {
        k: v
        for k, v in vars(args).items()
        if k in ("series", "start", "end", "years", "question", "title")
        and v is not None
    }
    slug = args.report
    if slug is not None:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug == "index":
            raise ValueError("Choose a lower-case report name like 'home-prices'.")
        target = RECIPES / f"{slug}.json"
        if target.exists() or (REPORTS / f"{slug}.html").exists():
            raise ValueError(
                f"{slug} already exists. Use 'atlas build {slug}' or a new name."
            )
    with stats.connect(read_only=args.offline) as db:
        result = series.analyse(recipe, db, refresh=args.refresh, offline=args.offline)
    series.explain(result)
    if slug:
        render_series(slug, result)
        with target.open("x") as f:
            f.write(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n")
        library()
    series.retain(result)


def build_reports(args):
    names = sorted(p.stem for p in RECIPES.glob("*.json"))
    recipe = None
    if args.action == "new":
        if args.slug in names or (REPORTS / f"{args.slug}.html").exists():
            raise ValueError(
                f"{args.slug} already exists. Use 'atlas build {args.slug}' or a new name."
            )
        recipe = {"metrics": args.metrics}
        for field in ("title", "question", "topic", "country", "start", "components"):
            if getattr(args, field) is not None:
                recipe[field] = getattr(args, field)
    elif args.slug and args.slug not in names:
        raise ValueError(f"Choose one of: {', '.join(names)}")
    with stats.connect(read_only=args.offline) as db:
        for slug in [args.slug] if args.slug else names:
            if slug == "index" or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
                raise ValueError(
                    "Use a lower-case report name like 'health-trends' (not 'index')."
                )
            saved = recipe or json.loads((RECIPES / f"{slug}.json").read_text())
            if "series" in saved:
                result = series.analyse(
                    saved, db, refresh=args.refresh, offline=args.offline
                )
                render_series(slug, result)
                series.retain(result)
                continue
            report = load(db, slug, args.refresh, args.offline, saved)
            if recipe is not None:
                recipe.update(country=report["country"], start=report["start"])
                with (RECIPES / f"{slug}.json").open("x") as file:
                    file.write(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n")
                print(f"Saved {file.name}")
            render(report)
            pins = {
                k: str(stats.ROOT / "owid" / k / v["version"] / "data.parquet")
                for k, v in report["sources"].items()
            }
            stats.remember("sql", {"query": report["sql"], "pins": pins})
            c = report["country"]
            print(
                f"  {len(report['countries'])} places · {c} {report['start']}–{max(report['countries'][c]['rows'])}"
            )
    library()


def main():
    cli = argparse.ArgumentParser(
        prog="atlas",
        description=__doc__,
        epilog="Example: atlas new health gdp life-expectancy --components cards scatter trend data",
    )
    actions = cli.add_subparsers(dest="action", required=True)
    source_cli.commands(actions)
    actions.add_parser("list", help="List saved reports")
    actions.add_parser("metrics", help="List reusable metrics and their OWID sources")
    search = actions.add_parser(
        "search", help="Find registered datasets and OWID charts"
    )
    search.add_argument("query")
    search.add_argument("--page", type=int, default=0)
    search.add_argument("--provider", choices=providers.REGISTRY)
    search.add_argument("--offline", action="store_true")
    actions.add_parser("components", help="List available report components")
    new = actions.add_parser("new", help="Create and build a report from metric names")
    new.add_argument("slug", help="Unique report name, e.g. health-trends")
    new.add_argument(
        "metrics", nargs="+", help="1–3 names from 'atlas metrics' or owid:CHART-SLUG"
    )
    new.add_argument(
        "--components", nargs="+", help="Names from 'atlas components', in tab order"
    )
    new.add_argument(
        "--country",
        type=str.upper,
        help="Three-letter code (default GBR when available)",
    )
    new.add_argument(
        "--start", type=int, help="First year (default closest usable year to 2000)"
    )
    new.add_argument("--title")
    new.add_argument("--topic")
    new.add_argument("--question")
    build = actions.add_parser(
        "build", help="Rebuild one saved report or the entire library"
    )
    build.add_argument("slug", nargs="?")
    for parser in (new, build):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--offline", action="store_true", help="Use cached data only, read-only"
        )
        mode.add_argument(
            "--refresh", action="store_true", help="Check all sources for updates now"
        )
    server = actions.add_parser(
        "serve", help="Serve the library or a report on localhost"
    )
    server.add_argument("slug", nargs="?", help="Start on this report")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument(
        "--open", action="store_true", help="Open in the default browser"
    )
    args = cli.parse_args()
    try:
        if args.action == "components":
            for name, spec in catalog.components().items():
                count = spec.get("minMetrics", 1)
                print(
                    f"{name:16} {spec['slot']:7} {spec['description']}"
                    + (f" (needs {count}+ metrics)" if count > 1 else "")
                )
        elif args.action == "metrics":
            for name, metric in catalog.metrics().items():
                print(
                    f"{name:20} {metric['label']} · {metric['unit']} · {metric['slug']}"
                )
            print("Also accepts owid:CHART-SLUG or 'owid:CHART-SLUG:Column name'.")
        elif args.action == "list":
            for p in sorted(RECIPES.glob("*.json")):
                title = json.loads(p.read_text()).get(
                    "title", p.stem.replace("-", " ").capitalize()
                )
                print(f"{p.stem:24} {title}")
        elif args.action == "serve":
            serve(args)
        elif args.action in ("new", "build", "compare"):
            REPORTS.mkdir(exist_ok=True)
            if args.action == "compare":
                compare(args)
            else:
                build_reports(args)
        else:
            source_cli.run(args)
    except KeyboardInterrupt:
        return
    except (
        ValueError,
        KeyError,
        OSError,
        stats.duckdb.Error,
        stats.pl.exceptions.PolarsError,
        http.client.HTTPException,
    ) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()

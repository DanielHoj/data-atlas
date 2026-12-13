"""Commands for the provider catalogue and versioned warehouse."""

import re
import sys

import providers
import series
import stats


def access(parser):
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument(
        "--offline", action="store_true", help="Only use cached snapshots"
    )
    flags.add_argument("--refresh", action="store_true", help="Refresh remote sources")


def commands(actions):
    actions.add_parser(
        "providers", help="List providers, registered datasets and capabilities"
    )
    actions.add_parser("cache", help="List local snapshots and DuckDB views")
    get = actions.add_parser("get", help="Fetch datasets or inspect cached files")
    get.add_argument("datasets", nargs="+", help="provider:ID or local name")
    access(get)
    imp = actions.add_parser(
        "import", help="Import CSV, TSV, Excel or JSON from your current directory"
    )
    imp.add_argument("file")
    imp.add_argument("--name", required=True, help="Local dataset name")
    imp.add_argument("--sheet", help="XLSX sheet name")
    imp.add_argument("--records", help="JSON key containing rows")
    imp.add_argument("--delimiter", help="CSV separator")
    imp.add_argument("--period", help="Time column for a series")
    imp.add_argument("--value", help="Numeric column for a series")
    imp.add_argument("--metric", help="Indicator column for long-format data")
    place = imp.add_mutually_exclusive_group()
    place.add_argument("--place", help="Place column")
    place.add_argument("--location", help="Single place name")
    imp.add_argument("--frequency", choices=providers.PERIODS)
    for field in (
        "unit",
        "measure",
        "statistic",
        "basis",
        "quality",
        "geography",
        "currency",
        "note",
        "url",
    ):
        imp.add_argument("--" + field)
    sql = actions.add_parser("sql", help="Query local DuckDB; use - for stdin")
    sql.add_argument("query")
    compare = actions.add_parser(
        "compare", help="Check comparability and analyse time series"
    )
    compare.add_argument("series", nargs="+", help="dataset[@Place][#Metric]")
    period = compare.add_mutually_exclusive_group()
    period.add_argument("--start", help="YYYY, YYYYQn or YYYY-MM")
    period.add_argument(
        "--years", type=int, help="Complete years ending at last common observation"
    )
    compare.add_argument("--end")
    compare.add_argument(
        "--report", help="Also save a new interactive report and recipe"
    )
    compare.add_argument("--title")
    compare.add_argument("--question")
    access(compare)
    history = actions.add_parser("history", help="Show retained analyses")
    history.add_argument("--limit", type=int, default=20)
    actions.add_parser(
        "replay", help="Rerun an analysis on pinned Parquet snapshots"
    ).add_argument("id")
    bench = actions.add_parser(
        "benchmark", help="Run offline checks or evaluate an OpenCode session"
    )
    bench.add_argument(
        "--case", choices=["housing", "growth-carbon"], default="housing"
    )
    bench.add_argument(
        "--session",
        action="append",
        help="Review a session by ID; repeat for comparison",
    )


def search(args):
    query = args.query.casefold()
    source = args.provider
    if source != "owid":
        for key, meta in providers.DATASETS.items():
            if source and key.split(":")[0] != source:
                continue
            text = " ".join(
                (
                    key,
                    meta["title"],
                    meta["measure"],
                    meta.get("alias", ""),
                    meta["note"],
                )
            ).casefold()
            if all(word in text for word in query.split()):
                print(key, meta["title"], meta["frequency"], sep="\t")
        if source in (None, "local") and (stats.ROOT / "stats.duckdb").exists():
            with stats.connect(read_only=True) as db:
                for key, path in db.execute(
                    "SELECT slug,path FROM catalog WHERE starts_with(slug,'local:')"
                ).fetchall():
                    if query in key.casefold():
                        print(key, path, sep="\t")
    if source in (None, "owid") and not args.offline:
        stats.search(args.query, args.page)
    elif (
        args.offline
        and source in (None, "owid")
        and (stats.ROOT / "stats.duckdb").exists()
    ):
        with stats.connect(read_only=True) as db:
            for (key,) in db.execute(
                "SELECT slug FROM catalog WHERE NOT contains(slug, ':')"
            ).fetchall():
                if query.replace(" ", "-") in key.casefold():
                    print("owid:" + key)


def run(args):
    if args.action == "providers":
        for name, spec in providers.REGISTRY.items():
            print(f"{name:14} {spec['name']} · {spec['scope']}")
            for key, item in spec.get("datasets", {}).items():
                print(f"  {name}:{key}  {item['title']}  {item.get('alias', '')}")
    elif args.action == "search":
        search(args)
    elif args.action == "get":
        with stats.connect(read_only=args.offline) as db:
            for text in args.datasets:
                key = providers.resolve(text)
                providers.describe(
                    key, *providers.get(db, key, args.refresh, args.offline)
                )
    elif args.action == "import":
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.name):
            raise ValueError(
                "Use lowercase letters, digits, hyphens and underscores for --name."
            )
        frame, meta = providers.local_data(args)
        key = "local:" + args.name
        with stats.connect() as db:
            path, checked = stats.get(
                db, key, refresh=True, loader=lambda k: providers.store(k, frame, meta)
            )
            providers.describe(key, path, checked)
    elif args.action == "cache":
        with stats.connect(read_only=True) as db:
            for key, checked, digest in db.execute(
                "SELECT slug,checked_at,version FROM catalog ORDER BY slug"
            ).fetchall():
                print(stats.view_name(key), checked.isoformat(), digest[:12])
    elif args.action == "sql":
        with stats.connect(read_only=True) as db:
            stats.sql(db, sys.stdin.read() if args.query == "-" else args.query)
    elif args.action == "history":
        series.history(args.limit)
    elif args.action == "replay":
        series.replay(args.id)
    elif args.action == "benchmark":
        import benchmark

        benchmark.run(args.session, args.case)
    else:
        raise ValueError(f"Unknown action {args.action}")

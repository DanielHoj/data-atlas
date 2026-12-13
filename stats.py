"""Explore OWID charts and query local Parquet snapshots with DuckDB."""

import argparse
import csv
import hashlib
import io
import json
import re
import ssl
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import duckdb
import polars as pl

ROOT = Path(__file__).resolve().parent / "warehouse"
SITE = "https://ourworldindata.org"
TTL = timedelta(days=1)


def download(url):
    request = Request(
        url,
        headers={"User-Agent": "PersonalStats/0.1 (Our World in Data research client)"},
    )
    context = ssl.create_default_context()
    # uv's managed Python can miss the NixOS system trust bundle.
    bundle = Path("/etc/ssl/certs/ca-certificates.crt")
    if not ssl.get_default_verify_paths().cafile and bundle.exists():
        context.load_verify_locations(cafile=bundle)
    with urlopen(request, timeout=45, context=context) as response:
        return response.read()


def search(query, page):
    params = {"q": query}
    if page:
        params["page"] = page
    results = json.loads(download(f"{SITE}/api/search?{urlencode(params)}"))["results"]
    # Multi-dimensional views need extra parameters, not just a chart slug.
    charts = [item for item in results if item["type"] == "chart"]
    for chart in charts:
        print(
            f"{chart['slug']}\t{chart['title']}\t{chart.get('variantName') or ''}\t{chart.get('source') or ''}"
        )
    if not charts:
        print("No standalone charts on this page. Try another term or --page.")


def snapshot(slug):
    payload = download(f"{SITE}/grapher/{slug}.zip")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        files = [name for name in archive.namelist() if name.endswith(".csv")]
        if len(files) != 1:
            raise ValueError(f"{slug}: expected one chart CSV")
        raw = archive.read(files[0])
        meta = json.loads(archive.read(files[0][:-4] + ".metadata.json"))
    if not meta.get("columns") or not meta.get("chart"):
        raise ValueError(f"{slug}: missing chart metadata")

    # ZIP timestamps and the download date change even if the series hasn't.
    stable = {key: value for key, value in meta.items() if key != "dateDownloaded"}
    digest = hashlib.sha256(raw)
    digest.update(json.dumps(stable, sort_keys=True).encode())
    version = digest.hexdigest()
    folder = ROOT / "owid" / slug / version
    if not folder.exists():
        frame = pl.read_csv(raw, infer_schema_length=None, try_parse_dates=True)
        if frame.is_empty() or "Entity" not in frame.columns:
            raise ValueError(f"{slug}: empty or unsupported chart")
        folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent) as temp:
            frame.write_parquet(Path(temp) / "data.parquet", compression="zstd")
            (Path(temp) / "metadata.json").write_text(
                json.dumps(meta, indent=2, ensure_ascii=False)
            )
            Path(temp).rename(folder)
    return version, folder / "data.parquet"


def connect(*, read_only=False):
    database = ROOT / "stats.duckdb"
    if read_only:
        if not database.exists():
            raise ValueError("No charts cached. Run get first.")
        return duckdb.connect(str(database), read_only=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect(str(database))
    db.execute("CREATE SCHEMA IF NOT EXISTS owid")
    db.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            slug VARCHAR, version VARCHAR, path VARCHAR,
            saved_at TIMESTAMPTZ, checked_at TIMESTAMPTZ
        );
        CREATE OR REPLACE VIEW catalog AS
        SELECT * FROM snapshots
        QUALIFY row_number() OVER (PARTITION BY slug ORDER BY saved_at DESC) = 1
    """)
    return db


def view_name(slug):
    schema = "sources" if ":" in slug else "owid"
    name = slug.replace('"', '""')
    return f'{schema}."{name}"'


def register_view(db, slug, path):
    if ":" in slug:
        db.execute("CREATE SCHEMA IF NOT EXISTS sources")
    source = str(path).replace("'", "''")
    db.execute(f"""CREATE OR REPLACE VIEW {view_name(slug)} AS
                   SELECT * FROM read_parquet('{source}')""")


def get(db, slug, refresh=False, offline=False, *, loader=None):
    if loader is None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", slug):
        raise ValueError(f"Expected a chart slug, got {slug!r}")
    cached = db.execute(
        "SELECT version, path, checked_at FROM catalog WHERE slug = ?", [slug]
    ).fetchone()
    if cached and not Path(cached[1]).is_file():
        cached = None
    if offline and not cached:
        raise ValueError(f"{slug}: not available locally")
    now = datetime.now(timezone.utc)
    if offline or (cached and not refresh and now - cached[2] < TTL):
        return Path(cached[1]), cached[2]
    try:
        version, path = (loader or snapshot)(slug)
    except (OSError, zipfile.BadZipFile) as exc:
        if not cached or refresh:
            raise
        print(
            f"Warning: {slug} refresh failed ({exc}); using cached data.",
            file=sys.stderr,
        )
        return Path(cached[1]), cached[2]

    if cached and cached[0] == version:
        db.execute(
            "UPDATE snapshots SET checked_at = ? WHERE slug = ? AND checked_at = ?",
            [now, slug, cached[2]],
        )
    else:
        db.execute("BEGIN")
        try:
            register_view(db, slug, path)
            db.execute(
                "INSERT INTO snapshots VALUES (?, ?, ?, ?, ?)",
                [slug, version, str(path), now, now],
            )
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
    return path, now


def describe(slug, path, checked):
    meta = json.loads(path.with_name("metadata.json").read_text())
    chart = meta["chart"]
    print(f'owid."{slug}" — {chart["title"]} | checked {checked.isoformat()}')
    print(f"{SITE}/grapher/{slug}", chart.get("citation", ""))
    print(path)
    print(pl.read_parquet_schema(path))
    for key in ["subtitle", "note"]:
        if chart.get(key):
            print(chart[key])
    for col in meta["columns"].values():
        print(
            " | ".join(
                str(col[k])
                for k in ("titleShort", "unit", "timespan", "descriptionShort")
                if col.get(k)
            )
        )


def remember(kind, payload):
    """Content-addressed recipes keep results reproducible without another DB writer."""
    data = json.dumps(
        dict(kind=kind, **payload), ensure_ascii=False, sort_keys=True, indent=2
    )
    key = hashlib.sha256(data.encode()).hexdigest()[:16]
    directory = ROOT / "history"
    directory.mkdir(exist_ok=True, parents=True)
    target = directory / f"{key}.json"
    if target.exists():
        target.touch()
    else:
        target.write_text(data)
    return key


def sql(db, query, *, record=True):
    statements = duckdb.extract_statements(query)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError("Provide one SELECT or WITH query.")
    payload = {"query": query}
    if record:
        payload["pins"] = dict(db.execute("SELECT slug, path FROM catalog").fetchall())
        if re.search(r"\b(?:catalog|snapshots)\b", query, re.I):
            payload["snapshots"] = db.execute("""
                SELECT slug, version, path, saved_at::VARCHAR, checked_at::VARCHAR
                FROM snapshots ORDER BY saved_at
            """).fetchall()
    result = db.execute(query)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow([col[0] for col in result.description])
    while rows := result.fetchmany(1000):
        out.writerows(rows)
    if record:
        remember("sql", payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    find = commands.add_parser("search", help="Find standalone OWID charts online")
    find.add_argument("query")
    find.add_argument("--page", type=int, default=0)
    fetch = commands.add_parser("get", help="Load charts, rechecking after 24 hours")
    fetch.add_argument("slugs", nargs="+")
    mode = fetch.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true")
    mode.add_argument("--offline", action="store_true")
    commands.add_parser("list", help="List local charts")
    sql = commands.add_parser(
        "sql", help="Query local DuckDB; use - to read SQL from stdin"
    )
    sql.add_argument("query")
    args = parser.parse_args()
    if args.action == "search":
        search(args.query, args.page)
    elif args.action == "get":
        with connect(read_only=args.offline) as db:
            for slug in args.slugs:
                describe(slug, *get(db, slug, args.refresh, args.offline))
    else:
        query = "SELECT slug, checked_at, version FROM catalog ORDER BY slug"
        if args.action == "sql":
            query = sys.stdin.read() if args.query == "-" else args.query
        with connect(read_only=True) as db:
            sql(db, query, record=args.action == "sql")


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        zipfile.BadZipFile,
        duckdb.Error,
        pl.exceptions.PolarsError,
    ) as error:
        sys.exit(f"stats: {error}")

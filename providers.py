"""Provider adapters. Each yields (place, period, metric, value) observations."""

import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin

import polars as pl

import stats

REGISTRY = json.loads(Path(__file__).with_name("providers.json").read_text())
DATASETS = {
    f"{provider}:{code}": dict(info, provider=config["name"])
    for provider, config in REGISTRY.items()
    for code, info in config.get("datasets", {}).items()
}
ALIASES = {v["alias"]: k for k, v in DATASETS.items() if "alias" in v}
FIELDS = ("Place", "Period", "Metric", "Value")
PERIODS = {"annual": 1, "quarterly": 4, "monthly": 12}


def caller_path(name):
    return (Path(os.getenv("ATLAS_CALLER", ".")) / Path(name).expanduser()).resolve()


def period(value, frequency=None):
    """Canonical calendar periods. Never silently aggregate a finer series."""
    text = str(value).strip()
    if isinstance(value, date) or re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        d = value if isinstance(value, date) else date.fromisoformat(text)
        if frequency == "annual":
            text = str(d.year)
        elif frequency == "quarterly":
            text = f"{d.year}Q{(d.month - 1) // 3 + 1}"
        elif frequency == "monthly":
            text = d.strftime("%Y-%m")
        else:
            raise ValueError(
                "Dates need an explicit --frequency annual, quarterly or monthly"
            )
    match = re.fullmatch(r"(\d{4})(?:[ -]?[QqKk]([1-4])|[-M](0?[1-9]|1[012]))?", text)
    if not match:
        raise ValueError(f"Unknown period {text!r}. Expected YYYY, YYYYQn or YYYY-MM.")
    year, quarter, month = match.groups()
    freq = "quarterly" if quarter else "monthly" if month else "annual"
    if frequency and freq != frequency:
        raise ValueError(f"Period {text!r} does not match {frequency}")
    return year + (
        f"Q{quarter}" if quarter else f"-{int(month):02}" if month else ""
    ), freq


def ej56(raw):
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"):
        if row["TAL"] != "Index":
            raise ValueError("EJ56: expected index data")
        yield row["OMRÅDE"], row["TID"], row["EJENDOMSKATE"], row["INDHOLD"]


def worksheet(raw, sheet):
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        if sheet and sheet not in book.sheetnames:
            raise ValueError(f"Available sheets: {', '.join(book.sheetnames)}")
        return list((book[sheet] if sheet else book.worksheets[0]).values)
    finally:
        book.close()


def abs_transfers(raw):
    rows = worksheet(raw, "Data1")
    for key, label in [
        ("A83728549A", "Established houses"),
        ("A83728550K", "Attached dwellings"),
    ]:
        i = rows[9].index(key)
        if (
            "Melbourne" not in rows[0][i]
            or rows[1][i] != "$'000"
            or rows[4][i] != "Quarter"
        ):
            raise ValueError(f"ABS definition changed for {key}")
        for r in rows[10:]:
            if isinstance(r[0], date):
                yield "Melbourne", r[0], label, r[i]


def wdi(raw):
    page, rows = json.loads(raw)
    if int(page["pages"]) != 1:
        raise ValueError("World Bank response was paginated; adjust per_page")
    for r in rows:
        yield r["country"]["value"], r["date"], r["indicator"]["value"], r["value"]


def eurostat(raw):
    data = json.loads(raw)
    if data["id"][-2:] != ["geo", "time"] or any(n != 1 for n in data["size"][:-2]):
        raise ValueError("Eurostat requires a single indicator and frequency")
    geo = data["dimension"]["geo"]["category"]
    times = data["dimension"]["time"]["category"]["index"]
    for code, i in geo["index"].items():
        for year, j in times.items():
            idx = str(i * len(times) + j)
            yield geo["label"][code], year, data["label"], data["value"].get(idx)


def ons(raw):
    doc = json.loads(raw)
    for row in doc["months"]:
        yield (
            "United Kingdom",
            datetime.strptime(row["date"], "%Y %b"),
            doc["description"]["title"],
            row["value"],
        )


def fred(raw):
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        yield (
            "United States",
            row["observation_date"],
            "Unemployment rate",
            row["UNRATE"],
        )


READERS = {fn.__name__: fn for fn in (ej56, abs_transfers, wdi, eurostat, ons, fred)}


def tidy(rows, meta):
    seen = set()
    data = []
    for place, when, metric, number in rows:
        if number in (None, "", ".", "..", ":"):
            continue
        if (
            place is None
            or metric is None
            or not str(place).strip()
            or not str(metric).strip()
        ):
            raise ValueError("Missing place or metric")
        label, freq = period(when, meta.get("frequency"))
        meta["frequency"] = freq
        key = (str(place), label, str(metric))
        if key in seen:
            raise ValueError(
                f"Duplicate observation {key}; select one series or aggregate explicitly."
            )
        seen.add(key)
        data.append((*key, float(number)))
    if not data:
        raise ValueError("No numeric observations found")
    frame = pl.DataFrame(data, schema=list(FIELDS), orient="row").sort(
        "Place", "Metric", "Period"
    )
    if not frame["Value"].is_finite().all():
        raise ValueError("Non-finite observations")
    return frame


def store(key, frame, meta):
    provider, name = key.split(":", 1)
    if not re.fullmatch(r"[a-z0-9-]+", provider) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]*", name
    ):
        raise ValueError(f"Invalid dataset ID {key!r}")
    if frame.is_empty():
        raise ValueError("No data to store")
    parent = stats.ROOT / provider / name
    parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(meta, sort_keys=True, ensure_ascii=False, indent=2)
    with TemporaryDirectory(dir=parent) as tmp:
        path = Path(tmp) / "data.parquet"
        frame.write_parquet(path, compression="zstd")
        digest = hashlib.sha256(text.encode())
        digest.update(path.read_bytes())
        version = digest.hexdigest()
        folder = parent / version
        if not folder.exists():
            (Path(tmp) / "metadata.json").write_text(text)
            Path(tmp).rename(folder)
    return version, folder / "data.parquet"


def fetch(key):
    meta = DATASETS[key].copy()
    url = meta["url"]
    if meta["reader"] == "abs_transfers":
        page = stats.download(url).decode()
        link = re.search(r'href="([^"]*/643202\.xlsx)"', page)
        if not link:
            raise ValueError("ABS Table 2 not found on latest release page")
        url = meta["file"] = urljoin(url, link[1])
    # FRED's CSV host can stall on urllib's HTTP/1.1 connections.
    if meta["reader"] == "fred" and shutil.which("curl"):
        response = subprocess.run(
            ["curl", "-q", "-fsSL", "--max-time", "30", url], capture_output=True
        )
        if response.returncode:
            raise OSError(response.stderr.decode(errors="replace"))
        raw = response.stdout
    else:
        raw = stats.download(url)
    frame = tidy(READERS[meta["reader"]](raw), meta)
    return store(key, frame, meta)


def local_data(args):
    path = caller_path(args.file)
    raw = path.read_bytes()
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        sep = args.delimiter or ("\t" if ext == ".tsv" else ",")
        frame = pl.read_csv(
            raw, separator=sep, infer_schema_length=None, try_parse_dates=True
        )
    elif ext == ".xlsx":
        rows = worksheet(raw, args.sheet)
        header = (
            [str(x).strip() if x is not None else "" for x in rows[0]] if rows else []
        )
        if not header or not all(header) or len(set(header)) != len(header):
            raise ValueError(
                "The Excel header row must have unique nonempty column names"
            )
        frame = pl.DataFrame(
            rows[1:],
            schema=header,
            orient="row",
            infer_schema_length=None,
            strict=False,
        )
    elif ext in (".ndjson", ".jsonl"):
        frame = pl.read_ndjson(io.BytesIO(raw), infer_schema_length=None)
    elif ext == ".json":
        records = json.loads(raw)
        if args.records:
            records = records[args.records]
        if not isinstance(records, list) or not all(
            isinstance(row, dict) for row in records
        ):
            raise ValueError(
                "Expected an array of JSON objects. Use --records KEY for a nested array."
            )
        frame = pl.from_dicts(records, infer_schema_length=None)
    else:
        raise ValueError("Expected CSV, TSV, XLSX, JSON, JSONL or NDJSON")
    meta = {
        "title": args.name,
        "provider": "Local file",
        "file": path.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    for field in (
        "sheet",
        "delimiter",
        "records",
        "unit",
        "frequency",
        "measure",
        "statistic",
        "basis",
        "quality",
        "geography",
        "currency",
        "note",
        "url",
        "period",
        "place",
        "location",
        "metric",
        "value",
    ):
        if getattr(args, field):
            meta[field] = getattr(args, field)
    if args.period or args.value:
        if not args.period or not args.value:
            raise ValueError("Use both --period COLUMN and --value COLUMN")

        def observations():
            for r in frame.iter_rows(named=True):
                place = r[args.place] if args.place else args.location or args.name
                metric = r[args.metric] if args.metric else args.measure or args.value
                yield place, r[args.period], metric, r[args.value]

        return tidy(observations(), meta), meta
    meta["raw"] = True
    return frame, meta


def resolve(key):
    key = ALIASES.get(key, key)
    if key.startswith("owid:"):
        return key[5:]
    if ":" not in key:
        return "local:" + key
    if not key.startswith("local:") and key not in DATASETS:
        raise ValueError(f"Unregistered dataset {key}. Run 'atlas providers'.")
    return key


def get(db, key, refresh=False, offline=False):
    if ":" not in key:
        return stats.get(db, key, refresh, offline)
    if key.startswith("local:"):
        if refresh:
            raise ValueError(f"Re-import {key} to update a local file.")
        offline = True
    return stats.get(db, key, refresh, offline, loader=fetch)


def describe(key, path, checked):
    if ":" not in key:
        return stats.describe(key, path, checked)
    meta = json.loads(path.with_name("metadata.json").read_text())
    frame = pl.scan_parquet(path)
    print(f"{stats.view_name(key)} · {meta['title']} · checked {checked.isoformat()}")
    print(path)
    if meta.get("raw"):
        print(frame.collect_schema())
    else:
        print(
            meta["frequency"],
            meta.get("unit", ""),
            frame.select(
                pl.col("Period").min().alias("first"),
                pl.col("Period").max().alias("last"),
            )
            .collect()
            .row(0),
        )
        print(
            "Metrics:",
            ", ".join(frame.select("Metric").unique().head(10).collect()["Metric"]),
        )
    print(meta.get("note", ""))
    print(meta.get("url", ""))

"""Time-series selection, comparisons and pinned analysis recipes."""

import json
import re
from pathlib import Path

import polars as pl

import catalog
import providers
import stats


def steps(label, frequency, offset):
    per_year = providers.PERIODS[frequency]
    part = 1 if per_year == 1 else int(label[5:])
    y, i = divmod(int(label[:4]) * per_year + part - 1 + offset, per_year)
    if per_year == 1:
        return str(y)
    return f"{y}Q{i + 1}" if per_year == 4 else f"{y}-{i + 1:02}"


def timeline(first, last, freq):
    labels = []
    while first <= last:
        labels.append(first)
        first = steps(first, freq, 1)
    return labels


def select(path, key, place, metric):
    meta = json.loads(path.with_name("metadata.json").read_text())
    if meta.get("raw"):
        raise ValueError(
            f"{key} is a raw table; re-import with --period and --value for a comparison."
        )
    if ":" not in key:
        item = {"slug": key, "column": metric}
        catalog.complete_metric(item, path, meta)
        frame = pl.scan_parquet(path)
        if place:
            frame = frame.filter(
                (pl.col("Entity") == place) | (pl.col("Code") == place)
            )
        frame = frame.select(
            pl.col("Entity").alias("Place"),
            pl.col("Year").cast(pl.String).alias("Period"),
            pl.lit(item["label"]).alias("Metric"),
            pl.col(item["column"]).cast(pl.Float64).alias("Value"),
        ).drop_nulls()
        meta = dict(
            title=meta["chart"]["title"],
            provider="Our World in Data",
            frequency="annual",
            url=f"{stats.SITE}/grapher/{key}",
            unit=item["unit"],
            measure=item["label"],
            note=meta["chart"].get("citation", ""),
        )
    else:
        frame = pl.scan_parquet(path)
        if place:
            frame = frame.filter(pl.col("Place") == place)
        if metric:
            frame = frame.filter(pl.col("Metric") == metric)
    frame = frame.collect().sort("Period")
    if not frame.height:
        raise ValueError(
            f"No data for {key} {place or ''} {metric or ''}. Use 'atlas get {key}' to inspect."
        )
    if frame["Place"].n_unique() != 1:
        examples = ", ".join(sorted(frame["Place"].unique())[:5])
        raise ValueError(f"Choose one place with '{key}@Place'. Examples: {examples}")
    result = []
    for (name,), group in frame.group_by("Metric", maintain_order=True):
        if group["Period"].n_unique() != group.height:
            raise ValueError(f"Duplicate periods in {key}: {name}")
        values = dict(zip(group["Period"], group["Value"]))
        result.append(
            dict(
                key=key,
                place=group["Place"][0],
                name=name,
                meta=meta,
                version=path.parent.name,
                values=values,
            )
        )
    return result


def assess(items):
    """Conservative policy for shared axes, not a statistical significance score."""
    reasons = []
    specs = [item["meta"] for item in items]
    if len(items) < 2:
        return ["Only one series selected."]
    if any(
        b.get("statistic") in a.get("incompatible", []) for a in specs for b in specs
    ):
        reasons.append(
            "Provider restriction: ABS says not to compare changes in sale medians with price-index movements."
        )
    for key in (
        "measure",
        "statistic",
        "frequency",
        "unit",
        "currency",
        "geography",
        "basis",
        "quality",
    ):
        values = {s.get(key) or "unspecified" for s in specs}
        if len(values) > 1:
            reasons.append(f"Different {key}: " + " / ".join(sorted(values)))
        elif "unspecified" in values and key not in ("currency", "basis", "quality"):
            reasons.append(f"Unknown {key}")
        elif (
            "unspecified" in values
            and key in ("basis", "quality")
            and any(
                s.get("currency") or "price" in s.get("measure", "").lower()
                for s in specs
            )
        ):
            reasons.append(f"Unknown price {key}")
    if len({s["name"] for s in items}) > 1:
        reasons.append("Different series or property definitions")
    return reasons


def analyse(recipe, db=None, *, refresh=False, offline=False, pins=None):
    paths = {}
    items = []
    for selector in recipe["series"]:
        source, _, metric = selector.partition("#")
        dataset, _, place = source.partition("@")
        key = providers.resolve(dataset)
        if key not in paths:
            if pins is not None:
                paths[key] = pins[key]
            else:
                paths[key] = str(providers.get(db, key, refresh, offline)[0])
        items.extend(select(Path(paths[key]), key, place, metric))
    if not items or len(items) > 12:
        raise ValueError(
            "Select 1–12 series. Use 'provider:id@Place#Metric' to narrow the selection."
        )
    if len({(i["key"], i["place"], i["name"]) for i in items}) != len(items):
        raise ValueError("Duplicate series; choose distinct places or measures")
    reasons = assess(items)
    shared = sorted(set.intersection(*(set(i["values"]) for i in items)))
    if len(shared) < 2:
        reasons.append(
            "No common observation window; showing each series over its own coverage."
        )
        if recipe.get("start") or recipe.get("end") or recipe.get("years"):
            raise ValueError(
                "No matching period range. Omit date limits to see separate histories."
            )
    for item in items:
        freq = item["meta"]["frequency"]
        values = item.pop("values")
        dates = shared if len(shared) >= 2 else sorted(values)
        first = recipe.get("start") or dates[0]
        end = recipe.get("end") or dates[-1]
        if recipe.get("years") is not None:
            first = steps(end, freq, -recipe["years"] * providers.PERIODS[freq])
        if first not in dates or end not in dates or first >= end:
            raise ValueError(
                f"Need observed start and end in {dates[0]}…{dates[-1]}; got {first}…{end}."
            )
        item["dates"] = timeline(dates[0], dates[-1], freq)
        item["values"] = [values.get(d) for d in item["dates"]]
        item.update(start=first, end=end)
    return {
        "series": items,
        "reasons": reasons,
        "shared": shared,
        "pins": paths,
        "recipe": recipe,
    }


def endpoints(item):
    start, end = item["start"], item["end"]
    a, b = [item["values"][item["dates"].index(d)] for d in (start, end)]
    return a, b, (b / a - 1) * 100 if a > 0 else None


def explain(result):
    if result["reasons"]:
        print("Separate series only — no shared axis, gap or ranking.")
        for reason in result["reasons"]:
            print("  •", reason)
    else:
        print("Comparable on recorded fields; matching observations and units.")
    for item in result["series"]:
        a, b, delta = endpoints(item)
        meta = item["meta"]
        print(
            f"\n{item['place']} · {item['name']} · {meta.get('statistic', 'unspecified')} · {item['key']}"
        )
        change = (
            f"{b - a:+.2f} percentage points"
            if meta.get("unit") == "%"
            else f"{delta:+.2f}%"
            if delta is not None
            else "relative change undefined"
        )
        print(
            f"  {item['start']} → {item['end']}: {a:,.10g} → {b:,.10g} {meta.get('unit', '')} ({change})"
        )
    for key in result["pins"]:
        meta = next(i["meta"] for i in result["series"] if i["key"] == key)
        details = " · ".join(
            meta[k] for k in ("frequency", "geography", "basis", "quality") if k in meta
        )
        print(f"\n{key} · {meta['provider']} · {details}: {meta.get('note', '')}")
        for field in ("url", "methodology"):
            if field in meta:
                print(meta[field])


def retain(result):
    key = stats.remember(
        "comparison", {"recipe": result["recipe"], "pins": result["pins"]}
    )
    print(f"Replay: atlas replay {key}")


def history(limit):
    files = sorted(
        (stats.ROOT / "history").glob("*.json"),
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    for f in files[:limit]:
        r = json.loads(f.read_text())
        text = r.get("query") or " ".join(r["recipe"]["series"])
        print(f"{f.stem}  {r['kind']:11}  {' '.join(text.split())[:110]}")


def replay(key):
    path = stats.ROOT / "history" / f"{key}.json"
    if not re.fullmatch(r"[a-f0-9]{16}", key) or not path.is_file():
        raise ValueError("Unknown analysis ID. See 'atlas history'.")
    record = json.loads(path.read_text())
    if record["kind"] == "comparison":
        explain(analyse(record["recipe"], pins=record["pins"]))
    else:
        with stats.duckdb.connect() as db:
            db.execute("CREATE SCHEMA owid")
            for name, file in record["pins"].items():
                stats.register_view(db, name, file)
            if "snapshots" in record:
                db.execute("""
                    CREATE TABLE snapshots(slug VARCHAR,version VARCHAR,path VARCHAR,saved_at TIMESTAMPTZ,checked_at TIMESTAMPTZ);
                    CREATE VIEW catalog AS SELECT * FROM snapshots
                    QUALIFY row_number() OVER (PARTITION BY slug ORDER BY saved_at DESC)=1
                """)
                if record["snapshots"]:
                    db.executemany(
                        "INSERT INTO snapshots VALUES (?,?,?,?,?)", record["snapshots"]
                    )
            stats.sql(db, record["query"], record=False)

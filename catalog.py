"""Resolve the short names used by Data Atlas recipes."""

import json
import re
from pathlib import Path

import polars as pl

BASE = Path(__file__).parent
ASSETS = BASE / "visualisations"


def metrics():
    return json.loads((BASE / "metrics.json").read_text())


def resolve_metric(item, known):
    if isinstance(item, dict):
        return item.copy()
    if isinstance(item, str) and item in known:
        return known[item].copy()
    if isinstance(item, str) and item.startswith("owid:"):
        _, slug, *column = item.split(":", 2)
        return {"slug": slug, "column": column[0] if column else None}
    raise ValueError(
        f"Unknown metric {item!r}. Run 'atlas metrics' or use owid:CHART-SLUG."
    )


def complete_metric(metric, path, metadata):
    """Only infer fields if the chart has an unambiguous numeric series."""
    slug = metric["slug"]
    schema = pl.read_parquet_schema(path)
    if (
        not {"Code", "Entity", "Year"} <= schema.keys()
        or not schema["Year"].is_integer()
    ):
        raise ValueError(f"{slug} is not an annual country series")
    columns = [k for k, dtype in schema.items() if k != "Year" and dtype.is_numeric()]
    column = metric.get("column")
    if not column and len(columns) == 1:
        column = columns[0]
    if column not in columns:
        choices = ", ".join(f"owid:{slug}:{k}" for k in columns)
        raise ValueError(
            f"{slug}: choose one numeric column: {choices or 'none available'}"
        )
    metric["column"] = column
    fields = metadata["columns"]
    field = fields.get(column) or next(
        (v for v in fields.values() if v.get("titleShort") == column), {}
    )
    metric.setdefault("label", field.get("titleShort") or column)
    metric.setdefault("unit", field.get("unit") or field.get("shortUnit") or "")
    metric.setdefault("decimals", 0 if schema[column].is_integer() else 2)


def components():
    registry = json.loads((ASSETS / "components.json").read_text())
    for path in sorted((ASSETS / "components").glob("*.json")):
        if path.stem in registry or not re.fullmatch(r"[a-z][a-z0-9-]*", path.stem):
            raise ValueError(f"Invalid or duplicate component: {path.name}")
        info = json.loads(path.read_text())
        if (
            not info.get("label")
            or not info.get("description")
            or not path.with_suffix(".js").is_file()
        ):
            raise ValueError(
                f"{path.name} requires label, description and a matching .js file"
            )
        registry[path.stem] = dict(info, slot="tab", plugin=True)
    return registry


def select_components(names, count):
    registry = components()
    if names is None:
        names = [
            name
            for name, spec in registry.items()
            if not spec.get("plugin") and count >= spec.get("minMetrics", 1)
        ]
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError("components must be a list of component names")
    selected = {}
    for name in names:
        if name not in registry:
            raise ValueError(f"Unknown component {name!r}. Run 'atlas components'.")
        if name in selected:
            raise ValueError(f"Duplicate component: {name}")
        spec = registry[name]
        minimum = spec.get("minMetrics", 1)
        if count < minimum:
            raise ValueError(
                f"{name} needs at least {minimum} metrics. Try 'trend' for one metric."
            )
        selected[name] = spec
    if not any(spec["slot"] == "tab" for spec in selected.values()):
        raise ValueError(
            "Include at least one tab, e.g. trend or data. See 'atlas components'."
        )
    return selected


def plugin_script(selected):
    scripts = []
    for name, spec in selected.items():
        if spec.get("plugin"):
            source = (
                (ASSETS / "components" / f"{name}.js")
                .read_text()
                .strip()
                .removesuffix(";")
            )
            scripts.append(f'"{name}": (\n{source}\n)')
    return "{\n" + ",\n".join(scripts) + "\n}"

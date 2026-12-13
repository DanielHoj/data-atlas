"""Reproduce the numeric reference and compare completed sessions without starting models."""

import json
import re
import subprocess
from pathlib import Path
from time import perf_counter

import series
import stats

BASE = Path(__file__).parent


def verify(name, case):
    pins = {}
    for key, version in case["versions"].items():
        path = stats.ROOT.joinpath(*key.split(":"), version, "data.parquet")
        if not path.exists():
            raise ValueError(
                f"Missing original {key} snapshot {version}. Benchmarks use fixed vintages."
            )
        pins[key] = str(path)
    if name == "growth-carbon":
        with stats.duckdb.connect() as db:
            db.execute("CREATE SCHEMA owid")
            for key, path in pins.items():
                stats.register_view(db, key.removeprefix("owid:"), path)
            row = db.execute((BASE / "analyses/uk.sql").read_text()).fetchone()
        if not row or list(row) != [2000, 2024, *case["expected"]]:
            raise ValueError(
                f"{name}: latest common period or data changed: {row}. Review the reference."
            )
        return case["expected"]
    if len(case["changes"]) != 4:
        raise ValueError("Incomplete housing reference")
    for index, start in enumerate(["2006Q2", "2021Q2"]):
        result = series.analyse(dict(case["recipe"], start=start), pins=pins)
        if not any(r.startswith("Provider restriction") for r in result["reasons"]):
            raise ValueError("Benchmark failure: missing ABS comparison restriction")
        changes = {
            i["name"]: round(series.endpoints(i)[2], 2) for i in result["series"]
        }
        if changes != {k: v[index] for k, v in case["changes"].items()}:
            raise ValueError(f"Housing change mismatch from {start}: {changes}")
    return [v[0] for v in case["changes"].values()]


def inspect_session(session, case, expected):
    if not re.fullmatch(r"ses_[a-zA-Z0-9]+", session):
        raise ValueError("Expected an OpenCode session ID")
    export = subprocess.run(
        ["opencode", "session", "export", session], capture_output=True, text=True
    )
    if export.returncode:
        raise ValueError(f"Unable to export session {session}")
    data = json.loads(export.stdout)
    info = data["info"]
    replies = [m for m in data["messages"] if m["type"] == "assistant"]
    if not replies:
        raise ValueError("No response in session")
    # Only use the final visible answer and tool metadata. Do not save transcripts.
    final = next(
        (
            " ".join(p["text"] for p in m["content"] if p["type"] == "text")
            for m in reversed(replies)
            if any(p["type"] == "text" for p in m["content"])
        ),
        "",
    )
    tools = [p for m in replies for p in m["content"] if p["type"] == "tool"]
    commands = [
        p["state"]["input"].get("command", "") for p in tools if p["name"] == "shell"
    ]
    values = [
        float(x)
        for x in re.findall(
            r"(?<![\d.])([+-]?\d+(?:\.\d+)?)\s*%", final.replace("−", "-")
        )
    ]
    matches = sum(any(abs(x - v) <= 0.51 for x in values) for v in expected)
    checks = {
        k: bool(re.search(pattern, final, re.I | re.S))
        for k, pattern in case["evidence"].items()
    }
    tokens = info["tokens"]
    model = info.get("model", {})
    elapsed = (info["time"]["updated"] - info["time"]["created"]) / 1000
    print(
        f"\n{session} · {model.get('providerID')}/{model.get('id')} · {model.get('variant', '')}"
    )
    print(
        f"{elapsed:.1f}s session span · {len(tools)} calls · {sum(p['name'] == 'websearch' for p in tools)} web searches"
    )
    print(
        f"Recorded tokens: {tokens['input']} input · {tokens['output']} output · {tokens.get('cache', {}).get('read', 0)} cache reads"
    )
    print(
        f"Signed % values found: {matches}/{len(expected)} · evidence cues: {sum(checks.values())}/{len(checks)}"
    )
    print("Missing cues:", ", ".join(k for k, v in checks.items() if not v) or "none")
    print(
        "Warehouse commands:",
        sum(
            bool(
                re.search(
                    r"\batlas (compare|get|sql|build|replay|import|new)\b|stats\.py (sql|get)",
                    x,
                )
            )
            for x in commands
        ),
    )
    print("Explicit offline commands:", sum("--offline" in x for x in commands))


def run(sessions, name):
    case = json.loads((BASE / "benchmarks" / f"{name}.json").read_text())
    print(case["prompt"])
    start = perf_counter()
    expected = verify(name, case)
    print(
        f"PASS · {name} offline reference · {(perf_counter() - start) * 1000:.0f} ms · {expected}"
    )
    for session in sessions or []:
        inspect_session(session, case, expected)
    if sessions:
        print(
            "\nCues are approximate, not a correctness grade. Manually review the final answer:"
        )
        print(case["review"])

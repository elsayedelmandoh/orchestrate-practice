"""Check output.csv against the published output contract.

    python code/validate.py --csv output.csv

Exits 0 when every check passes, 1 when anything fails. It reads the file as the
grader would: parsed CSV records, not lines.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import evidence  # noqa: E402

EXPECTED_HEADER = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]
JSON_COLUMNS = [
    "allocations_json",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
]


def check(csv_path: Path) -> tuple[list[str], dict]:
    failures: list[str] = []
    stats = {"rows": 0, "cases": 0, "json_cells": 0, "empty_allocations": 0}

    raw = csv_path.read_bytes()
    if b"\r\n" in raw:
        failures.append("CRLF line endings found; the contract asks for LF")
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        failures.append("file is not valid UTF-8")

    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        if header != EXPECTED_HEADER:
            failures.append(f"header mismatch: {header}")
        rows = list(reader)

    ds = evidence.Dataset.load()
    wanted = {r["case_id"]: r for r in ds.requests}
    scopes_by_case = {
        r["case_id"]: evidence._rows(
            ds.conns["case_scopes"],
            "SELECT scope_id, eligible FROM case_scopes WHERE case_id = ?",
            (r["case_id"],),
        )
        for r in ds.requests
    }

    seen = set()
    for row in rows:
        case_id = (row.get("case_id") or "").strip()
        if not case_id:
            failures.append(f"row {stats['rows'] + 2}: empty case_id")
            continue
        if case_id not in wanted:
            failures.append(f"{case_id}: not a scored request")
        if case_id in seen:
            failures.append(f"{case_id}: duplicate row")
        seen.add(case_id)
        stats["rows"] += 1

        parsed = {}
        for column in JSON_COLUMNS:
            cell = row.get(column) or ""
            if "\n" in cell:
                failures.append(f"{case_id}: {column} is not single-line")
            try:
                value = json.loads(cell)
            except json.JSONDecodeError as exc:
                failures.append(f"{case_id}: {column} is not JSON ({exc.msg})")
                continue
            if not isinstance(value, list):
                failures.append(f"{case_id}: {column} is not an array")
                continue
            if any(not isinstance(item, dict) for item in value):
                failures.append(f"{case_id}: {column} has a non-object entry")
            parsed[column] = value
            stats["json_cells"] += 1

        allocations = parsed.get("allocations_json", [])
        if not allocations:
            stats["empty_allocations"] += 1
        budget = float(wanted.get(case_id, {}).get("budget_usd") or 0)
        eligible = {s["scope_id"] for s in scopes_by_case.get(case_id, []) if str(s["eligible"]).strip() == "1"}
        total = 0.0
        for item in allocations:
            scope = (item.get("scope") or {}).get("scope_id")
            ad = item.get("ad_variant_id")
            amount = item.get("allocation_usd")
            if not ad:
                failures.append(f"{case_id}: allocation without ad_variant_id")
            if scope not in eligible:
                failures.append(f"{case_id}: allocation to {scope} which is not an eligible scope")
            if not isinstance(amount, (int, float)):
                failures.append(f"{case_id}: allocation amount {amount!r} is not a number")
            else:
                total += amount
        unallocated = row.get("unallocated_budget_usd")
        try:
            unallocated_value = float(unallocated)
        except (TypeError, ValueError):
            failures.append(f"{case_id}: unallocated_budget_usd {unallocated!r} is not a number")
            unallocated_value = None
        if budget and total > budget + 0.001:
            failures.append(f"{case_id}: allocations {total} exceed budget {budget}")
        if unallocated_value is not None and budget and abs(total + unallocated_value - budget) > 0.51:
            failures.append(
                f"{case_id}: allocations {total} + unallocated {unallocated_value} != budget {budget}"
            )
        if not (row.get("rationale") or "").strip():
            failures.append(f"{case_id}: empty rationale")

    missing = set(wanted) - seen
    if missing:
        failures.append(f"{len(missing)} scored cases missing, e.g. {sorted(missing)[:5]}")
    stats["cases"] = len(seen)
    return failures, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate output.csv against the contract.")
    parser.add_argument("--csv", default=str(ROOT / "output.csv"))
    args = parser.parse_args(argv)
    path = Path(args.csv)
    if not path.is_file():
        print(f"missing {path}", file=sys.stderr)
        return 2
    failures, stats = check(path)
    print(json.dumps(stats, indent=2))
    if failures:
        print(f"\n{len(failures)} problem(s):")
        for item in failures[:60]:
            print(f"  - {item}")
        if len(failures) > 60:
            print(f"  ... and {len(failures) - 60} more")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

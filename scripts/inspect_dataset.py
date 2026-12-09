"""Inspect a starter repo's dataset and draft the challenge file.

Saturday's job is to point this at the December starter repo and get a
`challenge.json` skeleton in one command, instead of reading CSV headers by hand.

    python scripts/inspect_dataset.py --dataset ../hackerrank-orchestrate-december26/dataset
    python scripts/inspect_dataset.py --dataset dataset --write challenge.json

It lists every CSV with its columns, row count and a sample row, takes the output
columns from a template `output.csv` when the repo ships one, guesses the id
column, and writes the draft. The prompt wording and the column meanings are the
only parts left for a human.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MAX_ROWS_COUNTED = 2_000_000
SAMPLE_CHARS = 60


def count_rows(path: Path) -> int:
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        reader = csv.reader(handle)
        next(reader, None)
        return sum(1 for _ in reader)


def scan(dataset_dir: Path) -> list[dict]:
    found = []
    for path in sorted(dataset_dir.glob("*.csv")):
        with path.open(newline="", encoding="utf-8", errors="replace") as handle:
            reader = csv.DictReader(handle)
            columns = list(reader.fieldnames or [])
            sample = next(reader, {})
        found.append(
            {
                "file": path.name,
                "columns": columns,
                "rows": count_rows(path),
                "sample": {key: str(value)[:SAMPLE_CHARS] for key, value in sample.items()},
            }
        )
    return found


def guess_id_column(columns: list[str]) -> str:
    for column in columns:
        if column.lower() == "id":
            return column
    for column in columns:
        if column.lower().endswith("_id"):
            return column
    return columns[0] if columns else "id"


def template_columns(dataset_dir: Path) -> list[str]:
    template = dataset_dir / "output.csv"
    if not template.is_file():
        return []
    with template.open(newline="", encoding="utf-8", errors="replace") as handle:
        return list(csv.DictReader(handle).fieldnames or [])


def pick_input(scan_result: list[dict], output_columns: list[str]) -> dict:
    """The rows to answer are the CSV that is not a lookup table and not the template."""
    candidates = [item for item in scan_result if item["file"] != "output.csv"]
    if not candidates:
        return {}
    for preferred in ("requests.csv", "request.csv", "input.csv", "items.csv", "messages.csv"):
        for item in candidates:
            if item["file"] == preferred:
                return item
    if output_columns:
        overlap = [
            item
            for item in candidates
            if set(output_columns) & set(item["columns"])
        ]
        if overlap:
            return overlap[0]
    return sorted(candidates, key=lambda item: item["rows"])[0]


def draft(dataset_dir: Path, scan_result: list[dict]) -> dict:
    output_columns = template_columns(dataset_dir)
    chosen = pick_input(scan_result, output_columns)
    columns = chosen.get("columns") or []
    id_column = guess_id_column(columns)
    if not output_columns:
        output_columns = [id_column, "answer", "reason"]

    meanings = {
        column: "describe this column's allowed values"
        for column in output_columns
        if column != id_column
    }
    return {
        "dataset_dir": str(dataset_dir),
        "input_file": chosen.get("file", "requests.csv"),
        "id_column": id_column,
        "output_columns": output_columns,
        "prompt_template": "prompts/row.md",
        "answer_schema": meanings,
        "usage_report": "code/evaluation/usage_report.md",
        "price_per_1m_input": 0,
        "price_per_1m_output": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Draft challenge.json from a dataset folder.")
    parser.add_argument("--dataset", default="dataset", help="Folder holding the CSVs.")
    parser.add_argument("--write", default="challenge.draft.json", help="Where to write the draft.")
    parser.add_argument("--quiet", action="store_true", help="Only write the draft.")
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset)
    if not dataset_dir.is_dir():
        print(f"error: {dataset_dir} is not a folder", file=sys.stderr)
        return 2

    scan_result = scan(dataset_dir)
    if not scan_result:
        print(f"error: no CSV files in {dataset_dir}", file=sys.stderr)
        return 2

    if not args.quiet:
        print(f"{dataset_dir}: {len(scan_result)} CSV files")
        for item in scan_result:
            print(f"\n{item['file']}: {item['rows']} rows, {len(item['columns'])} columns")
            print("  columns: " + ", ".join(item["columns"][:12]))
            sample = ", ".join(f"{key}={value!r}" for key, value in list(item["sample"].items())[:4])
            print(f"  sample: {sample}")

    result = draft(dataset_dir, scan_result)
    out = Path(args.write)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    if not args.quiet:
        print(f"\nwrote {out}")
        print(f"  input_file: {result['input_file']}")
        print(f"  id_column: {result['id_column']}")
        print(f"  output_columns: {', '.join(result['output_columns'])}")
        print("  next: fill the column meanings in answer_schema and write prompts/row.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())

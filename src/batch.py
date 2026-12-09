"""Run the agent over a dataset of rows and write the submission CSV.

The HackerRank Orchestrate starter repos hand you a `dataset/` folder and ask for
one output row per input row, with exact columns, in `dataset/output.csv`. This
runs the loop once per row, pulls the model's JSON answer into those columns, and
writes the CSV plus the usage report the submission has to include.

    python src/batch.py --challenge challenge.json --limit 3   # smoke test
    python src/batch.py --challenge challenge.json             # whole dataset

Nothing about the challenge is hardcoded: file names, id column, output columns
and the prompt come from the challenge JSON (see challenge.example.json).
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from agent import Agent, AgentError
from config import Config, ConfigError, load_config
from llm import ChatModel, ModelError
from tools import make_tools

ROOT = Path(__file__).resolve().parent.parent
SEED = 42
JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)
MAX_CELL_CHARS = 2_000

EXIT_OK = 0
EXIT_ROWS_FAILED = 1
EXIT_SETUP = 2


@dataclass
class Challenge:
    """Everything the batch runner needs, read from one JSON file."""

    dataset_dir: Path
    input_file: str
    id_column: str
    output_columns: list[str]
    prompt_template: Path
    answer_schema: dict[str, Any] = field(default_factory=dict)
    allowed_values: dict[str, list[str]] = field(default_factory=dict)
    usage_report: Path | None = None
    price_per_1m_input: float = 0.0
    price_per_1m_output: float = 0.0

    @classmethod
    def load(cls, path: Path) -> "Challenge":
        data = json.loads(path.read_text(encoding="utf-8"))
        base = path.resolve().parent
        schema = dict(data.get("answer_schema") or {})
        allowed = {
            key: list(spec["allowed"])
            for key, spec in schema.items()
            if isinstance(spec, dict) and spec.get("allowed")
        }
        report = data.get("usage_report")
        return cls(
            dataset_dir=(base / data.get("dataset_dir", "dataset")).resolve(),
            input_file=data.get("input_file", "requests.csv"),
            id_column=data.get("id_column", "request_id"),
            output_columns=list(data["output_columns"]),
            prompt_template=(base / data["prompt_template"]).resolve(),
            answer_schema=schema,
            allowed_values=allowed,
            usage_report=(base / report).resolve() if report else None,
            price_per_1m_input=float(data.get("price_per_1m_input") or 0.0),
            price_per_1m_output=float(data.get("price_per_1m_output") or 0.0),
        )


def read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def write_rows(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def _meaning(spec: Any) -> str:
    """A schema entry is either the meaning, or a dict with meaning and allowed values."""
    if isinstance(spec, dict):
        meaning = str(spec.get("meaning", "")).strip()
        allowed = spec.get("allowed") or []
        if allowed:
            meaning += f" (one of: {', '.join(str(item) for item in allowed)})"
        return meaning
    return str(spec)


def render_prompt(template: str, row: dict[str, str], schema: dict[str, Any]) -> str:
    row_text = "\n".join(
        f"- {key}: {value}" for key, value in row.items() if str(value or "").strip()
    )
    schema_text = "\n".join(f"- {key}: {_meaning(spec)}" for key, spec in schema.items())
    return template.replace("{row}", row_text).replace("{schema}", schema_text)


def _cell(value: Any) -> str:
    if isinstance(value, (list, tuple, dict)):
        value = json.dumps(value, ensure_ascii=False)
    text = str(value if value is not None else "").strip().replace("\r", " ").replace("\n", " ")
    return text[:MAX_CELL_CHARS]


def parse_answer(text: str, columns: list[str], id_column: str) -> tuple[dict[str, str], bool]:
    """Pull one JSON object out of the answer. Returns (cells, complete)."""
    wanted = [column for column in columns if column != id_column]
    match = JSON_OBJECT.search(text or "")
    if not match:
        return ({column: "" for column in wanted}, False)
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return ({column: "" for column in wanted}, False)
    if not isinstance(parsed, dict):
        return ({column: "" for column in wanted}, False)
    cells = {column: _cell(parsed.get(column, "")) for column in wanted}
    return (cells, all(cells[column] for column in wanted))


def write_usage_report(
    path: Path,
    *,
    challenge: Challenge,
    config: Config,
    stats: dict[str, Any],
) -> None:
    rows = max(stats["rows_done"], 1)
    input_tokens = stats["prompt_tokens"]
    output_tokens = stats["completion_tokens"]
    cost = (
        input_tokens / 1_000_000 * challenge.price_per_1m_input
        + output_tokens / 1_000_000 * challenge.price_per_1m_output
    )
    lines = [
        "# Usage report",
        "",
        f"- Model: `{config.provider}:{config.model}`",
        f"- Rows written: {stats['rows_done']} ({stats['rows_ok']} complete, {stats['rows_failed']} incomplete)",
        f"- Rows with a value outside the allowed set: {stats['rows_invalid']}",
        f"- Model calls: {stats['model_calls']}",
        f"- Tool calls: {stats['tool_calls']}",
        f"- Input tokens: {input_tokens}",
        f"- Output tokens: {output_tokens}",
        f"- Average per row: {input_tokens // rows} input, {output_tokens // rows} output",
        f"- Wall clock: {stats['duration_s']:.1f}s",
        "",
    ]
    if challenge.price_per_1m_input or challenge.price_per_1m_output:
        lines += [
            f"- Price used: {challenge.price_per_1m_input}/1M input, "
            f"{challenge.price_per_1m_output}/1M output",
            f"- Estimated total cost: {cost:.4f}",
            f"- Estimated cost per row: {cost / rows:.4f}",
        ]
    else:
        lines += ["- Estimated cost: no price configured in the challenge JSON, so none is claimed"]
    lines += ["", "Token counts come from the provider's own usage field, summed across every call."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the agent over a dataset and write output.csv.")
    parser.add_argument("--challenge", default=str(ROOT / "challenge.json"), help="Challenge JSON (see challenge.example.json).")
    parser.add_argument("--limit", type=int, help="Only run the first N rows.")
    parser.add_argument("--delay", type=float, default=0.0, help="Seconds to wait between rows.")
    parser.add_argument("--out", help="Where to write the CSV. Default: <dataset>/output.csv")
    parser.add_argument("--force", action="store_true", help="Redo rows that already have output.")
    parser.add_argument("--logs-dir", default=str(ROOT / "logs"))
    parser.add_argument("--dry-run", action="store_true", help="Print the rendered prompt for the first row and stop.")
    parser.add_argument("--tool", default="orchestrate-practice", help="Name written to the transcript's tool= line.")
    parser.add_argument("--transcript-path", default=str(ROOT / "log.txt"))
    parser.add_argument("--no-transcript", action="store_true")
    return parser


def run(args: argparse.Namespace) -> int:
    load_dotenv(ROOT / ".env")
    random.seed(SEED)

    logs_dir = Path(args.logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=logs_dir / "batch.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        force=True,
    )

    try:
        challenge = Challenge.load(Path(args.challenge))
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: cannot read the challenge file: {exc}", file=sys.stderr)
        return EXIT_SETUP

    input_path = challenge.dataset_dir / challenge.input_file
    if not input_path.is_file():
        print(f"error: {input_path} does not exist", file=sys.stderr)
        return EXIT_SETUP
    if not challenge.prompt_template.is_file():
        print(f"error: prompt template {challenge.prompt_template} does not exist", file=sys.stderr)
        return EXIT_SETUP

    _, rows = read_rows(input_path)
    if not rows:
        print(f"error: {input_path} has no rows", file=sys.stderr)
        return EXIT_SETUP
    if challenge.id_column not in rows[0]:
        print(f"error: {input_path} has no {challenge.id_column!r} column", file=sys.stderr)
        return EXIT_SETUP
    if args.limit:
        rows = rows[: args.limit]

    template = challenge.prompt_template.read_text(encoding="utf-8")
    if args.dry_run:
        row = rows[0]
        print(f"prompt for row {row.get(challenge.id_column)!r} (no model call made):\n")
        print(render_prompt(template, row, challenge.answer_schema))
        return EXIT_OK

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_SETUP

    out_path = Path(args.out) if args.out else challenge.dataset_dir / "output.csv"
    results: dict[str, dict[str, str]] = {}
    if out_path.is_file() and not args.force:
        _, existing = read_rows(out_path)
        results = {
            row.get(challenge.id_column, ""): row
            for row in existing
            if row.get(challenge.id_column)
        }

    model = ChatModel(
        api_key=config.api_key,
        base_url=config.base_url,
        model=config.model,
        timeout=config.request_timeout,
    )
    tools = make_tools(challenge.dataset_dir.parent)
    stats = {
        "rows_done": 0,
        "rows_ok": 0,
        "rows_failed": 0,
        "model_calls": 0,
        "tool_calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "rows_invalid": 0,
        "duration_s": 0.0,
    }
    started = time.monotonic()

    print(f"running {config.provider}:{config.model} over {len(rows)} rows from {input_path.name}")
    for index, row in enumerate(rows, start=1):
        row_id = str(row.get(challenge.id_column, "")).strip()
        if not row_id:
            logging.warning("row %d has no id, skipped", index)
            continue
        if row_id in results:
            print(f"[{index}/{len(rows)}] {row_id}: already done, skipped")
            continue

        prompt = render_prompt(template, row, challenge.answer_schema)
        agent = Agent(
            task=prompt,
            model=model,
            tools=tools,
            max_steps=config.max_steps,
            time_budget=config.time_budget,
            max_consecutive_tool_errors=config.max_consecutive_tool_errors,
        )
        try:
            result = agent.run()
            cells, complete = parse_answer(result.text, challenge.output_columns, challenge.id_column)
            answer = result.text
        except (AgentError, ModelError) as exc:
            cells = {column: "" for column in challenge.output_columns if column != challenge.id_column}
            complete = False
            answer = f"error: {exc}"
            logging.error("row %s failed: %s", row_id, exc)

        stats["model_calls"] += agent.usage.get("model_calls", 0)
        stats["prompt_tokens"] += agent.usage.get("prompt_tokens", 0)
        stats["completion_tokens"] += agent.usage.get("completion_tokens", 0)
        stats["tool_calls"] += agent.tool_calls
        invalid = {
            column: cells.get(column, "")
            for column, allowed in challenge.allowed_values.items()
            if cells.get(column) and cells[column] not in allowed
        }
        if invalid:
            complete = False
            stats["rows_invalid"] += 1
            logging.warning("row %s has values outside the allowed set: %s", row_id, invalid)
            print(f"    warning: {row_id} outside the allowed set: {invalid}")

        stats["rows_done"] += 1
        stats["rows_ok" if complete else "rows_failed"] += 1
        results[row_id] = {challenge.id_column: row_id, **cells}
        write_rows(out_path, challenge.output_columns, [results[r[challenge.id_column]] for r in rows if r[challenge.id_column] in results])
        print(f"[{index}/{len(rows)}] {row_id}: {'ok' if complete else 'incomplete'} "
              f"({agent.usage.get('model_calls', 0)} calls) {answer[:60]!r}")
        logging.info("row %s complete=%s answer=%s", row_id, complete, answer[:500])

        if args.delay:
            time.sleep(args.delay)

    stats["duration_s"] = time.monotonic() - started
    write_rows(out_path, challenge.output_columns, [results[r[challenge.id_column]] for r in rows if r[challenge.id_column] in results])
    report_path = challenge.usage_report or (out_path.parent / "usage_report.md")
    write_usage_report(report_path, challenge=challenge, config=config, stats=stats)

    print(
        f"wrote {out_path} ({stats['rows_done']} rows: {stats['rows_ok']} complete, "
        f"{stats['rows_failed']} incomplete) and {report_path}"
    )
    if not args.no_transcript:
        try:
            from transcript import append_entry

            append_entry(
                tool=args.tool,
                prompt=f"Run the agent over {input_path.name} ({len(rows)} rows)",
                summary=(
                    f"Batch run over {len(rows)} rows: {stats['rows_done']} written, "
                    f"{stats['rows_ok']} complete, {stats['rows_failed']} incomplete, "
                    f"{stats['model_calls']} model calls, {stats['tool_calls']} tool calls, "
                    f"{stats['prompt_tokens']} input and {stats['completion_tokens']} output tokens."
                ),
                actions=[
                    f"ran python src/batch.py --challenge {args.challenge}",
                    f"wrote {out_path}",
                    f"wrote {report_path}",
                ],
                path=args.transcript_path,
            )
        except OSError as exc:
            print(f"warning: could not write the transcript entry: {exc}", file=sys.stderr)
    return EXIT_OK if stats["rows_failed"] == 0 else EXIT_ROWS_FAILED


def main(argv: list[str] | None = None) -> int:
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())

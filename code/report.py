"""Write evaluation/usage_report.md from the run log.

    python code/report.py --usage runs/usage.jsonl --out code/evaluation/usage_report.md

The numbers come from the provider's own usage metadata for every call, recorded by
main.py as each row finishes. Prices are passed in; when they are not, the report
says the cost line is unpriced rather than inventing a number.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def render(records: list[dict], price_in: float | None, price_out: float | None, requests: int) -> str:
    ok = [r for r in records if r.get("status") == "ok"]
    failed = [r for r in records if r.get("status") == "failed"]
    row_problems = [
        (row.get("case_id"), row.get("problems"))
        for record in ok
        for row in (record.get("rows") or [])
        if row.get("problems")
    ]
    by_model: dict[str, dict] = defaultdict(lambda: {"calls": 0, "prompt": 0, "output": 0, "provider": ""})
    for record in ok:
        key = record.get("model") or "unknown"
        bucket = by_model[key]
        bucket["calls"] += 1
        bucket["prompt"] += int(record.get("prompt_tokens") or 0)
        bucket["output"] += int(record.get("output_tokens") or 0)
        bucket["provider"] = record.get("provider") or bucket["provider"]

    total_prompt = sum(b["prompt"] for b in by_model.values())
    total_output = sum(b["output"] for b in by_model.values())
    total_calls = sum(b["calls"] for b in by_model.values())
    runs = len(ok) + len(failed)

    lines = [
        "# Token usage and cost",
        "",
        f"Run: the full scored set, {runs} model call(s) made, {len(ok)} answered, {len(failed)} failed.",
        f"Per-request averages use {requests} scored requests.",
        "",
        "| model | provider | calls | input tokens | output tokens |",
        "| --- | --- | --- | --- | --- |",
    ]
    for model, bucket in sorted(by_model.items()):
        lines.append(
            f"| {model} | {bucket['provider']} | {bucket['calls']} | {bucket['prompt']:,} | {bucket['output']:,} |"
        )
    lines += [
        f"| **total** | | **{total_calls}** | **{total_prompt:,}** | **{total_output:,}** |",
        "",
        f"- Total tokens: {total_prompt + total_output:,} (input {total_prompt:,}, output {total_output:,})",
        f"- Average per request: input {total_prompt / requests:,.0f}, output {total_output / requests:,.0f}, "
        f"total {(total_prompt + total_output) / requests:,.0f}",
        f"- Model calls per request: {total_calls / requests:.2f}",
        f"- Rows answered per call: {requests / total_calls:.2f}" if total_calls else "",
        f"- Rows whose answer needed a constraint fix or carried a warning: {len(row_problems)}",
    ]
    if price_in is not None and price_out is not None:
        cost = total_prompt / 1_000_000 * price_in + total_output / 1_000_000 * price_out
        lines += [
            f"- Estimated cost at USD {price_in:g}/1M input and {price_out:g}/1M output: "
            f"**USD {cost:,.4f}** total, USD {cost / requests:,.5f} per request",
        ]
    else:
        lines.append(
            "- Estimated cost: unpriced. This run used a free tier; pass --price-in and --price-out "
            "to price it at list rates."
        )
    if failed:
        lines += ["", "## Rows that failed", ""]
        for record in failed[:20]:
            who = record.get("case_id") or ",".join(record.get("case_ids") or []) or "unknown"
            lines.append(f"- {who}: {str(record.get('error'))[:160]}")
        if len(failed) > 20:
            lines.append(f"- ... and {len(failed) - 20} more")
    lines += [
        "",
        "Cost model: four scored requests per model call. The prompt carries, for each request, the",
        "request, the campaign brief, the case's scopes, the campaign's ads, the delivery and derived performance table, the",
        "outcome and secondary records at the cutoff, the spend limits, any completed comparison, and",
        "the video segment metrics. Retrieval, joins, metric arithmetic, CSV writing, validation and",
        "the evaluator are deterministic Python and make no model calls.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the usage report.")
    parser.add_argument("--usage", default=str(ROOT / "runs" / "usage.jsonl"))
    parser.add_argument("--out", default=str(HERE / "evaluation" / "usage_report.md"))
    parser.add_argument("--price-in", type=float, default=None)
    parser.add_argument("--price-out", type=float, default=None)
    parser.add_argument("--requests", type=int, default=500)
    args = parser.parse_args(argv)
    records = load(Path(args.usage))
    text = render(records, args.price_in, args.price_out, args.requests)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out} from {len(records)} record(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

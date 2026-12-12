"""Run the campaign agent over the scored requests and write output.csv.

    python code/main.py --dry-run --case case_01     # render the prompt, no model call
    python code/main.py --limit 3                    # three rows, then stop
    python code/main.py --resume                     # fill in whatever is missing
    python code/main.py                              # the full 500

The CSV is rewritten after every row, in input order, so a crash or a quota wall
costs one row. Rows already present are skipped unless --force is passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import creative  # noqa: E402
import evidence  # noqa: E402
import prompt as prompt_mod  # noqa: E402
from llm import Model, ModelError  # noqa: E402

OUTPUT_COLUMNS = [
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
USAGE_LOG = HERE.parent / "runs" / "usage.jsonl"
JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply, fences and prose included."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = JSON_OBJECT.search(text)
        if not match:
            raise
        return json.loads(match.group(0))


def normalise(answer: dict, pack: dict) -> dict:
    """Shape one answer into the CSV columns and record what is wrong with it."""
    problems: list[str] = []
    row = {"case_id": pack["case_id"]}

    allocations = answer.get("allocations_json")
    if not isinstance(allocations, list):
        allocations = []
        problems.append("allocations_json not a list")
    clean_allocations = []
    eligible = {s["scope_id"] for s in pack["scopes"] if str(s["eligible"]).strip() == "1"}
    scope_caps = {}
    for scope in pack["scopes"]:
        try:
            scope_caps[scope["scope_id"]] = float(scope["max_spend_usd"])
        except (TypeError, ValueError):
            scope_caps[scope["scope_id"]] = None
    ad_caps = {}
    for limit in pack["limits"]:
        if limit["reported_on"] and limit["reported_on"] > pack["as_of"]:
            continue
        value = evidence._num(limit["max_spend_usd"])
        if isinstance(value, (int, float)):
            key = (limit["ad_id"], limit["scope_id"])
            ad_caps[key] = min(ad_caps.get(key, float(value)), float(value))
    for item in allocations:
        if not isinstance(item, dict):
            problems.append("allocation entry not an object")
            continue
        scope = (item.get("scope") or {}).get("scope_id")
        ad = item.get("ad_variant_id")
        amount = item.get("allocation_usd")
        if scope not in eligible:
            problems.append(f"dropped allocation to ineligible scope {scope}")
            continue
        if not isinstance(amount, (int, float)):
            problems.append(f"allocation amount not numeric for {ad}@{scope}")
            continue
        cap = min([c for c in (scope_caps.get(scope), ad_caps.get((ad, scope))) if c is not None], default=None)
        if cap is not None and amount > cap + 0.001:
            problems.append(f"clamped {ad}@{scope} from {amount} to its cap {cap}")
            amount = cap
        clean_allocations.append(
            {"ad_variant_id": ad, "scope": {"scope_id": scope}, "allocation_usd": round(float(amount), 2)}
        )

    budget = float(pack["request"]["budget_usd"])
    spent = sum(a["allocation_usd"] for a in clean_allocations)
    if spent > budget + 0.001:
        excess = spent - budget
        problems.append(f"trimmed {excess:.2f} to stay inside the budget")
        for item in sorted(clean_allocations, key=lambda a: -a["allocation_usd"]):
            if excess <= 0.001:
                break
            take = min(item["allocation_usd"], excess)
            item["allocation_usd"] = round(item["allocation_usd"] - take, 2)
            excess = round(excess - take, 2)
        clean_allocations = [a for a in clean_allocations if a["allocation_usd"] > 0]
        spent = sum(a["allocation_usd"] for a in clean_allocations)

    row["allocations_json"] = clean_allocations
    unallocated = answer.get("unallocated_budget_usd")
    if not isinstance(unallocated, (int, float)) or abs(float(unallocated) - (budget - spent)) > 0.011:
        if isinstance(unallocated, (int, float)):
            problems.append(
                f"unallocated {unallocated} recomputed to {round(budget - spent, 2)} from the allocations"
            )
        else:
            problems.append("unallocated_budget_usd not numeric; computed from allocations")
        unallocated = round(budget - spent, 2)
    row["unallocated_budget_usd"] = unallocated

    for column in JSON_COLUMNS[1:]:
        value = answer.get(column)
        if not isinstance(value, list):
            problems.append(f"{column} not a list")
            value = []
        row[column] = [item for item in value if isinstance(item, dict)]

    rationale = answer.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        problems.append("rationale missing")
        rationale = ""
    row["rationale"] = " ".join(rationale.split())
    return {"row": row, "problems": problems}


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            out = {}
            for column in OUTPUT_COLUMNS:
                value = row.get(column, "")
                if column in JSON_COLUMNS:
                    value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                out[column] = value
            writer.writerow(out)


def read_existing(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    done = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            case_id = row.get("case_id")
            if not case_id:
                continue
            restored = {"case_id": case_id}
            for column in JSON_COLUMNS:
                try:
                    restored[column] = json.loads(row.get(column) or "[]")
                except json.JSONDecodeError:
                    restored[column] = []
            restored["unallocated_budget_usd"] = row.get("unallocated_budget_usd", "")
            restored["rationale"] = row.get("rationale", "")
            done[case_id] = restored
    return done


def log_usage(record: dict) -> None:
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with USAGE_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the campaign agent over the scored requests.")
    parser.add_argument("--case", help="Only this case_id.")
    parser.add_argument("--cases-file", help="File with one case_id per line to run.")
    parser.add_argument("--sample", action="store_true", help="Use the 37 sample requests instead of the scored set.")
    parser.add_argument("--limit", type=int, help="Only the first N requests.")
    parser.add_argument("--out", default=str(ROOT / "output.csv"))
    parser.add_argument("--model", default=None)
    parser.add_argument("--delay", type=float, default=0.0, help="Seconds between calls.")
    parser.add_argument("--batch-size", type=int, default=1,
                        help="Cases per model call. 1 = one call per request; 5 keeps a full run "
                             "inside a 500-requests-per-day free tier.")
    parser.add_argument("--force", action="store_true", help="Redo rows already in the output.")
    parser.add_argument("--dry-run", action="store_true", help="Render the prompt and stop.")
    parser.add_argument("--show-pack", action="store_true", help="With --dry-run, also dump the pack.")
    parser.add_argument("--prompt-out", help="With --dry-run, write the rendered prompt here.")
    args = parser.parse_args(argv)

    ds = evidence.Dataset.load()
    if args.sample:
        requests = evidence.load_requests(evidence.DATASET / "sample_marketing_requests.csv")
    else:
        requests = list(ds.requests)
    all_case_ids = [r["case_id"] for r in requests]
    if args.cases_file:
        wanted = {line.strip() for line in Path(args.cases_file).read_text().splitlines() if line.strip()}
        requests = [r for r in requests if r["case_id"] in wanted]
    full_order = list(all_case_ids)
    if args.case:
        requests = [r for r in requests if r["case_id"] == args.case]
    if args.limit:
        requests = requests[: args.limit]
    if not requests:
        print("no requests matched", file=sys.stderr)
        return 2

    out_path = Path(args.out)
    existing = read_existing(out_path)
    if args.force:
        for request in requests:
            existing.pop(request["case_id"], None)

    cache = creative.load_cache()
    creative_notes = {path: creative.one_line(entry) for path, entry in cache.items() if entry}

    if args.dry_run:
        request = requests[0]
        pack = evidence.build_pack(ds, request)
        metrics = evidence.derived(pack)
        text = prompt_mod.render(pack, metrics, creative_notes)
        if args.prompt_out:
            Path(args.prompt_out).write_text(text, encoding="utf-8")
        print(text if not args.prompt_out else f"wrote {args.prompt_out} ({len(text)} chars)")
        if args.show_pack:
            print(json.dumps({k: v for k, v in pack.items() if k not in {"brief"}}, indent=2, default=str)[:4000])
        return 0

    model = Model(model=args.model)
    print(f"model={model.model} provider={model.provider} rows={len(requests)}", flush=True)

    rows_by_case = {cid: row for cid, row in existing.items()}
    order = full_order
    problems: dict[str, list[str]] = {}

    pending = [r for r in requests if r["case_id"] not in rows_by_case]
    batch_size = max(1, args.batch_size)
    groups = [pending[i:i + batch_size] for i in range(0, len(pending), batch_size)]
    done_count = 0

    for group_index, group in enumerate(groups, start=1):
        packs = [(evidence.build_pack(ds, request), request) for request in group]
        items = [(pack, evidence.derived(pack)) for pack, _ in packs]
        if len(group) == 1:
            text = prompt_mod.render(items[0][0], items[0][1], creative_notes)
            system = prompt_mod.SYSTEM
        else:
            text = prompt_mod.render_many(items, creative_notes)
            system = prompt_mod.BATCH_SYSTEM
        started = time.time()
        label = ",".join(request["case_id"] for request in group)
        try:
            reply = model.complete(system, text)
            try:
                payload = extract_json(reply.text)
            except json.JSONDecodeError:
                repair = text + ("\n\nYour previous reply could not be parsed as JSON. Reply again with"
                                 " one compact JSON object only, no markdown, no comments.")
                reply = model.complete(system, repair)
                payload = extract_json(reply.text)
        except (ModelError, json.JSONDecodeError, ValueError) as exc:
            print(f"[group {group_index}/{len(groups)}] {label}: FAILED {type(exc).__name__}: {exc}", flush=True)
            log_usage({"case_ids": [r["case_id"] for r in group], "status": "failed", "error": str(exc)[:500]})
            if len(group) > 1:
                groups.extend([[request] for request in group])
            continue

        answers = payload.get("cases") if isinstance(payload, dict) else payload
        if isinstance(payload, dict) and "cases" not in payload and any(
            key in payload for key in ("allocations_json", "rationale", "decision_metrics_json")
        ):
            answers = [payload]  # the model answered one case without wrapping it
        if not isinstance(answers, list):
            answers = []
        by_id = {}
        for item in answers:
            if isinstance(item, dict) and item.get("case_id"):
                by_id[str(item["case_id"])] = item
        row_notes = []
        missing = []
        for position, (pack, request) in enumerate(packs):
            case_id = request["case_id"]
            answer = by_id.get(case_id)
            if answer is None and len(packs) == len(answers) and position < len(answers):
                candidate = answers[position]
                if isinstance(candidate, dict):
                    answer = candidate
            if answer is None:
                missing.append(request)
                row_notes.append({"case_id": case_id, "status": "missing"})
                continue
            shaped = normalise(answer, pack)
            rows_by_case[case_id] = shaped["row"]
            done_count += 1
            row_notes.append({"case_id": case_id, "status": "ok", "problems": shaped["problems"]})
            print(
                f"[{done_count}/{len(pending)}] {case_id}: ok"
                f" alloc={len(shaped['row']['allocations_json'])}"
                f"{' problems=' + str(len(shaped['problems'])) if shaped['problems'] else ''}",
                flush=True,
            )
        log_usage(
            {
                "case_ids": [r["case_id"] for r in group],
                "status": "ok",
                "model": reply.model,
                "provider": reply.provider,
                "prompt_tokens": reply.prompt_tokens,
                "output_tokens": reply.output_tokens,
                "attempts": reply.attempts,
                "seconds": round(time.time() - started, 2),
                "prompt_chars": len(text),
                "rows": row_notes,
            }
        )
        if missing:
            print(f"  {len(missing)} case(s) missing from the reply, retrying alone", flush=True)
            groups.extend([[request] for request in missing])
        ordered = [rows_by_case[c] for c in order if c in rows_by_case]
        write_csv(out_path, ordered)
        if args.delay:
            time.sleep(args.delay)

    final = [rows_by_case[c] for c in order if c in rows_by_case]
    write_csv(out_path, final)
    print(f"wrote {out_path} with {len(final)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

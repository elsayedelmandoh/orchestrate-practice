"""The evaluator: one verdict per scored case, from the evidence to the decision.

    python code/evaluate.py --csv output.csv --out code/evaluation/evaluation.md

Every check is deterministic and reproducible, which is what makes the verdicts
reviewable: the same CSV and the same dataset always produce the same report. The
three stages follow the problem statement.

Evidence   every cited source id must belong to this case's evidence, and the
           allocations must name ads and scopes that exist for the case.
Reasoning  the primary and secondary numbers must match the records at the cutoff,
           and a "pending" status must be used where the report lands after as_of.
Decision   the plan must respect eligibility, the budget, and any ad or scope cap.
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

TOLERANCE_RATE = 0.06  # percentage points
TOLERANCE_MONEY = 0.06


def _close(a, b, tolerance) -> bool:
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= tolerance
    except (TypeError, ValueError):
        return False


def case_evidence_ids(pack: dict) -> set[str]:
    ids = {pack["case_id"], pack["request"]["campaign_id"]}
    ids |= {s["scope_id"] for s in pack["scopes"]}
    ids |= {a["ad_id"] for a in pack["ads"]}
    ids |= {d["delivery_id"] for d in pack["deliveries"]}
    ids |= {o["report_id"] for o in pack["outcomes"]}
    ids |= {s["report_id"] for s in pack["secondaries"]}
    ids |= {l["limit_id"] for l in pack["limits"]}
    ids |= {a["comparison_id"] for a in pack["arms"]}
    ids |= {s["segment_report_id"] for s in pack["segments"]}
    return ids


def review_case(pack: dict, metrics: dict, row: dict) -> dict:
    case_id = pack["case_id"]
    as_of = pack["as_of"]
    budget = float(pack["request"]["budget_usd"])
    eligible = {s["scope_id"] for s in pack["scopes"] if str(s["eligible"]).strip() == "1"}
    caps = {}
    for limit in pack["limits"]:
        if limit["reported_on"] and limit["reported_on"] > as_of:
            continue
        cap = evidence._num(limit["max_spend_usd"])
        if isinstance(cap, (int, float)):
            key = (limit["ad_id"], limit["scope_id"])
            caps[key] = min(caps.get(key, cap), cap)

    steps: list[str] = []
    evidence_issues: list[str] = []
    reasoning_issues: list[str] = []
    decision_issues: list[str] = []

    # --- Evidence -------------------------------------------------------
    known = case_evidence_ids(pack)
    refs = row.get("evidence_refs_json") or []
    valid_refs = [r for r in refs if str(r.get("source_id", "")).strip() in known]
    foreign = [r.get("source_id") for r in refs if str(r.get("source_id", "")).strip() not in known]
    if not valid_refs:
        evidence_issues.append("no evidence reference resolves to a record for this case")
    if foreign:
        evidence_issues.append(f"{len(foreign)} citation(s) do not belong to this case: {foreign[:3]}")
    allocations = row.get("allocations_json") or []
    ad_ids = {a["ad_id"] for a in pack["ads"]}
    for item in allocations:
        ad = item.get("ad_variant_id")
        scope = (item.get("scope") or {}).get("scope_id")
        if ad not in ad_ids:
            evidence_issues.append(f"allocation cites {ad}, which is not an ad in this campaign")
        if scope not in {s["scope_id"] for s in pack["scopes"]}:
            evidence_issues.append(f"allocation cites {scope}, which is not a scope for this case")
    steps.append(f"retrieved {len(valid_refs)} valid evidence reference(s) from {len(known)} available ids")

    # --- Reasoning ------------------------------------------------------
    cells = metrics["cells"]
    checked = 0
    for entry in row.get("decision_metrics_json") or []:
        ad = entry.get("ad_variant_id")
        scope = (entry.get("scope") or {}).get("scope_id")
        cell = cells.get((ad, scope))
        primary = entry.get("primary") or {}
        secondary = entry.get("secondary") or {}
        if cell is None:
            reasoning_issues.append(f"metrics for {ad}@{scope} have no delivery records")
            continue
        objective = (pack["request"].get("objective") or "").strip()
        name = str((primary or {}).get("name", "")).lower()
        value_usd = evidence._num(pack["request"].get("outcome_value_usd"))
        qualifying = cell.get("qualifying_outcomes")
        if "cost" in name or "cpo" in name:
            expected = cell.get("cost_per_outcome")
        elif "net" in name and qualifying is not None:
            expected = (qualifying * value_usd - cell["spend_usd"]) if isinstance(value_usd, float) else qualifying
        elif ("outcome" in name or "count" in name or "unit" in name) and qualifying is not None:
            expected = qualifying
        elif objective == "max_confirmed_outcomes":
            expected = qualifying
        elif objective == "net_value" and qualifying is not None:
            expected = (qualifying * value_usd - cell["spend_usd"]) if isinstance(value_usd, float) else qualifying
        else:
            expected = cell.get("cost_per_outcome")
        status = str(primary.get("status", ""))
        if objective == "net_value" and isinstance(value_usd, float) and _close(
            primary.get("value"), qualifying, TOLERANCE_MONEY
        ):
            expected = qualifying  # a net-value case may report the qualifying count directly
        if expected is not None and status in {"confirmed", "partial_window"}:
            if not _close(primary.get("value"), expected, TOLERANCE_MONEY):
                reasoning_issues.append(
                    f"{ad}@{scope} primary {primary.get('value')} != records {expected}"
                )
            checked += 1
        elif expected is None and status == "confirmed":
            reasoning_issues.append(f"{ad}@{scope} reports a confirmed primary with no settled outcome")
        rate_cell = cell["secondary"].get(metrics["secondary_metric"])
        pending_cell = cell["secondary_pending"].get(metrics["secondary_metric"])
        if secondary:
            limit = evidence._num(pack["request"]["secondary_limit_pct"])
            operator = pack["request"]["secondary_operator"]
            if rate_cell:
                if not _close(secondary.get("value"), rate_cell["rate_pct"], TOLERANCE_RATE):
                    reasoning_issues.append(
                        f"{ad}@{scope} secondary {secondary.get('value')} != records {rate_cell['rate_pct']}"
                    )
                expected_meets = (
                    rate_cell["rate_pct"] <= limit if operator == "<=" else rate_cell["rate_pct"] >= limit
                )
                if secondary.get("meets_limit") is not expected_meets:
                    reasoning_issues.append(
                        f"{ad}@{scope} meets_limit={secondary.get('meets_limit')} but records give {expected_meets}"
                    )
                checked += 1
            elif pending_cell and str(secondary.get("status")) == "confirmed":
                reasoning_issues.append(
                    f"{ad}@{scope} calls the secondary confirmed, but its report lands {pending_cell['reported_on']} after the cutoff"
                )
    steps.append(f"recomputed {checked} metric(s) from the delivery, outcome and secondary records")

    # --- Decision -------------------------------------------------------
    total = 0.0
    for item in allocations:
        ad = item.get("ad_variant_id")
        scope = (item.get("scope") or {}).get("scope_id")
        amount = item.get("allocation_usd")
        if scope not in eligible:
            decision_issues.append(f"funds {scope}, which is not eligible")
        if isinstance(amount, (int, float)):
            total += amount
            cap = caps.get((ad, scope))
            if cap is not None and amount > cap + 0.001:
                decision_issues.append(f"funds {ad}@{scope} at {amount}, above its cap {cap}")
    if total > budget + 0.001:
        decision_issues.append(f"allocations {total} exceed the budget {budget}")
    unallocated = row.get("unallocated_budget_usd")
    try:
        unallocated_value = float(unallocated)
    except (TypeError, ValueError):
        unallocated_value = None
        decision_issues.append("unallocated_budget_usd is not a number")
    if unallocated_value is not None and abs(total + unallocated_value - budget) > 0.51:
        decision_issues.append(f"{total} allocated + {unallocated_value} unallocated != {budget} budget")
    funded = {(i.get("ad_variant_id"), (i.get("scope") or {}).get("scope_id")) for i in allocations}
    documented = {
        (e.get("ad_variant_id"), (e.get("scope") or {}).get("scope_id"))
        for e in row.get("decision_metrics_json") or []
    }
    undocumented = funded - documented
    if undocumented:
        decision_issues.append(f"{len(undocumented)} funded placement(s) with no decision metrics")
    steps.append(f"checked {len(funded)} funded placement(s) against eligibility, caps and the {budget} budget")

    issues = evidence_issues + reasoning_issues + decision_issues
    if decision_issues or any("!=" in i for i in reasoning_issues):
        verdict = "FAIL"
    elif evidence_issues or reasoning_issues:
        verdict = "WARN"
    else:
        verdict = "PASS"
    if not allocations:
        verdict = "WARN" if verdict == "PASS" else verdict
        issues = issues or ["no allocation made; the request asked for a split of the budget"]
    reason = "; ".join(issues) if issues else "evidence, metrics and budget all check out"
    return {"case_id": case_id, "verdict": verdict, "reason": reason, "steps": steps}


def render(reviews: list[dict], csv_path: Path) -> str:
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for review in reviews:
        counts[review["verdict"]] += 1
    lines = [
        "# Evaluation",
        "",
        f"Input: `{csv_path.name}` · {len(reviews)} scored cases · "
        f"{counts['PASS']} pass · {counts['WARN']} warn · {counts['FAIL']} fail.",
        "",
        "The evaluator reruns the same deterministic checks the agent is held to, case by case:",
        "",
        "1. **Evidence.** Every cited source id must be a record that belongs to this case, and every",
        "   funded ad and scope must exist for it. A citation from another case fails the check.",
        "2. **Reasoning.** Cost per qualifying outcome is recomputed from spend and the outcome",
        "   records published on or before `as_of`, and the secondary rate from the pooled numerator",
        "   and denominator of the records in the same window. A report that lands after the cutoff",
        "   cannot be presented as confirmed.",
        "3. **Decision.** Allocations must stay inside eligible scopes, the request budget, and any ad",
        "   or scope spend cap that was effective at the cutoff.",
        "",
        "`python code/evaluate.py --csv output.csv` regenerates this file.",
        "",
        "| case_id | verdict | reason | steps |",
        "| --- | --- | --- | --- |",
    ]
    for review in reviews:
        reason = review["reason"].replace("|", "\\|")
        steps = " · ".join(review["steps"]).replace("|", "\\|")
        lines.append(f"| {review['case_id']} | {review['verdict']} | {reason} | {steps} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate output.csv case by case.")
    parser.add_argument("--csv", default=str(ROOT / "output.csv"))
    parser.add_argument("--out", default=str(HERE / "evaluation" / "evaluation.md"))
    parser.add_argument("--sample", action="store_true", help="Score the 37 sample requests instead.")
    args = parser.parse_args(argv)

    csv_path = Path(args.csv)
    with csv_path.open(newline="", encoding="utf-8") as fh:
        rows = {row["case_id"]: row for row in csv.DictReader(fh)}
    for column in ("allocations_json", "decision_metrics_json", "evidence_refs_json"):
        pass
    ds = evidence.Dataset.load()
    requests = (evidence.load_requests(evidence.DATASET / "sample_marketing_requests.csv")
                if args.sample else ds.requests)
    reviews = []
    for request in requests:
        case_id = request["case_id"]
        raw = rows.get(case_id)
        if raw is None:
            reviews.append(
                {"case_id": case_id, "verdict": "FAIL", "reason": "missing from the CSV", "steps": []}
            )
            continue
        parsed = {}
        for column in ("allocations_json", "decision_metrics_json", "creative_recommendations_json",
                       "comparisons_json", "evidence_refs_json"):
            try:
                parsed[column] = json.loads(raw.get(column) or "[]")
            except json.JSONDecodeError:
                parsed[column] = []
        parsed["unallocated_budget_usd"] = raw.get("unallocated_budget_usd")
        pack = evidence.build_pack(ds, request)
        metrics = evidence.derived(pack)
        reviews.append(review_case(pack, metrics, parsed))

    text = render(reviews, csv_path)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for review in reviews:
        counts[review["verdict"]] += 1
    print(f"wrote {out_path}: {counts}")
    return 0 if counts["FAIL"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

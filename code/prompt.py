"""Render one case's evidence pack into the text the model reasons over.

The prompt is deliberately plain: labelled sections, one record per line, every
record id visible so the answer can cite it. The output contract is restated at the
end so the model cannot drift into prose.
"""
from __future__ import annotations

from evidence import _fmt

SYSTEM = (
    "You are a marketing budget analyst at an agency. You answer one budget request at a "
    "time from the evidence supplied. You never invent ids, numbers or creative details: "
    "every claim comes from the records in the prompt, and you cite the record ids. "
    "You reply with one JSON object and nothing else."
)

OUTPUT_CONTRACT = """\
Reply with one JSON object with exactly these keys:

allocations_json: array of objects, one per funded placement:
  {"ad_variant_id": "<ad_id>", "scope": {"scope_id": "<scope_id>"}, "allocation_usd": <number>}
  Only eligible scopes. The sum of allocation_usd must be <= budget_usd. Money you would not
  spend stays out of this array and appears in unallocated_budget_usd. Respect any ad or scope
  spend cap in the limits table and the remaining budget.

unallocated_budget_usd: number, budget_usd minus the allocations above (a number, not a string).

decision_metrics_json: array of objects, one per ad and placement that affects the decision:
  {"ad_variant_id": "...", "scope": {"scope_id": "..."},
   "primary": {"name": "<objective metric>", "value": <number or null>, "unit": "USD|percent|count",
               "status": "confirmed|pending|unavailable|partial_window|projected"},
   "secondary": {"name": "<secondary metric>", "value": <number or null>, "unit": "percent",
                 "status": "...", "operator": "<or >=", "limit": <number>, "meets_limit": true|false|null}}
  Use the numbers in the derived table when it has them; use null and status "pending" when the
  report arrives after as_of.

creative_recommendations_json: array of objects:
  {"ad_variant_id": "<ad_id or null for a new idea>", "element": "<what part of the creative>",
   "proposed_change": "<what to keep, edit or make>", "reference": "<exact timestamp like 00:03-00:04,
   image detail, or the exact line of copy>", "reason": "<why, grounded in the records>",
   "source_id": "<the segment/report id behind it>"}

comparisons_json: array of objects, completed tests and proposed tests:
  completed: {"status": "analyzed", "comparison_id": "<ab-test id>", "arms": ["arm_a","arm_b"],
              "varied": ["..."], "held_fixed": ["..."], "finding": "<what the two arms showed on the
              primary and secondary metrics, with the numbers>"}
  proposed: {"status": "proposed", "comparison_id": null, "arms": ["current","candidate"],
             "varied": ["..."], "held_fixed": ["..."], "decision_rule": "<what result would change the plan>"}

evidence_refs_json: array of objects, every source you relied on:
  {"source_id": "<record id: case_id, scope_id, ad_id, delivery_id, outcome-report id,
   secondary-report id, ad-limit id, ab-test id, video-segment id>", "detail": "<what it supports>"}

rationale: one short paragraph: the plan, why it fits the goal, budget and secondary limit, and
what the client gets for the money.
"""


def _table(rows: list[str], empty: str = "(none)") -> str:
    return "\n".join(rows) if rows else empty


def render(pack: dict, metrics: dict, creative_notes: dict[str, str] | None = None,
           include_contract: bool = True) -> str:
    request = pack["request"]
    cells = metrics["cells"]
    as_of = pack["as_of"]
    lines: list[str] = []

    lines.append("## The request")
    lines.append(f"case_id: {request['case_id']}   campaign_id: {request['campaign_id']}")
    lines.append(f"as_of (evidence cutoff): {as_of}   decision_deadline: {request['decision_deadline']}")
    lines.append(f"budget_usd: {request['budget_usd']}")
    lines.append(
        f"objective: {request['objective']}   success_event: {request['success_event']}"
        f"   outcome_value_usd: {request.get('outcome_value_usd') or 'n/a'}"
        f"   incentive_cost_usd: {request.get('incentive_cost_usd') or 'n/a'}"
    )
    lines.append(
        f"secondary_metric: {request['secondary_metric']} {request['secondary_operator']} "
        f"{request['secondary_limit_pct']} percent"
    )
    lines.append("")
    lines.append("question:")
    lines.append(request["question"].strip())
    lines.append("")

    lines.append("## Campaign brief")
    lines.append(pack["brief"].strip() or "(no brief supplied)")
    lines.append("")

    lines.append("## Scopes for this case (only eligible=1 may be funded)")
    rows = []
    for scope in pack["scopes"]:
        rows.append(
            f"- {scope['scope_id']} | {scope['country']}/{scope['region']} | audience={scope['audience']}"
            f" | {scope['platform']} {scope['channel']} {scope['device']} {scope['os'] or '-'} {scope['language'] or '-'}"
            f" age={scope['age_band'] or '-'} | eligible={scope['eligible']}"
            f" | max_spend_usd={_fmt(scope['max_spend_usd'])}"
        )
    lines.append(_table(rows))
    lines.append("")

    lines.append("## Ads (campaign = the client's own creative, peer = a competitor's for reference)")
    notes = creative_notes or {}
    rows = []
    for ad in pack["ads"]:
        copy = " ".join((ad["ad_copy"] or "").split())
        media = ad["media_path"] or "-"
        note = notes.get(media, "") if media != "-" else ""
        rows.append(
            f"- {ad['ad_id']} | {ad['ad_source']} | {ad['brand']} | cta={ad['cta'] or '-'}"
            f" | media={media}" + (f" | creative: {note}" if note else "")
            + f"\n    copy: {copy}"
        )
    lines.append(_table(rows))
    lines.append("")

    lines.append("## Delivery and derived performance, per ad and scope")
    lines.append(
        "cost_per_outcome = spend / qualifying outcomes of success_event recorded on or before as_of."
        " secondary rate = pooled numerator / pooled denominator from records on or before as_of."
    )
    scope_caps = {}
    for scope in pack["scopes"]:
        try:
            scope_caps[scope["scope_id"]] = float(scope["max_spend_usd"])
        except (TypeError, ValueError):
            scope_caps[scope["scope_id"]] = None
    ad_caps = {}
    for limit in pack["limits"]:
        if limit["reported_on"] and limit["reported_on"] > as_of:
            continue
        value = _num(limit["max_spend_usd"])
        if isinstance(value, float):
            key = (limit["ad_id"], limit["scope_id"])
            ad_caps[key] = min(ad_caps.get(key, value), value)

    rows = []
    for (ad_id, scope_id), cell in sorted(cells.items()):
        secondary = cell["secondary"].get(metrics["secondary_metric"])
        pending_secondary = cell["secondary_pending"].get(metrics["secondary_metric"])
        rows.append(
            f"- {ad_id} @ {scope_id} | deliveries={','.join(cell['delivery_ids'])} | dates={','.join(cell['dates'])}"
            f" | spend={_fmt(cell['spend_usd'])} | impressions={_fmt(cell['impressions'])}"
            f" | clicks={_fmt(cell['clicks'])} | interactions={_fmt(cell['interactions'])}"
            f" | video_starts={_fmt(cell['video_starts'])}"
            f" | cap={_fmt(min([c for c in (scope_caps.get(scope_id), ad_caps.get((ad_id, scope_id))) if c is not None], default=None))}"
            f"\n    outcomes(confirmed, by event): {cell['outcomes_by_event'] or '{}'}"
            f"\n    qualifying({metrics['success_event']}): {_fmt(cell['qualifying_outcomes'])}"
            f" -> cost_per_outcome={_fmt(cell['cost_per_outcome'])}"
            + (
                f"\n    secondary {metrics['secondary_metric']}: {_fmt(secondary['numerator'])}/"
                f"{_fmt(secondary['denominator'])} = {_fmt(secondary['rate_pct'])}%"
                f" (window {secondary['windows']} days, reported {secondary['reported_on']}, settles {secondary['settles_on']})"
                if secondary
                else ""
            )
            + (
                f"\n    secondary pending after cutoff: {_fmt(pending_secondary['numerator'])}/"
                f"{_fmt(pending_secondary['denominator'])} = {_fmt(pending_secondary['rate_pct'])}%"
                f" (reported {pending_secondary['reported_on']}, settles {pending_secondary['settles_on']})"
                if pending_secondary
                else ""
            )
        )
    lines.append(_table(rows))
    lines.append("")

    lines.append("## Outcome records (raw; visible=no means published after the cutoff)")
    rows = []
    for row in pack["outcomes"]:
        rows.append(
            f"- {row['report_id']} | delivery={row['delivery_id']} | {row['event']} | stage={row['stage']}"
            f" | count={_fmt(_num(row['count']))} | reported_on={row['reported_on']}"
            f" | settles_on={row['settles_on'] or '-'} | visible={'yes' if row['reported_on'] <= as_of else 'no'}"
            + (f" | definition={row['measurement_definition']}" if row.get("measurement_definition") else "")
        )
    lines.append(_table(rows, "(no outcome records)"))
    lines.append("")

    lines.append("## Secondary metric records (raw)")
    rows = []
    for row in pack["secondaries"]:
        if row["metric"] != metrics["secondary_metric"]:
            continue
        rows.append(
            f"- {row['report_id']} | delivery={row['delivery_id']} | {row['metric']}"
            f" | {_fmt(_num(row['numerator']))}/{_fmt(_num(row['denominator']))}"
            f" | window_days={row['window_days']} | reported_on={row['reported_on']}"
            f" | settles_on={row['settles_on'] or '-'} | visible={'yes' if row['reported_on'] <= as_of else 'no'}"
        )
    lines.append(_table(rows, "(no secondary records)"))
    lines.append("")

    lines.append("## Spend and fulfillment limits")
    rows = []
    for row in pack["limits"]:
        rows.append(
            f"- {row['limit_id']} | scope={row['scope_id']} | ad={row['ad_id']}"
            f" | max_spend_usd={_fmt(_num(row['max_spend_usd']))}"
            f" | remaining_capacity={_fmt(_num(row['remaining_capacity']))}"
            f" | effective_on={row['effective_on']} | reported_on={row['reported_on']}"
            f" | visible={'yes' if row['reported_on'] <= as_of else 'no'}"
            + (f" | reason={row['reason']}" if row.get("reason") else "")
        )
    lines.append(_table(rows, "(no limits)"))
    lines.append("")

    lines.append("## Completed comparisons touching this case's scopes")
    rows = []
    for row in pack["arms"]:
        rows.append(
            f"- {row['comparison_id']} arm={row['arm_id']} delivery={row['delivery_id']}"
            f" | reported_on={row['reported_on']} | visible={'yes' if row['reported_on'] <= as_of else 'no'}"
            f"\n    assignment: {' '.join((row['assignment_method'] or '').split())}"
            f"\n    changed: {' '.join((row['changed_element'] or '').split())}"
            f"\n    held fixed: {' '.join((row['held_fixed'] or '').split())}"
        )
    lines.append(_table(rows, "(no completed comparisons)"))
    lines.append("")

    lines.append("## Video segments (timestamps are ms from the start of the linked original video)")
    rows = []
    for row in pack["segments"]:
        rows.append(
            f"- {row['segment_report_id']} | delivery={row['delivery_id']}"
            f" | {row['segment_start_ms']}-{row['segment_end_ms']} ms"
            f" | playbacks {row['playbacks_at_start']}->{row['playbacks_at_end']}"
            f" | cta_clicks={row['cta_clicks']} | reported_on={row['reported_on']}"
        )
    lines.append(_table(rows, "(no video segments)"))
    lines.append("")

    lines.append("## The primary metric to report")
    lines.append(
        "- objective cost_per_outcome: name it cost_per_outcome, value = spend divided by the qualifying\n"
        "  outcomes for that ad and scope at the cutoff, unit USD. Do not report the outcome count as the\n"
        "  primary value; the count belongs in the rationale.\n"
        "- objective max_confirmed_outcomes: name it with the success_event, value = the qualifying count,\n"
        "  unit count.\n"
        "- objective net_value: when outcome_value_usd is given, name it net_value and value = qualifying\n"
        "  outcomes x outcome_value_usd - spend. When it is not given, name it cost_per_outcome with that\n"
        "  value and say in the rationale that the signed contribution was not supplied."
    )
    lines.append("")
    lines.append("## Rules the plan must satisfy")
    lines.append(
        "- Fund only scopes marked eligible=1. A scope with eligible=0 cannot receive money at all.\n"
        "- Never allocate more than the cap for that ad in that scope (cap = the lower of the scope's\n"
        "  max_spend_usd and the ad limit's max_spend_usd).\n"
        "- Do not fund a placement whose secondary metric fails the client's limit when another\n"
        "  placement meets it. If every option fails, say so in the rationale and fund the one that\n"
        "  comes closest to the limit, or leave the money unallocated.\n"
        "- Every funded placement must also appear in decision_metrics_json with its primary value\n"
        "  and its secondary value, status and meets_limit.\n"
        "- allocations + unallocated_budget_usd must equal budget_usd exactly.\n"
        "- A result published after as_of is pending: name it as pending and say why it cannot change\n"
        "  today's plan. Never present it as confirmed.\n"
        "- A metric may only be reported with status confirmed when an outcome record for that delivery was published on or before as_of; if the only records land after the cutoff the status must be pending or unavailable."
    )
    lines.append("")
    if include_contract:
        lines.append("## What to produce")
        lines.append(OUTPUT_CONTRACT)
    return "\n".join(lines)


def _num(value):
    from evidence import _num as inner

    return inner(value)


BATCH_SYSTEM = (
    SYSTEM
    + " You answer several independent requests in one reply, each from its own evidence only, "
    "and you never let one case's numbers leak into another."
)

BATCH_INSTRUCTION = """\
You are answering {count} independent requests. Each one is in its own block below and none of
them may use another's evidence.

Reply with one JSON object:

{{"cases": [ {{"case_id": "<the case id>", {fields}}} , ... ]}}

Exactly {count} entries, in the same order as the blocks, each with the case_id of its block and
the fields described above. No prose, no markdown.
"""


def render_many(items: list[tuple[dict, dict]], creative_notes: dict[str, str] | None = None) -> str:
    """One prompt carrying several cases, with the contract stated once."""
    blocks = []
    for index, (pack, metrics) in enumerate(items, start=1):
        body = render(pack, metrics, creative_notes, include_contract=False)
        blocks.append(f"# CASE {index} OF {len(items)}\n\n{body}")
    fields = (
        '"allocations_json": [...], "unallocated_budget_usd": <number>, "decision_metrics_json": [...], '
        '"creative_recommendations_json": [...], "comparisons_json": [...], "evidence_refs_json": [...], '
        '"rationale": "<one paragraph>"'
    )
    return (
        "\n\n".join(blocks)
        + "\n\n## What to produce\n"
        + OUTPUT_CONTRACT
        + "\n"
        + BATCH_INSTRUCTION.format(count=len(items), fields=fields)
    )

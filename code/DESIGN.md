# How the solution works

One plan per scored request. The work splits in two: a deterministic Python layer that
finds and computes the evidence, and one model call per request that reasons over that
evidence and writes the plan.

```
dataset/ ──► evidence.py ──► prompt.py ──► llm.py ──► main.py ──► output.csv
              (join, filter    (render the    (one call,   (shape and    │
               compute)         evidence)      JSON mode)   write)       │
                                                                        ▼
                        validate.py ──► contract checks      evaluate.py ──► evaluation/evaluation.md
                        report.py   ──► evaluation/usage_report.md
```

## 1. Where the evidence comes from

Every case is answered from the supplied files only. The join path is the one the problem
statement describes: `case_id` → `case_scopes` → `scope_id` → `delivery_report` →
`delivery_id` → `outcome_reports`, `secondary_reports`, `video_segment_metrics`, and
`ab_tests`; `campaign_id` → `ads` (and `ad_limits` for caps); `campaign_briefs/*.md` for
the goal, the qualifying outcome and the budget.

| Output column | Built from |
| --- | --- |
| `allocations_json` | eligible `case_scopes`, the campaign's ads, spend per ad and scope, cost per qualifying outcome, `ad_limits` caps, the request budget |
| `unallocated_budget_usd` | budget minus the allocations, recomputed in code if the model's number disagrees |
| `decision_metrics_json` | spend and qualifying outcomes at the cutoff, the pooled secondary numerator and denominator, the request's operator and limit |
| `creative_recommendations_json` | the ad copy and CTA, the cached creative description, the video segment timestamps |
| `comparisons_json` | `ab_tests` arms with their changed and held-fixed elements, plus the outcome records for those deliveries |
| `evidence_refs_json` | the ids of every record the answer relied on |
| `rationale` | the model's summary, checked against the same numbers |

Two rules from the problem statement are enforced in code rather than trusted to the
model. Only `eligible = 1` scopes may be funded, and the allocations plus the unallocated
amount must equal the request budget. Both are re-checked by the validator and the
evaluator, so a bad answer is visible instead of silent.

## 2. The cutoff

Every request carries `as_of`. The pack includes only what was visible then for its
derived numbers, and keeps the later records in the prompt labelled `visible=no`. That
label matters: several requests ask why a pending result cannot change today's booking,
and the answer has to name the report that has not landed yet. Dropping those records
would make the question unanswerable; treating them as settled would make the answer
wrong.

## 3. One model call per request

The alternatives were an agent loop with query tools, and a two-stage pipeline (extract,
then decide).

- An agent loop would spend several calls per request and put the retrieval order at the
  mercy of the model. With 500 requests on a free key, calls are the binding constraint,
  and the retrieval is plain SQL that Python does exactly.
- A two-stage pipeline doubles the call count for no gain, because the second stage needs
  the same evidence the first one already had.
- One call with a complete pack keeps the cost per request flat, makes every row
  independent, and lets a failed row be retried alone.

The model is asked for JSON directly (`responseMimeType: application/json`), so parsing is
a `json.loads` with a fence-stripping fallback rather than a regex over prose.

## 4. What the evaluator does, and why it is deterministic

`evaluate.py` re-derives the numbers from the dataset and compares them with what the CSV
claims. A model judging its own output would agree with itself; recomputing from the
records is the only check that can actually fail. For each case it reports:

- **Evidence** — every cited id must belong to that case's evidence set. A citation
  borrowed from another case is caught, which is the failure mode that would otherwise
  pass unnoticed.
- **Reasoning** — cost per outcome within $0.06 of the recomputed value, secondary rate
  within 0.06 points, `meets_limit` consistent with the operator and limit, and no
  "confirmed" status on a report that lands after the cutoff.
- **Decision** — eligibility, budget, per-ad and per-scope caps effective at the cutoff,
  and metrics present for every funded placement.

Verdicts are PASS, WARN and FAIL with the reason and the steps taken. The same CSV and
dataset always produce the same report.

## 5. Failure modes and what happens

| Failure | Handling |
| --- | --- |
| Model returns prose or broken JSON | fence-stripped and re-parsed; if it still fails, the row is skipped, the reason goes to `runs/usage.jsonl`, and a re-run fills it |
| 429 or 5xx from the provider | four attempts with growing backoff that honours the wait, then the row is skipped |
| Provider rejects the model name | exit with the provider's message; `--model` picks another |
| A row has no deliveries for its scopes | the pack says so, the model is told the evidence is empty, and the evaluator marks it |
| Zero denominator in a secondary report | the rate is null and the status is not "confirmed" |
| Missing media file | the creative line falls back to the ad copy and the cache records it |
| Model allocates above a cap, to an ineligible scope, or over budget | the writer enforces the constraint deterministically before the row is written (drop, clamp, trim) and records every adjustment in the run log; the evaluator re-checks the written row independently, so an adjustment is visible, never silent |
| Interrupted run | the CSV is rewritten after every batch of four and existing rows are skipped, so a restart costs at most one batch |

## 6. Numbers measured on the submitted run

- Prompt size over the first 40 scored cases: 2.9k tokens median, 4.3k maximum.
- Four scored requests per model call. 158 calls made, 157 answered, one batch failed to
  parse and was retried. That is 3.18 rows per call.
- Tokens: 2,453,330 input, 683,237 output, 3.14M in total. 6,273 per request on average.
- Cost at Google's list rates for `gemini-3.5-flash-lite` ($0.30 per 1M input, $2.50 per
  1M output): USD 2.44 for the whole run, USD 0.0049 per request. The run itself was on
  the free tier, so the amount charged was zero.
- Evaluator verdicts on the submitted CSV: 496 pass, 2 warn, 2 fail out of 500.
- The validator reports 500 rows, 500 cases, 2,500 JSON cells, all checks passed, with two
  requests left deliberately unallocated.
- A 500-row run against the local mock model completes in under 4 seconds; that is the
  plumbing test, not a measure of answer quality.
- The solution has no third-party dependencies: `urllib`, `sqlite3`, `csv`, `json`,
  `zipfile` and `argparse` from the standard library. That is why the README's one command
  works on a clean machine.

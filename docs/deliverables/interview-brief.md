# Orchestrate December: the submission, and how to defend it

## The state of it

Three files are ready at the repository root `/downloads/dec`:

| File | Size | What is in it |
| --- | --- | --- |
| `code.zip` | 0.4 MB | The solution (`main.py`, `evidence.py`, `prompt.py`, `llm.py`, `validate.py`, `evaluate.py`, `report.py`, `creative.py`, `package.py`, `mock_model.py`, `log_turn.py`), `README.md`, `DESIGN.md`, `evaluation/evaluation.md`, `evaluation/usage_report.md`, and the seven OpenCode session traces under `agent-trace/opencode/` |
| `output.csv` | 500 rows | One plan per scored request, header exactly as the contract asks |
| `chat_transcript.zip` | 0.4 MB | `log.txt` and `agent-trace.zip` at its root, nothing else |

Checks: validator passes (500 rows, 500 cases, 2,500 JSON cells, no failures). Evaluator: 496 pass, 2 warn, 2 fail. Archives: no keys, README at the root, no nested archives, integrity ok.

## The 30-second version, in his words

"I built an agent that reads a marketing request, pulls the campaign brief, the client's eligible scopes, the ads, the delivery records, the outcome and secondary reports, the spend limits and any completed A/B test for that case, all filtered to the request's cutoff date. Python does the retrieval and the arithmetic; the model reasons over that evidence and returns a plan: where the money goes, what the metrics were, what to change in the creative, what comparison to run next, and which records support each claim. Then a deterministic evaluator re-checks every row against the same records."

## How it is put together

1. **Retrieval (`code/evidence.py`).** One pass over the eight sqlite files, joined the way the problem statement describes: `case_id` → `case_scopes` → `delivery_report` → `outcome_reports`, `secondary_reports`, `video_segment_metrics`; `campaign_id` → `ads` and `ad_limits`; plus the campaign brief markdown. Records published after `as_of` are kept in the pack but labelled `visible=no`, because several requests explicitly ask why a pending result cannot change today's booking.
2. **Derived numbers (`code/evidence.py`).** Cost per qualifying outcome = spend ÷ the outcome records for the request's `success_event` visible at the cutoff. Secondary rate = pooled numerator ÷ pooled denominator from records in the same window. Caps = the lower of the scope's `max_spend_usd` and the ad limit's `max_spend_usd`. These are computed in Python, not by the model.
3. **The prompt (`code/prompt.py`).** Labelled plain-text sections, one record per line, every record id visible so the answer can cite it. It ends with the output contract, the metric-mapping rules, and the hard rules: only eligible scopes, never above a cap, do not fund a placement that fails the secondary limit when another meets it, every funded placement needs metrics, allocations plus unallocated must equal the budget, and a metric can only be "confirmed" when an outcome record was published at or before the cutoff.
4. **The call (`code/llm.py`, `code/main.py`).** Four requests per call, JSON mode, 16,384 output tokens, four backed-off retries on 429 and 5xx, one repair call when a reply will not parse, then a fallback that re-runs the batch one row at a time.
5. **The writer (`code/main.py`).** Every row is normalised before it is written: allocations to ineligible scopes are dropped, allocations above a cap are clamped, anything over budget is trimmed, and `unallocated_budget_usd` is recomputed. Each adjustment goes into `runs/usage.jsonl`, so nothing is silently changed.
6. **The validator (`code/validate.py`).** Reads the CSV as the grader would: exact header, one row per scored case, every `_json` cell parses to an array of objects, allocations on eligible scopes, allocations plus unallocated equals the budget, no empty rationale.
7. **The evaluator (`code/evaluate.py`).** One verdict per case with the reason and the steps: citations must belong to that case, primary and secondary values are recomputed from the records (and the metric name decides what to compare against), a "confirmed" status on a post-cutoff report fails, and eligibility, caps and budget are re-checked.
8. **The reports.** `evaluation/usage_report.md` is built from the provider's own token counts for every call. `evaluation/evaluation.md` is the per-case verdict table.
9. **The transcript.** `log.txt` is written turn by turn by the coding session itself, in the challenge's four-label format, with `tool=OpenCode` and `model=gemini-3.5-flash-lite`. `agent-trace/opencode/` holds the seven sessions that worked on the checkout.

## Why these choices, and what was rejected

- **Batched calls instead of one call per row.** The free tier allows 500 requests a day per model. One call per row would consume the entire day with no room for a single retry. Four rows per call made the whole run 158 calls, 32% of the cap, and left room for two repair rounds.
- **No agent loop with query tools.** An agent that queries the database itself spends several calls per row and makes retrieval order depend on the model. The joins are plain SQL that Python does exactly and cheaply.
- **No two-stage extract-then-decide.** It doubles the call count for no gain: the second stage needs the same evidence the first already had.
- **Arithmetic in code, judgment in the model.** A model that divides wrong cannot be caught later. The pack carries the numbers already computed, and the evaluator recomputes them independently, so a disagreement is visible.
- **Keeping post-cutoff records, labelled.** Dropping them makes "why can't the pending result change today's booking" unanswerable; treating them as settled makes the answer wrong.
- **Describing each creative once.** 88 media files behind 221 ads: describing them per row would be 500 extra image calls for the same 88 files. The cache is reused, and videos were sampled into four frames with ffmpeg so a recommendation can cite a real timestamp.
- **A deterministic evaluator rather than a model judge.** A model judging its own output agrees with itself. Recomputing from the records is the only check that can actually fail.
- **Standard library only.** `urllib`, `sqlite3`, `csv`, `json`, `zipfile`: the one command in the README works on a clean machine with no install step.

## Numbers to quote

- 500 scored requests, 30 campaigns, 8 sqlite datasets, 30 briefs, 88 creative files (60 images, 28 videos).
- 158 model calls, 157 answered, one batch failed to parse and was retried; 3.18 rows per call.
- 2,453,330 input tokens, 683,237 output tokens, 3.14M total, 6,273 per request.
- USD 2.44 at list rates ($0.30/1M input, $2.50/1M output); zero charged on the free tier.
- Evaluator: 496 pass, 2 warn, 2 fail. Validator: all checks passed.
- Median prompt 2.9k tokens, maximum 4.3k, measured over the first 40 cases.

## Weak points, stated plainly

1. **Two cases fail the evaluator** because a funded placement is missing from `decision_metrics_json`: the plan spends money it does not justify in that row. Both are net-value cases.
2. **Two warnings**: two requests were left with no allocation at all.
3. **Net-value arithmetic is the soft spot.** On three net-value cases the model's net figure differs from the recomputed one by $1 to $478, usually because it subtracts spend differently. That is the first thing to fix with more time: make the pack carry the net value explicitly rather than letting the model compute it.
4. **The model never sees an image directly.** Creative recommendations rest on the cached description, the ad copy and the video segment metrics. A per-row vision pass would be stronger and would cost 500 more image calls.
5. **Constraints are enforced twice**: in the prompt and again in the writer. The writer's adjustments are logged, but a reviewer should know they exist.

## Likely questions, and honest answers

- *"Why not let the agent query the database with tools?"* Cost and determinism: several calls per row on a 500-a-day budget, and the retrieval order would vary between runs.
- *"How do you know the numbers are right?"* They are computed in Python from the same records the answer cites, and the evaluator recomputes them from scratch. When the model disagreed, the evaluator caught it, and that is what drove the two prompt fixes.
- *"What did the fixes look like?"* First pass: 436 pass. The failures were mostly the model reporting the outcome count where the client's primary metric is cost per outcome. I added a metric-mapping block, re-ran the 80 flagged rows, and got to 484. Then I added the status rule (no "confirmed" without a settled record) and re-ran the 8 still flagged, reaching 496.
- *"What breaks first at scale?"* The token-per-minute ceiling, not the request cap: four rows per call at 20k tokens each means roughly 12 calls a minute before the 250K ceiling bites. Pacing and smaller batches are the fix.
- *"How did you use AI?"* The solution was built in an OpenCode session, which is what `log.txt` and the trace archive record. The evidence retrieval, the arithmetic and the checks are deterministic code; the model's job is the judgment per request.
- *"What would you do with another day?"* Carry net value in the pack instead of computing it in the model, add a vision pass per creative, and add a second evaluator pass that reads the rationale against the citations.

## What is left

Upload the three files on the HackerRank December challenge page (manual browser upload is fine; MCP is optional), then take the interview in the hour after a successful submission. The interview is 30 minutes, camera on, and the interviewer has the submission in front of them.

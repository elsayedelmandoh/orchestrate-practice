# HackerRank Orchestrate — December 2026 edition, finished

The December edition of Orchestrate is done. This repository holds the working solution, the
evaluator, the reports, and the three files that go to HackerRank.

**The deliverables are in [`docs/deliverables/`](./docs/deliverables/):** `code.zip`,
`output.csv`, `chat_transcript.zip`, and `interview-brief.md`.

## What was built

An agent that answers one budget request at a time for the December problem, "Are the Campaigns
Working?". For each of the 500 scored requests it assembles the evidence — the campaign brief,
the client's eligible scopes, the ads, the delivery records, the outcome and secondary reports,
the spend limits, any completed A/B comparison and the video segment metrics — all filtered to
the request's `as_of` cutoff. Python does the retrieval and the arithmetic; one model call
reasons over the evidence for four requests at a time and returns a plan: which ads to fund, in
which scope, for how much, what the metrics were, what to keep or change in the creative, what
comparison to run next, and which records support each claim.

Two checks run over the result. `code/validate.py` checks the output contract row by row.
`code/evaluate.py` re-derives the numbers from the dataset and gives one verdict per scored case
on evidence, reasoning and decision.

## Final numbers

| Measure | Result |
| --- | --- |
| `output.csv` | 500 rows, one per scored request, header exactly as the contract asks |
| Validator | all checks passed: 500 cases, 2,500 JSON cells, no failures |
| Evaluator | 496 pass, 2 warn, 2 fail out of 500 |
| Model calls | 158 (157 answered, one batch retried), 3.18 rows per call |
| Tokens | 2,453,330 input, 683,237 output, 3.14M total, 6,273 per request |
| Cost at list rates | USD 2.44 (USD 0.0049 per request); the run itself was on the free tier, so nothing was charged |
| Model | `gemini-3.5-flash-lite`, one call per four requests |

The two failures are funded placements missing from `decision_metrics_json`; the two warnings are
requests left with no allocation. Both are written up, with the other weak points, in
[`code/DESIGN.md`](./code/DESIGN.md).

## Reproducing `output.csv`

```bash
export GEMINI_API_KEY=<your Google AI Studio key>
python3 code/main.py --batch-size 4 --delay 1
```

That writes `output.csv` at the repository root, one row per scored request, rewriting the file
after every batch so an interrupted run loses at most one batch. Re-running skips rows already
present. The solution uses only the Python standard library, so there is nothing to install.

Checks:

```bash
python3 code/validate.py --csv output.csv
python3 code/evaluate.py --csv output.csv --out code/evaluation/evaluation.md
python3 code/report.py --usage runs/usage.jsonl --out code/evaluation/usage_report.md
```

[`code/README.md`](./code/README.md) is the solution README (setup, the reproduce command, how
comparisons are used, how the evaluator reviews decisions, and what makes a rerun differ).
[`code/DESIGN.md`](./code/DESIGN.md) explains every part of the design, the alternatives that
were rejected and why, the failure modes, and the measured numbers.

## The supplied data

The performance figures are synthetic. Each request is a separate client decision from the
campaign archive: `case_id` finds the evidence for a request, `campaign_id` finds the shared
brief.

| File or folder | Contents |
| --- | --- |
| [`marketing_requests.csv`](./dataset/marketing_requests.csv) | 500 scored requests with decision dates, budgets, and metric rules |
| [`sample_marketing_requests.csv`](./dataset/sample_marketing_requests.csv) | 37 sample requests |
| [`sample_output.csv`](./dataset/sample_output.csv) | 37 worked plans matched to the sample requests by `case_id` |
| [`campaign_briefs/`](./dataset/campaign_briefs/) | Goals, audiences, success criteria, budgets, deadlines for 30 campaigns |
| [`ads.sqlite`](./dataset/ads.sqlite) | Client and competitor ad copy, call-to-action labels, media paths |
| [`media/`](./dataset/media/) | Creative assets referenced in the ad catalog |
| [`case_scopes.sqlite`](./dataset/case_scopes.sqlite) | Markets, audiences, placements, eligibility, scope caps |
| [`delivery_report.sqlite`](./dataset/delivery_report.sqlite) | Ads that ran, delivery dates, impressions, engagement, spend |
| [`outcome_reports.sqlite`](./dataset/outcome_reports.sqlite) | Funnel counts and qualifying outcomes by reporting date |
| [`secondary_reports.sqlite`](./dataset/secondary_reports.sqlite) | Secondary metric counts, denominators, observation windows |
| [`ad_limits.sqlite`](./dataset/ad_limits.sqlite) | Ad-specific spending and fulfillment limits |
| [`ab_tests.sqlite`](./dataset/ab_tests.sqlite) | Completed A/B comparisons and the deliveries assigned to each arm |
| [`video_segment_metrics.sqlite`](./dataset/video_segment_metrics.sqlite) | Playback and CTA engagement by timestamp range |

The complete challenge contract is in [`problem_statement.md`](./problem_statement.md).

## Output contract

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

500 data rows, one per scored `case_id`. Each `_json` column is a JSON array of objects; `[]`
means empty, `null` means pending or undefined, `0` means a measured zero. The
[JSON field guide](./dataset/output_json.md) has one example per column.

## Evaluation reports

Two reports ship inside `code.zip` and in the repository:

- `code/evaluation/evaluation.md` — one verdict per scored case, with the reason and the steps.
- `code/evaluation/usage_report.md` — model calls, tokens, per-request averages and cost for the
  run that produced the submitted CSV.

## The development transcript

`log.txt` sits beside [`AGENTS.md`](./AGENTS.md), append-only, with a `SESSION START` block and one
block per turn carrying `User Prompt`, `Agent Response Summary`, `Actions` and `Context`. It was
written turn by turn during the session, with `tool=OpenCode` and `model=gemini-3.5-flash-lite`.

The coding-agent sessions are exported under `agent-trace/opencode/`. This OpenCode version has no
`session export` command, so the sessions that worked on this checkout were exported from the
local session database as structured JSON, with the API key redacted.

```text
chat_transcript.zip
├── log.txt
└── agent-trace.zip
```

## The practice editions

The five archived practice editions from earlier in the month are still on the `main` branch under
`practice/`: `august26-notification-router`, `june26-evidence-review`, `may26-support-triage`,
`october26-ghost-data` and `september26-buy-or-wait`. Each one carries its own `challenge.json`,
`dataset/` and `code/`, and they were the dry runs that shaped the harness this edition uses.
Nothing on this branch removes or rewrites them.

## Submitting

The three files in `docs/deliverables/` go to the December challenge page on HackerRank:
`code.zip`, `output.csv` and `chat_transcript.zip`. Upload in the browser or through Orchestrate
MCP; both accept the same prepared files. After a successful submission the AI interview opens for
one hour, 30 minutes, camera on.

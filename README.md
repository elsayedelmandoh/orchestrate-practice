# HackerRank Orchestrate December 2026: campaign budget agent

The December edition of Orchestrate is finished. This repository holds the working solution, the
evaluator, the reports, and the three files that go to HackerRank.

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [Setup](#setup)
- [Contributing](#contributing)
- [Author](#author)

## Overview

The problem is "Are the Campaigns Working?": across 30 client campaigns, decide which ads to fund,
where to run them, and how to split each client's remaining budget, while respecting a secondary
metric the client wants protected. The answer is one plan per request for 500 scored requests.

The solution assembles the evidence for each request, then has one model call reason over four
requests at a time. Python does the retrieval and the arithmetic; the model does the judgment. Two
checks run over the result: a validator for the output contract, and an evaluator that re-derives
the numbers from the dataset and gives one verdict per scored case.

The deliverables are in [`docs/deliverables/`](./docs/deliverables/): `code.zip`, `output.csv`,
`chat_transcript.zip`, and `interview-brief.md`.

| Measure | Result |
| --- | --- |
| `output.csv` | 500 rows, one per scored request, header exactly as the contract asks |
| Validator | all checks passed: 500 cases, 2,500 JSON cells, no failures |
| Evaluator | 496 pass, 2 warn, 2 fail out of 500 |
| Model calls | 158 (157 answered, one batch retried), 3.18 rows per call |
| Tokens | 2,453,330 input, 683,237 output, 3.14M total, 6,273 per request |
| Cost at list rates | USD 2.44 (USD 0.0049 per request); the run was on the free tier, so nothing was charged |
| Model | `gemini-3.5-flash-lite`, one call per four requests |

### Results at a glance

![Bar chart of the evaluator verdicts across the 500 scored cases](./docs/assets/verdicts.png)

496 pass, 2 warn, 2 fail across the 500 scored cases; the warn and fail bars are hairlines at this scale.

![Bar chart of total input and output tokens, and a histogram of tokens per model call](./docs/assets/tokens.png)

3,136,567 tokens over 157 answered calls, mean 19,978 and median 19,988 per call; USD 2.44 at list rates, nothing charged on the free tier.

## Submission

HackerRank Orchestrate, December 2026, challenge "Are the Campaigns Working?"
([challenge page](https://www.hackerrank.com/contests/hackerrank-orchestrate-december26/challenges/are-the-campaigns-working)).
The challenge closed on Sunday 13 December 2026 at 14:30 EET.

| Field | Value |
| --- | --- |
| Submitted | Saturday 12 December 2026, 16:20 EET (14:20 UTC) |
| `code.zip` | 440,012 bytes |
| `output.csv` | 1,315,843 bytes |
| `chat_transcript.zip` | 395,834 bytes |
| Repository state sent | branch `orchestrate-december-submission` at commit `57d9d6b` |

The page said "Solution Submitted" and "Your solution has been received." and showed no
submission ID. A final submission cannot be changed on HackerRank; files could be replaced
only before the final Submit.

[`docs/submission.md`](./docs/submission.md) holds the full record: the confirmation wording,
the interview deadline, the rules that shaped the deliverable and the repository details.

## Key Features

**Evidence assembled in Python, not by the model.** For each request the agent joins the campaign
brief, the client's eligible scopes, the ads, the delivery records, the outcome and secondary
reports, the spend limits, any completed A/B comparison and the video segment metrics, all filtered
to the request's `as_of` cutoff. Records published after the cutoff are kept and labelled, because
several requests ask why a pending result cannot change today's booking.

**Four requests per model call.** The free tier allows 500 requests a day per model, so one call per
row would consume the entire day with no room for a retry. Batching cut the run to 158 calls and
also produced steadier answers than one row at a time.

**Constraints enforced in code, then re-checked independently.** Allocations to ineligible scopes
are dropped, allocations above a cap are clamped, anything over budget is trimmed, and every
adjustment is recorded in the run log. The evaluator then re-checks the written row from the
dataset, so an adjustment is visible rather than silent.

**A deterministic evaluator.** It recomputes cost per qualifying outcome, the pooled secondary
rate, the cap compliance and the budget reconciliation from the records, and checks that every
cited id belongs to that case. A model judging its own output would agree with itself; recomputing
can actually fail, and it did, which is what drove the two prompt fixes during the run.

### The supplied data

The performance figures are synthetic. Each request is a separate client decision from the campaign
archive: `case_id` finds the evidence for a request, `campaign_id` finds the shared brief.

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

### Output contract

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

500 data rows, one per scored `case_id`. Each `_json` column is a JSON array of objects; `[]` means
empty, `null` means pending or undefined, `0` means a measured zero. The
[JSON field guide](./dataset/output_json.md) has one example per column.

### Evaluation reports

Two reports ship inside `code.zip` and in the repository:

- `code/evaluation/evaluation.md`: one verdict per scored case, with the reason and the steps.
- `code/evaluation/usage_report.md`: model calls, tokens, per-request averages and cost for the run
  that produced the submitted CSV.

### The development transcript

`log.txt` sits beside [`AGENTS.md`](./AGENTS.md), append-only, with a `SESSION START` block and one
block per turn carrying `User Prompt`, `Agent Response Summary`, `Actions` and `Context`. It was
written turn by turn during the session, with `tool=OpenCode` and `model=gemini-3.5-flash-lite`.

The coding-agent sessions are exported under `agent-trace/opencode/`. This OpenCode version has no
`session export` command, so the sessions that worked on this checkout were exported from the local
session database as structured JSON, with the API key redacted.

```text
chat_transcript.zip
├── log.txt
└── agent-trace.zip
```

### The practice editions

The five archived practice editions from earlier in the month are still on the `main` branch under
`practice/`: `august26-notification-router`, `june26-evidence-review`, `may26-support-triage`,
`october26-ghost-data` and `september26-buy-or-wait`. Each one carries its own `challenge.json`,
`dataset/` and `code/`, and they were the dry runs that shaped the harness this edition uses.
Nothing on this branch removes or rewrites them.

## Setup

The solution uses only the Python standard library, so there is nothing to install.

```bash
export GEMINI_API_KEY=<your Google AI Studio key>
```

One command reproduces `output.csv`:

```bash
python3 code/main.py --batch-size 4 --delay 1
```

That writes `output.csv` at the repository root, one row per scored request, rewriting the file
after every batch so an interrupted run loses at most one batch. Re-running skips rows already
present.

Checks:

```bash
python3 code/validate.py --csv output.csv
python3 code/evaluate.py --csv output.csv --out code/evaluation/evaluation.md
python3 code/report.py --usage runs/usage.jsonl --out code/evaluation/usage_report.md
```

How the solution uses comparison results, how the evaluator reviews decisions, and what makes a
rerun differ are documented in [`code/README.md`](./code/README.md), which is the solution README
that ships inside `code.zip`. [`code/DESIGN.md`](./code/DESIGN.md) explains every part of the
design, the alternatives that were rejected and why, the failure modes, and the measured numbers.

## Contributing

The edition is finished, so the branch is frozen for the submission. If you want to take the
harness further: work on a branch, run `code/validate.py` and `code/evaluate.py` before proposing
anything, and keep the challenge-specific parts in the challenge file rather than in the code. The
known weak points, including the two evaluator failures and the net-value arithmetic, are written
up in [`code/DESIGN.md`](./code/DESIGN.md) and are the obvious place to start.

## Author

**Elsayed Elmandoh**

- Site: [https://elsayedelmandoh.github.io/](https://elsayedelmandoh.github.io/)
- GitHub: [https://github.com/elsayedelmandoh](https://github.com/elsayedelmandoh)
- LinkedIn: [https://www.linkedin.com/in/elsayed-elmandoh-b5849a1b8/](https://www.linkedin.com/in/elsayed-elmandoh-b5849a1b8/)

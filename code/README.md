# Campaign budget agent: HackerRank Orchestrate, December 2026

One plan per scored marketing request: which ads to fund, in which scope, for how much,
what to keep or test in the creative, and the evidence behind each call.

The agent is a deterministic retrieval layer plus one model call per request. Retrieval,
joins, metric arithmetic, CSV writing, validation and the evaluator are plain Python; the
model reasons over an assembled evidence pack and returns one JSON object.

## Table of Contents

- [Setup](#setup)
- [One command to reproduce `output.csv`](#one-command-to-reproduce-outputcsv)
- [Checking a run](#checking-a-run)
- [How the agent uses comparisons](#how-the-agent-uses-comparisons)
- [How the evaluator reviews decisions](#how-the-evaluator-reviews-decisions)
- [Cost, determinism and reproducibility](#cost-determinism-and-reproducibility)
- [Author](#author)

## Setup

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export GEMINI_API_KEY=...                          # a free AI Studio key is enough
```

The dataset is the supplied `dataset/` folder next to this one (`../dataset`). Nothing in
the code hardcodes a case, a label, a file name or an expected answer.

## One command to reproduce `output.csv`

```bash
python3 code/main.py --batch-size 4 --delay 1
```

That writes `output.csv` at the repository root, one row per scored request, in input order,
rewriting the file after every batch of four so an interrupted run loses at most one batch.
Re-running skips rows already present; `--force` redoes them.

Four requests per call is what keeps the run inside a free tier of 500 requests a day: the full
set costs 158 calls instead of 500. `--batch-size 1` gives one request per call when quality
matters more than the call budget.

Useful switches: `--limit 3` for a smoke test, `--case case_36` for one request,
`--dry-run --case case_36` to print the rendered prompt without spending a model call,
`--sample` to run the 37 sample requests instead of the scored set.

## Checking a run

```bash
python code/validate.py --csv output.csv          # the output contract, row by row
python code/evaluate.py --csv output.csv          # one verdict per scored case
python code/report.py                             # token and cost report for the run
```

`validate.py` checks the header, the case coverage, that every `_json` cell parses to an
array of objects, that allocations land on eligible scopes, that allocations plus the
unallocated amount equal the request budget, and that no rationale is empty.

## How the agent uses comparisons

The evidence pack carries every completed comparison whose arms ran inside the case's
scopes: the arms, what changed, what was held fixed, the assignment method, and the
outcome and secondary records for those deliveries at the cutoff. A comparison is only
usable when it isolates the change being credited, so the prompt states that a variant
which differs in several ways compares the full ads, not the single element. When the
evidence cannot settle the question, the agent proposes a test instead: the arms, what
varies, what stays fixed, and the result on the primary and secondary metrics that would
change the plan. Proposed tests are never counted as evidence for today's allocation.

Records published after `as_of` are kept in the pack but labelled `visible=no`, so a
pending report can be named as pending rather than being mistaken for a settled result.

## How the evaluator reviews decisions

`code/evaluate.py` reruns three deterministic checks per case and writes
`evaluation/evaluation.md`:

1. **Evidence.** Every cited source id must resolve to a record that belongs to this case;
   a citation borrowed from another case fails. Funded ads and scopes must exist for it.
2. **Reasoning.** Cost per qualifying outcome is recomputed from spend and the outcome
   records at the cutoff, and the secondary rate from the pooled numerator and denominator
   in the same window. A report that lands after the cutoff cannot be marked confirmed.
3. **Decision.** Allocations must stay inside eligible scopes, the request budget, and any
   ad or scope cap effective at the cutoff, and every funded placement must carry metrics.

Verdicts are PASS, WARN or FAIL with the reason and the steps taken, one row per scored
case. Because the checks are deterministic, the report regenerates identically from the
same CSV and dataset.

## Cost, determinism and reproducibility

- One model call per scored request. At the default `gemini-3.5-flash-lite` the median
  prompt is about 3k tokens and the answer about 600, so a full run is roughly 1.5M input
  and 300k output tokens; `evaluation/usage_report.md` reports the measured numbers for the
  submitted run.
- Temperature is 0.2 and rows are independent, so a rerun can differ in wording. The
  metric arithmetic, allocations caps and CSV shape are enforced in code, not by the model.
- Rows that fail after retries are left out of the CSV rather than filled with guesses;
  `runs/usage.jsonl` records why. Re-run with `--resume` behaviour (the default) to fill
  them in.
- No key, token or `.env` file is packaged or logged; the prompt and the transcript never
  contain credentials.

## Author

**Elsayed Elmandoh**

- Site: [https://elsayedelmandoh.github.io/](https://elsayedelmandoh.github.io/)
- GitHub: [https://github.com/elsayedelmandoh](https://github.com/elsayedelmandoh)
- LinkedIn: [https://www.linkedin.com/in/elsayed-elmandoh-b5849a1b8/](https://www.linkedin.com/in/elsayed-elmandoh-b5849a1b8/)

Built with Instinct, an AI agent.

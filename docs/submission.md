# Submission record

What was sent to HackerRank, when, and what the page said afterwards. Written from the
submission page and the files on disk, not from memory.

## The entry

| Field | Value |
| --- | --- |
| Competition | HackerRank Orchestrate, December 2026 |
| Challenge | Are the Campaigns Working? |
| Challenge page | https://www.hackerrank.com/contests/hackerrank-orchestrate-december26/challenges/are-the-campaigns-working |
| Submission page | https://www.hackerrank.com/contests/hackerrank-orchestrate-december26/challenges/are-the-campaigns-working/submission |
| Starter repository | https://github.com/interviewstreet/hackerrank-orchestrate-december26 |
| Opened | Saturday 12 December 2026, 14:30 EET |
| Closed | Sunday 13 December 2026, 14:30 EET (12:30 UTC) |
| Submitted | Saturday 12 December 2026, 16:20 EET (14:20 UTC), about 22 hours before the close |
| Submission ID | none was shown. The confirmation page carried no ID, no receipt number and no timestamp, only the wording below and the interview deadline. |

## What the confirmation page said

Verbatim, as it appeared after the final Submit:

> Solution Submitted

> Your solution has been received.

> Start the AI Interview now.

> You have till December 13, 2026, 3:30 PM EET to start your interview.

> The judge is getting ready. This may take a few minutes - we'll email you when it's ready. Refresh

The header counted down to that deadline. The Start button was disabled at first because the
judge was still preparing.

## Files sent

| File | Bytes | What it is |
| --- | --- | --- |
| `code.zip` | 440,012 | The solution. 24 files: `main.py`, `evidence.py`, `prompt.py`, `llm.py`, `creative.py`, `validate.py`, `evaluate.py`, `report.py`, `package.py`, `log_turn.py`, `mock_model.py`, `README.md` at the root, `DESIGN.md`, `requirements.txt`, `evaluation/evaluation.md`, `evaluation/usage_report.md`, and the seven session traces under `agent-trace/opencode/` |
| `output.csv` | 1,315,843 | The run's output. 500 rows, one per scored request, header exactly as the contract asks |
| `chat_transcript.zip` | 395,834 | The development transcript. `log.txt` and `agent-trace.zip` at the top level, nothing else, with the trace archive left zipped |

The same three files are kept in [`docs/deliverables/`](./deliverables/).

## Where the code lives

| Field | Value |
| --- | --- |
| Repository | https://github.com/elsayedelmandoh/orchestrate-hackerrank |
| Branch | `orchestrate-december-submission` |
| Commit the archives were built from | `57d9d6b` |

## Replaceability

HackerRank's Orchestrate guide, read before submitting:

> You can replace files before final submission.

> Important Note: You cannot change your files after final submission.

Files could be swapped on the upload screen until the final Submit was pressed. Once pressed
the entry is final. Nothing in this repository changes what HackerRank holds.

## Rules that shaped the deliverable

- Three files, each up to 50 MB: a code ZIP, an output CSV, and a chat transcript ZIP.
- The transcript ZIP carries `log.txt` and `agent-trace.zip` at its top level, outside any folder, with the trace archive left zipped.
- `log.txt` records the prompts and responses of the agent sessions used, with `tool=` and `model=` set.
- The code ZIP excludes the supplied dataset, installed dependencies, caches and keys, and carries no nested archive.
- Participants work independently and submit their own work.
- Scoring: code 30%, output 30%, interview 30%, transcript 10%.

## Interview

The interview has to be started by December 13, 2026 at 3:30 PM EET. Per the HackerRank guide
the interview stays open for one hour once it is started, so the hour runs from the start, not
from the submission. The interview is started by hand.

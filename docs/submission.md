# Submission

Three files go up, not one: the code zip, the completed output CSV, and the chat
transcript. The transcript is scored (10% of the result), so it is not paperwork
to do at the end.

Deadline: Sunday 13 December 2026, 13:30 Cairo. The challenge opens Saturday
12 December, 14:30 Cairo.

## What to upload

| Artifact | What it is | Where it comes from |
| --- | --- | --- |
| `code.zip` | The code package | `python scripts/package.py --out dist/code.zip` |
| `output.csv` | One row per input row, exact columns | `python src/batch.py --challenge challenge.json` |
| `log.txt` | The AI-tool transcript, scored | written by every run, plus `python scripts/log_turn.py` for the turn itself |

## Packaging rules, and how the script enforces them

| Rule | Enforced by |
| --- | --- |
| `README.md` must be inside the zip | `package.py` refuses a zip without it |
| No nested `.zip`, `.tar`, `.gz` inside the zip | `package.py` lists them and fails |
| `dataset/`, `.venv`, `venv`, `__pycache__`, `.git`, `logs/`, `output/` stay out | exclusion list in `package.py` |
| No key anywhere in the zip | every member is scanned for the values in `.env` and for key-shaped text |
| `log.txt` is uploaded separately, not zipped | excluded unless `--include-log` |

Run it before every upload:

```
python scripts/package.py --out dist/code.zip
```

It prints every file it packaged, the zip size, and then either the problems or
`no keys found in the zip, README present, no nested archives`.

If the December starter repo keeps code under `code/`, package that folder instead
and copy the README into it first:

```
python scripts/package.py --root code --out code.zip
```

## The transcript

`log.txt` lives in the repo root and is append-only. Every turn gets an entry with
the user's prompt, a short summary, the actions taken, and a `tool=` line naming the
exact harness.

`src/main.py` and `src/batch.py` write their own entry after every run, so the
record does not depend on remembering. For the turn itself (the message, the
reasoning, the edits) use the helper, which redacts keys the same way:

```
python scripts/log_turn.py --session-start --tool "Codex CLI"
python scripts/log_turn.py --tool "Codex CLI" --prompt "<the message>" \
    --summary "<what you did>" --action "edited src/batch.py"
```

Before the session starts, delete the practice entries so the uploaded file holds
only the challenge session: `rm log.txt`, then `python scripts/log_turn.py
--session-start --tool "<your harness>"`. The first entry of the uploaded file has
to be that `SESSION START` line.

Two things the grader checks and a redacted log still satisfies: the entry exists,
and `tool=` is a real harness name. A heading is redacted too, so a key pasted into
the first line of a prompt cannot reach the file.

Before uploading, confirm the transcript has no key in it:

```
grep -c AIza log.txt     # 0
grep -c "sk-" log.txt    # 0
```

## Pre-flight checklist

- [ ] `python -m pytest -q` passes
- [ ] `python src/batch.py --challenge challenge.json` wrote one row per input row
- [ ] every row is complete; no value outside an allowed set (the usage report says)
- [ ] `code/evaluation/usage_report.md` is inside the zip
- [ ] `python scripts/package.py` reports no problems
- [ ] `log.txt` has a `SESSION START` entry and one entry per turn
- [ ] no key in `log.txt`, in the zip, or in the CSV
- [ ] the three files are uploaded before the Sunday 14:30 Cairo deadline (target 13:45)

## Sunday: the order that matters

The submission has to be in before the interview can start, so the order is fixed.

| Time (Cairo) | What |
| --- | --- |
| Sat 14:30 | The challenge email arrives. Read the problem statement before writing code |
| Sun 13:45 | Target: all three files uploaded |
| Sun 14:30 | Hard deadline: the submission closes |
| Sun 15:30 | Hard deadline: you can start the AI interview up to this time, not after it |

The 30 minutes run from when you start, so starting at 15:00 finishes at 15:30, and
starting at 15:29 still starts. Starting late is the risk: a broken upload at 15:25
leaves no time for the interview.

Before the interview: microphone and camera working, the repo open at `src/agent.py`,
and `README.md` and this file beside it.

Times are HackerRank's UTC times converted to Cairo: the challenge opens and closes
at 12:30 UTC, and the interview closes at 13:30 UTC.

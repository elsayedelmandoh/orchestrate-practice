# AGENTS.md

Practice repo for **HackerRank Orchestrate (December 2026)**. This file is the
contract for any AI coding tool working here: Codex CLI, Claude Code, Gemini CLI,
opencode, Cursor, Antigravity, Aider, or anything else that reads `AGENTS.md`.

Read this file before acting in the repo.

---

## 1. What this repo is

A working agent harness: a bounded model loop with tools (`src/agent.py`,
`src/llm.py`, `src/tools.py`), a single-task runner (`src/main.py`), a dataset
runner that writes the submission CSV (`src/batch.py`), tests, and docs.

The challenge itself arrives Saturday 12 December 2026, 14:30 Cairo, in a separate
starter repo. Until then, everything challenge-specific lives in
`challenge.example.json`; after it arrives, `challenge.json` is the one file that
changes. Do not hardcode a dataset path, an output column or a prompt.

## 2. Log file — this is a scored artifact

Every turn goes into `log.txt` in the repo root. That file is uploaded as the chat
transcript and it is scored, so it has to be complete and it must never contain a
secret.

- Append only. Never rewrite, reorder or delete earlier entries.
- One entry per user turn, plus one `SESSION START` entry per session.
- `src/main.py` and `src/batch.py` append an entry themselves after every run, so a
  run cannot go unrecorded. They redact keys on the way in. Pass `--no-transcript`
  (or set `AGENT_TRANSCRIPT=0`) for a throwaway run that must stay out of the file.
- Write the turn itself, and any run you did not start from those two scripts, with
  the helper, which redacts the same way:

  ```
  python scripts/log_turn.py --session-start --tool "Codex CLI"
  python scripts/log_turn.py --tool "Codex CLI" --prompt "<the user's message>" \
      --summary "<what you did, 2-5 sentences>" --action "edited src/agent.py"
  ```

- `tool=` must be the exact name of the harness writing the entry. Not "AI", not a
  model name, not a placeholder. A missing or generic `tool=` invalidates the entry.
- Never log API keys, tokens, cookies or private keys. If a key reaches a prompt,
  the helper replaces it with `[REDACTED]`; do not work around that.

## 3. Rules that matter for the submission

- The entry is solo: the participant is the author.
- Keys come from `.env` through the environment. `.env` is gitignored and must
  never be committed, zipped or pasted into a log.
- The solution must be runnable from a terminal, read only the provided
  `dataset/` files, and be deterministic where it can be.
- Do not use organizer-only files or hardcoded labels.

## 4. Commands

```
python src/main.py "a task"                     # one task through the loop
python src/main.py --task-file input/task.txt   # task from a file
python src/batch.py --challenge challenge.json --limit 3   # rows -> output.csv
python src/batch.py --challenge challenge.json --delay 5   # whole dataset
python scripts/list_models.py                   # which models the key can call
python -m pytest -q                             # 47 tests
python scripts/package.py --out dist/code.zip   # build and check the submission zip
```

The free tier is 15 requests a minute; use `--delay 5` on a full run and let the
client's 429 retries do their job.

## 5. Working in this repo

- Work on a branch. Do not push to `main` unless the owner asks for the merge.
- No pull requests unless asked.
- Write Markdown docs under `docs/` for anything built.
- Keep the tools in `src/tools.py` small and honest: a tool that fails returns an
  error message the model can read, never an exception that kills the run.
- Tests must not touch a real provider: they use `scripts/mock_model_server.py`.

## 6. Packaging checklist

`python scripts/package.py` builds the zip and refuses the common mistakes:

- `README.md` inside the zip is mandatory.
- No nested `.zip`, `.tar`, `.gz` inside it.
- No `dataset/`, `.venv`, `venv`, `__pycache__`, `.git`, `logs/`, `output/`.
- No key anywhere in the zip; the script scans every member and fails if it finds
  one.
- `log.txt` is uploaded separately as the transcript, not inside the zip.

Submit three things: `code.zip`, the completed `output.csv`, and `log.txt`.

## 7. Before you answer the user

- [ ] I read this file this session.
- [ ] I appended a `SESSION START` entry with the real `tool=` name.
- [ ] I will append a per-turn entry before finishing this turn.
- [ ] Nothing I write to the log contains a key.
- [ ] Challenge-specific details stayed in `challenge.json`, not in code.

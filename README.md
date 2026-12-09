# Orchestrate Agent

24-hour hackathon agent. Built for HackerRank Orchestrate December '26.

The agent takes one task, reasons over it with a model, calls tools when they
help, and writes a final answer to `output/result.txt`. The loop is bounded by a
step limit, a wall-clock budget and a cap on repeated tool failures, so a bad
model turn cannot hang a run.

## Setup

1. Python 3.10+ installed.
2. Create a virtual environment and install dependencies:

   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in your keys. Never commit `.env`.

## Run

```
python src/main.py                                   # task from input/task.txt
python src/main.py "the task text"                   # task on the command line
python src/main.py --task-file input/task.txt         # task from a file
cat input/task.txt | python src/main.py --task-file -  # task from stdin
```

Output is written to `output/`: `result.txt` holds the answer, `run.json` holds
the run (status, steps, tool calls, and the step trace). Logs are written to
`logs/run.log`.

Exit codes: `0` answer written, `2` no key or bad setting, `3` step limit, `4`
time budget, `5` repeated tool failures, `6` model request failed, `7` no task.
`docs/failure-modes.md` has the details.

## Batch mode: a dataset in, a submission CSV out

The Orchestrate starter repos give a `dataset/` folder and want one row per input
row in `dataset/output.csv`. `src/batch.py` runs the loop once per row:

```
python src/batch.py --challenge challenge.example.json --limit 3
python src/batch.py --challenge challenge.example.json --delay 5
```

File names, id column, output columns and the prompt all come from the challenge
JSON, so a new challenge needs no code change. `docs/batch-mode.md` explains it.

## Run it without a key

`scripts/mock_model_server.py` is a small OpenAI-compatible server that proves the
loop end to end, over the same HTTP path a real provider uses:

```
python scripts/mock_model_server.py --port 8765
```

```
OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_MODEL=mock python src/main.py "What is 21 * 2?"
```

## Submission artifacts

`AGENTS.md` is the contract for AI coding tools in this repo: every turn goes into
`log.txt`, which is the scored chat transcript. The runners append their own entry
after each run (`--no-transcript` to skip), so a run is recorded even when nobody
writes a log line by hand.

```
python scripts/log_turn.py --session-start --tool "Codex CLI"   # once per session
python scripts/log_turn.py --tool "Codex CLI" --prompt "..." --summary "..."
python scripts/inspect_dataset.py --dataset dataset              # draft challenge.json
python src/batch.py --challenge challenge.json --dry-run         # show the prompt, no model call
python scripts/package.py --out dist/code.zip                    # build + check the zip
```

`docs/submission.md` has the packaging rules and the pre-flight checklist.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

## Secrets

All keys come from environment variables (see `.env.example`). No keys are
hardcoded anywhere in the code, and no key is written to the log or to
`run.json`.

## Determinism

The agent runs with a fixed random seed and temperature 0 where the model supports
it, so the same input gives the same output.

## Project layout

- `src/main.py` - entry point: reads the task, runs the agent, writes the output
- `src/agent.py` - the agent loop (model call, tool calls, limits)
- `src/llm.py` - chat-completions client for any OpenAI-compatible endpoint
- `src/tools.py` - the tools the agent can call, with their schemas
- `src/config.py` - settings and keys from the environment
- `src/batch.py` - run the loop over a dataset and write the submission CSV
- `src/transcript.py` - the one log.txt entry format, used by the scripts and the runners
- `scripts/mock_model_server.py` - mock model for a key-free end-to-end run
- `scripts/list_models.py` - ask the provider which models your key can call
- `scripts/log_turn.py` - append a turn to `log.txt`, with keys redacted
- `scripts/inspect_dataset.py` - read a dataset folder and draft `challenge.json`
- `scripts/package.py` - build the submission zip and check it against the rules
- `tests/` - loop, tool and end-to-end tests
- `challenge.example.json`, `prompts/`, `dataset/` - batch mode: rows in, `output.csv` out
- `input/` - single-task files (`task.example.txt` shows the shape)
- `output/` - `result.txt` and `run.json` (submission artifacts)
- `logs/` - run logs
- `docs/` - `agent-loop.md`, `running.md`, `failure-modes.md`, `batch-mode.md`, `submission.md`
- `AGENTS.md` - the rules an AI coding tool follows in this repo

## Author

Elsayed Elmandoh - NLP/LLM Engineer - [elsayedelmandoh.github.io](https://elsayedelmandoh.github.io/)

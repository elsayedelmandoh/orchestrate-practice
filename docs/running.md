# Running it

## Setup

```
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .env.example .env         # then put a key in it
```

For the tests: `pip install -r requirements-dev.txt`.

## Giving it a task

Any one of these:

```
python src/main.py                                   # task from input/task.txt
python src/main.py "sort these tickets by urgency"    # task on the command line
python src/main.py --task-file input/task.txt         # task from a file
cat input/task.txt | python src/main.py --task-file -  # task from stdin
```

To keep the task out of the command line, copy `input/task.example.txt` to
`input/task.txt` and run `python src/main.py`.

## What it writes

| File | Contents |
| --- | --- |
| `output/result.txt` | The final answer: the text of the model's last message |
| `output/run.json` | Status, provider and model, steps, tool calls, duration, the task, and the step trace |
| `logs/run.log` | One line per step, tool call and retry |

`--out-dir` and `--logs-dir` move the first two. Each run also appends one entry to
`log.txt` in the repo root, the transcript the submission is scored on:
`--tool "Codex CLI"` sets the harness name on the entry, `--transcript-path` writes
somewhere else, and `--no-transcript` (or `AGENT_TRANSCRIPT=0`) skips it.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Final answer written |
| 2 | No API key, or a bad setting |
| 3 | Step limit hit with no final answer |
| 4 | Time budget ran out |
| 5 | Too many tool calls failed in a row |
| 6 | Model request failed (bad key, wrong model name, network) |
| 7 | No task given, or the task file could not be read |

A non-zero exit still writes `output/run.json` with the reason, except codes 2
and 7, where the run never started.

## Proving the loop works without a key

`scripts/mock_model_server.py` is an OpenAI-compatible server that answers the
first request with a tool call and the next with a final answer. It is the same
HTTP path as a real provider.

```
python scripts/mock_model_server.py --port 8765        # terminal 1
```

```
OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_MODEL=mock python src/main.py "What is 21 * 2?"
```

On Windows PowerShell:

```
$env:OPENAI_API_KEY="mock"; $env:OPENAI_BASE_URL="http://127.0.0.1:8765/v1"; $env:OPENAI_MODEL="mock"; python src/main.py "What is 21 * 2?"
```

The run should print `done -> output/result.txt (2 steps, 1 tool calls, ...)` and
`output/result.txt` should say `The tool computed 21 * 2 = 42.`

### Scripting a longer mock run

`--plan` plays a list of turns from a JSON file, so a multi-tool run can be
rehearsed without a provider: each turn is either a set of tool calls or a final
answer, and `{tool_1}`, `{tool_2}` in a final answer are replaced by the outputs
of those tool calls.

```
python scripts/mock_model_server.py --port 8765 --plan scripts/mock_plan.example.json
```

```
OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_MODEL=mock python src/main.py "Summarise the repo"
```

The example plan reads `requirements.txt`, lists `src/`, and computes 15% of 240,
so `output/result.txt` comes back with all three tool outputs in it. That is the
same loop, tool dispatch and output path a real model uses; only the model's
answers are scripted.

## Running against a real model

With `OPENAI_API_KEY` in `.env`:

```
python src/main.py --task-file input/task.txt
```

The default model name is `gpt-4o-mini`. Model names change; if the API answers
with an unknown-model error, set `OPENAI_MODEL` to one your key can use.

With a Gemini key instead, set `GEMINI_API_KEY` and leave `OPENAI_API_KEY` empty;
the run then goes through Gemini's OpenAI-compatible endpoint with
`gemini-3.5-flash-lite` unless `GEMINI_MODEL` says otherwise.

## Which model can my key call?

Model names change, and a free-tier key cannot call every model. Ask the
provider instead of guessing:

```
python scripts/list_models.py
```

It prints every model the key can answer a prompt with, then the model the
run would use right now. Put a name from that list in `GEMINI_MODEL` (or
`OPENAI_MODEL`) if the default is not there.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

The end-to-end test starts the mock server on a free port, runs the loop over
real HTTP, and then runs `main()` once to check `result.txt` and `run.json`.

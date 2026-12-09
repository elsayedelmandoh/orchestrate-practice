# Failure modes

Every failure below is deliberate: it says what happened, where to look, and what
the run left behind. Nothing fails silently, and a failed run never writes a
result that looks like a real answer.

## No API key

```
$ python src/main.py "a task"
error: No API key found. Copy .env.example to .env and set OPENAI_API_KEY or GEMINI_API_KEY.
$ echo $?
2
```

Nothing is written. The check happens before the agent starts, in
`load_config()` (`src/config.py`).

## Bad setting

A limit that is not a number, or is zero or negative, stops the run the same way:
exit code 2 and the variable named in the message.

## Model request failed

Bad key, unknown model name, wrong base URL, or no network: the client retries
twice with backoff on network errors, 429 and 5xx, then stops the run.

- Exit code 6.
- `run.json` has `status: "failed"` and the HTTP status plus the start of the
  provider's error message.
- The key itself is never written to the log or to `run.json`.

## Tool error

A tool that cannot do what the model asked (missing file, path outside the repo,
bad JSON arguments, non-2xx URL, division by zero) returns an `error: ...` message
instead of raising.

- The message goes back to the model as the tool result.
- The run continues; the model can fix its call.
- Each error is counted in `run.json`'s trace with `ok: false`.

## Too many tool errors in a row

After `AGENT_MAX_TOOL_ERRORS` (default 3) consecutive failures the loop stops.

- Exit code 5.
- `run.json` says which tool failed last and why.

The counter resets on any successful call, so scattered errors are fine; only a
stuck loop stops the run.

## Step limit

`AGENT_MAX_STEPS` (default 12) model turns with no final answer.

- Exit code 3.
- `result.txt` holds the last text the model produced, which may be empty.
- `run.json` keeps the full trace, so the last few steps show what it kept doing.

## Time budget

`AGENT_TIME_BUDGET` (default 900 s) is checked before every model call, so a run
stops at a turn boundary rather than mid-request.

- Exit code 4.
- Same files as the step limit.

A single request is separately capped by `AGENT_REQUEST_TIMEOUT` (default 60 s).

## No task

```
$ python src/main.py
error: no task given. Pass one: python src/main.py 'the task', --task-file path, or put it in input/task.txt (see input/task.example.txt).
$ echo $?
7
```

## What a failed run leaves behind

`output/run.json` is written for every failure that happens after the task is
read, with `status`, `error`, `exit_code`, `steps`, `tool_calls`, and the step
trace. `output/result.txt` is written too, holding whatever final text existed
(usually nothing), so a stale answer from an earlier run cannot be mistaken for
this one.

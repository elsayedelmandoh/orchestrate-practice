# The agent loop

`src/main.py` reads one task, hands it to `Agent`, and writes the result. The loop
inside `Agent` is small on purpose: a model call, the tool calls the model asks
for, and a stop condition.

## One turn

```
task text
   |
   v
messages = [system prompt, user task]
   |
   v
+---> model.complete(messages, tool_schemas)        src/llm.py
|        |
|        +-- text only ----------> write output, stop
|        |
|        +-- tool_calls ---------> run each tool     src/tools.py
|                                   |
|                                   +--> tool result appended to messages
|                                        |
+----------------------------------------+
   (bounded by steps, time, tool errors)
```

The system prompt tells the model three things: use the tools when they help, do
not repeat a failing call, and finish with plain text and no tool calls. That
last sentence is the contract for the output file: the text of the final message
becomes `output/result.txt`.

## What is passed to the model

- `src/llm.py` posts to `{base_url}/chat/completions` with `temperature: 0`, the
  full message history, and the tool schemas. The same client works with OpenAI,
  Gemini's OpenAI-compatible endpoint, or any local server.
- Tool schemas come from `tool_specs()` in `src/tools.py`, sorted by name, so the
  same run sends the same request every time.
- Assistant messages are put back into the history in the API's own shape
  (`assistant_message()` in `src/llm.py`), including the tool calls, because the
  next request needs the call ids to match the tool results.
- A provider can attach data to a tool call that has to travel back with it.
  Gemini puts a thought signature in `extra_content.google.thought_signature`
  and rejects the next request with HTTP 400 if it is dropped, so the client
  keeps `extra_content` and echoes it. OpenAI sends nothing there, and the
  field is simply absent.

## Tool results

`run_tool()` never raises. It returns `(text, ok)`:

- success: the tool's text, truncated at 4000 characters with a marker.
- failure: a string starting with `error:` that explains what went wrong, with
  `ok=False`.

Either way the text goes back to the model as a `tool` message, so a wrong path or
bad JSON is something the model can recover from inside the same run.

## The three limits

| Limit | Setting | Default | When it trips |
| --- | --- | --- | --- |
| Steps | `AGENT_MAX_STEPS` | 12 | After N model turns with no final answer |
| Time | `AGENT_TIME_BUDGET` | 900 s | Checked before every model call |
| Tool errors | `AGENT_MAX_TOOL_ERRORS` | 3 | N tool calls fail in a row |

Each raises its own error type (`StepLimitReached`, `TimeBudgetExceeded`,
`ToolErrorLimitReached`), and `main.py` maps that to an exit code and a
`run.json` status. See `failure-modes.md`.

A single request also has its own timeout (`AGENT_REQUEST_TIMEOUT`, 60 s) and two
retries with backoff on network errors, 429 and 5xx.

## The trace

`Agent.trace` collects one entry per step: the model's text and every tool call
with its arguments, ok flag and output. `main.py` writes it into
`output/run.json` whether the run succeeded or failed, so a bad run can be read
back without re-running it. Trace strings are trimmed at 4000 characters each.

## Tools

| Tool | What it does |
| --- | --- |
| `read_file` | Read a UTF-8 file under the repo root, up to 200 KB |
| `write_file` | Write a UTF-8 file, creating folders |
| `list_files` | List a directory |
| `csv_query` | Filter a dataset CSV by one column (case-insensitive substring), or sample it; says how many rows it scanned |
| `http_get` | GET a URL, return status and the start of the body |
| `calculate` | Arithmetic through `ast`, no `eval`: numbers, `+ - * / // % **`, `abs/round/min/max/sum` |

File tools resolve paths against the repo root and refuse anything that escapes
it. Add a tool by appending a `Tool(...)` in `make_tools()`; nothing else needs to
change, because the schemas are generated from that list.

## Where to change behaviour

- Prompt wording: `SYSTEM_PROMPT` in `src/agent.py`.
- Limits: `.env`, or the defaults in `src/config.py`.
- Provider or model: `.env` (`OPENAI_*` or `GEMINI_*`).
- Tools: `make_tools()` in `src/tools.py`.

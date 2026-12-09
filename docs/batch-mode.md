# Batch mode: dataset in, submission CSV out

The HackerRank Orchestrate starter repos do not hand you one task. They hand you a
`dataset/` folder and ask for one output row per input row, with exact columns, in
`dataset/output.csv`. The September repo's `AGENTS.md` says it plainly:

```
request_id,amount_safe_to_pay,affordability_status,...   # exact columns, this order
```

and the same shape shows up in the other editions (`message_id,action,...` in
August, `user_id,...` in June), each with `code/main.py` as the entry point and
`code/evaluation/usage_report.md` required in the submission.

`src/batch.py` runs the loop once per row and turns each answer into that CSV, so
Saturday's change is a JSON file rather than code.

```
python src/batch.py --challenge challenge.json --limit 3    # three rows first
python src/batch.py --challenge challenge.json --delay 5    # whole dataset
```

## What happens to one row

1. The row is rendered into the prompt template: `{row}` becomes its columns,
   `{schema}` becomes the answer keys and their meaning.
2. The agent loop runs with the tools rooted at the dataset's parent folder, so the
   model can read other dataset files if the row is not enough.
3. The final answer is parsed for one JSON object. Its keys are copied into the
   output columns; anything missing or unparseable becomes an empty cell and the
   row is counted as incomplete.
4. The CSV is rewritten after every row, in input order, so a crash costs one row.

A row that fails never stops the run: a tool error, a step limit, a model error or
an answer with no JSON all leave that row empty, get counted in the report, and
the loop moves on. Exit code is 0 when every row came back complete, 1 when some
did not, 2 when the setup itself is wrong (no dataset, no key, bad challenge file).

## The challenge file

Everything challenge-specific lives in one JSON file (`challenge.example.json`):

| Field | Meaning |
| --- | --- |
| `dataset_dir` | Folder holding the input CSV and media, usually `dataset` |
| `input_file` | The rows to answer, e.g. `requests.csv` |
| `id_column` | Column that identifies a row, e.g. `request_id` |
| `output_columns` | Exact header the grader expects, in order |
| `prompt_template` | Markdown with `{row}` and `{schema}` placeholders |
| `answer_schema` | Key to meaning, rendered into `{schema}`. An entry can be a plain meaning, or `{"meaning": ..., "allowed": [...]}` |
| `usage_report` | Where to write the usage report |
| `price_per_1m_input`, `price_per_1m_output` | Optional, for the cost estimate |

When an entry lists `allowed` values, the prompt shows them and any answer outside
the set is counted as incomplete and printed as a warning, so a grader's enum
column cannot quietly fill with values it will reject. The value is kept in the
CSV rather than blanked, so a bad row is visible instead of invisible.

Change the file names, columns and prompt there and no code moves.

## Resume and rate limits

- Rows already present in the output CSV are skipped, so a run can be restarted
  after a crash or a quota wall. `--force` redoes them.
- `--delay` waits between rows. On a free tier with 15 requests a minute and 500 a
  day, `--delay 5` keeps the loop under the minute limit, and the client already
  retries 429s (four times, honouring `Retry-After`) before giving up.
- `--limit N` runs a few rows to check the shape before spending quota.

## The usage report

`code/evaluation/usage_report.md` is written from the provider's own token counts,
summed across every call: model name, rows written, model and tool calls, input and
output tokens, average per row, wall clock, and a cost estimate only when a price
is configured.

A real three-row run against Gemini (`gemini-3.5-flash-lite`) came out as 17 model
calls, 14 tool calls, 15,893 input and 377 output tokens, 65s wall clock, all
three rows complete.

## Trying it without a key

The mock server can stand in for the model, so the shape can be checked offline:

```
python scripts/mock_model_server.py --port 8765 --plan scripts/mock_plan.example.json
OPENAI_API_KEY=mock OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_MODEL=mock python src/batch.py --challenge challenge.example.json --limit 1
```

## Saturday: the dataset swap in one command

The challenge file is the only thing that changes when the real dataset lands.

```
python scripts/inspect_dataset.py --dataset dataset      # lists each CSV, writes challenge.draft.json
python src/batch.py --challenge challenge.json --dry-run  # prints the rendered prompt for row 1
python src/batch.py --challenge challenge.json --limit 3  # three rows, checks the shape and quota
python src/batch.py --challenge challenge.json            # the whole dataset
```

`inspect_dataset.py` prints every CSV with its columns, row count and a sample row,
takes the output columns from a template `output.csv` when the repo ships one,
guesses the id column, and writes the draft. The only human parts left are the
prompt wording in `prompts/row.md` and the meaning of each answer column.

`--dry-run` renders the exact prompt for the first row without calling the model,
so a broken template or a missing column shows up before any quota is spent.

## Where this lands in the real repo

The starter repo puts code in `code/` and the report in `code/evaluation/`. This
practice repo keeps `src/`; when the December repo arrives, either run
`python src/batch.py` from inside it with `--challenge` pointing at its files, or
copy `src/` into `code/` and keep the same `challenge.json`.

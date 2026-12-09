# Week 6 hidden-test run command (W6.5)

## The command

From the repository root:

```sh
.venv/bin/python -m scripts.run_hidden_tests --tasks hidden.jsonl --out results.jsonl
```

Defaults: provider `gemini`, model `gemini-3.1-flash-lite`, 3 runs per task, retrieval `auto`
(the SQLite index `data/index/beldesk.sqlite` if it exists, otherwise BM25 over the synthetic corpus).
Options: `--repeats N`, `--provider {gemini,dry,scripted}`, `--model`, `--retrieval {auto,bm25,db,hybrid}`,
`--db <path>`, `--summary <file.json>`, `--traces-dir <dir>`, `--sleep <seconds between Gemini calls>`, `--max-retries`.

## Setup

As in the README:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export GEMINI_API_KEY=...        # only for --provider gemini; never commit it
```

The SQLite index is optional. To build it, follow the README section on the full SQLite index
(`requirements-retrieval.lock.txt`, then `python3 -m scripts.build_index`). Without it the command uses BM25
and writes `"retrieval": "bm25"` and the reason in `retrieval_fallback` on every row.

## Input

A JSONL file, one task per line:

- `id` (required): letters, digits, `_`, `-`, `.`; unique in the file.
- The citizen input: `turns` (list of strings, one per citizen message) or one of `input`, `question`,
  `prompt`, `message` (one string, one turn).
- `lang` (optional): `tr` or `en`. If absent it is detected from the text with the agent's own rule
  (`src/rag/answer.py`, `_language`), default `tr`.
- `expected` (optional): Beldesk task format (`docs/week6_contract.md`, task schema v2). Without it, or if it
  is not in that format, the row is not graded and `task_success` is `null`.
- `budget` (optional): `max_steps`, `max_tool_calls`, `max_total_tokens`, `max_latency_s`. Unknown keys are an error.
- Any other field is copied to the output under `task`.

```json
{"id": "H-01", "question": "What is the marriage application fee?"}
{"id": "H-02", "turns": ["Sokak lambası yanmıyor, bildirim açın.", "Onaylıyorum."], "lang": "tr"}
```

A malformed line, a missing `id`, a duplicate `id` or missing citizen input stops the command before any
task runs, with the line number in the message and exit code 2. An existing non-empty `--out` file is never
overwritten.

## Output

One JSON object per task and run (tasks × repeats rows), appended and flushed as each finishes, so a crash keeps
the earlier rows. The sandbox is reset before every task-run. Fields: `id`, `run`, `lang`, `answer` (last
citizen-facing answer), `turn_answers`, `tool_calls` (`turn`, `tool`, `args`, `ok`, `error`), `final_state`
(rows added to `tickets` and `ticket_drafts`), `stop_reason`, `steps`, `input_tokens`, `output_tokens`,
`cost_usd` (list price), `latency_s`, `task_success`, `failed_checks`, `budget_report`, `retrieval`,
`retrieval_fallback`, `provider`, `model`, `prompt_version`, `git_commit`, `error`, `task`.
Unmeasured values are `null`, never 0.

A provider failure after retries writes the row with `"error": "provider_error"` and the command continues.
Exit code: 0 if no row has an error, 1 if any row has one, 2 if the input or setup is invalid.

## Trying it without a key

`--provider dry` runs the whole pipeline with a stub model (no network, no key; answers are fixed stop
messages and tokens are `null`):

```sh
printf '%s\n' '{"id": "H-01", "question": "Nikah başvurusu ücreti ne kadar?"}' > /tmp/hidden_demo.jsonl
.venv/bin/python -m scripts.run_hidden_tests --tasks /tmp/hidden_demo.jsonl --out /tmp/hidden_demo_results.jsonl --provider dry --repeats 1
```

`--provider scripted` replays the `scripted_outputs` field of each task; the offline tests in
`tests/test_week6_hidden.py` use it.

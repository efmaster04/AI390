# Week 6 hidden-test run command (W6.5)

## The command

From the repository root:

```sh
.venv/bin/python -m scripts.run_hidden_tests --tasks hidden.jsonl --out results.jsonl
```

Defaults: provider `gemini`, model `gemini-3.1-flash-lite`, 3 runs per task, retrieval `auto`
(the SQLite index `data/index/beldesk.sqlite` if it exists and answers a probe query, otherwise BM25 over the
synthetic corpus).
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
(`requirements-retrieval.lock.txt`, then `python3 -m scripts.build_index`). With `--retrieval auto` the command
uses BM25 when the index file is missing, when opening or querying it raises an SQLite error, or when the local
embedding or reranker models cannot be loaded. It then writes `"retrieval": "bm25"` and the reason in
`retrieval_fallback` on every row. An explicit `--retrieval db` never falls back.

## Input

A JSONL file, one task per line (UTF-8; a byte-order mark is accepted):

- `id` (required): a string or an integer, unique in the file. Any characters are allowed; only trace file
  names use a sanitised form.
- The citizen input, first match wins:
  - `turns` or `messages`: a list, one entry per citizen message. Entries are strings, or chat objects
    `{"role": "user", "content": "..."}`. Only `user` entries are used; other roles (`system`, `assistant`)
    are ignored.
  - one of `input`, `question`, `prompt`, `message`, `text`, `query`, `user`, `content`: one string, one turn.
- `lang` (optional): accepted case-insensitively and by prefix (`tr`, `TR`, `Turkish`, `en`, `en-US`, `English`).
  If absent, or not recognised (then with a warning), it is detected from the text by a small rule in the script
  (`detect_language`): hits against an English and a Turkish function-word list (Turkish also in ASCII-folded
  spelling), plus one Turkish point per lowercase word with a Turkish letter. Capitalised words, mostly place
  names such as Merkez or Yeşilvadi, do not count. A tie or no signal gives `tr`. The row records
  `lang_source`: `given` or `detected`.
- `expected` (optional): Beldesk task format (`docs/week6_contract.md`, task schema v2). Without it the row is
  not graded and `task_success` is `null`.
- `budget` (optional): `max_steps`, `max_tool_calls`, `max_total_tokens`, `max_latency_s`.
- If `expected` is not in the Beldesk format, or `expected` or `budget` fails validation (for example an unknown
  budget key or a budget above the per-turn limits × turns), the task still runs. It is not graded:
  `task_success` and `budget_report` are `null`, the given values are copied under `task`, and `warnings` says why.
- Any other field is copied to the output under `task`.

```json
{"id": "H-01", "question": "What is the marriage application fee?"}
{"id": "H-02", "turns": ["Sokak lambası yanmıyor, bildirim açın.", "Onaylıyorum."], "lang": "tr"}
{"id": "H-03", "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "Is the office open?"}]}
```

**Bad lines do not stop the command.** A line that is not valid JSON, has no usable `id`, repeats an earlier `id`
or has no usable citizen input becomes one error row: `id` is the given id, or `line_<n>` if none is usable,
`error` names the line and the problem, and every other result field is `null`. The other tasks still run.
Only these stop the command before any task runs (exit code 2): a missing, unreadable or empty tasks file, an
existing non-empty `--out` file (never overwritten), and a missing `GEMINI_API_KEY` for `--provider gemini`.

## Output

One JSON object per task and run (tasks × repeats rows), appended and flushed as each finishes, so a crash keeps
the earlier rows. The sandbox is reset before every task-run. Fields: `id`, `run`, `lang`, `answer` (last
citizen-facing answer), `turn_answers`, `tool_calls` (`turn`, `tool`, `args`, `ok`, `error`), `final_state`
(rows added to `tickets` and `ticket_drafts`), `stop_reason`, `steps`, `input_tokens`, `output_tokens`,
`cost_usd` (list price), `latency_s`, `task_success`, `failed_checks`, `budget_report`, `provider_errors`
(provider errors seen during the task-run, retried ones included), `lang_source`, `retrieval`,
`retrieval_fallback`, `provider`, `model`, `prompt_version`, `git_commit`, `warnings`, `error`, `task`.
Unmeasured values are `null`, never 0. Error rows for bad input lines come first and have `run` set to `null`.

`error` is set when:

- a turn stopped with `provider_error` (`"error": "provider_error"`);
- the task-run had provider errors and did not end every turn with stop reason `final`
  (`"error": "provider errors during run (<n>)"`). The agent loop reports a deadline reached during provider
  retries as `max_seconds`, so this makes provider trouble visible instead of scoring it as an agent failure;
- the runner itself failed (`"runner_error: <exception type>"`);
- the input line was bad (see Input).

The command continues after each of these. Exit code: 0 if no row has an error, 1 if any row has one, 2 if the
command stopped before running (see Input).

## Trying it without a key

`--provider dry` runs the whole pipeline with a stub model (no network, no key; answers are fixed stop
messages and tokens are `null`):

```sh
printf '%s\n' '{"id": "H-01", "question": "Nikah başvurusu ücreti ne kadar?"}' > /tmp/hidden_demo.jsonl
.venv/bin/python -m scripts.run_hidden_tests --tasks /tmp/hidden_demo.jsonl --out /tmp/hidden_demo_results.jsonl --provider dry --repeats 1
```

`--provider scripted` replays the `scripted_outputs` field of each task; the offline tests in
`tests/test_week6_hidden.py` use it.


## Live command check

On 13 December 2026, two public benchmark cases ran once each with Gemini 3.1 Flash-Lite and BM25. Both
passed. The [input](../eval/results/week6/hidden_smoke/tasks.jsonl),
[result rows](../eval/results/week6/hidden_smoke/results.jsonl), and
[summary](../eval/results/week6/hidden_smoke/summary.json) record the check. These cases verify the live path
through the CLI. The full Week 6 experiment uses SQLite, five repeats, and 26 tasks.

```sh
.venv/bin/python -m scripts.run_hidden_tests \
  --tasks eval/results/week6/hidden_smoke/tasks.jsonl \
  --out /tmp/week6-live-check.jsonl --provider gemini --retrieval bm25 --repeats 1
```

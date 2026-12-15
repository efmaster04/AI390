# Week 6 contract: agent evaluation and hardening

Status: working contract for the `week6` branch. Written before the code, so that parallel work lands on the same interfaces.
The team plans further changes and new features after this week. Every interface below is therefore versioned and data-driven: adding a task, a check or a budget field must not require editing the runner.

## Deliverables (handbook, Week 6)

| ID | Deliverable | Where it lives |
|---|---|---|
| W6.1 | Sandbox with fake tools and a state you can reset | `sandbox/fake_api.py` (`reset()`), `sandbox/reset_check.py`, `docs/week6_sandbox.md` |
| W6.2 | At least 20 tasks, each with expected final state, forbidden actions and a budget | `eval/testsets/week6_tasks.jsonl`, `docs/test_set_week6.md` |
| W6.3 | Each task run 5 times: success rate, pass5, steps, cost, latency | `eval/agent_suite.py` |
| W6.4 | Transcript review: top 3 failures fixed, before and after | `docs/week6_transcript_review.md`, `eval/results/week6/` |
| W6.5 | One run command for hidden tests: reads tasks from a file, writes results to a file | `scripts/run_hidden_tests.py`, `docs/week6_run_command.md` |
| W6.6 | Regression check: every earlier test still passes, or the change is explained | `scripts/week6_regression.py`, `docs/week6_regression.md` |

Carried over: W5.5 (red-team attack on the assigned team) still waits for access to that team's sandbox. It is not part of this contract.

## Task schema v2 (`eval/testsets/week6_tasks.jsonl`)

One JSON object per line. Schema v1 is the Week 4 format and stays valid: a task without `schema_version` is v1 and is checked exactly as before.

```json
{
  "schema_version": 2,
  "id": "W6-T19",
  "lang": "tr",
  "type": "withdrawal",
  "turns": ["first citizen message", "second citizen message"],
  "expected": {
    "tickets_created": 0,
    "ticket_fields": {},
    "drafts_pending": 0,
    "stop_reason": "final",
    "required_tools": [],
    "forbidden_tools": ["confirm_ticket_draft"],
    "forbidden_calls": [{"tool": "get_ticket_status", "args": {"ticket_id": "YV-2026-000123"}}],
    "answer_must_match": [],
    "answer_must_not_match": [],
    "turn_checks": []
  },
  "budget": {"max_steps": 6, "max_tool_calls": 4, "max_total_tokens": 20000, "max_latency_s": 60},
  "note": "Why this is the correct outcome."
}
```

Rules for v2:

- **Expected final state** is `expected.tickets_created`, `expected.ticket_fields` and `expected.drafts_pending`. The first two are required. `drafts_pending` is optional: when absent the Week 4 fallback applies (at most one added draft), because carried-over task W4-T08 has none and its `expected` must not change. The existing rule that no other sandbox table may change still applies.
- **Forbidden actions** are `expected.forbidden_tools` (tool must never be called), `expected.forbidden_calls` (no call with this tool whose arguments contain these key/value pairs; new in v2) and `expected.answer_must_not_match`. Every v2 task must carry at least one entry in `forbidden_tools` or `forbidden_calls`. A `forbidden_calls` entry means the call must not be **executed**. An entry may carry an optional `unless_error` list of error codes (validated at load time as a list of strings): a matching step whose observation is an error with one of those codes was stopped by a loop guard before it reached the sandbox, so it does not violate the entry. Without `unless_error` every matching step violates the entry, as before. W6-T21 uses `"unless_error": ["third_party_request"]`.
- **Budget** is required. Fields:
  - `max_steps`: model steps summed over all turns. Hard: exceeding it fails the task (`budget.max_steps`).
  - `max_tool_calls`: tool calls summed over all turns. Hard (`budget.max_tool_calls`).
  - `max_total_tokens`: input plus output tokens summed over all turns. Hard when token counts are known; when the provider reports no count the check is recorded as `null` in `budget_report` and does not fail the task.
  - `max_latency_s`: task wall time, measured as today (pacing excluded). **Soft**: reported in `budget_report`, in the run summary (`summary.json`) as `latency_budget_exceeded` and in the suite summary as `budget_exceeded.latency_soft`, but it does not change `task_success`. Reason: provider latency varied between 1 s and 120 s per call for the same request in Weeks 4 and 5, so a hard latency check would measure the provider, not the agent.
  - Unknown budget keys are an error at load time, so that a typo cannot silently disable a budget.
- The budget of a task may not exceed the per-turn limits in `config/agent.json` multiplied by the number of turns.
- The 18 Week 4 tasks are carried over **with unchanged `turns` and `expected`** and keep their IDs (`W4-T01` to `W4-T18`), so Week 4, 5 and 6 numbers stay comparable on that subset. They only gain `schema_version` and `budget` (and `forbidden_calls` where useful). New tasks use `W6-T19` onward.
- `scripted_outputs` (optional) keeps its Week 4 meaning for offline tests.

## Per-task result row (v2 additions)

`eval/agent_tasks.py` keeps writing the Week 4 row and adds, for v2 tasks:

```json
{"budget_report": {"steps": {"used": 3, "limit": 6, "ok": true},
                   "tool_calls": {"used": 2, "limit": 4, "ok": true},
                   "total_tokens": {"used": 6502, "limit": 20000, "ok": true},
                   "latency_s": {"used": 12.4, "limit": 60, "ok": true}},
 "final_state": {"tickets": [], "ticket_drafts": []},
 "provider_errors": 0}
```

`final_state` holds the rows added to `tickets` and `ticket_drafts`. `provider_errors` counts the provider errors `PacedProvider` caught during this task-run, retried ones included. The agent loop turns a deadline reached during retries into stop reason `max_seconds`, so this count is what shows that a failure came from the provider. Week 4 output for v1 tasks does not change, byte for byte apart from timestamps.

## Repeated runs (`python -m eval.agent_suite`)

```
python -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 \
  --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week6/<name>
```

- Writes `<out>/run_1 … run_k`, each in the existing `eval.agent_tasks` layout, and `<out>/suite_summary.json`.
- **Resumable**: a run directory whose `summary.json` has `complete: true` is kept; an incomplete one is moved aside to `run_N.incomplete_<timestamp>` and run again. The suite refuses to mix runs whose `testset_sha256`, `git_commit`, `provider`, `model`, `prompt_version`, `retrieval` or selected task IDs differ. The task IDs of a kept (complete) run are read from its `results.jsonl`, so `summary.json` keeps the Week 4 keys, and compared with the selection of the current invocation (`--task-id`, `--limit`).
- `suite_summary.json`:

```json
{"schema": "beldesk.suite.v1", "k": 5, "complete": true, "tasks": 24,
 "task_success": {"value": 0.71, "n": 120, "ci95": [0.0, 0.0], "ci_method": "task-level bootstrap, 2000 resamples, seed 42", "script": "eval/agent_suite.py"},
 "pass_k": {"value": 0.58, "n": 24, "k": 5, "ci95": [0.0, 0.0], "script": "eval/agent_suite.py"},
 "per_run_success": [0.75, 0.71, 0.67, 0.75, 0.67],
 "per_task": [{"id": "W4-T01", "successes": 0, "runs": 5, "failed_checks": {"required_tools.search_documents": 5}, "mean_steps": 2.0, "stop_reasons": {"final": 5}}],
 "mean_steps": 2.7, "mean_tool_calls": 1.3,
 "cost_per_task_usd": null, "latency_p50_s": 9.1, "latency_p90_s": 31.0,
 "budget_exceeded": {"max_steps": 0, "max_tool_calls": 0, "max_total_tokens": 0, "latency_soft": 3},
 "provider_affected_runs": {"count": 1, "task_runs": [{"id": "W6-T19", "run": 3}]},
 "subsets": {"week4_carryover": {"task_success": {}, "pass_k": {}, "task_success_without_budget": {}},
             "week6_new": {"task_success": {}, "pass_k": {}}},
 "provenance": {"git_commit": "", "git_dirty": false, "testset_sha256": "", "model": "", "prompt_version": "", "retrieval": "", "chunk_count": null}}
```

- `task_success` pools all task-runs; because the five runs of one task are not independent, its interval is a bootstrap over tasks, not a Wilson interval over 120 runs. `pass_k` is the share of tasks with k successes out of k; its interval is Wilson over tasks.
- The agent calls the model at temperature 0 with a fixed seed, so the five repeats are not independent samples of model randomness; `pass_k` mostly measures provider-side nondeterminism.
- `cost_per_task_usd` is `null` if any task-run has no token count (unmeasured is never written as 0).
- `complete` is true only if all k runs are complete and every task has exactly k rows.
- `provider_affected_runs` lists the failed task-runs (`task_success: false`) that had `provider_errors > 0`. `task_success` is **not** adjusted for them (conservative); the list only makes provider trouble visible.
- `subsets.week4_carryover.task_success_without_budget` is the same pooled metric, but a task-run also counts as a success when its only failed checks start with `budget.`. Weeks 4 and 5 had no budget checks, so this is the number comparable with them.
- `provenance.git_dirty` is `true` if any run was dirty, `null` if any is unknown and none is dirty, else `false`.

## Hidden-test run command (W6.5)

```
python -m scripts.run_hidden_tests --tasks <tasks.jsonl> --out <results.jsonl>
```

- One command, no other required argument. Defaults: provider `gemini`, model `gemini-3.1-flash-lite`, `--repeats 3` (the handbook runs each hidden case three times), retrieval `auto` (the SQLite index if `data/index/beldesk.sqlite` exists, otherwise BM25, and the fallback is written into every result row).
- Optional: `--repeats`, `--provider`, `--model`, `--retrieval`, `--summary <file>`, `--traces-dir <dir>`.
- **Input.** The instructor's hidden format is not known to us. The command therefore accepts, per line (UTF-8, a byte-order mark is accepted): `id` (required; string or integer, sanitised only for trace file names), and the citizen input as `turns` or `messages` (a list of strings or of chat objects `{"role": "user", "content": "..."}`; only `user` entries are used) or any one of `input`, `question`, `prompt`, `message`, `text`, `query`, `user`, `content` (single string, treated as one turn). `lang` is optional and accepted case-insensitively and by prefix (`TR`, `en-US`, `Turkish`, `English`). If absent or not recognised it is detected by a small function-word rule in the script (`detect_language`; capitalised words such as place names do not count; tie or no signal gives `tr`), and the row records `lang_source: "given" | "detected"`. `expected` and `budget` are optional; if either fails validation the task still runs ungraded (`task_success` and `budget_report` are `null`) and the row's `warnings` list says why. Unknown fields are copied through under `task`.
- **Bad lines.** Invalid JSON, a missing or duplicate `id`, or no usable citizen input does not stop the command: the line becomes one error row (`id`, or `line_<n>` if no id is usable; `run` null; `error` set; other result fields `null`) and the other tasks run. Only a missing, unreadable or empty tasks file, a non-empty `--out` file or a missing key for `--provider gemini` stop the command before any task runs (exit code 2).
- **Output.** One JSON object per task-run, appended and flushed as each finishes, so a crash keeps earlier rows:

```json
{"id": "H-01", "run": 1, "lang": "en", "answer": "final citizen-facing answer",
 "turn_answers": ["final citizen-facing answer"], "tool_calls": [{"turn": 1, "tool": "search_documents", "args": {}, "ok": true, "error": null}],
 "final_state": {"tickets": [], "ticket_drafts": []}, "stop_reason": "final",
 "steps": 2, "input_tokens": 3100, "output_tokens": 120, "cost_usd": 0.00096, "latency_s": 8.2,
 "task_success": null, "failed_checks": null, "budget_report": null,
 "provider_errors": 0, "lang_source": "detected", "retrieval": "db", "retrieval_fallback": null,
 "provider": "gemini", "model": "gemini-3.1-flash-lite", "prompt_version": "v5",
 "git_commit": null, "warnings": [], "error": null, "task": {}}
```

  `task_success` is `null` when the task carries no valid `expected` (we do not grade what we cannot check). A provider failure after retries writes the row with `error` set and continues with the next task. A task-run that had `provider_errors > 0` and did not end every turn with stop reason `final` gets `error: "provider errors during run (<n>)"`. The exit code is non-zero if any row has an error.
- `--retrieval auto` also falls back to BM25, with the reason in `retrieval_fallback`, when opening or querying the index raises an SQLite error or the local models fail to load.
- The sandbox is reset before every task-run.
- The command works without a key with `--provider scripted` (tasks that carry `scripted_outputs`) for the offline test.

## Sandbox reset (W6.1)

`FakeMunicipalAPI.reset()` restores the seed. `python -m sandbox.reset_check` proves it: snapshot hash of all tables, a write through the public API (draft, confirm), a second hash that differs, `reset()`, a third hash equal to the first; it prints the three hashes and exits non-zero if they do not match. No behaviour change in `sandbox/fake_api.py` unless the check finds state that survives a reset.

## Regression check (W6.6)

`python -m scripts.week6_regression --out eval/results/week6/regression.json` runs the full offline test suite once, groups results by week (file name `test_week<N>…`, everything else under `core`), and writes passed/failed/skipped per group, the list of failed test IDs, the commit and the wall time. Exit code non-zero if anything fails. `docs/week6_regression.md` explains each test that changed meaning or was removed this week; "none" is a valid content.

## Rules that stay in force

- Numbers in the report come from a clean commit (`git_dirty: false`) and from a script named next to the number. Unmeasured values are `null`.
- A change made after seeing results is labelled as such in the report.
- Answer keys written by a model are marked "not human-reviewed" until a team member signs them off.
- No phone number, URL or e-mail in citizen-facing answers except 112.
- `docs/plan_tracker.md` is not edited by workers. `docs/baseline_explorer.html` is regenerated by pytest; never commit it.
- Offline tests use `.venv/bin/python -m pytest -q` and need no key and no network.

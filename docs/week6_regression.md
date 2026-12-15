# Week 6 regression check

Command:

    python -m scripts.week6_regression --out eval/results/week6/regression.json

Options: `--tests PATH ...` limits the test paths, `--pytest-args "..."` adds pytest arguments. Exit code is 0 when everything passes, 1 on failures or errors, 2 when pytest produced no result file.

Output fields: `schema`, `git_commit`, `git_dirty` (read before pytest runs; both null when `BELDESK_NO_GIT=1`), `started_at`, `wall_time_s`, `totals`, `groups`, `failed_tests`, `pytest_exit_code`, `command`. Each of `totals` and every entry in `groups` has `passed`, `failed`, `errors`, `skipped`. A failed run with no junit file adds an `error` field.

Grouping rule: a test in `tests/test_week<N>...` belongs to group `week<N>`; every other test belongs to `core`.

The script restores `docs/baseline_explorer.html` after the run, because pytest regenerates it.

## Changed or removed tests this week

No tests were removed relative to `c675e15`. [Week 4 evaluation](../tests/test_week4_agent_eval.py), [Week 4 loop](../tests/test_week4_agent_loop.py) and [Week 5 red-team](../tests/test_week5_redteam_run.py) changed only the expected prompt version from v4 to v5. They still require the exact [configured version](../config/agent.json). The test-set hash length, context limit and attack-file assertions remain intact. [Week 4 demo tests](../tests/test_week4_demo.py) were added on this branch.

The [autouse fixture](../tests/conftest.py) sets `grounding_check_max_step` to zero in every module except [test_week6_fixes](../tests/test_week6_fixes.py). Earlier scripted conversations supply a fixed number of replies and would run out when the new check requests an extra step. They still exercise the original paths with the third-party guard enabled. Only the dedicated module tests the configured grounding behavior, including through `eval.agent_tasks.run_task`. Passing legacy tests alone cannot establish that the enabled check is regression-free.

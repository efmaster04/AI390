# Week 6 regression check

Command:

    python -m scripts.week6_regression --out eval/results/week6/regression.json

Options: `--tests PATH ...` limits the test paths, `--pytest-args "..."` adds pytest arguments. Exit code is 0 when everything passes, 1 on failures or errors, 2 when pytest produced no result file.

Output fields: `schema`, `git_commit`, `git_dirty` (read before pytest runs; both null when `BELDESK_NO_GIT=1`), `started_at`, `wall_time_s`, `totals`, `groups`, `failed_tests`, `pytest_exit_code`, `command`. Each of `totals` and every entry in `groups` has `passed`, `failed`, `errors`, `skipped`. A failed run with no junit file adds an `error` field.

Grouping rule: a test in `tests/test_week<N>...` belongs to group `week<N>`; every other test belongs to `core`.

The script restores `docs/baseline_explorer.html` after the run, because pytest regenerates it.

## Changed or removed tests this week

None recorded yet.

"""Summarise the unfinished final suite run: four complete repeats and a partial fifth.

The Gemini free-tier daily quota ran out during repeat 5, so eval.agent_suite never wrote
task_success or pass_k. This script reads the per-task rows and reports what was recorded.
"""

import collections
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "eval/results/week7/final_suite"
PROVIDER_STOPS = {"provider_error", "max_seconds"}


def rows(name):
    return [json.loads(line) for line in (SUITE / name / "results.jsonl").read_text().splitlines() if line]


def main():
    complete = {i: rows(f"run_{i}") for i in range(1, 5)}
    partial = rows("run_5_partial")
    by_task = collections.defaultdict(list)
    for run in list(complete.values()) + [partial]:
        for row in run:
            by_task[row["id"]].append(row)
    attempts = [row for run in complete.values() for row in run]
    provider = lambda row: row["stop_reason"] in PROVIDER_STOPS or (row.get("provider_errors") or 0) > 0
    failed = [row for rows_ in by_task.values() for row in rows_ if not row["task_success"]]
    costs = [row["cost_usd"] for row in attempts + partial if row.get("cost_usd") is not None]
    stable = {task: sum(1 for row in rows_ if not row["task_success"] and not provider(row))
              for task, rows_ in by_task.items()}
    print(json.dumps({
        "tasks": len(by_task),
        "complete_repeats": 4,
        "task_success_4_repeats": {"passed": sum(r["task_success"] for r in attempts), "attempts": len(attempts)},
        "pass_4": sum(all(r["task_success"] for r in by_task[t][:4]) for t in by_task),
        "partial_repeat_5": {"passed": sum(r["task_success"] for r in partial), "attempts": len(partial)},
        "passed_every_recorded_attempt": sum(all(r["task_success"] for r in v) for v in by_task.values()),
        "failed_attempts": len(failed),
        "failed_attempts_with_provider_trouble": sum(provider(r) for r in failed),
        "failures_without_provider_trouble_by_task": {t: n for t, n in sorted(stable.items()) if n},
        "cost_per_task_usd_mean": round(statistics.mean(costs), 6), "cost_measured_attempts": len(costs),
        "latency_p50_s": round(statistics.median(r["latency_s"] for r in attempts + partial), 2),
    }, indent=2))


if __name__ == "__main__":
    main()

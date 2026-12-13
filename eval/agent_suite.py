"""Run the agent task set k times (W6.3) and summarise success, pass_k, steps, cost and latency.

    python -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 \\
        --provider gemini --retrieval db --out-dir eval/results/week6/<name>

Each run is a normal eval.agent_tasks run in <out>/run_<i>. Complete runs are kept on a rerun,
incomplete ones are moved aside and run again. See docs/week6_contract.md, "Repeated runs".
"""
from collections import Counter
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
from statistics import mean, median, quantiles

from eval import agent_tasks
from eval.run_e2e import commit_hash
from eval.stats import wilson_ci

SCRIPT = "eval/agent_suite.py"
# Runs that differ in any of these fields measure different systems and are never pooled.
# The selected task IDs are compared too (derived from results.jsonl of a complete run).
PROVENANCE_KEYS = ("testset_sha256", "git_commit", "provider", "model", "prompt_version", "retrieval")
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 42
SUBSETS = {"week4_carryover": lambda task_id: task_id.startswith("W4-"),
           "week6_new": lambda task_id: not task_id.startswith("W4-")}


def bootstrap_ci(per_task, resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED):
    """95% percentile interval of pooled success, resampling tasks (successes, runs) with replacement."""
    rng = random.Random(seed)
    values = []
    for _ in range(resamples):
        sample = [per_task[rng.randrange(len(per_task))] for _ in per_task]
        values.append(sum(s for s, _ in sample) / sum(r for _, r in sample))
    values.sort()
    return values[int(0.025 * resamples)], values[min(resamples - 1, int(0.975 * resamples))]


def success_metrics(per_task, k):
    """task_success (pooled, task-level bootstrap) and pass_k (Wilson over tasks) for (successes, runs) pairs."""
    if not per_task:
        return None, None
    successes, runs = sum(s for s, _ in per_task), sum(r for _, r in per_task)
    lo, hi = bootstrap_ci(per_task)
    task_success = dict(value=successes / runs, n=runs, ci95=[lo, hi],
                        ci_method=f"task-level bootstrap, {BOOTSTRAP_RESAMPLES} resamples, seed {BOOTSTRAP_SEED}",
                        script=SCRIPT)
    value, lo, hi = wilson_ci(sum(s == r == k for s, r in per_task), len(per_task))
    pass_k = dict(value=value, n=len(per_task), k=k, ci95=[lo, hi], ci_method="Wilson over tasks", script=SCRIPT)
    return task_success, pass_k


def percentile(values, q):
    if len(values) == 1:
        return values[0]
    return quantiles(values, n=100, method="inclusive")[q - 1]


def read_run(path):
    summary = json.loads((path / "summary.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (path / "results.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    return summary, rows


def budget_only_failure(row):
    """True if the task-run passed or its only failed checks are hard budget checks."""
    return row["failed_checks"] is not None and all(c.startswith("budget.") for c in row["failed_checks"])


def combined_dirty(values):
    """True if any run was dirty; None if any is unknown and none is dirty; else False."""
    return True if True in values else None if None in values else False


def observed_cost(rows):
    costs = [row["cost_usd"] for row in rows if row["cost_usd"] is not None]
    return dict(measured_runs=len(costs), total_runs=len(rows),
                mean_usd=sum(costs) / len(costs) if costs else None)


def suite_summary(runs, k):
    """Aggregate [(summary, rows), ...] of runs 1..n into the suite_summary.json structure."""
    rows = [row for _, run_rows in runs for row in run_rows]
    by_task = {}
    for row in rows:
        by_task.setdefault(row["id"], []).append(row)
    complete = (len(runs) == k and all(s["complete"] for s, _ in runs)
                and all(len(task_rows) == k for task_rows in by_task.values()))
    per_task = []
    for task_id, task_rows in by_task.items():
        failed = Counter(name for r in task_rows for name in r["failed_checks"] or [])
        per_task.append(dict(id=task_id, successes=sum(bool(r["task_success"]) for r in task_rows),
                             runs=len(task_rows), failed_checks=dict(failed),
                             mean_steps=mean(r["steps"] for r in task_rows),
                             stop_reasons=dict(Counter(r["stop_reason"] for r in task_rows))))
    # Week 4/5 comparability: the same pooled metric with budget-only failures counted as successes.
    without_budget = {task_id: sum(budget_only_failure(r) for r in task_rows) for task_id, task_rows in by_task.items()}

    def metrics(selected):
        if not complete:
            return None, None
        return success_metrics([(t["successes"], t["runs"]) for t in selected], k)

    task_success, pass_k = metrics(per_task)
    subsets = {}
    for name, member in SUBSETS.items():
        ts, pk = metrics([t for t in per_task if member(t["id"])])
        subsets[name] = dict(task_success=ts, pass_k=pk)
    if complete:
        carryover = [(without_budget[t["id"]], t["runs"]) for t in per_task if SUBSETS["week4_carryover"](t["id"])]
        subsets["week4_carryover"]["task_success_without_budget"] = success_metrics(carryover, k)[0]
    else:
        subsets["week4_carryover"]["task_success_without_budget"] = None
    # Provider trouble is not subtracted from task_success (conservative); it is only made visible.
    affected = [dict(id=row["id"], run=number) for number, (_, run_rows) in enumerate(runs, 1)
                for row in run_rows if row["task_success"] is False and (row.get("provider_errors") or 0) > 0]
    costs = observed_cost(rows)
    latencies = sorted(r["latency_s"] for r in rows)
    exceeded = {field["summary"]: 0 for field in agent_tasks.BUDGET_FIELDS.values()}
    for row in rows:
        for key, field in agent_tasks.BUDGET_FIELDS.items():
            entry = (row.get("budget_report") or {}).get(field["report"])
            if entry and entry["ok"] is False:
                exceeded[field["summary"]] += 1
    first = runs[0][0] if runs else {}
    return dict(
        schema="beldesk.suite.v1", k=k, complete=complete, runs_recorded=len(runs), tasks=len(per_task),
        task_success=task_success, pass_k=pass_k,
        per_run_success=[sum(bool(r["task_success"]) for r in run_rows) / len(run_rows) if run_rows else None
                         for _, run_rows in runs],
        per_task=per_task,
        mean_steps=mean(r["steps"] for r in rows) if rows else None,
        mean_tool_calls=mean(r["tool_calls"] for r in rows) if rows else None,
        cost_per_task_usd=costs["mean_usd"] if costs["measured_runs"] == costs["total_runs"] else None,
        observed_cost=costs,
        latency_p50_s=median(latencies) if latencies else None,
        latency_p90_s=percentile(latencies, 90) if latencies else None,
        latency_note="Task wall time excluding inter-call pacing; includes retry backoff.",
        budget_exceeded=exceeded, provider_affected_runs=dict(count=len(affected), task_runs=affected),
        subsets=subsets,
        provenance=dict(git_commit=first.get("git_commit"),
                        git_dirty=combined_dirty([s.get("git_dirty") for s, _ in runs]) if runs else None,
                        testset_sha256=first.get("testset_sha256"), model=first.get("model"),
                        prompt_version=first.get("prompt_version"), retrieval=first.get("retrieval"),
                        chunk_count=first.get("chunk_count")),
        ended_at=datetime.now(timezone.utc).isoformat())


def check_provenance(runs, expected):
    for name, (summary, rows) in runs.items():
        found = {key: summary.get(key) for key in PROVENANCE_KEYS}
        if summary.get("complete"):  # an incomplete run holds only a prefix of the selected tasks
            found["task_ids"] = [row["id"] for row in rows]
        for key, value in found.items():
            if value != expected[key]:
                raise ValueError(f"{name} has {key}={value!r}, current run has {expected[key]!r}; "
                                 "refusing to mix runs. Use a new --out-dir.")


def run_suite(args):
    k = args.repeats
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    kept = {}
    for i in range(1, k + 1):
        path = out / f"run_{i}"
        if not path.exists():
            continue
        try:
            summary, rows = read_run(path)
        except (OSError, json.JSONDecodeError):
            summary = None
        if summary and summary.get("complete"):
            kept[path.name] = (summary, rows)
    # Validate kept runs against this invocation before any new run starts or anything is moved.
    config = agent_tasks.load_config()
    raw = args.tasks.read_bytes()
    tasks = agent_tasks.select_tasks(agent_tasks.load_tasks(raw, config), args.task_id, args.limit)
    expected = dict(testset_sha256=hashlib.sha256(raw).hexdigest(),
                    git_commit=None if os.getenv("BELDESK_NO_GIT") == "1" else commit_hash(),
                    provider=args.provider, model=args.model, prompt_version=Path(config["prompt_path"]).stem,
                    retrieval=args.retrieval, task_ids=[t["id"] for t in tasks])
    check_provenance(kept, expected)
    runs = []
    for i in range(1, k + 1):
        path = out / f"run_{i}"
        if path.name in kept:
            runs.append(kept[path.name])
            continue
        if path.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            path.rename(out / f"run_{i}.incomplete_{stamp}")
        run_args = copy.copy(args)
        run_args.out_dir = path
        agent_tasks.run(run_args)
        summary, rows = read_run(path)
        check_provenance({path.name: (summary, rows)}, expected)
        runs.append((summary, rows))
        agent_tasks.write_json(out / "suite_summary.json", suite_summary(runs, k))
        if not summary["complete"]:
            break
    data = suite_summary(runs, k)
    agent_tasks.write_json(out / "suite_summary.json", data)
    return data


def parser():
    cli = agent_tasks.parser()
    cli.description = __doc__
    cli.add_argument("--repeats", type=int, default=5)
    return cli


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    if args.out_dir is None:
        cli.error("--out-dir is required for a suite")
    if args.repeats < 1 or args.sleep < 0 or args.max_retries < 0 or (args.limit is not None and args.limit < 1):
        cli.error("Require a positive repeat count and limit and nonnegative waits/retries")
    try:
        data = run_suite(args)
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    print(json.dumps({key: data[key] for key in ("k", "complete", "tasks", "task_success", "pass_k")},
                     ensure_ascii=False, indent=2))
    return 0 if data["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

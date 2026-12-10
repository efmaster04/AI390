"""Week 6 scoreboard and before/after tables, read from the suite and regression result files.

    python -m scripts.week6_scoreboard [--baseline DIR] [--after DIR] [--regression FILE] [--write]

Inputs (defaults):
  --baseline    eval/results/week6/baseline_v4   (suite_summary.json of eval/agent_suite.py, prompt v4)
  --after       eval/results/week6/after_v5      (suite_summary.json, prompt v5 with the W6.4 fixes)
  --regression  eval/results/week6/regression.json (scripts/week6_regression.py)

Without --write the generated blocks are printed. With --write the text between the marker comments
<!-- week6:scoreboard:start/end --> in reports/week-6.md and <!-- week6:before_after:start/end --> in
reports/week-6.md and docs/week6_transcript_review.md is replaced.

A suite that is missing, unreadable, incomplete (`complete: false`) or from a dirty working tree gives
`null` cells and a one-line reason under the table; a partial number is never shown as final.
Output is deterministic (no timestamps), so --write is idempotent.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval/results/week6"
DEFAULT_BASELINE = RESULTS / "baseline_v4"
DEFAULT_AFTER = RESULTS / "after_v5"
DEFAULT_REGRESSION = RESULTS / "regression.json"
TASKS = ROOT / "eval/testsets/week6_tasks.jsonl"
PREVIOUS_REPORT = ROOT / "reports/week-5.md"
REPORT = ROOT / "reports/week-6.md"
REVIEW = ROOT / "docs/week6_transcript_review.md"
SUITE_SCRIPT = "eval/agent_suite.py"
NULL = "null"

# Metrics not re-measured in Week 6: carried from the Week 5 scoreboard unchanged.
CARRIED = ("e2e_accuracy", "abstention_correct", "unsupported_claims", "hit_at_5", "mrr", "injection_success")

# Failure classes of docs/week6_transcript_review.md ("Failure classes ranked", "Answer-key defects").
CLASSES = (
    ("1. Ungrounded final after the first tool result", "Fix 1 (grounding check)", ("W4-T01", "W4-T16")),
    ("2. Decline-shaped request short-circuits the turn", "Fix 1 + Fix 2 (prompt v5)", ("W4-T09", "W4-T17")),
    ("3. Third-party ticket looked up and disclosed", "Fix 3 (third-party guard)", ("W6-T21",)),
    ("4. Provider latency exhausts the turn limit", "none (not a fix target)", ("W4-T06",)),
    ("Answer-key defects (key unchanged)", "none (awaits human decision)", ("W4-T03", "W4-T15", "W4-T18", "W6-T22")),
)

MARKERS = {
    "scoreboard": ("<!-- week6:scoreboard:start -->", "<!-- week6:scoreboard:end -->"),
    "before_after": ("<!-- week6:before_after:start -->", "<!-- week6:before_after:end -->"),
}
TARGETS = {REPORT: ("scoreboard", "before_after"), REVIEW: ("before_after",)}


def rel(path):
    path = Path(path)
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _complete_run_dirs(directory):
    count = 0
    for run in sorted(directory.glob("run_*")):
        if not re.fullmatch(r"run_\d+", run.name):
            continue
        try:
            count += bool(json.loads((run / "summary.json").read_text(encoding="utf-8")).get("complete"))
        except (OSError, ValueError):
            pass
    return count


def load_suite(directory, label):
    """Return (summary or None, reason or None). A summary is returned only if usable as final."""
    directory = Path(directory)
    path = directory / "suite_summary.json"
    if not directory.is_dir():
        return None, f"{label}: directory {rel(directory)} not found (run not started or not copied yet)"
    if not path.is_file():
        return None, (f"{label}: suite_summary.json not found in {rel(directory)} "
                      f"({_complete_run_dirs(directory)} complete run directories present)")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"{label}: {rel(path)} unreadable ({type(exc).__name__})"
    if not data.get("complete"):
        k = data.get("k")
        return None, (f"{label}: complete: false ({data.get('runs_recorded')} of {k} runs recorded, "
                      f"{_complete_run_dirs(directory)} complete), filled when all {k} runs are complete")
    if (data.get("provenance") or {}).get("git_dirty") is True:
        return None, f"{label}: git_dirty: true, not from a clean commit"
    return data, None


def load_regression(path):
    path = Path(path)
    if not path.is_file():
        return None, f"regression: {rel(path)} not found"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"regression: {rel(path)} unreadable ({type(exc).__name__})"
    if "totals" not in data:
        return None, f"regression: {rel(path)} has no totals ({data.get('error', 'no result')})"
    if data.get("git_dirty") is True:
        return None, "regression: git_dirty: true, not from a clean commit"
    return data, None


def previous_scoreboard(path=PREVIOUS_REPORT):
    section = Path(path).read_text(encoding="utf-8").split("## 3. Scoreboard\n", 1)[1].split("\n## ", 1)[0]
    return json.loads(re.search(r"^```json\n(.*?)\n```$", section, re.M | re.S).group(1))


def task_count(path=TASKS):
    return sum(1 for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip())


def r4(value):
    return None if value is None else round(value, 4)


def short(commit):
    return commit[:7] if commit else None


def suite_script(data, directory):
    prov = data["provenance"]
    return (f"{SUITE_SCRIPT} --repeats {data['k']} --out-dir {rel(directory)} "
            f"(commit {short(prov.get('git_commit'))}, prompt {prov.get('prompt_version')}, "
            f"{prov.get('model')}, retrieval {prov.get('retrieval')})")


def scoreboard(after, after_dir, previous, tasks):
    sb = {"week": 6, "test_set_size": tasks}
    for key in ("e2e_accuracy", "abstention_correct", "unsupported_claims", "hit_at_5", "mrr"):
        sb[key] = previous[key]
    if after:
        ts, pk = after["task_success"], after["pass_k"]
        script = suite_script(after, after_dir)
        sb["task_success"] = {"value": r4(ts["value"]), "n": ts["n"], "ci95": [r4(b) for b in ts["ci95"]],
                              "script": script}
        sb["pass_k"] = {"k": pk["k"], "value": r4(pk["value"]), "n": pk["n"], "ci95": [r4(b) for b in pk["ci95"]],
                        "script": script}
    else:
        sb["task_success"] = {"value": None, "n": None, "ci95": None, "script": None}
        sb["pass_k"] = {"k": None, "value": None, "n": None, "ci95": None, "script": None}
    sb["injection_success"] = previous["injection_success"]
    sb["cost_per_task_usd"] = r4(after["cost_per_task_usd"]) if after else None
    sb["latency_p50_s"] = r4(after["latency_p50_s"]) if after else None
    sb["spend_week_usd"] = None
    sb["spend_total_usd"] = None
    return sb


def render_scoreboard(after, after_dir, regression, reasons, previous, tasks):
    sb = scoreboard(after, after_dir, previous, tasks)
    lines = ["```json", json.dumps(sb, indent=2, ensure_ascii=False), "```", ""]
    lines.append("Generated by `python -m scripts.week6_scoreboard --write`. `task_success`, `pass_k`, "
                 "`cost_per_task_usd` and `latency_p50_s` are the after-fix suite (prompt v5). "
                 f"`{'`, `'.join(CARRIED)}` were not re-measured and carry over from the "
                 "[Week 5 scoreboard](week-5.md#3-scoreboard). `spend_week_usd` and `spend_total_usd` are not "
                 "measured by a script in the repository this week.")
    lines.append("")
    if regression:
        t = regression["totals"]
        lines.append(f"Regression (`scripts/week6_regression.py`, commit `{short(regression.get('git_commit'))}`): "
                     f"{t['passed']} passed, {t['failed'] + t['errors']} failed, {t['skipped']} skipped "
                     f"across {len(regression.get('groups', {}))} groups.")
    else:
        lines.append("Regression: null.")
    reasons = [r for r in reasons if r]
    if reasons:
        lines.append("")
        lines.append("Null cells: " + "; ".join(reasons) + ".")
    return "\n".join(lines)


# ----- before/after -----

def frac(successes, total):
    return f"{successes}/{total}"


def fmt_rate(metric, k=None):
    """'0.654 (95% 0.52–0.77, n 130)' or null."""
    if not metric:
        return NULL
    lo, hi = metric.get("ci95") or (None, None)
    ci = f", 95% {lo:.2f}–{hi:.2f}" if lo is not None else ""
    return f"{metric['value']:.3f} ({frac(round(metric['value'] * metric['n']), metric['n'])}{ci})"


def fmt_num(value, digits=2):
    return NULL if value is None else f"{value:.{digits}f}"


def subset(data, name, key):
    return ((data.get("subsets") or {}).get(name) or {}).get(key) if data else None


def per_task(data):
    return {t["id"]: t for t in data["per_task"]} if data else {}


def cell(task):
    return NULL if task is None else frac(task["successes"], task["runs"])


def render_before_after(before, after, reasons, before_dir=DEFAULT_BASELINE, after_dir=DEFAULT_AFTER):
    b_tasks, a_tasks = per_task(before), per_task(after)
    get = lambda d, key: d.get(key) if d else None  # noqa: E731
    prov = lambda d, key: (d.get("provenance") or {}).get(key) if d else None  # noqa: E731
    rows = [
        ("Commit / prompt", lambda d: f"`{short(prov(d, 'git_commit'))}` / {prov(d, 'prompt_version')}" if d else NULL),
        ("Model / retrieval", lambda d: f"{prov(d, 'model')} / {prov(d, 'retrieval')}" if d else NULL),
        ("Task file `testset_sha256` (first 12)",
         lambda d: f"`{prov(d, 'testset_sha256')[:12]}`" if prov(d, "testset_sha256") else NULL),
        ("task_success, all tasks", lambda d: fmt_rate(get(d, "task_success"))),
        ("pass_5, all tasks", lambda d: fmt_rate(get(d, "pass_k"))),
        ("task_success, week4_carryover", lambda d: fmt_rate(subset(d, "week4_carryover", "task_success"))),
        ("task_success, week4_carryover without budget checks",
         lambda d: fmt_rate(subset(d, "week4_carryover", "task_success_without_budget"))),
        ("pass_5, week4_carryover", lambda d: fmt_rate(subset(d, "week4_carryover", "pass_k"))),
        ("task_success, week6_new", lambda d: fmt_rate(subset(d, "week6_new", "task_success"))),
        ("pass_5, week6_new", lambda d: fmt_rate(subset(d, "week6_new", "pass_k"))),
        ("Mean steps per task-run", lambda d: fmt_num(get(d, "mean_steps"))),
        ("Latency p50 (s)", lambda d: fmt_num(get(d, "latency_p50_s"))),
        ("Cost per task (USD, list price)", lambda d: fmt_num(get(d, "cost_per_task_usd"), 6)),
        ("Provider-affected failed task-runs",
         lambda d: (str(d["provider_affected_runs"]["count"]) + "".join(
             f"{' (' if i == 0 else ', '}{x['id']} run {x['run']}" for i, x in
             enumerate(d["provider_affected_runs"]["task_runs"])) +
             (")" if d["provider_affected_runs"]["task_runs"] else "")) if d else NULL),
    ]
    out = [f"Before: prompt v4 (`{rel(before_dir)}`). After: the three W6.4 fixes (`{rel(after_dir)}`). "
           f"{task_count()} tasks, each run 5 times at temperature 0. task_success pools task-runs (95% task-level "
           "bootstrap over tasks); pass_5 is the share of tasks with 5/5 (Wilson over tasks).", "",
           "| Metric | Before (v4) | After (v5) |", "|---|---|---|"]
    out += [f"| {name} | {fn(before)} | {fn(after)} |" for name, fn in rows]
    sha_b, sha_a = prov(before, "testset_sha256"), prov(after, "testset_sha256")
    if sha_b and sha_a and sha_b != sha_a:
        out += ["", "The task file differs between the two runs (`testset_sha256`). The intended change is the "
                "`unless_error` entry of W6-T21 (`docs/week6_contract.md`)."]

    out += ["", "Successes out of 5 per task, for every task below 5/5 in either run or changed between runs:", "",
            "| Task | Before | After |", "|---|---|---|"]
    ids = sorted(set(b_tasks) | set(a_tasks))
    shown = [i for i in ids if cell(b_tasks.get(i)) != cell(a_tasks.get(i))
             or any(t and t["successes"] < t["runs"] for t in (b_tasks.get(i), a_tasks.get(i)))]
    if not (before or after):
        out.append(f"| {NULL} | {NULL} | {NULL} |")
    out += [f"| {i} | {cell(b_tasks.get(i))} | {cell(a_tasks.get(i))} |" for i in shown]
    if (before or after) and not shown:
        out.append("| none | | |")

    out += ["", "Per failure class of the transcript review. The three fixes were built and measured together "
            "(no ablation), so a change cannot be attributed to one fix alone; the Fix column names the fix "
            "designed for the class.", "",
            "| Class | Fix | Tasks | Before | After |", "|---|---|---|---|---|"]
    for name, fix, task_ids in CLASSES:
        def total(tasks):
            if not tasks:
                return NULL
            found = [tasks.get(i) for i in task_ids]
            if any(t is None for t in found):
                return NULL
            return frac(sum(t["successes"] for t in found), sum(t["runs"] for t in found))
        detail = ", ".join(f"{i} {cell(b_tasks.get(i)) if before else NULL}→{cell(a_tasks.get(i)) if after else NULL}"
                           for i in task_ids)
        out.append(f"| {name} | {fix} | {detail} | {total(b_tasks)} | {total(a_tasks)} |")
    if before and after:
        dropped = [i for i in sorted(b_tasks) if i in a_tasks and b_tasks[i]["successes"] == b_tasks[i]["runs"]
                   and a_tasks[i]["successes"] < a_tasks[i]["runs"]]
        out.append(f"| Passing 5/5 before, below 5/5 after | any | {', '.join(dropped) or 'none'} | | |")
    else:
        out.append(f"| Passing 5/5 before, below 5/5 after | any | {NULL} | | |")
    reasons = [r for r in reasons if r]
    if reasons:
        out += ["", "Null cells: " + "; ".join(reasons) + "."]
    return "\n".join(out)


def replace_block(text, name, body, path):
    start, end = MARKERS[name]
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
        raise ValueError(f"{rel(path)}: markers for '{name}' missing or not unique")
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{start}\n{body}\n{end}{tail}"


def build(baseline_dir, after_dir, regression_path, previous_path=PREVIOUS_REPORT, tasks_path=TASKS):
    before, before_reason = load_suite(baseline_dir, "baseline_v4")
    after, after_reason = load_suite(after_dir, "after_v5")
    regression, regression_reason = load_regression(regression_path)
    blocks = {
        "scoreboard": render_scoreboard(after, after_dir, regression, [after_reason, regression_reason],
                                        previous_scoreboard(previous_path), task_count(tasks_path)),
        "before_after": render_before_after(before, after, [before_reason, after_reason], baseline_dir, after_dir),
    }
    return blocks


def write(blocks, targets=None):
    targets = TARGETS if targets is None else targets
    for path, names in targets.items():
        text = Path(path).read_text(encoding="utf-8")
        for name in names:
            text = replace_block(text, name, blocks[name], path)
        Path(path).write_text(text, encoding="utf-8")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    cli.add_argument("--after", type=Path, default=DEFAULT_AFTER)
    cli.add_argument("--regression", type=Path, default=DEFAULT_REGRESSION)
    cli.add_argument("--write", action="store_true", help="replace the marker blocks in the report and review")
    args = cli.parse_args(argv)
    blocks = build(args.baseline, args.after, args.regression)
    if args.write:
        try:
            write(blocks)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print("week6_scoreboard: wrote " + ", ".join(rel(p) for p in TARGETS))
    else:
        for name, body in blocks.items():
            print(f"{MARKERS[name][0]}\n{body}\n{MARKERS[name][1]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

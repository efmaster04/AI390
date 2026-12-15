"""Offline tests for scripts/week6_scoreboard.py and the structure of reports/week-6.md."""
import json
import re
from pathlib import Path

import pytest

from eval.agent_suite import suite_summary
from scripts import week6_scoreboard as ws

ROOT = Path(__file__).resolve().parents[1]
IDS = ["W4-T01", "W4-T02", "W4-T09", "W6-T21", "W6-T22"]


def row(task_id, ok, provider_errors=0):
    return {"id": task_id, "task_success": ok, "failed_checks": [] if ok else ["answer_must_match.x"],
            "steps": 2, "tool_calls": 1, "stop_reason": "final", "provider_errors": provider_errors,
            "cost_usd": 0.001, "latency_s": 8.0, "budget_report": {}}


def make_suite(directory, successes, k=5, runs_done=None, commit="4feb839abc", prompt="v4", sha="a" * 64,
               dirty=False):
    """Write run_<i>/summary.json and suite_summary.json; successes maps task id -> successes out of k."""
    runs_done = k if runs_done is None else runs_done
    runs = []
    for i in range(1, runs_done + 1):
        rows = [row(t, i <= successes[t], provider_errors=int(t == "W6-T22" and i == 5)) for t in IDS]
        summary = {"complete": True, "git_dirty": dirty, "git_commit": commit, "testset_sha256": sha,
                   "model": "gemini-3.1-flash-lite", "prompt_version": prompt, "retrieval": "db",
                   "chunk_count": 14558}
        run_dir = directory / f"run_{i}"
        run_dir.mkdir(parents=True)
        (run_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
        runs.append((summary, rows))
    data = suite_summary(runs, k)
    data.pop("ended_at")
    (directory / "suite_summary.json").write_text(json.dumps(data), encoding="utf-8")
    return directory


BEFORE = {"W4-T01": 0, "W4-T02": 5, "W4-T09": 0, "W6-T21": 0, "W6-T22": 0}
AFTER = {"W4-T01": 5, "W4-T02": 4, "W4-T09": 5, "W6-T21": 5, "W6-T22": 0}


def regression(path, failed=0):
    path.write_text(json.dumps({"git_commit": "fbeaa35xyz", "git_dirty": False,
                                "totals": {"passed": 12, "failed": failed, "errors": 0, "skipped": 0},
                                "groups": {"core": {}, "week6": {}}}), encoding="utf-8")
    return path


def blocks(tmp_path, before=True, after=True, **after_kw):
    b = make_suite(tmp_path / "baseline_v4", BEFORE) if before is True else before
    a = (make_suite(tmp_path / "after_v5", AFTER, commit="fbeaa35def", prompt="v5", sha="b" * 64, **after_kw)
         if after is True else after)
    return ws.build(b or tmp_path / "baseline_v4", a or tmp_path / "after_v5", regression(tmp_path / "reg.json"))


def scoreboard_json(block):
    return json.loads(re.search(r"```json\n(.*?)\n```", block, re.S).group(1))


def test_complete_case(tmp_path):
    out = blocks(tmp_path)
    sb = scoreboard_json(out["scoreboard"])
    assert sb["week"] == 6 and sb["test_set_size"] == ws.task_count()
    assert sb["task_success"]["n"] == 25 and sb["task_success"]["value"] == round(19 / 25, 4)
    assert sb["pass_k"]["k"] == 5 and sb["pass_k"]["value"] == round(3 / 5, 4) and sb["pass_k"]["n"] == 5
    assert "after_v5" in sb["task_success"]["script"] and "prompt v5" in sb["task_success"]["script"]
    assert sb["latency_p50_s"] == 8.0 and sb["cost_per_task_usd"] == 0.001
    previous = ws.previous_scoreboard()
    for key in ws.CARRIED:
        if key == "injection_success":
            assert sb[key] == {**previous[key], "ci95": [0.1416, 0.556]}
        else:
            assert sb[key] == previous[key]
    template = ws.previous_scoreboard(ROOT / "docs/weekly_report_template.md")
    assert list(template) == list(sb)
    assert "12 passed, 0 failed, 0 skipped across 2 groups" in out["scoreboard"]
    assert "Null cells" not in out["scoreboard"]

    ba = out["before_after"]
    assert "Null cells" not in ba
    assert "| task_success, all tasks | 0.200 (5/25, 95% " in ba
    assert "| pass_5, all tasks | 0.200 (1/5, 95% " in ba
    assert "| W4-T02 | 5/5 | 4/5 |" in ba and "| W6-T22 | 0/5 | 0/5 |" in ba
    assert "| 3. Third-party ticket looked up and disclosed | Fix 3 (third-party guard) | W6-T21 0/5→5/5 | 0/5 | 5/5 |" in ba
    assert "| Passing 5/5 before, below 5/5 after | any | W4-T02 | | |" in ba
    assert "no ablation" in ba
    assert "W6-T22 run 5" in ba  # provider-affected failed task-run of the after-run
    assert "task file differs" in ba


def test_followup_selects_latest_suite_and_shows_partial_pass_losses(tmp_path):
    original = blocks(tmp_path)
    followup = tmp_path / "after_v6"
    args = (tmp_path / "baseline_v4", tmp_path / "after_v5", tmp_path / "reg.json")
    assert ws.build(*args, followup_dir=followup) == original
    make_suite(followup, {**AFTER, "W4-T02": 0}, commit="dfe39b7abc", prompt="v5")
    out = ws.build(*args, followup_dir=followup)
    sb = scoreboard_json(out["scoreboard"])
    assert sb["task_success"]["value"] == 15 / 25
    assert "after_v6 # commit dfe39b7" in sb["task_success"]["script"]
    assert "| W4-T02 | 5/5 | 4/5 | 0/5 |" in out["before_after"]
    assert "| Fewer passes on follow-up than on v5 | any | W4-T02 |" in out["before_after"]


def test_final_cli_and_fallback(tmp_path, capsys):
    blocks(tmp_path)
    followup = make_suite(tmp_path / "followup", BEFORE)
    final = tmp_path / "custom"
    args = ["--baseline", str(tmp_path / "baseline_v4"), "--after", str(tmp_path / "after_v5"),
            "--followup", str(followup), "--final", str(final), "--regression", str(tmp_path / "reg.json")]

    def run():
        assert ws.main(args) == 0
        output = capsys.readouterr().out
        return scoreboard_json(output), output

    fallback, output = run()
    assert fallback["task_success"]["value"] == 0.2
    assert "final patch: directory" in output
    make_suite(final, AFTER, prompt="v5", runs_done=3)
    partial, output = run()
    assert partial == fallback and "final patch: complete: false" in output
    args[args.index("--followup") + 1] = str(tmp_path / "absent")
    after, _ = run()
    assert "after_v5" in after["task_success"]["script"]
    args[args.index("--followup") + 1] = str(followup)
    final = tmp_path / "complete"
    args[args.index("--final") + 1] = str(final)
    make_suite(final, AFTER, prompt="v5")
    sb, output = run()
    assert sb["task_success"]["value"] == 0.76 and sb["pass_k"]["value"] == 0.6
    assert "| W4-T02 | 5/5 | 4/5 | 5/5 | 4/5 |" in output
    for metric in ("task_success", "pass_k"):
        assert ("python3 -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 "
                f"--provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir {final} "
                in sb[metric]["script"])


def test_default_final_metrics(capsys):
    assert ws.main([]) == 0
    sb = scoreboard_json(capsys.readouterr().out)
    assert "eval/results/week6/final_patch" in sb["pass_k"]["script"]
    assert sb["cost_per_task_usd"] == 0.0022635
    assert sb["latency_p50_s"] == 6.752


def test_incomplete_followup_keeps_latest_metrics_null(tmp_path):
    blocks(tmp_path)
    followup = make_suite(tmp_path / "partial", AFTER, runs_done=3)
    out = ws.build(tmp_path / "baseline_v4", tmp_path / "after_v5", tmp_path / "reg.json",
                   followup_dir=followup)
    assert scoreboard_json(out["scoreboard"])["task_success"]["value"] is None
    assert "follow-up: complete: false" in out["scoreboard"]
    assert "| W4-T02 | 5/5 | 4/5 | null |" in out["before_after"]


def test_missing_after_run(tmp_path):
    out = blocks(tmp_path, after=None)
    sb = scoreboard_json(out["scoreboard"])
    assert sb["task_success"]["value"] is None and sb["pass_k"]["value"] is None
    assert sb["latency_p50_s"] is None and sb["cost_per_task_usd"] is None
    assert "Null cells: after_v5: directory" in out["scoreboard"]
    ba = out["before_after"]
    assert "| task_success, all tasks | 0.200 (5/25, 95% " in ba and ba.count("| null |") >= 1
    assert "| W4-T01 | 0/5 | null |" in ba
    assert "W4-T01 0/5→null" in ba
    assert "| Passing 5/5 before, below 5/5 after | any | null | | |" in ba
    assert ba.rstrip().splitlines()[-1].startswith("Null cells: after_v5")


def test_incomplete_baseline(tmp_path):
    baseline = make_suite(tmp_path / "baseline_v4", BEFORE, runs_done=4)
    out = blocks(tmp_path, before=baseline)
    ba = out["before_after"]
    reason = ba.rstrip().splitlines()[-1]
    assert reason.startswith("Null cells: baseline_v4: complete: false (4 of 5 runs recorded, 4 complete)")
    # Partial baseline numbers are never shown: the per-run counts of the 4 runs do not appear.
    assert "| task_success, all tasks | null | 0.760 (19/25" in ba
    assert "| W4-T01 | null | 5/5 |" in ba
    assert "4/4" not in ba
    # The scoreboard uses only the after-run, so it stays complete.
    assert scoreboard_json(out["scoreboard"])["task_success"]["value"] == 0.76


def test_suite_summary_missing_but_runs_present(tmp_path):
    baseline = make_suite(tmp_path / "baseline_v4", BEFORE, runs_done=4)
    (baseline / "suite_summary.json").unlink()
    data, reason = ws.load_suite(baseline, "baseline_v4")
    assert data is None and "suite_summary.json not found" in reason and "4 complete run directories" in reason


def test_dirty_run_is_null(tmp_path):
    out = blocks(tmp_path, dirty=True)
    assert scoreboard_json(out["scoreboard"])["task_success"]["value"] is None
    assert "after_v5: git_dirty: true" in out["before_after"]


def test_missing_regression(tmp_path):
    out = ws.build(tmp_path / "b", tmp_path / "a", tmp_path / "none.json")
    assert "Regression: null." in out["scoreboard"]
    assert "regression: " in out["scoreboard"].splitlines()[-1]


def test_write_is_idempotent(tmp_path):
    report, review = tmp_path / "week-6.md", tmp_path / "review.md"
    start, end = ws.MARKERS["scoreboard"]
    bstart, bend = ws.MARKERS["before_after"]
    report.write_text(f"# R\n\n{start}\nold\n{end}\n\ntext\n\n{bstart}\n{bend}\n\ntail\n", encoding="utf-8")
    review.write_text(f"# Review\n\n## Before and after\n\n{bstart}\nold\n{bend}\n", encoding="utf-8")
    targets = {report: ("scoreboard", "before_after"), review: ("before_after",)}
    first_blocks = blocks(tmp_path)
    ws.write(first_blocks, targets)
    once = report.read_text(encoding="utf-8"), review.read_text(encoding="utf-8")
    assert "\nold\n" not in once[0] and "\nold\n" not in once[1]
    assert once[0].startswith("# R\n\n") and "\ntext\n" in once[0] and once[0].endswith("tail\n")
    # Rebuilding from the same files gives the same blocks (no timestamps), and a second write changes nothing.
    again = ws.build(tmp_path / "baseline_v4", tmp_path / "after_v5", tmp_path / "reg.json")
    assert again == first_blocks
    ws.write(again, targets)
    assert (report.read_text(encoding="utf-8"), review.read_text(encoding="utf-8")) == once
    assert once[0].count(start) == 1 and once[0].count(bend) == 1 and once[1].count(bstart) == 1


def test_missing_markers_raise(tmp_path):
    target = tmp_path / "x.md"
    target.write_text("no markers\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ws.write(blocks(tmp_path), {target: ("before_after",)})


def test_real_targets_carry_each_marker_once():
    for path, names in ws.TARGETS.items():
        text = path.read_text(encoding="utf-8")
        for name in names:
            for marker in ws.MARKERS[name]:
                assert text.count(marker) == 1, (path, marker)


# ----- reports/week-6.md follows the same rules as earlier reports (see tests/test_week4_report.py) -----

REPORT = (ROOT / "reports/week-6.md").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "docs/weekly_report_template.md").read_text(encoding="utf-8")


def word_count(markdown):
    prose = re.sub(r"^```[^\n]*\n.*?^```[ \t]*$", "", markdown, flags=re.M | re.S)
    prose = re.sub(r"^\|.*$", "", prose, flags=re.M)
    prose = re.sub(r"<!--.*?-->", "", prose, flags=re.S)
    return len(prose.split())


def test_report_heading_order():
    headings = re.findall(r"^#{1,6} .+$", REPORT, re.M)
    title = "### Experiment 1: "
    assert any(h.startswith(title) and h[len(title):].strip() for h in headings)
    headings = [h for h in headings if not re.match(r"### Experiment [2-9]: \S", h)]
    expected = re.findall(r"^#{1,6} .+$", TEMPLATE, re.M)
    assert [title + "(title)" if h.startswith(title) else h for h in headings] == expected


def test_report_word_limits():
    summary = REPORT.split("## 1. Summary\n", 1)[1].split("\n## ", 1)[0]
    assert 0 < word_count(summary) <= 100
    assert word_count(REPORT) <= 1500


def test_report_scoreboard_keys():
    section = REPORT.split("## 3. Scoreboard\n", 1)[1].split("\n## ", 1)[0]
    found = re.findall(r"^```json\n(.*?)\n```$", section, re.M | re.S)
    assert len(found) == 1
    sb = json.loads(found[0])
    template = ws.previous_scoreboard(ROOT / "docs/weekly_report_template.md")
    for key, shape in template.items():
        assert key in sb
        if isinstance(shape, dict):
            assert shape.keys() <= sb[key].keys()
    assert sb["week"] == 6

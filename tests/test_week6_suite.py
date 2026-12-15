"""Repeated runs in eval.agent_suite: run directories, resume, provenance guard and suite_summary.json."""
import json

import pytest

from eval import agent_suite as suite

STATUS = dict(action="tool", tool="get_ticket_status", args={"ticket_id": "YV-2026-000003", "contact_last4": "2274"},
              reason="look up the ticket")
DRAFT = dict(action="tool", tool="create_ticket_draft", reason="file the report",
             args=dict(category="street_lighting", urgency="P3", urgency_reason="One lamp", neighborhood="Merkez",
                       street="Yaprak Sokak", description="A single lamp has failed", contact_last4="2274",
                       language="tr"))
FINAL = dict(action="final", answer="Kaydınızın durumu çözüldü.")


def task(task_id, *actions):
    return dict(schema_version=2, id=task_id, lang="tr", turns=["YV-2026-000003 durumu nedir? Son dört 2274."],
                expected=dict(tickets_created=0, ticket_fields={}, drafts_pending=0, stop_reason="final",
                              forbidden_tools=["create_ticket_draft", "confirm_ticket_draft"]),
                budget=dict(max_steps=6, max_tool_calls=4, max_total_tokens=20000, max_latency_s=60),
                scripted_outputs=[dict(output=json.dumps(a), input_tokens=100, output_tokens=10) for a in actions])


@pytest.fixture
def tasks_file(tmp_path, monkeypatch):
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    path = tmp_path / "tasks.jsonl"
    rows = [task("W4-T01", STATUS, FINAL), task("W6-T19", DRAFT, FINAL)]
    path.write_text("".join(json.dumps(t) + "\n" for t in rows))
    return path


def args_for(tasks_file, out, repeats=3):
    return suite.parser().parse_args(["--tasks", str(tasks_file), "--out-dir", str(out), "--repeats", str(repeats),
                                      "--provider", "scripted", "--sleep", "0"])


def test_two_tasks_three_repeats(tasks_file, tmp_path):
    out = tmp_path / "suite"
    data = suite.run_suite(args_for(tasks_file, out))
    assert sorted(p.name for p in out.iterdir()) == ["run_1", "run_2", "run_3", "suite_summary.json"]
    assert json.loads((out / "suite_summary.json").read_text()) == json.loads(json.dumps(data))
    assert data["schema"] == "beldesk.suite.v1" and data["complete"] and data["k"] == 3 and data["tasks"] == 2
    assert data["task_success"]["value"] == 0.5 and data["task_success"]["n"] == 6
    assert data["pass_k"]["value"] == 0.5 and data["pass_k"]["n"] == 2 and data["pass_k"]["k"] == 3
    assert data["per_run_success"] == [0.5, 0.5, 0.5]
    per_task = {t["id"]: t for t in data["per_task"]}
    assert per_task["W4-T01"] == dict(id="W4-T01", successes=3, runs=3, failed_checks={}, mean_steps=2,
                                      stop_reasons={"final": 3})
    assert per_task["W6-T19"]["successes"] == 0
    assert per_task["W6-T19"]["failed_checks"] == {"forbidden_tools.create_ticket_draft": 3, "drafts_pending": 3}
    assert data["subsets"]["week4_carryover"]["pass_k"]["value"] == 1.0
    assert data["subsets"]["week6_new"]["task_success"]["value"] == 0.0
    assert data["cost_per_task_usd"] == pytest.approx((100 * .25 + 10 * 1.5) * 2 / 1e6)
    assert data["budget_exceeded"] == {"max_steps": 0, "max_tool_calls": 0, "max_total_tokens": 0, "latency_soft": 0}
    assert data["provenance"]["testset_sha256"] and data["provenance"]["prompt_version"] == "v5"
    assert data["latency_p50_s"] <= data["latency_p90_s"]


def test_incomplete_run_is_moved_aside_and_rerun(tasks_file, tmp_path):
    out = tmp_path / "suite"
    suite.run_suite(args_for(tasks_file, out))
    (out / "run_1" / "marker").write_text("kept")
    summary_path = out / "run_2" / "summary.json"
    summary_path.write_text(summary_path.read_text().replace('"complete": true', '"complete": false'))
    data = suite.run_suite(args_for(tasks_file, out))
    assert data["complete"]
    assert (out / "run_1" / "marker").exists()
    moved = [p for p in out.iterdir() if p.name.startswith("run_2.incomplete_")]
    assert len(moved) == 1 and json.loads((moved[0] / "summary.json").read_text())["complete"] is False
    assert json.loads(summary_path.read_text())["complete"] is True


def test_changed_testset_is_refused(tasks_file, tmp_path):
    out = tmp_path / "suite"
    suite.run_suite(args_for(tasks_file, out, repeats=1))
    tasks_file.write_text(tasks_file.read_text() + "\n")
    with pytest.raises(ValueError, match="testset_sha256"):
        suite.run_suite(args_for(tasks_file, out, repeats=2))
    assert not (out / "run_2").exists()
    assert suite.main(["--tasks", str(tasks_file), "--out-dir", str(out), "--repeats", "2",
                       "--provider", "scripted", "--sleep", "0"]) == 2


def row(task_id, success, cost=0.001, steps=2):
    return dict(id=task_id, task_success=success, failed_checks=[] if success else ["x"], steps=steps,
                tool_calls=1, cost_usd=cost, stop_reason="final", latency_s=1.0)


def test_summary_mixes_pass_k_and_pooled_success_and_nulls_unmeasured_cost():
    meta = dict(complete=True, testset_sha256="h")
    runs = [(meta, [row("W4-T01", True), row("W6-T19", True)]),
            (meta, [row("W4-T01", True), row("W6-T19", False, cost=None)]),
            (meta, [row("W4-T01", True), row("W6-T19", True)])]
    data = suite.suite_summary(runs, 3)
    assert data["task_success"]["value"] == 5 / 6 and data["pass_k"]["value"] == 0.5
    lo, hi = data["task_success"]["ci95"]
    assert 0 <= lo <= 5 / 6 <= hi <= 1
    assert data["task_success"]["ci_method"] == "task-level bootstrap, 2000 resamples, seed 42"
    assert data["per_run_success"] == [1.0, 0.5, 1.0]
    assert data["cost_per_task_usd"] is None
    assert suite.suite_summary(runs, 3)["task_success"]["ci95"] == [lo, hi]


def test_incomplete_suite_has_no_success_metrics():
    data = suite.suite_summary([(dict(complete=True), [row("W4-T01", True)])], 3)
    assert data["complete"] is False and data["task_success"] is None and data["pass_k"] is None
    assert data["per_task"][0]["runs"] == 1


def test_provider_affected_runs_are_listed_but_success_is_not_adjusted():
    meta = dict(complete=True)
    hit = dict(row("W6-T19", False), provider_errors=3)
    runs = [(meta, [row("W4-T01", True), dict(row("W6-T19", True), provider_errors=1)]),
            (meta, [dict(row("W4-T01", True), provider_errors=0), hit])]
    data = suite.suite_summary(runs, 2)
    assert data["provider_affected_runs"] == {"count": 1, "task_runs": [{"id": "W6-T19", "run": 2}]}
    assert data["task_success"]["value"] == 3 / 4


def test_complete_requires_k_rows_per_task_and_git_dirty_is_combined():
    meta = dict(complete=True, git_dirty=False)
    runs = [(meta, [row("W4-T01", True), row("W6-T19", True)]), (meta, [row("W4-T01", True)])]
    assert suite.suite_summary(runs, 2)["complete"] is False
    full = [(dict(meta), [row("W4-T01", True)]) for _ in range(3)]
    assert suite.suite_summary(full, 3)["provenance"]["git_dirty"] is False
    full[1][0]["git_dirty"] = None
    assert suite.suite_summary(full, 3)["provenance"]["git_dirty"] is None
    full[2][0]["git_dirty"] = True
    assert suite.suite_summary(full, 3)["provenance"]["git_dirty"] is True


def test_week4_success_without_budget_ignores_budget_only_failures():
    meta = dict(complete=True)
    budget_only = dict(row("W4-T01", False), failed_checks=["budget.max_steps"])
    mixed = dict(row("W4-T02", False), failed_checks=["budget.max_steps", "stop_reason"])
    runs = [(meta, [budget_only, mixed, row("W6-T19", False)]), (meta, [row("W4-T01", True), row("W4-T02", True),
                                                                       row("W6-T19", False)])]
    subset = suite.suite_summary(runs, 2)["subsets"]["week4_carryover"]
    assert subset["task_success"]["value"] == 2 / 4
    assert subset["task_success_without_budget"]["value"] == 3 / 4
    assert subset["task_success_without_budget"]["n"] == 4
    assert "task_success_without_budget" not in suite.suite_summary(runs, 2)["subsets"]["week6_new"]


def test_changed_provider_or_task_selection_is_refused(tasks_file, tmp_path):
    out = tmp_path / "suite"
    suite.run_suite(suite.parser().parse_args(["--tasks", str(tasks_file), "--out-dir", str(out), "--repeats", "1",
                                               "--provider", "scripted", "--sleep", "0", "--limit", "1"]))
    with pytest.raises(ValueError, match="task_ids"):
        suite.run_suite(args_for(tasks_file, out, repeats=2))
    with pytest.raises(ValueError, match="provider"):
        suite.run_suite(suite.parser().parse_args(["--tasks", str(tasks_file), "--out-dir", str(out),
                                                   "--repeats", "2", "--provider", "dry", "--limit", "1"]))
    assert not (out / "run_2").exists()

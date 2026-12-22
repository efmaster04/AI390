import hashlib
import json

import pytest

from scripts import week7_baseline_tasks as runner


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    tasks = [json.loads(line) for line in runner.TASKS.read_text(encoding="utf-8").splitlines() if line]
    selected = [task for task in tasks if task["id"] in {"W4-T05", "W4-T08"}]
    selected[0]["scripted_outputs"] = [{"output": "Onaylıyor musunuz?"}, {"output": "YV-2026-123456"}]
    selected[1]["scripted_outputs"] = [{"output": "Please confirm.", "input_tokens": 8, "output_tokens": 4}]
    source = tmp_path / "tasks.jsonl"
    source.write_text("".join(json.dumps(t) + "\n" for t in selected), encoding="utf-8")
    out = tmp_path / "out"
    return out, ["--tasks", str(source), "--out-dir", str(out), "--repeats", "2"]


def read_summary(out):
    return json.loads((out / "suite_summary.json").read_text(encoding="utf-8"))


def test_week6_checks_and_schema(case, monkeypatch):
    out, args = case
    monkeypatch.delenv("BELDESK_NO_GIT")
    monkeypatch.setattr(runner.agent_tasks, "commit_hash", lambda: "abc")
    monkeypatch.setattr(runner.agent_tasks, "git_dirty", out.exists)
    assert runner.main(args + ["--provider", "scripted"]) == 0
    data = read_summary(out)
    assert data["schema"] == "beldesk.suite.v1" and data["complete"]
    assert data["system"] == "week1_baseline_v1"
    assert data["provenance"]["git_commit"] == "abc" and data["git_dirty"] is False
    assert data["prompt_sha256"] == hashlib.sha256(runner.PROMPT.read_bytes()).hexdigest()
    assert data["mean_tool_calls"] == 0
    assert data["task_success"]["n"] == 4 and data["task_success"]["value"] == 0.5
    assert data["pass_k"]["k"] == 2 and data["pass_k"]["value"] == 0.5
    ticket, text = data["per_task"]
    assert ticket["failed_checks"]["tickets_created"] == 2
    assert ticket["failed_checks"]["required_tools.confirm_ticket_draft"] == 2
    assert text["successes"] == 2
    assert data["observed_cost"]["total_runs"] == 4 and data["latency_p50_s"] >= 0


@pytest.mark.parametrize("error", [runner.ProviderError("HTTP 503", retryable=True),
                                   runner.agent_tasks.TurnDeadlineExceeded()])
def test_history_and_resume(case, monkeypatch, error):
    out, args = case
    calls = []

    class Offline:
        def generate(self, system, user, temperature, max_tokens, seed):
            assert system == runner.PROMPT.read_text(encoding="utf-8").strip()
            assert (temperature, max_tokens, seed) == (0, 400, 42)
            calls.append(user)
            if len(calls) == 3:
                raise error
            return {"output": "Please confirm."}

    monkeypatch.setattr(runner, "make_provider", lambda *args: Offline())
    args += ["--provider", "dry", "--max-retries", "0"]
    assert runner.main(args) == 1
    data = read_summary(out)
    assert not data["complete"] and data["task_success"] is None and data["pass_k"] is None
    assert data["provider_failure_count"] == 1
    assert data["provider_failures"][0]["id"] == "W4-T08"
    assert [row["id"] for row in data["per_task"]] == ["W4-T05"]
    history = json.loads(calls[1])
    assert history[0] == {"role": "user", "content": calls[0]}
    assert history[1] == {"role": "assistant", "content": "Please confirm."}
    assert history[2]["role"] == "user" and "onaylıyorum" in history[2]["content"]
    assert runner.main(args) == 0
    assert calls[3] == calls[2] and calls[4] == calls[0]
    assert read_summary(out)["task_success"]["n"] == 4
    assert runner.main(args) == 0
    assert len(calls) == 7


def test_token_budget_is_hard(case):
    out, args = case
    source = out.parent / "tasks.jsonl"
    task = json.loads(source.read_text(encoding="utf-8").splitlines()[1])
    task["budget"]["max_total_tokens"] = 11
    source.write_text(json.dumps(task), encoding="utf-8")
    assert runner.main(args + ["--provider", "scripted"]) == 0
    data = read_summary(out)
    assert data["per_task"][0]["failed_checks"] == {"budget.max_total_tokens": 2}
    assert data["budget_exceeded"]["max_total_tokens"] == 2

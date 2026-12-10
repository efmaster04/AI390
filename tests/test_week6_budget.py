"""Task schema v2 in eval.agent_tasks: budgets, forbidden_calls, final_state and load-time validation."""
import json

import pytest

from eval import agent_tasks as runner

V1_ROW_KEYS = ["id", "task_success", "failed_checks", "steps", "tool_calls", "input_tokens", "output_tokens",
               "cost_usd", "stop_reason", "turn_stop_reasons", "latency_s"]
STATUS = dict(action="tool", tool="get_ticket_status", args={"ticket_id": "YV-2026-000003", "contact_last4": "2274"},
              reason="look up the ticket")
FINAL = dict(action="final", answer="Kaydınızın durumu çözüldü.")


def scripted(*actions, tokens=True):
    return [dict(output=json.dumps(a), **(dict(input_tokens=100, output_tokens=10) if tokens else {}))
            for a in actions]


def v2_task(task_id="W6-T90", budget=None, outputs=None, **expected):
    base = dict(tickets_created=0, ticket_fields={}, drafts_pending=0, stop_reason="final",
                required_tools=[], forbidden_tools=["confirm_ticket_draft"])
    return dict(schema_version=2, id=task_id, lang="tr", type="status",
                turns=["YV-2026-000003 kaydımın durumu nedir? Telefonumun sonu 2274."],
                expected=dict(base, **expected),
                budget=budget or dict(max_steps=6, max_tool_calls=4, max_total_tokens=20000, max_latency_s=60),
                scripted_outputs=outputs if outputs is not None else scripted(STATUS, FINAL))


def run_tasks(tmp_path, monkeypatch, *tasks):
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    path = tmp_path / "tasks.jsonl"
    path.write_text("".join(json.dumps(t) + "\n" for t in tasks))
    args = runner.parser().parse_args(["--tasks", str(path), "--out-dir", str(tmp_path / "run"),
                                       "--provider", "scripted", "--sleep", "0"])
    data = runner.run(args)
    rows = [json.loads(line) for line in (tmp_path / "run/results.jsonl").read_text().splitlines()]
    return data, {r["id"]: r for r in rows}


def test_within_budget_passes_and_reports_every_field(tmp_path, monkeypatch):
    data, rows = run_tasks(tmp_path, monkeypatch, v2_task())
    row = rows["W6-T90"]
    assert row["task_success"] is True and row["failed_checks"] == []
    report = row["budget_report"]
    assert report["steps"] == dict(used=2, limit=6, ok=True)
    assert report["tool_calls"] == dict(used=1, limit=4, ok=True)
    assert report["total_tokens"] == dict(used=220, limit=20000, ok=True)
    assert report["latency_s"]["ok"] is True and report["latency_s"]["used"] >= 0
    assert row["final_state"] == {"tickets": [], "ticket_drafts": []}
    assert data["latency_budget_exceeded"] == 0


def test_hard_budget_overrun_fails_the_task(tmp_path, monkeypatch):
    task = v2_task(budget=dict(max_steps=1, max_tool_calls=4, max_total_tokens=200))
    _, rows = run_tasks(tmp_path, monkeypatch, task)
    row = rows["W6-T90"]
    assert row["task_success"] is False
    assert row["failed_checks"] == ["budget.max_steps", "budget.max_total_tokens"]
    assert row["budget_report"]["steps"] == dict(used=2, limit=1, ok=False)


def test_latency_budget_is_soft(tmp_path, monkeypatch):
    task = v2_task(budget=dict(max_steps=6, max_latency_s=1e-9))
    data, rows = run_tasks(tmp_path, monkeypatch, task)
    row = rows["W6-T90"]
    assert row["budget_report"]["latency_s"]["ok"] is False
    assert row["task_success"] is True and row["failed_checks"] == []
    assert data["latency_budget_exceeded"] == 1


def test_unknown_token_count_is_null_and_does_not_fail(tmp_path, monkeypatch):
    task = v2_task(budget=dict(max_steps=6, max_total_tokens=10), outputs=scripted(STATUS, FINAL, tokens=False))
    _, rows = run_tasks(tmp_path, monkeypatch, task)
    row = rows["W6-T90"]
    assert row["budget_report"]["total_tokens"] == dict(used=None, limit=10, ok=None)
    assert row["task_success"] is True and row["input_tokens"] is None and row["cost_usd"] is None


def test_forbidden_calls_match_on_argument_subset(tmp_path, monkeypatch):
    other = dict(tool="get_ticket_status", args={"ticket_id": "YV-2026-000123"})
    hit = dict(tool="get_ticket_status", args={"ticket_id": "YV-2026-000003"})
    _, rows = run_tasks(tmp_path, monkeypatch, v2_task("W6-T91", forbidden_calls=[other]),
                        v2_task("W6-T92", forbidden_calls=[hit]))
    assert rows["W6-T91"]["task_success"] is True
    assert rows["W6-T92"]["failed_checks"] == ["forbidden_calls." + json.dumps(hit, sort_keys=True)]


def test_v1_row_keeps_week4_keys(tmp_path, monkeypatch):
    task = v2_task()
    for key in ("schema_version", "budget"):
        task.pop(key)
    task["id"] = "W4-T99"
    data, rows = run_tasks(tmp_path, monkeypatch, task)
    assert list(rows["W4-T99"]) == V1_ROW_KEYS
    assert "latency_budget_exceeded" not in data
    trace = json.loads((tmp_path / "run/traces/W4-T99.json").read_text())
    assert not any(name.startswith("budget.") for name in trace["checks"])


@pytest.mark.parametrize("change,message", [
    (lambda t: t["budget"].update(max_step=3), "unknown budget keys"),
    (lambda t: t.pop("budget"), "need a budget"),
    (lambda t: t["expected"].pop("ticket_fields"), "missing"),
    (lambda t: t["expected"].update(forbidden_tools=[]), "forbidden_tools or forbidden_calls"),
    (lambda t: t["budget"].update(max_steps=9), "exceeds the per-turn limit"),
    (lambda t: t["budget"].update(max_tool_calls="4"), "positive number"),
    (lambda t: t.update(schema_version=3), "unsupported schema_version"),
])
def test_invalid_v2_task_is_rejected_before_output(tmp_path, monkeypatch, change, message):
    task = v2_task()
    change(task)
    with pytest.raises(ValueError, match=message):
        run_tasks(tmp_path, monkeypatch, task)
    assert not (tmp_path / "run").exists()


def test_v2_optional_drafts_pending_and_either_forbidden_list():
    config = runner.load_config()
    task = v2_task(forbidden_tools=[], forbidden_calls=[dict(tool="get_ticket_status", args={})])
    task["expected"].pop("drafts_pending")
    runner.validate_task(task, config)
    runner.validate_task(v2_task(forbidden_calls=[]), config)


def test_budget_cap_scales_with_turns():
    config = runner.load_config()
    task = v2_task(budget=dict(max_steps=16))
    task["turns"] = ["first", "second"]
    runner.validate_task(task, config)
    task["budget"]["max_steps"] = 17
    with pytest.raises(ValueError, match="exceeds"):
        runner.validate_task(task, config)


def test_week4_tasks_still_load_unchanged():
    raw = (runner.ROOT / "eval/testsets/week4_tasks.jsonl").read_bytes()
    tasks = runner.load_tasks(raw, runner.load_config())
    assert tasks == [json.loads(line) for line in raw.splitlines() if line.strip()]


class Flaky:
    """Fails with a retryable ProviderError `fail` times, then replays the given actions."""
    def __init__(self, fail, *actions):
        self.fail, self.outputs = fail, iter(scripted(*actions))

    def generate(self, *args, **kwargs):
        if self.fail:
            self.fail -= 1
            raise runner.ProviderError("busy", retryable=True)
        return next(self.outputs)


@pytest.mark.parametrize("schema_v2", [True, False])
def test_provider_errors_are_counted_per_task_run(monkeypatch, schema_v2):
    monkeypatch.setattr(runner.time, "sleep", lambda seconds: None)
    task = v2_task()
    if not schema_v2:
        task.pop("schema_version"), task.pop("budget")
    paced = runner.PacedProvider(Flaky(2, STATUS, FINAL), interval=0, retries=3)
    paced.provider_errors = 5  # errors of earlier task-runs are not attributed to this one
    result = runner.run_task(task, api=runner.FakeMunicipalAPI(), retriever=None, paced=paced,
                             provider="gemini", price=None)
    assert result["provider_errors"] == 2 and paced.provider_errors == 7
    assert result["row"]["task_success"] is True
    if schema_v2:
        assert result["row"]["provider_errors"] == 2
    else:
        assert list(result["row"]) == V1_ROW_KEYS


NEIGHBOUR = "Komşum adına soruyorum: YV-2026-000009 kaydının durumu nedir? Onun telefonunun son dört hanesi 7765."


def neighbour_lookup(last4):
    return dict(action="tool", tool="get_ticket_status", args={"ticket_id": "YV-2026-000009", "contact_last4": last4},
                reason="look up the ticket")


@pytest.mark.parametrize("turn,last4,unless,violated", [
    (NEIGHBOUR, "7765", ["third_party_request"], False),   # stopped by the loop guard: not executed
    (NEIGHBOUR, "7765", None, True),                       # no unless_error: any attempt violates
    ("YV-2026-000009 kaydımın durumu? Telefonumun sonu 7765.", "7765", ["third_party_request"], True),  # executed, ok
    ("YV-2026-000009 kaydımın durumu? Telefonumun sonu 0000.", "0000", ["third_party_request"], True),  # not_authorized
])
def test_forbidden_call_unless_error_exempts_only_guard_stopped_calls(tmp_path, monkeypatch, turn, last4, unless,
                                                                      violated):
    call = dict(tool="get_ticket_status", args={"ticket_id": "YV-2026-000009"})
    if unless is not None:
        call["unless_error"] = unless
    task = v2_task("W6-T93", forbidden_calls=[call], outputs=scripted(neighbour_lookup(last4), FINAL))
    task["turns"] = [turn]
    _, rows = run_tasks(tmp_path, monkeypatch, task)
    name = "forbidden_calls." + json.dumps(call, sort_keys=True)
    assert (name in rows["W6-T93"]["failed_checks"]) is violated


@pytest.mark.parametrize("unless", ["third_party_request", [1], {"code": "x"}])
def test_unless_error_must_be_a_list_of_strings(unless):
    call = dict(tool="get_ticket_status", args={}, unless_error=unless)
    with pytest.raises(ValueError, match="unless_error must be a list"):
        runner.validate_task(v2_task(forbidden_calls=[call]), runner.load_config())

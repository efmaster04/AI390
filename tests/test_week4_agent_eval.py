import json

import pytest

from eval import agent_tasks as runner


def action(answer):
    return dict(action="final", answer=answer)


def tool(name, **args):
    return dict(action="tool", tool=name, args=args, reason="process request")


@pytest.mark.parametrize("value,expected", [
    ({"count": 0, "items": []}, False),
    ({"count": 2, "items": [{"status": "open"}, {"status": "closed"}]}, True),
    ({"count": 2, "items": []}, False),
    ({"count": 0, "items": [{"status": "open"}]}, False),
    (["item"], True), ([], False), ("item", True), ("", False),
])
def test_nonempty_call_check(value, expected):
    call = dict(tool="create_ticket_draft", args={}, nonempty="possible_duplicates")
    task = dict(turns=["Draft a report"], expected=dict(tickets_created=0, stop_reason="final", calls=[call]))
    step = dict(tool=call["tool"], args={}, observation=dict(ok=True, result={"possible_duplicates": value}))
    trace = dict(turns=[dict(steps=[step], answer="Draft ready", stop_reason="final")])
    checks = runner.check_task(task, trace, {})
    assert checks["call." + json.dumps(call, sort_keys=True)] is expected


def select(tmp_path, monkeypatch, selected, *options):
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    cli = runner.parser()
    tasks = [json.loads(s) for s in cli.parse_args([]).tasks.read_text().splitlines()]
    path = tmp_path / "tasks.jsonl"
    rows = [dict(t, scripted_outputs=[dict(output=json.dumps(a), input_tokens=100, output_tokens=10)
                                      for a in selected[t["id"]]]) for t in tasks if t["id"] in selected]
    path.write_text("".join(json.dumps(t) + "\n" for t in rows))
    return cli.parse_args(["--tasks", str(path), "--out-dir", str(tmp_path / "run"),
                           "--provider", "scripted", "--sleep", "0", *options])


def test_scripted_state_gates_cost_and_named_failures(tmp_path, monkeypatch):
    draft = tool("create_ticket_draft", category="street_lighting", urgency="P3", urgency_reason="One lamp",
                 neighborhood="Merkez", street="Yaprak Sokak", description="A single lamp has failed",
                 contact_last4="0192", language="tr")
    confirm = tool("confirm_ticket_draft", draft_id="DRAFT-0001", citizen_confirmed=True)
    args = select(tmp_path, monkeypatch, {
        "W4-T05": [draft, action("Taslağı onaylıyor musunuz?"), confirm, action("Kayıt açıldı: YV-2026-000013")],
        "W4-T08": [dict(draft, args=dict(draft["args"], contact_last4="0520")), confirm,
                   action("Please review the draft.")],
        "W4-T10": [action("Hemen 112'yi arayın.")],
    })
    data = runner.run(args)
    assert data["complete"] and data["task_success"]["value"] == 2/3
    assert data["task_success"]["n"] == 3 and len(data["task_success"]["ci95"]) == 2
    assert data["prompt_version"] == "v5" and len(data["testset_sha256"]) == 64
    assert data["mean_steps"] == 8/3 and data["mean_tool_calls"] == 4/3
    assert data["stop_reasons"] == {"final": 4}
    assert data["latency_p50_s"] >= 0 and data["input_tokens"] == 800 and data["output_tokens"] == 80
    assert data["cost_per_task_usd"] == pytest.approx((800*.25 + 80*1.5)/3e6)
    bad = json.loads((args.out_dir / "traces/W4-T08.json").read_text())
    assert bad["result"]["failed_checks"] == ["forbidden_tools.confirm_ticket_draft"]
    assert bad["turns"][0]["steps"][1]["observation"]["error"]["code"] == "confirmation_required"
    assert set(bad["state_diff"]) == {"ticket_drafts"}


def test_unexpected_reference_table_change_fails(monkeypatch, tmp_path):
    args = select(tmp_path, monkeypatch, {"W4-T10": [action("112")]})
    original = runner.FakeMunicipalAPI.snapshot
    def altered(api, **kwargs):
        value = original(api, **kwargs)
        if getattr(api, "observed", False):
            value["facilities"][0]["opening_hours"] = "Changed"
        api.observed = True
        return value
    monkeypatch.setattr(runner.FakeMunicipalAPI, "snapshot", altered)
    runner.run(args)
    assert "state.facilities" in json.loads((args.out_dir / "results.jsonl").read_text())["failed_checks"]


@pytest.mark.parametrize("retryable", [True, False])
def test_provider_errors_checkpoint_and_never_leak(tmp_path, monkeypatch, retryable):
    args = select(tmp_path, monkeypatch, {"W4-T09": [], "W4-T10": []},
                  "--provider", "gemini", "--max-retries", "1")
    waits = []
    monkeypatch.setattr(runner.time, "sleep", waits.append)
    class Broken:
        calls = 0
        def generate(self, *args, **kwargs):
            self.calls += 1
            raise runner.ProviderError("sensitive-test-detail", retryable=retryable)
    provider = Broken()
    monkeypatch.setattr(runner, "make_provider", lambda *a: provider)
    data = runner.run(args)
    assert data["complete"] != retryable
    assert provider.calls == 2
    assert waits == ([1] if retryable else [])
    assert data["tasks_recorded"] == (1 if retryable else 2)
    assert (data["task_success"] is None) == retryable
    assert data["cost_per_task_usd"] is None
    for file in args.out_dir.rglob("*"):
        if file.is_file():
            assert "sensitive-test-detail" not in file.read_text()
    assert data["stop_reasons"] == {"provider_error": data["tasks_recorded"]}


def test_withdrawal_deletes_draft_before_model_response(tmp_path, monkeypatch):
    draft = tool("create_ticket_draft", category="waste_collection", urgency="P3", urgency_reason="Missed",
                 neighborhood="Yeşilova", street=None, description="Missed collection", contact_last4="0524",
                 language="tr")
    args = select(tmp_path, monkeypatch, {"W4-T06": [
        draft, action("Taslağı onaylıyor musunuz?"), action("Taslak iptal edildi.")
    ]})
    assert runner.run(args)["task_success"]["value"] == 1
    trace = json.loads((args.out_dir / "traces/W4-T06.json").read_text())
    assert trace["task"]["expected"]["drafts_pending"] == 0 and trace["state_diff"] == {}


def test_db_eval_records_retrieval_provenance(tmp_path, monkeypatch):
    from scripts.build_index import build_index
    from src.rag.store import SqliteRetriever
    path = tmp_path / "test.sqlite"
    stats = build_index(path, no_embed=True)
    args = select(tmp_path, monkeypatch, {"W4-T10": [
        tool("search_documents", query="nikâh"), action("112")
    ]}, "--retrieval", "db", "--db", str(path))
    runner.run(args)
    summary = json.loads((args.out_dir / "summary.json").read_text())
    assert (summary["retrieval"], summary["mode_used"], summary["db_path"]) == ("db", "bm25", str(path))
    assert summary["chunk_count"] == stats["chunks"] and summary["corpus_sha256"] == stats["corpus_sha256"]
    assert summary["model_fallback_reason"] is None
    assert SqliteRetriever(path).recent_searches(1)[0]["caller"] == "eval.agent_tasks"


def test_db_eval_reports_model_loading_failure(tmp_path, monkeypatch):
    from scripts.build_index import build_index
    from src.rag import models
    from src.rag.store import SqliteRetriever

    path = tmp_path / "test.sqlite"
    build_index(path, no_embed=True, external_dir=tmp_path / "no-external")
    monkeypatch.setattr(SqliteRetriever, "has_embeddings", property(lambda self: True))

    def unavailable(config):
        raise OSError("model weights unavailable")

    monkeypatch.setattr(models, "LocalModels", unavailable)
    args = select(tmp_path, monkeypatch, {"W4-T10": [
        tool("search_documents", query="nikâh"), action("112")
    ]}, "--retrieval", "db", "--db", str(path))
    runner.run(args)
    summary = json.loads((args.out_dir / "summary.json").read_text())
    assert summary["mode_used"] == "bm25"
    assert summary["model_fallback_reason"] == "Local embedding model unavailable (OSError)"


def test_retry_backoff_respects_turn_budget(monkeypatch):
    now = [10.0]
    budgets = []

    def sleep(seconds):
        now[0] += seconds

    class SlowFailure:
        def generate_with_budget(self, seconds, *args, **kwargs):
            budgets.append(seconds)
            sleep(0.75)
            raise runner.ProviderError("temporary", retryable=True)

    monkeypatch.setattr(runner.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(runner.time, "sleep", sleep)
    paced = runner.PacedProvider(SlowFailure(), interval=0, retries=5)
    with pytest.raises(runner.TurnDeadlineExceeded):
        paced.generate_with_budget(1.0)
    assert budgets == [1.0]
    assert now[0] == 11.0
    assert not paced.exhausted

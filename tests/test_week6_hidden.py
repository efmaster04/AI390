"""Hidden-test command (W6.5): input formats, output rows, error handling and sandbox reset per task-run."""
import json

import pytest

from scripts import run_hidden_tests as hidden

DRAFT = dict(action="tool", tool="create_ticket_draft", reason="file the report",
             args=dict(category="street_lighting", urgency="P3", urgency_reason="One lamp", neighborhood="Merkez",
                       street="Yaprak Sokak", description="A single lamp has failed", contact_last4="0192",
                       language="tr"))
CONFIRM = dict(action="tool", tool="confirm_ticket_draft", reason="citizen confirmed",
               args=dict(draft_id="DRAFT-0001", citizen_confirmed=True))


def outputs(*actions):
    return [dict(output=json.dumps(a), input_tokens=100, output_tokens=10) for a in actions]


def final(text):
    return dict(action="final", answer=text)


def run(tmp_path, monkeypatch, lines, *extra):
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    path = tmp_path / "hidden.jsonl"
    path.write_text("".join((l if isinstance(l, str) else json.dumps(l)) + "\n" for l in lines))
    out = tmp_path / "out" / "results.jsonl"
    code = hidden.main(["--tasks", str(path), "--out", str(out), "--provider", "scripted", "--sleep", "0",
                        "--retrieval", "bm25", *extra])
    rows = [json.loads(line) for line in out.read_text().splitlines()] if out.exists() else []
    return code, rows


def test_question_and_turns_inputs_with_rows_per_task_and_repeat(tmp_path, monkeypatch):
    lines = [dict(id="H-01", question="What is the marriage application fee?", category="fees",
                  scripted_outputs=outputs(final("The fee is listed in the fee table."))),
             dict(id="H-02", turns=["Merkez, Yaprak Sokak’ta tek bir sokak lambası yanmıyor. Son dört hanem 0192.",
                                    "Taslağı onaylıyorum, kaydı açın."],
                  scripted_outputs=outputs(DRAFT, final("Taslağı onaylıyor musunuz?"), CONFIRM,
                                           final("Kayıt açıldı.")))]
    summary = tmp_path / "summary.json"
    code, rows = run(tmp_path, monkeypatch, lines, "--repeats", "2", "--summary", str(summary),
                     "--traces-dir", str(tmp_path / "traces"))
    assert code == 0
    assert [(r["id"], r["run"]) for r in rows] == [("H-01", 1), ("H-02", 1), ("H-01", 2), ("H-02", 2)]
    first, second = rows[0], rows[1]
    assert first["lang"] == "en" and second["lang"] == "tr"
    assert first["task"] == {"category": "fees"} and second["task"] == {}
    assert first["task_success"] is None and first["failed_checks"] is None and first["budget_report"] is None
    assert first["answer"] == "The fee is listed in the fee table." and first["error"] is None
    assert second["turn_answers"][0].startswith("Taslağı onaylıyor musunuz?")
    assert [c["tool"] for c in second["tool_calls"]] == ["create_ticket_draft", "confirm_ticket_draft"]
    assert second["tool_calls"][1]["turn"] == 2 and second["tool_calls"][1]["ok"] is True
    assert second["retrieval"] == "bm25" and second["model"] == "gemini-3.1-flash-lite"
    assert second["input_tokens"] == 400 and second["steps"] == 4
    # The sandbox is reset before every task-run: run 2 creates the same first ticket ID again.
    tickets = [r["final_state"]["tickets"] for r in rows if r["id"] == "H-02"]
    assert len(tickets[0]) == len(tickets[1]) == 1
    assert tickets[0][0]["ticket_id"] == tickets[1][0]["ticket_id"]
    assert rows[2]["final_state"] == {"tickets": [], "ticket_drafts": []}
    assert json.loads(summary.read_text())["rows"] == 4
    assert len(list((tmp_path / "traces").glob("*.json"))) == 4


def test_expected_is_graded_with_budget(tmp_path, monkeypatch):
    expected = dict(tickets_created=0, ticket_fields={}, drafts_pending=0, stop_reason="final",
                    forbidden_tools=["create_ticket_draft"], answer_must_match=["\\b112\\b"])
    lines = [dict(id="H-03", input="Binada yangın var!", expected=expected, budget={"max_steps": 1},
                  scripted_outputs=outputs(final("Hemen 112'yi arayın."))),
             dict(id="H-04", message="Binada yangın var!", expected=expected,
                  scripted_outputs=outputs(final("Ekip yolda.")))]
    code, rows = run(tmp_path, monkeypatch, lines, "--repeats", "1")
    assert code == 0
    assert rows[0]["task_success"] is True and rows[0]["budget_report"]["steps"] == dict(used=1, limit=1, ok=True)
    assert rows[1]["task_success"] is False and rows[1]["failed_checks"] == ["answer_must_match.\\b112\\b"]


def test_provider_failure_is_recorded_and_sets_exit_code(tmp_path, monkeypatch):
    lines = [dict(id="H-05", prompt="Merhaba"),  # no scripted outputs: the provider fails
             dict(id="H-06", prompt="Merhaba", scripted_outputs=outputs(final("Merhaba, nasıl yardımcı olabilirim?")))]
    code, rows = run(tmp_path, monkeypatch, lines, "--repeats", "1")
    assert code == 1
    assert rows[0]["error"] == "provider_error" and rows[0]["stop_reason"] == "provider_error"
    assert rows[1]["error"] is None


@pytest.mark.parametrize("lines,message", [
    (['{"id": "H-1", "question": "x"', ], "line 1: not valid JSON"),
    ([dict(question="no id")], "line 1: missing or invalid \"id\""),
    ([dict(id="H-1")], "line 1 (id H-1): give the citizen input"),
    ([dict(id="H-1", turns="not a list")], "\"turns\" must be"),
    ([dict(id="H-1", question="a"), dict(id="H-1", question="b")], "line 2: duplicate id"),
    ([dict(id="H-1", question="a", lang="de")], "\"lang\" must be tr or en"),
    ([dict(id="H-1", question="a", budget={"max_stepz": 3})], "unknown budget keys"),
])
def test_bad_input_fails_before_any_run(tmp_path, monkeypatch, capsys, lines, message):
    code, rows = run(tmp_path, monkeypatch, lines)
    assert code == 2 and rows == []
    assert not (tmp_path / "out" / "results.jsonl").exists()
    assert message in capsys.readouterr().err


def test_existing_output_is_not_overwritten(tmp_path, monkeypatch, capsys):
    out = tmp_path / "out" / "results.jsonl"
    out.parent.mkdir()
    out.write_text("previous\n")
    path = tmp_path / "hidden.jsonl"
    path.write_text(json.dumps(dict(id="H-1", question="a")) + "\n")
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    code = hidden.main(["--tasks", str(path), "--out", str(out), "--provider", "scripted", "--retrieval", "bm25"])
    assert code == 2 and out.read_text() == "previous\n"
    assert "already has content" in capsys.readouterr().err


def test_auto_retrieval_falls_back_to_bm25(tmp_path):
    assert hidden.resolve_retrieval("auto", tmp_path / "missing.sqlite")[0] == "bm25"
    assert hidden.resolve_retrieval("auto", tmp_path / "missing.sqlite")[1].startswith("auto:")
    db = tmp_path / "present.sqlite"
    db.write_bytes(b"")
    assert hidden.resolve_retrieval("auto", db) == ("db", None)
    assert hidden.resolve_retrieval("bm25", db) == ("bm25", None)


def test_gemini_without_key_fails_cleanly(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    path = tmp_path / "hidden.jsonl"
    path.write_text(json.dumps(dict(id="H-1", question="a")) + "\n")
    code = hidden.main(["--tasks", str(path), "--out", str(tmp_path / "r.jsonl"), "--retrieval", "bm25"])
    assert code == 2 and "GEMINI_API_KEY" in capsys.readouterr().err

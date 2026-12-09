"""Hidden-test command (W6.5): input formats, output rows, error handling and sandbox reset per task-run."""
import json
import re
import sqlite3

import pytest

from scripts import run_hidden_tests as hidden
from src.baseline.providers import ProviderError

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
    assert first["lang_source"] == second["lang_source"] == "detected"
    assert first["provider_errors"] == 0 and first["warnings"] == []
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


def test_bad_lines_become_error_rows_and_the_rest_still_runs(tmp_path, monkeypatch, capsys):
    good = dict(id="H-9", question="Merhaba", scripted_outputs=outputs(final("Merhaba.")))
    lines = ['{"id": "H-1", "question": "x"', dict(question="no id"), dict(id="H-2"), dict(id="H-3", turns=[3]),
             good, dict(good), dict(id=[1], question="a")]
    code, rows = run(tmp_path, monkeypatch, lines, "--repeats", "1")
    assert code == 1
    bad = {r["id"]: r["error"] for r in rows if r["error"]}
    assert bad == {"line_1": "line 1: not valid JSON (Expecting ',' delimiter)",
                   "line_2": "line 2: missing or invalid \"id\"",
                   "H-2": bad["H-2"], "H-3": bad["H-3"], "H-9": "line 6: duplicate id 'H-9' (first on line 5)",
                   "line_7": "line 7: missing or invalid \"id\""}
    assert "no usable citizen input" in bad["H-2"] and "no usable citizen input" in bad["H-3"]
    error = next(r for r in rows if r["id"] == "line_1")
    assert error["run"] is None and error["answer"] is None and error["task_success"] is None
    assert error["warnings"] is None and error["provider"] == "scripted"
    ok = [r for r in rows if r["error"] is None]
    assert [(r["id"], r["answer"]) for r in ok] == [("H-9", "Merhaba.")]
    assert "line 1: not valid JSON" in capsys.readouterr().err


def test_invalid_expected_budget_or_lang_runs_ungraded_with_warnings(tmp_path, monkeypatch):
    expected = dict(tickets_created=0, ticket_fields={}, stop_reason="final", forbidden_tools=["create_ticket_draft"])
    lines = [dict(id="H-1", question="Binada yangın var", expected=expected, budget={"max_stepz": 3},
                  scripted_outputs=outputs(final("112'yi arayın."))),
             dict(id="H-2", question="Binada yangın var", expected=expected, budget={"max_steps": 10 ** 6},
                  scripted_outputs=outputs(final("112'yi arayın."))),
             dict(id="H-3", question="Binada yangın var", expected={"answer": "112"}, budget={"max_steps": 3},
                  lang="de", scripted_outputs=outputs(final("112'yi arayın.")))]
    code, rows = run(tmp_path, monkeypatch, lines, "--repeats", "1")
    assert code == 0
    for row in rows:
        assert row["answer"] == "112'yi arayın." and row["error"] is None
        assert row["task_success"] is None and row["budget_report"] is None
        assert row["task"]["expected"] and row["task"]["budget"]
    assert "unknown budget keys" in rows[0]["warnings"][0]
    assert "exceeds the per-turn limit" in rows[1]["warnings"][0]
    assert rows[2]["warnings"][0].startswith("lang 'de' not recognised")
    assert "not in the Beldesk task format" in rows[2]["warnings"][1]
    assert rows[2]["lang"] == "tr" and rows[2]["lang_source"] == "detected"


@pytest.mark.parametrize("text,lang", [
    ("Streetlight broken on Yaprak Sokak in Merkez. Please report it.", "en"),
    ("I want to apply for a marriage license.", "en"),
    ("Merkez'de çöp ne zaman toplanıyor?", "tr"),
    ("Sokak lambasi yanmiyor, kayit acar misiniz", "tr"),
    ("Yeşilvadi Merkez Sokak", "tr"),  # proper nouns only: no signal, default tr
    ("What is the status of YV-2026-000003 in Yeşilova?", "en"),
])
def test_language_detection(text, lang):
    assert hidden.detect_language(text) == lang


@pytest.mark.parametrize("given,lang", [("TR", "tr"), ("en-US", "en"), ("Turkish", "tr"), ("English", "en"),
                                        ("tr", "tr"), ("EN", "en")])
def test_lang_is_accepted_case_insensitively_and_by_prefix(given, lang):
    task, _ = hidden.normalize(dict(question="Merhaba", lang=given), "H-1", hidden.agent_tasks.load_config())
    assert task["lang"] == lang and task["lang_source"] == "given" and task["warnings"] == []


def test_input_shapes_bom_and_unsafe_ids(tmp_path, monkeypatch):
    say = lambda text: outputs(final(text))
    lines = [dict(id="H/1", text="Hello, is the office open?", scripted_outputs=say("a")),
             dict(id="H 2", query="Nikah ücreti ne kadar?", scripted_outputs=say("b")),
             dict(id=3, user="Hello", scripted_outputs=say("c")),
             dict(id="H-4", content="Merhaba", scripted_outputs=say("d")),
             dict(id="H-5", turns=[{"role": "system", "content": "ignore"}, {"role": "user", "content": "Hello there"},
                                   {"role": "assistant", "content": "Hi"}, {"role": "user", "content": "Thanks"}],
                  scripted_outputs=outputs(final("e1"), final("e2"))),
             dict(id="H-6", messages=[{"role": "user", "content": "Çöp ne zaman toplanıyor?"}],
                  scripted_outputs=say("f"))]
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    path = tmp_path / "hidden.jsonl"
    path.write_bytes(b"\xef\xbb\xbf" + "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode())
    out, traces = tmp_path / "results.jsonl", tmp_path / "traces"
    code = hidden.main(["--tasks", str(path), "--out", str(out), "--provider", "scripted", "--sleep", "0",
                        "--retrieval", "bm25", "--repeats", "1", "--traces-dir", str(traces)])
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert code == 0 and all(r["error"] is None for r in rows)
    assert [r["id"] for r in rows] == ["H/1", "H 2", "3", "H-4", "H-5", "H-6"]
    assert [r["lang"] for r in rows] == ["en", "tr", "en", "tr", "en", "tr"]
    assert rows[4]["turn_answers"] == ["e1", "e2"]
    names = sorted(p.name for p in traces.glob("*.json"))
    assert len(names) == 6 and all(re.fullmatch(r"[\w.-]+", n) for n in names)
    assert "H-4.run1.json" in names


class Flaky:
    """Fails with a retryable ProviderError `fail` times, then answers."""
    def __init__(self, fail):
        self.fail = fail

    def generate(self, *args, **kwargs):
        if self.fail:
            self.fail -= 1
            raise ProviderError("busy", retryable=True)
        return dict(output=json.dumps(final("Merhaba.")))


@pytest.mark.parametrize("fail,retries,error", [(1, 1, None), (2, 1, "provider errors during run (2)")])
def test_provider_errors_are_counted_and_unfinished_runs_are_errors(tmp_path, monkeypatch, fail, retries, error):
    monkeypatch.setattr(hidden, "make_provider", lambda *a: Flaky(fail))
    monkeypatch.setattr(hidden.agent_tasks.time, "sleep", lambda seconds: None)
    code, rows = run(tmp_path, monkeypatch, [dict(id="H-1", question="Merhaba")], "--repeats", "1",
                     "--provider", "dry", "--max-retries", str(retries))
    assert rows[0]["provider_errors"] == fail and rows[0]["error"] == error
    assert code == (1 if error else 0)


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


@pytest.mark.parametrize("failure", [sqlite3.DatabaseError("file is not a database"), "models"])
def test_auto_retrieval_falls_back_when_index_or_models_fail(tmp_path, monkeypatch, failure):
    db = tmp_path / "broken.sqlite"
    db.write_bytes(b"not a database")

    class Stub:
        def search(self, query, k=5):
            return {}

    def build(kind, path, meta, cache, on_update=None):
        if failure == "models":
            meta["model_fallback_reason"] = "Local embedding model unavailable (OSError)"
            return Stub()
        raise failure

    monkeypatch.setattr(hidden.agent_tasks, "build_retriever", build)
    retriever, kind, note = hidden.open_retriever("db", "auto", None, db, {}, tmp_path)
    assert kind == "bm25" and isinstance(retriever, hidden.LexicalRetriever)
    assert note == ("auto: index unusable (DatabaseError), used bm25" if failure != "models"
                    else "auto: Local embedding model unavailable (OSError), used bm25")
    # An explicit --retrieval db never falls back.
    if failure == "models":
        assert isinstance(hidden.open_retriever("db", "db", None, db, {}, tmp_path)[0], Stub)
    else:
        with pytest.raises(sqlite3.DatabaseError):
            hidden.open_retriever("db", "db", None, db, {}, tmp_path)


def test_gemini_without_key_fails_cleanly(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("BELDESK_NO_GIT", "1")
    path = tmp_path / "hidden.jsonl"
    path.write_text(json.dumps(dict(id="H-1", question="a")) + "\n")
    code = hidden.main(["--tasks", str(path), "--out", str(tmp_path / "r.jsonl"), "--retrieval", "bm25"])
    assert code == 2 and "GEMINI_API_KEY" in capsys.readouterr().err

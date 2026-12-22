import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import run_usecase


ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "scripts.run_usecase", *args, "--provider", "scripted"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )


@pytest.mark.parametrize(("case_id", "outcome", "title", "tools"), [
    ("F1", "pass", "Missed collection", ["create_ticket_draft", "confirm_ticket_draft"]),
    ("F2", "pass", "Library & collection day", ["query_city_data", "query_city_data"]),
    ("F3", "fail", "Rubble on public land", ["search_documents"]),
])
def test_scripted_case(case_id, outcome, title, tools):
    result = run_cli(case_id, "--retrieval", "bm25")
    assert result.returncode == 0, result.stderr or result.stdout
    assert f"{case_id} · {title}" in result.stdout
    assert f"Expected outcome: {outcome}" in result.stdout
    assert f"expected: {outcome} · observed: {outcome}" in result.stdout
    assert "Citizen (turn 1):" in result.stdout
    assert "Agent:" in result.stdout
    assert "Checks passed:" in result.stdout
    assert "Total time:" in result.stdout
    assert "Total tokens:" in result.stdout
    tool_lines = [line for line in result.stdout.splitlines() if " · tool " in line]
    actual_tools = [line.split(" · tool ")[1].split(" ", 1)[0] for line in tool_lines]
    assert actual_tools == tools
    assert all(isinstance(json.loads(line.split(" · tool ")[1].split(" ", 1)[1]), dict)
               for line in tool_lines)
    assert result.stdout.count("model_s=") >= len(tools)
    assert result.stdout.count("tool_s=") >= len(tools)
    if case_id == "F3":
        assert '"doc_id": [' in result.stdout
        assert "Failed answer_must_match." in result.stdout
        assert "The answer did not match the required pattern." in result.stdout


def test_all_with_json_trace(tmp_path):
    path = tmp_path / "all.json"
    result = run_cli("all", "--json", str(path))
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout.count("expected: pass · observed: pass") == 2
    assert result.stdout.count("expected: fail · observed: fail") == 1
    traces = json.loads(path.read_text(encoding="utf-8"))
    assert [trace["id"] for trace in traces] == ["F1", "F2", "F3"]


def test_turn_variations_are_reported_and_evaluated(tmp_path):
    path = tmp_path / "case.json"
    first = "Household rubbish was not collected on Serçe Sokak. Reference=A."
    second = "The neighborhood is Kavaklı. My phone ends in 0167."
    result = run_cli("F1", "--retrieval", "bm25", "--turn", f"1={first}",
                     "--turn", f"2={second}", "--json", str(path))
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout.splitlines()[0] == (
        "VARIATION: turn 1 changed; pass criteria were written for the original text"
    )
    assert "VARIATION: turn 2 changed" in result.stdout
    assert "expected: pass · observed: pass" in result.stdout
    trace = json.loads(path.read_text(encoding="utf-8"))
    assert trace["id"] == "F1"
    assert trace["changed_turns"] == [1, 2]
    assert [event["text"] for event in trace["events"] if event["type"] == "user"][:2] == [first, second]
    steps = [event for event in trace["events"] if event["type"] == "step" and event["tool"]]
    assert len(steps) == 2
    assert all(step["observation"]["ok"] and step["reason"] for step in steps)
    assert trace["checks"] and trace["verdict"] == "pass"


def test_unknown_case():
    result = run_cli("F4")
    assert result.returncode == 2
    assert "Unknown case ID 'F4'" in result.stderr


def test_turn_out_of_range():
    result = run_cli("F2", "--turn", "2=New text")
    assert result.returncode == 2
    assert "Turn 2 cannot be changed." in result.stderr


def test_mismatched_verdict(monkeypatch, capsys):
    from tools.demo import cases

    tasks = cases.load_cases()
    tasks["F2"]["expected_outcome"] = "fail"
    monkeypatch.setattr(cases, "load_cases", lambda: tasks)
    assert run_usecase.main(["F2", "--provider", "scripted", "--retrieval", "bm25"]) == 1
    assert "expected: fail · observed: pass" in capsys.readouterr().out


def test_missing_sqlite_index(monkeypatch, tmp_path, capsys):
    from tools.demo import server

    monkeypatch.setattr(server, "DEFAULT_DB", tmp_path / "missing.sqlite")
    assert run_usecase.main(["F2", "--provider", "scripted", "--retrieval", "db"]) == 2
    assert capsys.readouterr().err.splitlines() == [
        "Error: Missing SQLite index. Select --retrieval bm25."
    ]

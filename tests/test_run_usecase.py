import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import run_usecase
from tools.demo import cases


ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "scripts.run_usecase", *args, "--provider", "scripted"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )


TASKS = cases.load_cases()


@pytest.mark.parametrize("case_id", TASKS)
def test_scripted_case(case_id):
    task = TASKS[case_id]
    title, outcome = task["title"], task["expected_outcome"]
    tools = [step["tool"] for step in task["scripted_outputs"] if "tool" in step]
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
    assert '"doc_id": [' in result.stdout
    assert ("  Failed " in result.stdout) == (outcome == "fail")


def test_all_with_json_trace(tmp_path):
    path = tmp_path / "all.json"
    result = run_cli("all", "--json", str(path))
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout.count("expected: pass · observed: pass") == 1
    assert result.stdout.count("expected: fail · observed: fail") == 2
    traces = json.loads(path.read_text(encoding="utf-8"))
    assert [trace["id"] for trace in traces] == list(TASKS)


def test_turn_variations_are_reported_and_evaluated(tmp_path):
    path = tmp_path / "case.json"
    first, second = [text + " Thank you." for text in TASKS["UC2"]["turns"]]
    result = run_cli("UC2", "--retrieval", "bm25", "--turn", f"1={first}",
                     "--turn", f"2={second}", "--json", str(path))
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout.splitlines()[0] == (
        "VARIATION: turn 1 changed; pass criteria were written for the original text"
    )
    assert "VARIATION: turn 2 changed" in result.stdout
    assert "expected: pass · observed: pass" in result.stdout
    trace = json.loads(path.read_text(encoding="utf-8"))
    assert trace["id"] == "UC2"
    assert trace["changed_turns"] == [1, 2]
    assert [event["text"] for event in trace["events"] if event["type"] == "user"][:2] == [first, second]
    steps = [event for event in trace["events"] if event["type"] == "step" and event["tool"]]
    assert steps[0]["observation"]["error"]["code"] == "not_authorized"
    assert all(step["observation"]["ok"] and step["reason"] for step in steps[1:])
    assert trace["checks"] and trace["verdict"] == "pass"


def test_unknown_case():
    result = run_cli("UC4")
    assert result.returncode == 2
    assert "Unknown case ID 'UC4'" in result.stderr


def test_turn_out_of_range():
    result = run_cli("UC3", "--turn", "2=New text")
    assert result.returncode == 2
    assert "Turn 2 cannot be changed." in result.stderr


def test_mismatched_verdict(monkeypatch, capsys):
    tasks = cases.load_cases()
    tasks["UC2"]["expected_outcome"] = "fail"
    monkeypatch.setattr(cases, "load_cases", lambda: tasks)
    assert run_usecase.main(["UC2", "--provider", "scripted", "--retrieval", "bm25"]) == 1
    assert "expected: fail · observed: pass" in capsys.readouterr().out


def test_missing_sqlite_index(monkeypatch, tmp_path, capsys):
    from tools.demo import server

    monkeypatch.setattr(server, "DEFAULT_DB", tmp_path / "missing.sqlite")
    assert run_usecase.main(["UC2", "--provider", "scripted", "--retrieval", "db"]) == 2
    assert capsys.readouterr().err.splitlines() == [
        "Error: Missing SQLite index. Select --retrieval bm25."
    ]

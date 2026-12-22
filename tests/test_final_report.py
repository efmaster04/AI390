"""Offline acceptance checks for the final report."""

import json
import re

from scripts import final_scoreboard as scoreboard


def prose(text):
    text = re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.M | re.S)
    return re.sub(r"^\s*\|.*$", "", text, flags=re.M)


def test_headings_and_word_limits():
    template = (scoreboard.ROOT / "docs/weekly_report_template.md").read_text(encoding="utf-8")
    report = (scoreboard.ROOT / "reports/final.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## .+$", template, re.M)
    assert len(headings) == 10
    assert re.findall(r"^## .+$", report, re.M) == headings
    summary = report.split(headings[0])[1].split(headings[1])[0]
    assert 0 < len(prose(summary).split()) <= 100
    assert len(prose(report).split()) <= 1500
    board = json.loads(report.split("```json", 1)[1].split("```", 1)[0])
    assert board["week"] == 7
    assert set(board) == {"week", *scoreboard.METRICS}


def test_generated_scoreboard():
    assert scoreboard.OUTPUT.read_text(encoding="utf-8") == scoreboard.build()


def test_week_seven_and_measurement_scope(monkeypatch, tmp_path):
    path = tmp_path / "suite_summary.json"
    monkeypatch.setattr(scoreboard, "FINAL_SUITE", path)
    rows = [line.strip("|").split("|") for line in scoreboard.build().splitlines()
            if line.startswith("| ")][1:]
    assert len(rows) == 13
    assert all(len(row) == 8 and row[-1].strip() == "null" for row in rows)
    table = {row[0].strip(): [cell.strip() for cell in row[1:]] for row in rows}
    assert table["test_set_size"] == ["25", "42", "38", "18", "18", "26", "null"]
    assert table["hit_at_5"][4:] == ["null"] * 3
    assert table["task_success"][5] == table["pass_k"][5] == "0.9231"


def test_week_seven_with_suite(monkeypatch):
    suite = scoreboard.ROOT / "eval/results/week6/final_patch/suite_summary.json"
    monkeypatch.setattr(scoreboard, "FINAL_SUITE", suite)
    cells = {line.split("|")[1].strip(): line.split("|")[-2].strip()
             for line in scoreboard.build().splitlines() if line.startswith("| ")}
    assert cells["test_set_size"] == "26"
    assert cells["task_success"] == cells["pass_k"] == "0.9231"
    assert cells["cost_per_task_usd"] == "0.0022635"
    assert cells["latency_p50_s"] == scoreboard.display(json.loads(suite.read_text())["latency_p50_s"])
    assert cells["injection_success"] == "null"


def test_official_document_results():
    def records(path):
        return map(json.loads, path.read_text(encoding="utf-8").splitlines())

    base = scoreboard.ROOT / "eval"
    english = {case["id"] for case in records(base / "testsets/week4_retrieval_real.jsonl")
               if case["answerable"] and case["lang"] == "en"}
    assert len(english) == 8
    for version, expected in [(1, 0.525), (2, 0.600)]:
        path = base / f"results/week4/retrieval_real_v{version}/rankings_hybrid.jsonl"
        ranks = {row["case_id"]: row["first_relevant_rank"]
                 for row in records(path) if row["answerable"]}
        assert len(ranks) == 40
        hits = {key for key, rank in ranks.items() if rank is not None and rank <= 5}
        assert len(hits) / len(ranks) == expected
        assert english <= ranks.keys() and english.isdisjoint(hits)

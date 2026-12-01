import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT = (ROOT / "reports/week-4.md").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "docs/weekly_report_template.md").read_text(encoding="utf-8")
SUMMARY = json.loads(
    (ROOT / "eval/results/week4/run_v6_db/summary.json").read_text(encoding="utf-8")
)


def scoreboard(markdown):
    section = markdown.split("## 3. Scoreboard\n", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"^```json\n(.*?)\n```$", section, re.MULTILINE | re.DOTALL)
    assert len(blocks) == 1
    return json.loads(blocks[0])


def headings(markdown):
    return re.findall(r"^#{1,6} .+$", markdown, re.MULTILINE)


def word_count(markdown):
    prose = re.sub(r"^```[^\n]*\n.*?^```[ \t]*$", "", markdown, flags=re.M | re.S)
    prose = re.sub(r"^\s*\|.*$", "", prose, flags=re.M)
    prose = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose)
    return sum(any(char.isalnum() for char in token) for token in prose.split())


def test_heading_order():
    title = "### Experiment 1: "
    actual = headings(REPORT)
    assert any(line.startswith(title) and line[len(title):].strip() for line in actual)
    # The template shows one experiment block; further "### Experiment N:" blocks are allowed.
    actual = [line for line in actual if not re.match(r"### Experiment [2-9]: \S", line)]
    assert [title + "(title)" if line.startswith(title) else line for line in actual] == headings(TEMPLATE)


def test_scoreboard_matches_evidence():
    scores = scoreboard(REPORT)
    for key, shape in scoreboard(TEMPLATE).items():
        assert key in scores
        if isinstance(shape, dict):
            assert shape.keys() <= scores[key].keys()
    assert scores["week"] == 4
    assert scores["test_set_size"] == SUMMARY["tasks_recorded"] == SUMMARY["tasks_selected"] == 18
    for key in ("task_success", "cost_per_task_usd", "latency_p50_s"):
        assert scores[key] == SUMMARY[key]
    assert scores["cost_per_task_usd"] is None
    previous = scoreboard((ROOT / "reports/week-3.md").read_text(encoding="utf-8"))
    for key in ("e2e_accuracy", "abstention_correct", "unsupported_claims"):
        assert scores[key] == previous[key]
    # Retrieval was re-measured this week on the 14,558-chunk database index.
    hybrid = json.loads((ROOT / "eval/results/week4/retrieval_db_v3/summary.json").read_text(encoding="utf-8"))["modes"]["hybrid"]
    assert scores["hit_at_5"]["value"] == round(hybrid["hit_at_k"]["5"]["value"], 4)
    assert scores["hit_at_5"]["n"] == hybrid["hit_at_k"]["5"]["n"]
    assert scores["hit_at_5"]["ci95"] == [round(bound, 4) for bound in hybrid["hit_at_k"]["5"]["ci95"]]
    assert scores["mrr"]["n"] == hybrid["mrr"]["n"]
    assert scores["mrr"]["value"] == round(hybrid["mrr"]["value"], 4)
    for key in ("pass_k", "injection_success"):
        assert all(value is None for value in scores[key].values())
    assert scores["spend_week_usd"] == 0
    assert scores["spend_total_usd"] == previous["spend_total_usd"]


def test_word_limits():
    summary = REPORT.split("## 1. Summary\n", 1)[1].split("\n## ", 1)[0]
    assert 0 < word_count(summary) <= 100
    assert word_count(REPORT) <= 1500

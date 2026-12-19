"""Offline acceptance checks for Appendix A."""

import re

from scripts import final_scoreboard as scoreboard

LIMITS = {
    "Summary": 200,
    "Architecture": 600,
    "The scoreboard over 7 weeks": 400,
    "Key experiments": 900,
    "Failure analysis": 700,
    "Safety design": 500,
    "Limitations": 300,
    "Contributions": 200,
    "AI tools used": 100,
}


def report():
    return scoreboard.REPORT.read_text(encoding="utf-8")


def test_headings_and_word_limits():
    text = report()
    sections = re.split(r"^## ", text, flags=re.MULTILINE)[1:]
    assert [part.splitlines()[0] for part in sections] == [
        f"{number}. {title}" for number, title in enumerate(LIMITS, 1)
    ]
    # Tabloları, diyagramı ve başlıkları da sayan muhafazakâr sınır.
    assert len(text.split()) <= 4000
    for section, (title, limit) in zip(sections, LIMITS.items()):
        assert 0 < len(section.partition("\n")[2].split())
        assert len(section.split()) + 1 <= limit, title


def test_generated_scoreboard():
    expected = scoreboard.build()
    assert scoreboard.OUTPUT.read_text(encoding="utf-8") == expected
    assert scoreboard.matches(report(), expected)
    assert not scoreboard.matches(report().replace("| task_success |", "| typo |"), expected)


def test_week_seven_and_measurement_scope():
    rows = [line.strip("|").split("|") for line in scoreboard.build().splitlines()
            if line.startswith("| ")][1:]
    assert len(rows) == 13
    assert all(len(row) == 8 and row[-1].strip() == "null" for row in rows)
    table = {row[0].strip(): [cell.strip() for cell in row[1:]] for row in rows}
    assert table["test_set_size"] == ["25", "42", "38", "18", "18", "26", "null"]
    assert table["hit_at_5"][4:] == ["null"] * 3
    assert table["task_success"][5] == table["pass_k"][5] == "0.9231"


def test_official_document_results():
    import json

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

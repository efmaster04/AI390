from collections import Counter
import re

import pytest

from eval.week3_provenance import CASES, read_cases
from scripts.build_index import EXTERNAL_MAX_WORDS, EXTERNAL_OVERLAP_WORDS, fit_chunks, too_long_rule
from src.rag.chunking import chunk_documents
from src.rag.external import load_external
from src.rag.store import config_for


REAL_CASES = read_cases(CASES.with_name("week4_retrieval_real.jsonl"))
IDENTIFIER = re.compile(r"\b(?:madde\s+\d+|article\s+\d+|\d{4})\b", re.IGNORECASE)


@pytest.fixture(scope="module")
def documents():
    return load_external()


@pytest.fixture(scope="module")
def passages(documents):
    return {p.passage_id: p.text for doc in documents for p in doc.passages}


@pytest.mark.parametrize("case", REAL_CASES, ids=lambda c: c["id"])
def test_case_schema_and_evidence(case, passages):
    assert set(case) == set("id split lang role text answerable expected_answer_facts review_status "
                            "reviewer case_type audience dataset_version gold".split())
    assert case["split"] == "test" and case["role"] == "public"
    assert case["lang"] in {"en", "tr"} and case["audience"] in {"staff", "citizen"}
    assert case["dataset_version"] == "real-v1" and case["review_status"] == "draft"
    assert case["reviewer"] == "none (AI-authored, awaiting human review)"
    assert isinstance(case["text"], str) and case["text"].strip()
    assert isinstance(case["case_type"], str) and case["case_type"].strip()
    assert bool(IDENTIFIER.search(case["text"])) == (case["case_type"] == "exact_identifier")
    facts = case["expected_answer_facts"]
    assert isinstance(facts, list) and len(facts) == 1 and isinstance(facts[0], str)
    assert re.search(r"[A-Za-z]", facts[0]) and facts[0].endswith(".")
    assert type(case["answerable"]) is bool and isinstance(case["gold"], list)
    if not case["answerable"]:
        assert case["gold"] == []
        assert case["case_type"] == "unanswerable_control"
        return
    assert case["case_type"] != "unanswerable_control"
    assert 1 <= len(case["gold"]) <= 2
    assert len({g["passage_id"] for g in case["gold"]}) == len(case["gold"])
    for item in case["gold"]:
        assert set(item) == {"passage_id", "quote"}
        quote = " ".join(item["quote"].split())
        assert 8 <= len(quote.split()) <= 40
        assert quote in " ".join(passages[item["passage_id"]].split())


def test_gold_quotes_fit_sqlite_search_chunks(documents):
    # Puanlayıcı alıntının tamamını aynı sonuçta arar.
    windows = chunk_documents(documents, EXTERNAL_MAX_WORDS, EXTERNAL_OVERLAP_WORDS)
    chunks = {}
    for chunk in fit_chunks(windows, too_long_rule(None, config_for())):
        chunks.setdefault(chunk.passage_id, []).append(chunk.text)
    for case in REAL_CASES:
        for item in case["gold"]:
            assert any(item["quote"] in t for t in chunks[item["passage_id"]]), case["id"]


def test_case_counts_and_distribution():
    assert sorted(c["id"] for c in REAL_CASES) == [f"W4-RR-{i:03}" for i in range(1, 47)]
    positives = [c for c in REAL_CASES if c["answerable"]]
    assert len(positives) == 40 and len(REAL_CASES) - len(positives) == 6
    assert Counter(c["lang"] for c in positives) == {"tr": 32, "en": 8}
    assert sum(c["case_type"] == "exact_identifier" for c in positives) == 6
    documents = set()
    sources = Counter()
    for case in positives:
        ids = {item["passage_id"].split("#")[0] for item in case["gold"]}
        documents.update(ids)
        sources.update({doc_id.split("-")[1] for doc_id in ids})
    assert len(documents) >= 18
    assert sources["MEVZUAT"] >= 26 and sources["ISKI"] >= 8 and sources["IBB"] >= 3

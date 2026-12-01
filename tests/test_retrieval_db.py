from datetime import datetime
import json
from shutil import copyfile

import pytest

from eval import retrieval_db
from eval.stats import wilson_ci
from eval.week3_provenance import CASES, read_cases
from scripts.build_index import build_index
from src.rag.corpus import DEFAULT_CORPUS, digest
from src.rag.store import SqliteRetriever


def test_retrieval_db_cli_without_embeddings(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    document = DEFAULT_CORPUS / "YV-D001-marriage.md"
    copyfile(document, corpus / document.name)
    db = tmp_path / "index.sqlite"
    build_index(db, no_embed=True, corpus_dir=corpus, external_dir=tmp_path / "external")
    out = tmp_path / "results"

    def git_state():
        assert not out.exists()
        assert SqliteRetriever(db, log=False).recent_searches() == []
        return {"commit": "a" * 40, "dirty": True}

    monkeypatch.setattr(retrieval_db, "git_state", git_state)
    original = db.read_bytes()
    retrieval_db.main(["--db", str(db), "--out-dir", str(out), "--no-rerank"])
    assert db.read_bytes() == original

    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["script"] == "eval/retrieval_db.py"
    assert datetime.fromisoformat(summary["timestamp_utc"]).utcoffset().total_seconds() == 0
    assert summary["git_commit"] == "a" * 40 and summary["git_dirty"] is True
    assert summary["cases_sha256"] == digest(CASES.read_bytes())
    assert summary["k"] == 10 and summary["rerank_requested"] is False

    stats = summary["db_stats"]
    assert stats == SqliteRetriever(db, log=False).stats()
    assert stats["documents"] == sum(stats["publishers"].values()) == 1
    assert stats["chunks"] > 0 and stats["embeddings"] == 0
    assert len(stats["corpus_sha256"]) == 64

    modes = summary["modes"]
    for mode in ("dense", "hybrid"):
        assert modes[mode]["status"] == "skipped"
        assert "embeddings" in modes[mode]["reason"]
        assert not (out / f"rankings_{mode}.jsonl").exists()

    rankings = [json.loads(line) for line in
                (out / "rankings_bm25.jsonl").read_text(encoding="utf-8").splitlines()]
    cases = read_cases()
    assert [row["case_id"] for row in rankings] == [case["id"] for case in cases]
    assert all(len(row["results"]) <= 10 for row in rankings)
    first = rankings[0]
    assert first["first_relevant_rank"] is not None
    gold = first["results"][first["first_relevant_rank"] - 1]
    assert gold["doc_id"] == "YV-D001" and gold["passage_id"] == "YV-D001#requirements"
    assert gold["chunk_id"]

    ranks = [row["first_relevant_rank"] for row in rankings if row["answerable"]]
    n = sum(case["answerable"] for case in cases)
    assert len(ranks) == summary["n_answerable"] == n < len(rankings)
    assert summary["n_unanswerable_controls"] == len(rankings) - n
    assert all(row["first_relevant_rank"] is None for row in rankings if not row["answerable"])
    bm25 = modes["bm25"]
    assert bm25["status"] == "ok" and bm25["rerank"] is False and bm25["mean_latency_s"] >= 0
    for k in (1, 3, 5, 10):
        value, lower, upper = wilson_ci(sum(rank is not None and rank <= k for rank in ranks), n)
        assert bm25["hit_at_k"][str(k)] == {"value": value, "n": n, "ci95": [lower, upper]}
    assert bm25["mrr"] == {"value": sum(1 / rank for rank in ranks if rank) / n, "n": n}

    assert SqliteRetriever(db, log=False).recent_searches() == []


@pytest.mark.parametrize("k,cutoffs", [(3, {"1", "3"}), (5, {"1", "3", "5"})])
def test_warmup_latency_and_language_metrics(k, cutoffs):
    class FakeRetriever:
        def __init__(self):
            self.calls = []

        def search(self, query, *, role, k, mode, rerank):
            self.calls.append((query, mode, rerank))
            results = [{"rank": 1, "passage_id": "d#p", "doc_id": "d", "chunk_id": "c", "text": "gold"}]
            return {"results": results if query == "case tr" else [], "mode_used": mode,
                    "rerank": rerank, "timings_s": {"total": {"case tr": 1, "case en": 3}.get(query, 99)}}

    cases = [dict(id=lang, text=f"case {lang}", lang=lang, answerable=True,
                  gold=[{"passage_id": "d#p", "quote": "gold"}]) for lang in ("tr", "en")]
    retriever = FakeRetriever()
    for mode in ("bm25", "dense", "hybrid"):
        rows, summary = retrieval_db.measure(retriever, cases, mode, k, rerank=True)
        assert retriever.calls[-3:] == [("su aboneliği", mode, True), ("case tr", mode, True),
                                       ("case en", mode, True)]
        assert len(rows) == 2
        assert summary["mean_latency_s"] == summary["latency_p50_s"] == 2
        assert set(summary["hit_at_k"]) == cutoffs
        if k >= 5:
            assert summary["by_language"] == {"tr": {"hit_at_5": 1, "n": 1},
                                              "en": {"hit_at_5": 0, "n": 1}}
        else:
            assert "by_language" not in summary


def test_custom_cases_cli(tmp_path, monkeypatch):
    from src.rag.external import DEFAULT_EXTERNAL

    cases_path = CASES.with_name("week4_retrieval_real.jsonl")
    db = tmp_path / "index.sqlite"
    build_index(db, no_embed=True, corpus_dir=DEFAULT_CORPUS,
                external_dir=DEFAULT_EXTERNAL / "ibb" / "EX-IBB-0002.md")
    monkeypatch.setattr(retrieval_db, "git_state", lambda: {"commit": None, "dirty": None})
    out = tmp_path / "results"
    retrieval_db.main(["--db", str(db), "--out-dir", str(out), "--modes", "bm25", "--no-rerank",
                       "--cases", str(cases_path), "--label", "real-corpus"])
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["cases_path"] == str(cases_path)
    assert summary["cases_sha256"] == digest(cases_path.read_bytes())
    assert summary["label"] == "real-corpus"
    assert (summary["n_answerable"], summary["n_unanswerable_controls"]) == (40, 6)
    cases = {c["id"]: c for c in read_cases(cases_path)}
    rankings = read_cases(out / "rankings_bm25.jsonl")
    assert [r["case_id"] for r in rankings] == list(cases)
    breakdown = summary["modes"]["bm25"]["by_case_type"]
    expected_hits = {}
    for row in rankings:
        case = cases[row["case_id"]]
        if case["answerable"]:
            rank = row["first_relevant_rank"]
            expected_hits.setdefault(case["case_type"], []).append(rank is not None and rank <= 5)
    assert any(any(values) for values in expected_hits.values())
    assert breakdown == {kind: {"n": len(values), "hit_at_5": sum(values) / len(values)}
                         for kind, values in expected_hits.items()}

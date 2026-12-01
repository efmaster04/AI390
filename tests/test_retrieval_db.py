from datetime import datetime
import json
from shutil import copyfile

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
        assert SqliteRetriever(db).recent_searches() == []
        return {"commit": "a" * 40, "dirty": True}

    monkeypatch.setattr(retrieval_db, "git_state", git_state)
    retrieval_db.main(["--db", str(db), "--out-dir", str(out), "--no-rerank"])

    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["script"] == "eval/retrieval_db.py"
    assert datetime.fromisoformat(summary["timestamp_utc"]).utcoffset().total_seconds() == 0
    assert summary["git_commit"] == "a" * 40 and summary["git_dirty"] is True
    assert summary["cases_sha256"] == digest(CASES.read_bytes())
    assert summary["k"] == 10 and summary["rerank_requested"] is False

    stats = summary["db_stats"]
    assert stats == SqliteRetriever(db).stats()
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

    logs = SqliteRetriever(db).recent_searches(len(cases) + 1)
    assert len(logs) == len(cases)
    assert all((log["caller"], log["role"], log["mode"], log["k"]) ==
               ("eval.retrieval_db", "public", "bm25", 10) for log in logs)

from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from scripts import build_index as index_builder
from scripts.build_index import build_index
from src.rag.chunking import Chunk, chunk_documents
from src.rag.corpus import load_corpus
from src.rag.retrieval import source_context
from src.rag.store import SqliteRetriever

import tempfile
NO_EXTERNAL = tempfile.mkdtemp(prefix="beldesk-noext-")  # tests must not depend on the real external corpus


class Models:
    def __init__(self):
        self.batches = []
        self.stop_after = None

    def encode(self, texts, kind):
        np = pytest.importorskip("numpy")
        if kind == "passage":
            if self.stop_after == len(self.batches):
                raise RuntimeError("interrupted")
            self.batches.append(list(texts))
        return np.array([[text.lower().count("nikâh"), len(text) % 7, 1] for text in texts])

    def rerank(self, query, texts):
        return [text.lower().count(query.lower()) for text in texts]


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "index.sqlite"
    stats = build_index(path, no_embed=True, external_dir=NO_EXTERNAL)
    assert stats["documents"] == 31
    assert stats["chunks"] == len(chunk_documents(load_corpus()))
    assert stats["embeddings"] == 0
    return path


def test_fts_and_audit(database):
    store = SqliteRetriever(database, caller="unit")
    for query, doc_ids in [("nikâh", {"YV-D001"}), ("çöp", {"YV-D011", "YV-D012"})]:
        response = store.search(query, mode="auto")
        assert response["mode_used"] == "bm25"
        assert doc_ids.intersection(r["doc_id"] for r in response["results"])
        assert source_context(response)[0]["chunk_id"] == response["results"][0]["chunk_id"]
        assert all(set(Chunk.__dataclass_fields__) <= r.keys() for r in response["results"])
    log = store.recent_searches(1)[0]
    assert log["caller"] == "unit" and log["query"] == "çöp" and log["mode"] == "bm25"
    result = response["results"][0]
    assert store.searches_returning(result["doc_id"])[0] == log
    audit = json.loads(log["results_json"])[0]
    assert audit["rank"] == 1 and audit["bm25_score"] == result["bm25_score"]
    assert "text" not in audit
    assert store.stats()["documents"] == sum(store.stats()["publishers"].values())
    for mode in ("dense", "hybrid"):
        with pytest.raises(ValueError, match="embeddings"):
            store.search("park", mode=mode)
    SqliteRetriever(database, log=False).search("park", mode="bm25")
    assert len(store.recent_searches()) == 4
    assert store.recent_searches(1)[0]["error_type"] == "ValueError"


def test_fts_literals_and_limits(database):
    store = SqliteRetriever(database)
    for q in ("", " )! *:'", '" OR NOT * ); DROP TABLE chunks; --', " ".join(map(str, range(20000)))):
        results = store.search(q, mode="bm25")["results"]
        if q in ("", " )! *:'"):
            assert results == []
    assert store.stats()["chunks"] == 92
    with pytest.raises(ValueError, match="role"):
        store.search("park", role="unknown", mode="auto")


def test_resume_atomic_and_dense(database):
    store = SqliteRetriever(database)
    store.search("park", mode="auto")
    original = database.read_bytes()
    models = Models()
    models.stop_after = 1
    with pytest.raises(RuntimeError, match="interrupted"):
        build_index(database, models=models, embed_batch=11, external_dir=NO_EXTERNAL)
    assert database.read_bytes() == original
    models.stop_after = None
    stats = build_index(database, models=models, embed_batch=11, external_dir=NO_EXTERNAL)
    assert stats["chunks"] == stats["embeddings"] == sum(map(len, models.batches)) == 92
    count = len(models.batches)
    build_index(database, models=models, external_dir=NO_EXTERNAL)
    assert len(models.batches) == count
    assert len(store.recent_searches()) == 1
    assert store.auto_mode == "bm25"
    store.models = models
    private = next(d for d in load_corpus() if d.access == ("staff",))
    query = private.title
    for mode in ("bm25", "dense", "hybrid", "auto"):
        response = store.search(query, mode=mode, k=20)
        assert response["mode_used"] == ("hybrid" if mode == "auto" else mode)
        assert response["results"]
        assert all(r["doc_id"] != private.doc_id for r in response["results"])
        assert all(not pid.startswith(private.doc_id + "#") for pid in response["candidate_passage_ids"])
        assert all(r["reranker_score"] is not None for r in response["results"])
    assert any(r["doc_id"] == private.doc_id for r in store.search(
        query, role="staff", mode="bm25", k=20, rerank=False)["results"])
    assert len(store.searches_returning(private.doc_id)) == 1
    dense = store.search("nikâh", mode="dense", rerank=False)["results"]
    assert all(-1.00001 <= r["dense_score"] <= 1.00001 for r in dense)
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT count(*) FROM embeddings WHERE length(vector)=4*dim").fetchone() == (92,)


def test_rebuild_waits_for_open_wal_connection_and_keeps_audit_history(database):
    store = SqliteRetriever(database, caller="before-rebuild")
    wal = database.with_name(database.name + "-wal")
    pending = database.with_name(database.name + ".building")
    with closing(sqlite3.connect(database)) as old_db:
        assert old_db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        assert old_db.execute("SELECT count(*) FROM retrieval_log").fetchone() == (0,)
        assert store.search("nikâh", mode="bm25")["results"]
        audit = store.recent_searches()
        assert len(audit) == 1 and audit[0]["caller"] == "before-rebuild"
        assert wal.stat().st_size > 0

        assert not old_db.in_transaction
        published_inode = database.stat().st_ino
        with pytest.raises(RuntimeError, match="index is in use; close readers and rerun"):
            build_index(database, no_embed=True, external_dir=NO_EXTERNAL)

        assert pending.is_file() and database.stat().st_ino == published_inode
        assert old_db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert old_db.execute("SELECT caller FROM retrieval_log").fetchall() == [("before-rebuild",)]

    build_index(database, no_embed=True, external_dir=NO_EXTERNAL)
    assert not pending.exists() and database.stat().st_ino != published_inode
    with closing(sqlite3.connect(database)) as new_db:
        assert new_db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert new_db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    rebuilt = SqliteRetriever(database, caller="after-rebuild")
    assert rebuilt.recent_searches() == audit
    assert rebuilt.search("park", mode="bm25")["results"]
    assert [row["caller"] for row in rebuilt.recent_searches()] == ["after-rebuild", "before-rebuild"]


@pytest.mark.parametrize("setting,value,key,expected", [
    ("EXTERNAL_MAX_WORDS", 91, "external_max_words", "91"),
    ("EXTERNAL_OVERLAP_WORDS", 16, "external_overlap_words", "16"),
    ("HEURISTIC_MAX_CHARS", 1100, "fit_rule", "chars:1100"),
    (None, None, "fit_rule", "tokenizer"),
])
def test_index_hash_includes_external_chunk_settings(database, monkeypatch, setting, value, key, expected):
    with closing(sqlite3.connect(database)) as db:
        original = dict(db.execute("SELECT key,value FROM meta"))
    assert {name: original[name] for name in ("external_max_words", "external_overlap_words", "fit_rule")} == {
        "external_max_words": "90", "external_overlap_words": "15", "fit_rule": "chars:1200",
    }
    models = None
    if setting is None:
        models = SimpleNamespace(encoder=SimpleNamespace(tokenizer=object()))
    else:
        monkeypatch.setattr(index_builder, setting, value)

    stats = build_index(database, no_embed=True, external_dir=NO_EXTERNAL, models=models)

    with closing(sqlite3.connect(database)) as db:
        updated = dict(db.execute("SELECT key,value FROM meta"))
    assert updated[key] == expected
    assert stats["corpus_sha256"] == original["corpus_sha256"]
    assert stats["index_sha256"] == updated["index_sha256"] != original["index_sha256"]


def test_external_provenance_and_changed_search_text(tmp_path):
    from src.rag.external import DEFAULT_EXTERNAL
    import shutil

    root = tmp_path / "external"
    shutil.copytree(DEFAULT_EXTERNAL / "_sample", root)
    path = tmp_path / "external.sqlite"
    models = Models()
    first = build_index(path, models=models, external_dir=root)
    assert first["documents"] == 33 and first["publishers"]["Sample"] == 2
    file = next(root.rglob("EX-SA-0001.md"))
    file.write_text(
        file.read_text(encoding="utf-8").replace('"title":"Sample Library"', '"title":"Kitaplık"'),
        encoding="utf-8",
    )
    models.batches.clear()
    second = build_index(path, models=models, external_dir=root)
    assert second["corpus_sha256"] != first["corpus_sha256"]
    assert len(models.batches) == len(models.batches[0]) == 1
    row, = SqliteRetriever(path).search("kitaplık", mode="auto")["results"]
    assert (row["publisher"], row["jurisdiction"], row["synthetic"]) == ("Sample", "Example Town", False)


def test_connection_settings_and_read_only_access(database):
    original = database.read_bytes()
    read_only = SqliteRetriever(database, log=False)
    with read_only._connection() as db:
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("CREATE INDEX chunks_doc_id ON chunks(doc_id)")
    assert read_only.search("nikâh", mode="bm25")["results"]
    assert read_only.recent_searches() == []
    assert database.read_bytes() == original
    with SqliteRetriever(database)._connection() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert [row["name"] for row in db.execute("PRAGMA index_info(chunks_doc_id)")] == ["doc_id"]


def test_query_cap_is_shared_by_lexical_dense_reranking_and_audit(tmp_path):
    class RecordingModels(Models):
        def encode(self, texts, kind):
            if kind == "query":
                self.encoded_queries = texts
            return super().encode(texts, kind)

        def rerank(self, query, texts):
            self.reranked_query = query
            return super().rerank(query, texts)

    models = RecordingModels()
    path = tmp_path / "index.sqlite"
    build_index(path, models=models, external_dir=NO_EXTERNAL)
    store = SqliteRetriever(path, models=models)
    prefix = "nikâh 12345678901 test@example.org +90-532-123-45-67"
    query = prefix.ljust(2000) + " çöp"
    lexical = store.search(query, mode="bm25", rerank=False)
    assert lexical["candidate_passage_ids"] == store.search(prefix, mode="bm25", rerank=False)["candidate_passage_ids"]
    response = store.search(query, mode="hybrid")
    assert response["query"] == models.encoded_queries[0] == models.reranked_query == query[:2000]
    log = store.recent_searches(1)[0]
    assert log["query"].rstrip() == "nikâh [redacted] [redacted] [redacted]"
    assert json.loads(log["timings_json"])["query_truncated"] is True


def test_missing_document_provenance_columns(database):
    with closing(sqlite3.connect(database)) as db:
        db.execute("ALTER TABLE documents DROP COLUMN synthetic")
        db.execute("ALTER TABLE documents DROP COLUMN jurisdiction")
    rows = SqliteRetriever(database, log=False).search("nikâh", mode="bm25")["results"]
    assert rows
    assert all(row["synthetic"] is True and row["jurisdiction"] == "Yeşilvadi" for row in rows)

"""Rebuild the local SQLite index, resuming completed embedding batches."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from src.rag.chunking import chunk_documents
from src.rag.corpus import DEFAULT_CORPUS, corpus_hash, digest, load_corpus
from src.rag.external import DEFAULT_EXTERNAL, load_external
from src.rag.lexical import tokenize
from src.rag.models import LocalModels
from src.rag.store import DEFAULT_DB, config_for, database_stats, index_lock, utc_now

SCHEMA = """
CREATE TABLE documents(doc_id TEXT PRIMARY KEY, title TEXT, title_en TEXT, language TEXT,
 version TEXT, updated_at TEXT, source TEXT, publisher TEXT, jurisdiction TEXT, license_note TEXT,
 retrieved_at TEXT, access_json TEXT, synthetic INTEGER, review_status TEXT, sha256 TEXT, path TEXT);
CREATE TABLE chunks(chunk_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents,
 passage_id TEXT, heading TEXT, ord INTEGER, text TEXT, search_text TEXT, n_words INTEGER, start INTEGER, end INTEGER);
CREATE VIRTUAL TABLE chunks_fts USING fts5(search_text, tokenize='unicode61 remove_diacritics 0');
CREATE TABLE embeddings(chunk_id TEXT NOT NULL REFERENCES chunks, model TEXT, revision TEXT, dim INTEGER,
 vector BLOB NOT NULL, PRIMARY KEY(chunk_id,model,revision), CHECK(dim>0 AND length(vector)=dim*4));
CREATE TABLE retrieval_log(id INTEGER PRIMARY KEY, ts_utc TEXT, query TEXT, role TEXT, mode TEXT,
 k INTEGER, rerank INTEGER, results_json TEXT, timings_json TEXT, caller TEXT, error_type TEXT);
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def populate(db, documents, chunks, config, external_settings):
    db.executescript(SCHEMA)
    for d in documents:
        db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            d.doc_id, d.title, d.title_en, d.language, d.version, d.updated_at, d.source,
            getattr(d, "publisher", "Yeşilvadi (synthetic)"), getattr(d, "jurisdiction", "Yeşilvadi"),
            getattr(d, "license_note", None), getattr(d, "retrieved_at", None),
            json.dumps(d.access), d.synthetic, d.review_status, d.sha256, d.path))
    for i, c in enumerate(chunks):
        row = db.execute("INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?,?,?)", (
            c.chunk_id, c.doc_id, c.passage_id, c.heading, i, c.text, c.search_text,
            len(c.text.split()), c.start, c.end))
        db.execute("INSERT INTO chunks_fts(rowid,search_text) VALUES(?,?)",
                   (row.lastrowid, " ".join(tokenize(c.search_text))))
    corpus = corpus_hash(documents)
    meta = dict(schema_version=1, built_at=utc_now(), documents=len(documents), chunks=len(chunks),
                corpus_sha256=corpus, max_words=config["max_words"], overlap_words=config["overlap_words"],
                index_sha256=digest(json.dumps([1, corpus, config, external_settings], sort_keys=True)),
                **external_settings)
    db.executemany("INSERT INTO meta VALUES(?,?)", meta.items())
    db.commit()


def copy_embeddings(db, path, model_key):
    db.execute("ATTACH DATABASE ? AS prior", (str(path),))
    try:
        with db:
            db.execute("INSERT OR IGNORE INTO embeddings SELECT e.* FROM prior.embeddings e "
                       "JOIN prior.chunks old USING(chunk_id) JOIN main.chunks c USING(chunk_id) "
                       "WHERE old.search_text=c.search_text AND e.model=? AND e.revision=?", model_key)
    finally:
        db.execute("DETACH DATABASE prior")


def embed_missing(db, config, models, batch_size):
    import numpy as np
    key = config["embedding_model"], config["embedding_revision"]
    missing = db.execute("SELECT c.chunk_id,c.search_text FROM chunks c WHERE NOT EXISTS "
                         "(SELECT 1 FROM embeddings e WHERE e.chunk_id=c.chunk_id AND model=? AND revision=?) "
                         "ORDER BY ord", key).fetchall()
    if missing and models is None:
        try:
            models = LocalModels(config)
        except (ImportError, OSError, RuntimeError) as exc:
            raise RuntimeError("Local embedding model unavailable. Install local weights or use --no-embed.") from exc
    dim = db.execute("SELECT dim FROM embeddings LIMIT 1").fetchone()
    for start in range(0, len(missing), batch_size):
        batch = missing[start:start+batch_size]
        vectors = np.asarray(models.encode([text for _, text in batch], "passage"), dtype="<f4")
        if (vectors.ndim != 2 or vectors.shape[0] != len(batch) or not vectors.shape[1]
                or not np.isfinite(vectors).all() or (dim and vectors.shape[1] != dim[0])):
            raise ValueError("invalid passage embedding batch")
        dim = (vectors.shape[1],)
        with db:
            db.executemany("INSERT INTO embeddings VALUES(?,?,?,?,?)",
                           [(cid, *key, len(v), v.tobytes()) for (cid, _), v in zip(batch, vectors)])


EXTERNAL_MAX_WORDS = 90
EXTERNAL_OVERLAP_WORDS = 15
HEURISTIC_MAX_CHARS = 1200
INDEX_IN_USE = "index is in use; close readers and rerun"


def _fit_rule(models, config):
    tokenizer = getattr(getattr(models, "encoder", None), "tokenizer", None)
    if tokenizer is None:
        return f"chars:{HEURISTIC_MAX_CHARS}", lambda text: len(text) > HEURISTIC_MAX_CHARS
    limit = config["max_model_tokens"] - 4

    def too_long(text):
        return len(tokenizer.encode("passage: " + text, add_special_tokens=True, truncation=False)) > limit

    return "tokenizer", too_long


def too_long_rule(models, config):
    """Token count when the embedding tokenizer is loaded, a character cap otherwise."""
    return _fit_rule(models, config)[1]


def fit_chunks(chunks, too_long):
    """Halve over-long chunks at a word boundary until each fits. No text is dropped."""
    from dataclasses import replace
    from src.rag.corpus import digest
    output, queue = [], list(reversed(chunks))
    while queue:
        chunk = queue.pop()
        words = chunk.text.split()
        if len(words) < 2 or not too_long(chunk.search_text):
            output.append(chunk)
            continue
        prefix = chunk.search_text[:len(chunk.search_text) - len(chunk.text)]
        middle = len(words) // 2
        parts = []
        for index, piece in enumerate((" ".join(words[:middle]), " ".join(words[middle:]))):
            cid = f"{chunk.passage_id}:{chunk.start}-{chunk.end}.{index}:{digest(piece)[:10]}"
            parts.append(replace(chunk, chunk_id=cid, text=piece, search_text=prefix + piece))
        queue.extend(reversed(parts))
    return output


def checkpoint(db):
    busy, _, _ = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    if busy:
        raise RuntimeError(INDEX_IN_USE)


def build_index(db_path=DEFAULT_DB, *, no_embed=False, embed_batch=None, models=None, config_path=None,
                corpus_dir=DEFAULT_CORPUS, external_dir=DEFAULT_EXTERNAL):
    config = config_for(config_path)
    batch_size = config["batch_size"] if embed_batch is None else embed_batch
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("embed_batch must be positive")
    path = Path(db_path).resolve()
    synthetic = load_corpus(corpus_dir)
    external = load_external(external_dir)
    documents = synthetic + external
    # The 31 synthetic guides keep the Week 3 window. Legislation is denser (numbers, citations),
    # so it gets a smaller window, and any chunk still over the model limit is halved, never truncated.
    if models is None and not no_embed:
        from src.rag.models import LocalModels
        models = LocalModels(config)
    fit_rule, too_long = _fit_rule(models, config)
    external_settings = dict(external_max_words=EXTERNAL_MAX_WORDS,
                             external_overlap_words=EXTERNAL_OVERLAP_WORDS, fit_rule=fit_rule)
    chunks = chunk_documents(synthetic, config["max_words"], config["overlap_words"])
    chunks += fit_chunks(chunk_documents(external, EXTERNAL_MAX_WORDS, EXTERNAL_OVERLAP_WORDS),
                         too_long)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + ".building")
    with index_lock(path, exclusive=True):
        with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", delete=False) as file:
            temp = Path(file.name)
        try:
            with closing(sqlite3.connect(temp)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                populate(db, documents, chunks, config, external_settings)
                if not no_embed:
                    for previous in (pending, path):
                        if previous.exists():
                            copy_embeddings(db, previous, (config["embedding_model"], config["embedding_revision"]))
            os.replace(temp, pending)
        finally:
            temp.unlink(missing_ok=True)
        with closing(sqlite3.connect(pending)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            if not no_embed:
                embed_missing(db, config, models, batch_size)
            if path.exists():
                db.execute("ATTACH DATABASE ? AS published", (str(path),))
                try:
                    with db:
                        db.execute("INSERT INTO retrieval_log SELECT * FROM published.retrieval_log")
                finally:
                    db.execute("DETACH DATABASE published")
            stats = database_stats(db)
            stats["total_words"] = sum(len(p.text.split()) for d in documents for p in d.passages)
            # Değişimden önce iki veritabanının WAL kayıtlarını kendi ana dosyalarına işle.
            checkpoint(db)
            if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise sqlite3.OperationalError("Could not switch the new index to DELETE journal mode")
        if path.exists():
            try:
                with closing(sqlite3.connect(path, timeout=0)) as db:
                    checkpoint(db)
                    if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                        raise RuntimeError(INDEX_IN_USE)
            except sqlite3.OperationalError as exc:
                if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise RuntimeError(INDEX_IN_USE) from exc
                raise
        for suffix in ("-wal", "-shm"):
            sidecar = path.with_name(path.name + suffix)
            try:
                size = sidecar.stat().st_size
            except FileNotFoundError:
                continue
            if size > 0:
                raise RuntimeError(INDEX_IN_USE)
        os.replace(pending, path)
    return stats


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=DEFAULT_DB)
    cli.add_argument("--no-embed", action="store_true")
    cli.add_argument("--embed-batch", type=int)
    args = cli.parse_args(argv)
    try:
        stats = build_index(args.db, no_embed=args.no_embed, embed_batch=args.embed_batch)
    except ImportError as exc:
        cli.error(f"Embedding dependency unavailable ({exc}). Use --no-embed.")
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        cli.error(str(exc))
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

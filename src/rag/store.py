"""SQLite evidence retrieval and query auditing."""
from collections import OrderedDict
from copy import deepcopy
from threading import Lock
from contextlib import closing, contextmanager
from datetime import datetime, timezone
try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt
import json
import math
import os
from pathlib import Path
import sqlite3
from time import perf_counter

from .corpus import ROOT, permitted
from .external import PERSONAL_PATTERN
from .lexical import reciprocal_rank_fusion, tokenize

DEFAULT_DB = ROOT / "data/index/beldesk.sqlite"
ACCESS = "EXISTS (SELECT 1 FROM json_each(d.access_json) WHERE value IN ('public', :role))"
JOIN = " FROM chunks c JOIN documents d ON d.doc_id=c.doc_id "
SCORES = ("bm25_score", "dense_score", "rrf_score", "reranker_score")
MAX_QUERY_CHARS = 2000


def config_for(path=None):
    return json.loads(Path(path or ROOT / "config/retrieval.json").read_text(encoding="utf-8"))


def utc_now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def index_lock(path, *, exclusive=False):
    # Dizin kilidi, atomik dosya değişimi sırasında eski inode'a günlük yazılmasını önler.
    path = Path(path)
    if fcntl is not None:
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            os.close(fd)
    else:
        lock_path = path.parent / f".{path.name}.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+b") as handle:
            if os.path.getsize(lock_path) == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def database_stats(db):
    stats = {}
    for table in ("documents", "chunks", "embeddings"):
        stats[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    stats["publishers"] = dict(db.execute("SELECT publisher,count(*) FROM documents GROUP BY publisher"))
    stats.update(dict(db.execute("SELECT key,value FROM meta WHERE key IN ('corpus_sha256','index_sha256')")))
    return stats


class SqliteRetriever:
    def __init__(self, db_path=DEFAULT_DB, *, models=None, config_path=None, log=True, caller=None):
        self.path = Path(db_path).resolve()
        self.config = config_for(config_path)
        self.models, self.log, self.caller = models, log, caller
        self._cache = OrderedDict()
        self._cache_lock = Lock()
        self._matrix_key = None
        self._matrix = self._indices = None

    @contextmanager
    def _connection(self, timings=None):
        started = perf_counter()
        with index_lock(self.path):
            if timings is not None:
                timings["index_lock"] = perf_counter() - started
            mode = "rw" if self.log else "ro"
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA busy_timeout=5000")
                if self.log:
                    db.execute("PRAGMA journal_mode=WAL").fetchone()
                    try:
                        db.execute("CREATE INDEX IF NOT EXISTS chunks_doc_id ON chunks(doc_id)")
                    except sqlite3.OperationalError as exc:
                        if (getattr(exc, "sqlite_errorcode", 0) & 255) != sqlite3.SQLITE_READONLY:
                            raise
                yield db

    def stats(self):
        with self._connection() as db:
            return database_stats(db)

    def _model_key(self):
        return (self.config["embedding_model"], self.config["embedding_revision"])

    def _has_embeddings(self, db):
        return bool(db.execute("SELECT 1 FROM embeddings WHERE model=? AND revision=? LIMIT 1",
                               self._model_key()).fetchone())

    @property
    def has_embeddings(self):
        with self._connection() as db:
            return self._has_embeddings(db)

    @property
    def auto_mode(self):
        return "hybrid" if self.models is not None and self.has_embeddings else "bm25"

    def warmup(self, *, rerank=True):
        if self.models is None:
            return
        with self._connection() as db:
            if self._has_embeddings(db):
                index_key = db.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()[0]
                self._dense(db, "belediye", "public", index_key, 1)
            else:
                self.models.encode(["belediye"], "query")
            if rerank:
                self.models.rerank("belediye", ["Belediye hizmetleri"])

    def _dense(self, db, query, role, index_key, limit, timings=None):
        import numpy as np
        timings = {} if timings is None else timings
        started = perf_counter()
        if self._matrix_key != index_key:
            rows = db.execute("SELECT chunk_id,dim,vector FROM embeddings WHERE model=? AND revision=? "
                              "ORDER BY chunk_id", self._model_key())
            indices, vectors = {}, []
            for i, (cid, dim, blob) in enumerate(rows):
                vector = np.frombuffer(blob, dtype="<f4")
                if len(vector) != dim:
                    raise ValueError("invalid stored embedding dimension")
                indices[cid] = i
                vectors.append(vector)
            matrix = np.stack(vectors)
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            self._matrix = matrix / np.where(norms == 0, 1, norms)
            self._indices, self._matrix_key = indices, index_key
        timings["matrix"] = perf_counter() - started
        started = perf_counter()
        q = np.asarray(self.models.encode([query], "query"), dtype=np.float32)
        if q.shape != (1, self._matrix.shape[1]) or not np.isfinite(q).all():
            raise ValueError("invalid query embedding")
        q = q[0] / (np.linalg.norm(q) or 1)
        timings["embedding"] = perf_counter() - started
        started = perf_counter()
        eligible = [row[0] for row in db.execute("SELECT c.chunk_id" + JOIN + "WHERE " + ACCESS,
                                                  {"role": role})]
        ids = [cid for cid in eligible if cid in self._indices]
        scores = self._matrix[[self._indices[cid] for cid in ids]] @ q
        ranked = sorted(zip(ids, scores), key=lambda pair: (-pair[1], pair[0]))[:limit]
        timings["dense_rank"] = perf_counter() - started
        return {cid: float(score) for cid, score in ranked}

    @contextmanager
    def _audit(self, db, query, role, mode, k, rerank, *, query_truncated):
        if not self.log:
            yield {}
            return
        start = perf_counter()
        entry = {}
        try:
            yield entry
        except Exception as exc:
            entry["error_type"] = type(exc).__name__
            raise
        finally:
            if "timings" in entry or "error_type" in entry:
                audit_start = perf_counter()
                timings = entry.get("timings", {"total": perf_counter()-start})
                if query_truncated:
                    timings = dict(timings, query_truncated=True)
                audit = [{key: row[key] for key in ("chunk_id", "doc_id", "rank", *SCORES)}
                         for row in entry.get("results", [])]
                redacted = PERSONAL_PATTERN.sub("[redacted]", query)
                db.execute("INSERT INTO retrieval_log(ts_utc,query,role,mode,k,rerank,results_json,timings_json,"
                           "caller,error_type) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (utc_now(), redacted, role, entry.get("mode", mode), k, rerank, json.dumps(audit),
                            json.dumps(timings), self.caller, entry.get("error_type")))
                db.commit()
                if "response_timings" in entry:
                    entry["response_timings"]["audit"] = perf_counter() - audit_start

    def search(self, query, *, role="public", k=5, mode="hybrid", rerank=True):
        start = perf_counter()
        limit = self.config["candidate_k"]
        permitted((), role)
        if not isinstance(query, str) or type(k) is not int or not 1 <= k <= limit:
            raise ValueError("expected a text query and k between 1 and candidate_k")
        if mode not in {"auto", "hybrid", "dense", "bm25"}:
            raise ValueError("unknown retrieval mode")
        query_truncated = len(query) > MAX_QUERY_CHARS
        query = query[:MAX_QUERY_CHARS]
        apply_rerank = rerank and self.models is not None
        detail = {}
        with self._connection(detail) as db, self._audit(
            db, query, role, mode, k, apply_rerank, query_truncated=query_truncated
        ) as entry:
            detail["connection"] = perf_counter() - start
            meta = dict(db.execute("SELECT key,value FROM meta"))
            available = self.models is not None and self._has_embeddings(db)
            used = ("hybrid" if available else "bm25") if mode == "auto" else mode
            entry["mode"] = used
            if used != "bm25" and not available:
                raise ValueError(f"{used} requires models and indexed embeddings; use bm25 or auto")
            terms = list(dict.fromkeys(tokenize(query)))[:64]
            cache_size = self.config.get("cache_size", 256)
            if cache_size > 0:
                # BM25 yalnızca terimleri görür. Encoder ve reranker harf büyüklüğüne duyarlı olabilir.
                normalized = (tuple(terms) if used == "bm25" and not apply_rerank
                              else " ".join(query.split()))
                cache_key = (normalized, role, k, mode, used, rerank, apply_rerank,
                             meta["corpus_sha256"], meta["index_sha256"], meta["built_at"])
                with self._cache_lock:
                    cached = self._cache.get(cache_key)
                    if cached is not None:
                        self._cache.move_to_end(cache_key)
                if cached is not None:
                    response = deepcopy(cached)
                    response["query"] = query
                    elapsed = perf_counter() - start
                    response["timings_s"] = dict(retrieval=elapsed, reranking=0.0, total=elapsed)
                    entry.update(results=response["results"], response_timings=response["timings_s"],
                                 timings=dict(response["timings_s"], **detail, cache_hit=True))
                    return response
            lexical, dense, fusion, reranked = {}, {}, {}, {}
            lexical_start = perf_counter()
            if terms and used in ("bm25", "hybrid"):
                expression = " OR ".join(f'"{term}"' for term in terms)
                lexical = dict(db.execute(
                    "SELECT c.chunk_id,-bm25(chunks_fts)" + JOIN +
                    "JOIN chunks_fts ON chunks_fts.rowid=c.rowid WHERE chunks_fts MATCH :expression AND " +
                    ACCESS + " ORDER BY bm25(chunks_fts),c.chunk_id LIMIT :limit",
                    dict(expression=expression, role=role, limit=limit)))
            detail["bm25"] = perf_counter() - lexical_start
            if terms and used in ("dense", "hybrid"):
                dense = self._dense(db, query, role, meta["built_at"], limit, detail)
            if used == "hybrid":
                order, fusion = reciprocal_rank_fusion([list(lexical), list(dense)], self.config["rrf_constant"])
            else:
                order = list(dense if used == "dense" else lexical)
            order = order[:limit]
            rows = {}
            if order:
                placeholders = ",".join("?" for _ in order)
                document_columns = {column["name"] for column in db.execute("PRAGMA table_info(documents)")}
                provenance = "".join(f",d.{key}" for key in ("jurisdiction", "synthetic")
                                     if key in document_columns)
                rows = {r["chunk_id"]: dict(r) for r in db.execute(
                    "SELECT c.*,d.title,d.title_en,d.source,d.version,d.access_json,d.publisher"
                    + provenance + JOIN + f"WHERE c.chunk_id IN ({placeholders})", order)}
            passages = [rows[cid]["passage_id"] for cid in order]
            retrieved = perf_counter()
            if apply_rerank and order:
                scores = list(map(float, self.models.rerank(query, [rows[cid]["search_text"] for cid in order])))
                if len(scores) != len(order) or not all(map(math.isfinite, scores)):
                    raise ValueError("invalid reranker scores")
                reranked = dict(zip(order, scores))
                order.sort(key=lambda cid: (-reranked[cid], cid))
            detail["reranker"] = perf_counter() - retrieved
            results = []
            for rank, cid in enumerate(order[:k], 1):
                row = rows[cid]
                synthetic = row.get("synthetic")
                if synthetic is None:
                    synthetic = row["doc_id"].startswith("YV-")
                if row.get("jurisdiction") is None:
                    row["jurisdiction"] = "Yeşilvadi" if synthetic else None
                row.update(rank=rank, access=tuple(json.loads(row.pop("access_json"))),
                           synthetic=bool(synthetic), bm25_score=lexical.get(cid),
                           dense_score=dense.get(cid), rrf_score=fusion.get(cid), reranker_score=reranked.get(cid))
                results.append(row)
            end = perf_counter()
            timings = dict(retrieval=retrieved-start, reranking=end-retrieved, total=end-start)
            entry.update(results=results, response_timings=timings, timings=dict(timings, **detail, cache_hit=False))
            response = dict(query=query, role=role, mode=mode, mode_used=used, rerank=apply_rerank,
                        corpus_sha256=meta["corpus_sha256"], index_sha256=meta["index_sha256"],
                        candidate_passage_ids=passages, results=results, timings_s=timings)
            if cache_size > 0:
                cached = deepcopy(response)
                with self._cache_lock:
                    self._cache[cache_key] = cached
                    self._cache.move_to_end(cache_key)
                    while len(self._cache) > cache_size:
                        self._cache.popitem(last=False)
            return response

    def recent_searches(self, n=10):
        if type(n) is not int or n < 0:
            raise ValueError("n must be a nonnegative integer")
        with self._connection() as db:
            return [dict(row) for row in db.execute("SELECT * FROM retrieval_log ORDER BY id DESC LIMIT ?", (n,))]

    def searches_returning(self, doc_id):
        with self._connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM retrieval_log WHERE EXISTS (SELECT 1 FROM json_each(results_json) "
                "WHERE json_extract(value,'$.doc_id')=?) ORDER BY id DESC", (doc_id,))]

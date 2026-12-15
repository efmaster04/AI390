"""Model-free BM25 retrieval over authorized municipal passages."""
from dataclasses import asdict
import json
from time import perf_counter

from src.rag.chunking import chunk_documents
from src.rag.corpus import DEFAULT_CORPUS, ROOT, corpus_hash, digest, load_corpus, permitted
from src.rag.lexical import BM25
from src.rag.store import MAX_QUERY_CHARS


class LexicalRetriever:
    def __init__(self, *, corpus_dir=DEFAULT_CORPUS):
        config = json.loads((ROOT / "config/retrieval.json").read_text())
        documents = load_corpus(corpus_dir)
        self.chunks = chunk_documents(documents, config["max_words"], config["overlap_words"])
        self.candidate_k = config["candidate_k"]
        self.corpus_sha256 = corpus_hash(documents)
        self.index_sha256 = digest(json.dumps(["bm25", self.corpus_sha256, [c.chunk_id for c in self.chunks]]))
        self.indices = {}

    def search(self, query, *, role="public", k=5):
        start = perf_counter()
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be nonempty text")
        if type(k) is not int or not 1 <= k <= self.candidate_k:
            raise ValueError("k outside candidate range")
        query = query[:MAX_QUERY_CHARS]
        if role not in self.indices:
            chunks = [c for c in self.chunks if permitted(c.access, role)]
            self.indices[role] = chunks, BM25([c.search_text for c in chunks])
        chunks, index = self.indices[role]
        hits = sorted(((score, c) for score, c in zip(index.scores(query), chunks) if score > 0),
                      key=lambda pair: (-pair[0], pair[1].chunk_id))[:self.candidate_k]
        results = [dict(rank=i, **asdict(c), bm25_score=score, dense_score=None,
                        rrf_score=None, reranker_score=None)
                   for i, (score, c) in enumerate(hits[:k], 1)]
        elapsed = perf_counter() - start
        return dict(query=query, role=role, mode="bm25", rerank=False, results=results,
                    corpus_sha256=self.corpus_sha256, index_sha256=self.index_sha256,
                    candidate_passage_ids=[c.passage_id for _, c in hits],
                    timings_s=dict(retrieval=elapsed, reranking=0.0, total=elapsed))

# Municipal retrieval store

Build the database from the repository root. The first command needs Python with SQLite FTS5 and JSON support. The second also needs the project's existing retrieval environment and pinned model weights installed locally.

```sh
python3 -m scripts.build_index --no-embed
python3 -m scripts.build_index --embed-batch 32
python3 -m eval.agent_tasks --provider dry --retrieval db --db data/index/beldesk.sqlite
```

Both builders accept `--db PATH`. The current index combines 31 synthetic documents (92 chunks) and 175 external documents for 14,667 chunks. Validated external source files live under `data/corpus/external/<publisher-slug>/`. The word total counts source passages once, before overlapping windows.

| Table | Contents |
| --- | --- |
| `documents` | Document ID, bilingual titles, language, version, dates, source URL, publisher, jurisdiction, license note, access roles, review status, synthetic flag, hash and corpus-relative path |
| `chunks` | Stable chunk ID, parent document, section ID and heading, ordinal, evidence and indexed text, word count and character offsets within the section |
| `chunks_fts` | FTS5 postings linked by chunk rowid, with Turkish case normalization and `unicode61 remove_diacritics 0` |
| `embeddings` | One little-endian float32 vector per chunk, model and revision, with its dimension |
| `retrieval_log` | UTC time, raw query, role, effective mode, requested k, reranking flag, ranked IDs and scores, timings and caller |
| `meta` | Schema version, build time, chunk settings and counts, corpus and index hashes |

The `index_sha256` hash includes the external chunk window, overlap and fitting rule, stored in `meta` as `external_max_words`, `external_overlap_words` and `fit_rule` (`tokenizer` or `chars:1200` with the default character cap).

SQLite keeps the published index and audit history in one file. FTS5 supplies BM25 without a separate search service. BM25 uses at most 64 distinct quoted terms from the first 2,000 query characters. Access rules restrict candidates before ranking. FTS5 uses index-wide document frequencies. Dense retrieval scores authorized rows against a cached NumPy matrix using exact cosine similarity. At 10,000 chunks of 384 dimensions the matrix uses about 15 MiB, so a linear scan is practical. There is no approximate nearest-neighbor (ANN) index. CPU embedding during build and cross-encoder reranking at query time are the expected bottlenecks.

Use `SqliteRetriever(path, models=..., caller=...).search(query, mode="auto")` to select hybrid when the indexed model revision and local models are available, or BM25 otherwise. Explicit hybrid and dense modes require both. Hybrid fuses ranked lists using the configured RRF constant. The tool always searches as public. Applications must authenticate staff independently. External documents retain their actual publisher and synthetic flag in raw search hits. The existing Week 3 `source_context` formatter hardcodes its synthetic flag.

## Auditing

```sql
SELECT ts_utc, caller, role, mode, query, results_json
FROM retrieval_log ORDER BY id DESC LIMIT 10;

SELECT DISTINCT l.id, l.ts_utc, l.query
FROM retrieval_log AS l, json_each(l.results_json) AS hit
WHERE json_extract(hit.value, '$.doc_id') = 'YV-D001'
ORDER BY l.id DESC;

SELECT publisher, count(*) FROM documents GROUP BY publisher;
```

The Python equivalents are `recent_searches(n)`, `searches_returning(doc_id)` and `stats()`. Logs contain user-entered text. Restrict file access and establish a retention period for deployments. Use `log=False` for unlogged searches.

Builds use a POSIX directory lock, so searches in the same index directory wait during a rebuild. Each completed embedding batch is checkpointed in a sibling `.building` database. Repeating the command reuses vectors only when the chunk ID, model revision, model name and indexed text still match. A successful build copies the search history and atomically replaces the published file. Use a local filesystem. Direct SQL writers bypass the application's rebuild lock.

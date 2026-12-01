# Week 4 retrieval on real municipal documents

This set measures whether Beldesk can find Turkish source passages in its external corpus for questions from residents and municipal staff. An AI author selected passages first, then wrote questions in everyday language. All 46 cases (40 answerable + 6 controls) were reviewed and approved by Tarık Edip Yenikomşu on 2026-12-01 (recorded in `data/corpus/review_log.jsonl` against the frozen `cases_sha256` `687708a61f47216c222ef75f148fd2af3cd7fb3db973fdcbc8533b70d3361199` so the evaluated file hash remains unchanged).

| Gold source | Documents | Turkish questions | English questions | Answerable total |
| --- | ---: | ---: | ---: | ---: |
| Mevzuat | 19 | 22 | 6 | 28 |
| İSKİ | 6 | 7 | 1 | 8 |
| İBB | 2 | 3 | 1 | 4 |
| Total | 27 | 32 | 8 | 40 |

Each answerable case cites a passage ID and an uninterrupted quotation of 8–40 words. Six questions deliberately name a law by number to test exact-identifier retrieval. Eight English questions target Turkish evidence. The six additional Turkish controls ask for local operational records, such as appointment availability, that the corpus does not contain. Their gold lists are empty.

With a local index that includes the external corpus, run:

```sh
python3 -m eval.retrieval_db --cases eval/testsets/week4_retrieval_real.jsonl \
  --label real-v1 --out-dir eval/results/week4/retrieval_real
```

At the default retrieval depth of ten, each measured mode reports hit@1/3/5/10 and MRR over the 40 answerable questions. A hit requires a returned chunk from the correct passage containing the quote. The summary records the case file path, SHA-256 and run label, with hit@5 and sample size by case type. Controls are searched and recorded separately from the metric denominator.

Because the author saw the evidence, these queries may be easier than actual user requests. The set avoids near-identical provincial zoning regulations. Other documents may still contain equivalent answers that the gold labels miss. Results apply to the sampled passages and the indexed corpus snapshot.

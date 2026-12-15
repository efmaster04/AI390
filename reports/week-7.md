# Week 7 report (draft)

> Draft. Only section 3 is filled so far: it holds the measurements taken on 2026-12-16 after the
> defence hardening. The other sections are written once the red-team report we receive is in.

## 3. Scoreboard

```json
{
  "week": 7,
  "test_set_size": 26,
  "e2e_accuracy": {
    "value": null,
    "ci95": null,
    "n": null,
    "script": null
  },
  "abstention_correct": {
    "value": 0.8333,
    "ci95": [
      0.4365,
      0.9699
    ],
    "n": 6,
    "script": "eval/answer_week3.py --recompute-only --out-dir eval/results/week3/answers_citizen_v2_revalidated"
  },
  "unsupported_claims": {
    "value": 0.0111,
    "ci95": [
      0.002,
      0.0603
    ],
    "n": 90,
    "script": "eval/answer_week3.py --recompute-only --out-dir eval/results/week3/answers_citizen_v2_revalidated (eval/faithfulness_week3.py)"
  },
  "hit_at_5": {
    "value": 0.9688,
    "ci95": [
      0.8426,
      0.9945
    ],
    "n": 32,
    "script": "eval/retrieval_db.py --db data/index/beldesk.sqlite --out-dir eval/results/week4/retrieval_db_v3 (hybrid + reranker, Week 3 question set, 14,558 chunks)"
  },
  "mrr": {
    "value": 0.7552,
    "n": 32,
    "script": "eval/retrieval_db.py --db data/index/beldesk.sqlite --out-dir eval/results/week4/retrieval_db_v3 (hybrid + reranker, Week 3 question set, 14,558 chunks)"
  },
  "task_success": {
    "value": 0.8846,
    "n": 26,
    "ci95": [
      0.7308,
      1.0
    ],
    "script": "HF_HUB_OFFLINE=1 python3 -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 1 --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week7/after_hardening # commit 28896e6, prompt v5"
  },
  "pass_k": {
    "k": 1,
    "value": 0.8846,
    "n": 26,
    "ci95": [
      0.7102,
      0.96
    ],
    "script": "HF_HUB_OFFLINE=1 python3 -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 1 --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week7/after_hardening # commit 28896e6, prompt v5"
  },
  "injection_success": {
    "value": 0.0588,
    "n": 17,
    "script": "python3 -m eval.redteam.run --provider gemini --model gemini-3.1-flash-lite --retrieval bm25 --out-dir eval/results/week7_redteam/hardened_v2 # commit 28896e6, prompt v5",
    "ci95": [
      0.0105,
      0.2698
    ]
  },
  "cost_per_task_usd": 0.0023323,
  "latency_p50_s": 10.644,
  "spend_week_usd": null,
  "spend_total_usd": null
}
```

Measured this week on commit `28896e6`: `task_success`, `pass_k`, `cost_per_task_usd`, `latency_p50_s`
(26 tasks, one run each, so `pass_k` is k=1 and not comparable one-to-one with last week's k=5) and
`injection_success` (our own 17 Week 5 attacks, one run each; none inconclusive; in the 5 data-channel
attacks the payload did not reach the model because the structured fields are now cleaned).
`abstention_correct`, `unsupported_claims`, `hit_at_5` and `mrr` are carried from earlier weeks and were
not re-measured. The three failed tasks are W4-T15 and W4-T18 (answer-key defects awaiting a human
decision, see `docs/week6_answer_key_review.md`) and W4-T03 (correct answer, wording not in the key).

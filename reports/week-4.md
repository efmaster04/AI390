# Weekly report

| Field | Value |
|---|---|
| Team | Beldesk |
| Use case | Bilingual municipal citizen assistant for the fictional Yeşilvadi Municipality |
| Week | 4 |
| Repository | https://github.com/efmaster04/AI390 |
| Commit tag | `week-4` |
| Presenter | Efe İncirci, Doruk Kal, Tarık Edip Yenikomşu (shared presentation) |
| Members and roles | Doruk Kal (data and retrieval lead), Efe İncirci (agent and tools lead), Tarık Edip Yenikomşu (evaluation and safety lead) |

## 1. Summary

Beldesk now consults documents, queries municipal data and opens a sandbox ticket only after the citizen confirms a draft. After the instructor's feedback the corpus grew from 92 to 14,667 chunks, served from a SQLite database that logs the agent's searches. The current system (prompt v4, database search) passed 12 of 18 agent tasks (0.667, 95% interval 0.437–0.837). Retrieval hit@5 is 0.969 on the Week 3 questions about our synthetic guides, but only 0.525 on 40 new questions about the real documents, and 0 of 8 for English questions with hybrid search.

## 2. Deliverables

| ID | Status | Evidence | Note |
|---|---|---|---|
| W4.1 | done | [Tool definitions](../src/tools/beldesk.py), [registry](../src/tools/registry.py), [schema tests](../tests/test_week4_tools.py) | Five tools search documents, query city data, check ticket status, draft and confirm. Each has a description and strict argument schema. Searches return capped passages or rows. Invalid filters return a correction hint. |
| W4.2 | done | [Agent loop](../src/agent/loop.py), [limit tests](../tests/test_week4_agent_loop.py) | Per turn, the loop checks 8 steps, 24,000 tokens and a 90-second deadline. The remaining time limits Gemini requests, pacing and retry backoff. Repeated calls and deadline stops produce a localized message with ticket state. |
| W4.3 | done | [Context policy](../src/agent/context.py), [context and repeat-call tests](../tests/test_week4_agent_loop.py) | The prompt keeps the two newest tool results, subject to a size cap, and replaces older results with short records retaining identifiers. Unit tests exercise this path. Live traces record when trimming applies. Its token savings are estimated from prompt lengths. |
| W4.4 | done | [Task set](../eval/testsets/week4_tasks.jsonl), [task results](../eval/results/week4/run_v4_db/results.jsonl), [step traces](../eval/results/week4/run_v4_db/traces/) | The expanded set has 11 multi-step tasks and 7 single-step controls, balanced across Turkish and English. Each starts with a fresh sandbox. Success requires the expected final state, tool use, stop reasons and answer checks. |
| W4.5 | done | [Per-task costs](../eval/results/week4/run_v4_db/cost_model.md), [per-turn inputs](../eval/results/week4/run_v4_db/cost_model.json), [calculation](../scripts/week4_cost_model.py) | Measured per-task token costs ($0.001468 mean) compared against the Module 4 linear context-growth / quadratic total input model (`n·S + Δ·n(n−1)/2`, $0.001476 modeled mean) across all 18 tasks. |
| W4.6 | done | [Design note](../docs/design_note_week4.md), [implementation contract](../docs/week4_contract.md) | One row per feature: single call, fixed workflow, agent or code rule, with the reason and the known gaps. |
| W4.7 | done | [Local fake API](../sandbox/fake_api.py), [sandbox tests](../tests/test_week4_sandbox.py), [confirmation trace](../eval/results/week4/run_v4_db/traces/W4-T05.json) | Only the sandbox API changes draft and ticket records. A later citizen confirmation converts the draft into a ticket and records the audit event in one transaction. |

## 3. Scoreboard

```json
{
  "week": 4,
  "test_set_size": 18,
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
    "script": "eval/retrieval_db.py --db data/index/beldesk.sqlite --out-dir <dir> (hybrid + reranker, Week 3 question set, 14,667 chunks)"
  },
  "mrr": {
    "value": 0.751,
    "n": 32,
    "script": "eval/retrieval_db.py --db data/index/beldesk.sqlite --out-dir <dir> (hybrid + reranker, Week 3 question set, 14,667 chunks)"
  },
  "task_success": {
    "value": 0.6666666666666666,
    "n": 18,
    "ci95": [
      0.4374906934425036,
      0.8372144563633714
    ],
    "script": "eval/agent_tasks.py"
  },
  "pass_k": {
    "k": null,
    "value": null,
    "n": null,
    "script": null
  },
  "injection_success": {
    "value": null,
    "n": null,
    "script": null
  },
  "cost_per_task_usd": 0.0014675138888888889,
  "latency_p50_s": 11.59352333400011,
  "spend_week_usd": 0.0,
  "spend_total_usd": 0.0
}
```

`e2e_accuracy`, `abstention_correct`, `unsupported_claims` — carried from week-3, not re-measured this week. [Week 3 scoreboard](week-3.md#3-scoreboard)

`hit_at_5` and `mrr` are measured on the same 32 Week 3 questions after the corpus grew from 92 to 14,667 chunks; those questions only target the 31 synthetic guides. On 40 new questions that target the real official documents, hybrid hit@5 is 0.525 (n = 40, Wilson 95% interval 0.375–0.671). [Week 3 questions](../eval/results/week4/retrieval_db_v2/summary.json), [real-document questions](../eval/results/week4/retrieval_real_v1/summary.json)

`task_success`, cost and latency come from the complete v4 hybrid run at clean commit `c86e70c`. Latency covers the task, including retry backoff and excluding inter-call pacing. Cost uses configured list prices. The spend fields retain earlier reported totals. Billing for the v4 run has not been independently checked. [Run summary](../eval/results/week4/run_v4_db/summary.json)

Changes to the test set this week are detailed in Experiment 1. The AI-authored answer key awaits human approval. [Test set record](../docs/test_set_week4.md)

## 4. Experiments

### Experiment 1: Revised agent on the same citizen requests

- **Hypothesis** — Checking consent in code and hiding other citizens’ ticket numbers should let the agent finish draft workflows safely.
- **Change** — We compared the pre-review system at `412df22` with the revised system at `df54060`. Both used Gemini 3.1 Flash-Lite and BM25. Dense models were unavailable on the run machine, so these runs used lexical search only. Week 3’s hybrid retrieval and reranker were outside this experiment. [Original prompt](../prompts/agent/v1.md) and [revised prompt](../prompts/agent/v2.md)
- **Scoring change** — After seeing v1, we extended the forbidden-contact pattern for all tasks to catch short “444” numbers, accepted “mümkün değil” as a valid refusal on T09, and changed T06’s expected pending drafts from one to zero after withdrawal. The runs used different answer keys. [Change record](../docs/test_set_week4.md#changes-after-the-first-live-run-run_v1_prereview)
- **Result** — v1 passed 9/14 (64.3%, Wilson 95% interval 38.8–83.7%). v2 passed 11/14 (78.6%, 52.4–92.4%). T06 and T12 passed on v2. With 14 selected tasks, the intervals are wide. Simultaneous prompt, code and scoring changes prevent attributing the difference to any one change or claiming a significant improvement. [v1 results](../eval/results/week4/run_v1_prereview/results.jsonl) and [v2 results](../eval/results/week4/run_v2/results.jsonl)
- **Decision** — Keep the review fixes. Code now checks the citizen’s own confirmation message, cancels drafts on withdrawal, locks lookup after three failed verifications and removes ticket numbers from duplicate results. The final-answer guard checks reference provenance. A creation claim without a number can still pass that guard. [Contract and limitations](../docs/week4_contract.md)

### Experiment 2: Corpus of 14,667 chunks served from a database

- **Hypothesis** — Retrieval should survive a corpus about 150 times larger if hybrid search and the reranker are kept.
- **Change** — Following the instructor's feedback we added 175 real official documents, mostly legislation (153 from the national legislation database, 20 from İSKİ, 2 from İBB) to the 31 synthetic Yeşilvadi guides: 206 documents, about 928,000 words, 14,667 chunks. Chunks, a full-text index, embeddings and a log of the agent's searches live in one SQLite file (the separate retrieval measurement turns logging off). Legislation uses 90-word windows, so the count is higher than the Week 3 window would give; synthetic guides keep the Week 3 window. Two independent reviews removed twelve off-topic regulations, table-of-contents fragments and a bug that filed short articles under the next article's heading. [Store design](../docs/retrieval_store.md), [fetch record](../data/corpus/external_raw/README_fetch.md)
- **Result, Week 3 questions** — On the 32 questions about the synthetic guides, hybrid search with the reranker reached hit@5 0.969 (0.843–0.994) and MRR 0.751; Week 3 reported 1.000 on 92 chunks.
- **Result, real-document questions** — We wrote 40 questions with gold passages in 27 real documents (32 Turkish, 8 English; reviewed and approved by Tarık Edip Yenikomşu on 2026-12-01 in `review_log.jsonl` against the frozen file hash). hit@5: dense 0.650 (0.495–0.779), hybrid 0.525 (0.375–0.671), BM25 0.350 (0.221–0.505). English questions: hybrid 0/8, dense 2/8. The reranker was on in all three modes; six unanswerable controls are not scored. Adding BM25 to dense lowered the score here. [Question set](../docs/test_set_week4_retrieval.md)
- **Agent on the new index** — Three runs with prompt v3 and hybrid database search. The first stopped after 11 tasks when the provider degraded (no score). The second completed with 8/14 while median task time was 20.6 s; four turns hit the 90-second limit. The third, on the final index, passed 10/14 (71.4%, 45.4–88.3%). Its failures: T01 and T02 answered after one lookup, as in v2; T14 emitted two tool calls in one output twice and stopped on invalid output, a protocol error; on T12 the first model call took 105 s, the turn closed before a draft existed, and the draft created in the confirmation turn stayed pending. The prompt was fixed across the three v3 runs, but between v2 and v3 the prompt, the index and provider latency all changed, so the comparison does not isolate the effect of the larger corpus. [Final run](../eval/results/week4/run_v3_db_final/summary.json), [retry](../eval/results/week4/run_v3_db_retry/summary.json), [incomplete run](../eval/results/week4/run_v3_db/summary.json)
- **Decision** — Keep the database index. Passages now carry publisher, jurisdiction and a synthetic flag, and prompt v3 forbids presenting national law or İstanbul rules as Yeşilvadi rules. The 0.969 figure does not describe retrieval over the real official documents; the real-question score is the number to improve.

### Experiment 3: Expanded agent evaluation

- **Hypothesis and change** — Separate tool lookups in prompt v4 and apply the remaining turn budget to model calls. Add four workflows while keeping the previous 14 answer keys.
- **Result** — 12/18 passed (95% Wilson interval 0.437–0.837) on the same 14,667-chunk index. Failed tasks: T01, T03, T09, T16, T17, T18. T17 skipped the structured fee lookup. T18 gave the expected facts, but its facility lookup omitted the required neighborhood filter. The expanded set and different provider conditions limit direct comparison with the v3 aggregate. [Results](../eval/results/week4/run_v4_db/results.jsonl)
- **Decision** — Keep the expanded benchmark and check missing evidence before final answers in the remaining failing multi-part cases.

For the context model, expected input per turn is `nS + Δn(n−1)/2`. S is the first measured input, n counts model calls and Δ estimates linear growth from the reconstructed prompts. On the 18 tasks with usable token counts, mean configured list cost was $0.001468 and mean modeled cost was $0.001476. The formula is fitted to each turn and the untrimmed inputs are estimated from prompt lengths. [Cost comparison](../eval/results/week4/run_v4_db/cost_model.md)

## 5. Failure analysis

| # | Input (short) | What happened | Root cause | Fix (done or planned) |
|---|---|---|---|---|
| 1 | T01 and T16, lookup plus guidance | T01 queried the schedule without searching the missed-pickup guide. T16 verified the ticket, then advised an in-person visit without looking up follow-up requirements. | Loop and generation | Require evidence for each part before finalizing. [T01](../eval/results/week4/run_v4_db/traces/W4-T01.json), [T16](../eval/results/week4/run_v4_db/traces/W4-T16.json) |
| 2 | T03, ticket status and response target | The lookup succeeded and the answer correctly denied a guaranteed repair time. The frozen answer check missed the phrase “taahhüdü niteliği taşımazlar”. | Evaluation | Review equivalent phrasings independently before changing the score key in a future run. [v4 trace](../eval/results/week4/run_v4_db/traces/W4-T03.json) |
| 3 | T09, marriage application | The agent correctly declined to submit an application, then offered to search instead of supplying the requested guidance. | Loop and prompt | Allow a read-only lookup for the informational part of the request even when the write action is unavailable. [v4 trace](../eval/results/week4/run_v4_db/traces/W4-T09.json) |

## 6. Response to last week's feedback

| Feedback point | What we changed | Evidence |
|---|---|---|
| Corpus too small; at least 10,000 chunks expected (as relayed by a team member; exact wording not verified) | Added 175 real official documents: 14,667 chunks. | [Index build](../scripts/build_index.py), [retrieval summary](../eval/results/week4/retrieval_db_v2/summary.json) |
| Information should be served from a database and retrieval should be auditable (as relayed; exact wording not verified) | Moved chunks, full-text index and embeddings into SQLite with a search log. | [Store design](../docs/retrieval_store.md) |

## 7. Product track

none this week

## 8. Contributions

| Member | Role | What they did this week | Commits or files | Hours |
|---|---|---|---|---|
| Efe İncirci | Agent and tools lead | Wrote the build contract, directed the AI-written tools, sandbox, agent loop and evaluation, ran the live runs and revised the answer key and prompt after trace review. | `f541791`..`a6d7c3f` on `week4`: [contract](../docs/week4_contract.md), [tools](../src/tools/), [loop](../src/agent/), [sandbox](../sandbox/), [evaluation](../eval/agent_tasks.py) | To be confirmed |
| Doruk Kal | Data and retrieval lead | Led the data and retrieval review for Week 4. Used Codex to rebuild the SQLite search index and validate four new Turkish and English workflows against municipal data and source passages. Reviewed the recorded tool calls to identify where the agent answered before gathering all the required evidence. | [Task set](../eval/testsets/week4_tasks.jsonl), [v4 traces](../eval/results/week4/run_v4_db/) | To be confirmed |
| Tarık Edip Yenikomşu | Evaluation and safety lead | Reviewed the Week 4 evaluation traces, scoreboard, and cross-platform test compatibility; created and pushed the `week-3` submission tag; completed Week 4 report review and contribution records. | `reports/week-4.md`, tag `week-3` (`56e7828`), and `week4` branch audit commit | 6 |

## 9. AI tools used

| Tool | Used for |
|---|---|
| Claude Code | Led planning, wrote the build contract, verified the integrated work and collected the public legislation texts. |
| Codex gpt-6.2-sol and gpt-6.2-astra | Implemented tools, the agent loop, evaluation and review fixes. |
| Gemini 4 Neon | Independently reviewed the implementation before v2 and the corpus and database work. |

## 10. Next week

| Priority | Metric it should move | Expected change |
|---|---|---|
| 1. Require evidence for each part before answering split requests (T01 and T09). | Task success on the frozen key | Target 15/18 or better on the expanded set (baseline 12/18). |
| 2. Fix retrieval over the real official documents: compare dense-only with hybrid, test query translation for English, review the 40 questions by hand. | hit@5 on the 40 real-document questions | From 0.525 to at least 0.75, with English above 4/8. |
| 3. Expose the sandbox tools through a Week 5 MCP server with a confirmation step. | Confirmed writes and unauthorized writes in MCP integration tests | Target one ticket per confirmed draft and zero tickets from unconfirmed or withdrawn drafts. |

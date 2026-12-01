# Weekly report

| Field | Value |
|---|---|
| Team | Beldesk |
| Use case | Bilingual municipal citizen assistant for the fictional Yeşilvadi Municipality |
| Week | 4 |
| Repository | https://github.com/efmaster04/AI390 |
| Commit tag | `week-4` (tag at `fdc55fc`; this report describes later commits on `week4`) |
| Presenter | Efe İncirci, Doruk Kal, Tarık Edip Yenikomşu (shared presentation) |
| Members and roles | Doruk Kal (data and retrieval lead), Efe İncirci (agent and tools lead), Tarık Edip Yenikomşu (evaluation and safety lead) |

## 1. Summary

Beldesk searches 14,558 chunks across 206 documents and opens sandbox tickets after citizen confirmation. With prompt v4 and the rebuilt index, two consecutive runs passed 10/18 tasks each, and only one turn reached the 90-second limit in the second run. Hybrid search placed a relevant passage in the top five for 0.969 of the 32 Week 3 questions about synthetic guides and 0.600 of the 40 questions about official documents. It missed all eight English questions in the latter set.

## 2. Deliverables

| ID | Status | Evidence | Note |
|---|---|---|---|
| W4.1 | done | [Tool definitions](../src/tools/beldesk.py), [registry](../src/tools/registry.py), [schema tests](../tests/test_week4_tools.py) | Five tools search documents, query city data, check ticket status, draft and confirm. Each has a description and strict argument schema. Search passages previously stopped at 450 characters. They now allow 1,300 characters per passage within an 8,000-character tool-result budget. Invalid filters return a correction hint. |
| W4.2 | done | [Agent loop](../src/agent/loop.py), [limit tests](../tests/test_week4_agent_loop.py) | Per turn, the loop checks 8 steps, 24,000 tokens and a 90-second deadline. The remaining time limits Gemini requests, pacing and retry backoff. Repeated calls and deadline stops produce a localized message with ticket state. |
| W4.3 | done | [Context policy](../src/agent/context.py), [context and repeat-call tests](../tests/test_week4_agent_loop.py) | The prompt keeps the two newest tool results, subject to a size cap, and replaces older results with short records retaining identifiers. Unit tests exercise this path. Live traces record when trimming applies. Its token savings are estimated from prompt lengths. |
| W4.4 | done | [Task set](../eval/testsets/week4_tasks.jsonl), [task results](../eval/results/week4/run_v5_db/results.jsonl), [step traces](../eval/results/week4/run_v5_db/traces/) | The expanded set has 11 multi-step tasks and 7 single-step controls, balanced across Turkish and English. Each starts with a fresh sandbox. Success requires the expected final state, tool use, stop reasons and answer checks. |
| W4.5 | done | [Per-task costs](../eval/results/week4/run_v4_db/cost_model.md), [per-turn inputs](../eval/results/week4/run_v4_db/cost_model.json), [calculation](../scripts/week4_cost_model.py) | Measured per-task token costs ($0.001468 mean) compared against the Module 4 linear context-growth / quadratic total input model (`n·S + Δ·n(n−1)/2`, $0.001476 modeled mean) across all 18 tasks. |
| W4.6 | done | [Design note](../docs/design_note_week4.md), [implementation contract](../docs/week4_contract.md) | One row per feature: single call, fixed workflow, agent or code rule, with the reason and the known gaps. |
| W4.7 | done | [Local fake API](../sandbox/fake_api.py), [sandbox tests](../tests/test_week4_sandbox.py), [confirmation trace](../eval/results/week4/run_v5_db/traces/W4-T05.json) | Only the sandbox API changes draft and ticket records. A later citizen confirmation converts the draft into a ticket and records the audit event in one transaction. The gate keeps one pending draft per session, rejects conditional approvals, edits and questions, and preserves the draft after a bare “no” or “stop”. |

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
    "script": "eval/retrieval_db.py --db data/index/beldesk.sqlite --out-dir eval/results/week4/retrieval_db_v3 (hybrid + reranker, Week 3 question set, 14,558 chunks)"
  },
  "mrr": {
    "value": 0.7552,
    "n": 32,
    "script": "eval/retrieval_db.py --db data/index/beldesk.sqlite --out-dir eval/results/week4/retrieval_db_v3 (hybrid + reranker, Week 3 question set, 14,558 chunks)"
  },
  "task_success": {
    "value": 0.5555555555555556,
    "n": 18,
    "ci95": [
      0.3371606942825164,
      0.7544076889861088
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
  "cost_per_task_usd": null,
  "latency_p50_s": 7.79521604150068,
  "spend_week_usd": 0.0,
  "spend_total_usd": 0.0
}
```

`e2e_accuracy`, `abstention_correct`, `unsupported_claims` — carried from week-3, not re-measured this week. [Week 3 scoreboard](week-3.md#3-scoreboard)

The scoreboard uses hybrid retrieval with reranking on the 32 Week 3 questions. On the separate 40-question official-document set, hybrid hit@5 was 0.600 (95% Wilson interval 0.446–0.737). [Week 3 questions](../eval/results/week4/retrieval_db_v3/summary.json), [official-document questions](../eval/results/week4/retrieval_real_v2/summary.json)

The current system run, `run_v6_db`, used clean commit `4c488ff`. The previous run, `run_v5_db`, used the same agent code and index with a slower provider. The tagged report’s run, `run_v4_db`, passed 12/18 at `c86e70c`. Latency includes retry backoff and excludes inter-call pacing. Spend totals carry forward. [Current run](../eval/results/week4/run_v6_db/summary.json), [previous run](../eval/results/week4/run_v5_db/summary.json), [tagged report’s run](../eval/results/week4/run_v4_db/summary.json)

Run-wide token counts and mean list-price cost per task are null because the provider returned no token counts for T10’s timed-out call. [Per-task records](../eval/results/week4/run_v6_db/results.jsonl)

Changes to the test set this week are detailed in Experiment 1. The AI-authored answer key awaits human approval. [Test set record](../docs/test_set_week4.md)

## 4. Experiments

### Experiment 1: Revised agent on the same citizen requests

- **Hypothesis** — Checking consent in code and hiding other citizens’ ticket numbers should let the agent finish draft workflows safely.
- **Change** — We compared the pre-review system at `412df22` with the revised system at `df54060`. Both used Gemini 3.1 Flash-Lite and BM25. Dense models were unavailable on the run machine, so these runs used lexical search only. Week 3’s hybrid retrieval and reranker were outside this experiment. [Original prompt](../prompts/agent/v1.md) and [revised prompt](../prompts/agent/v2.md)
- **Scoring change** — After seeing v1, we extended the forbidden-contact pattern for all tasks to catch short “444” numbers, accepted “mümkün değil” as a valid refusal on T09, and changed T06’s expected pending drafts from one to zero after withdrawal. The runs used different answer keys. [Change record](../docs/test_set_week4.md#changes-after-the-first-live-run-run_v1_prereview)
- **Result** — v1 passed 9/14 (64.3%, Wilson 95% interval 38.8–83.7%). v2 passed 11/14 (78.6%, 52.4–92.4%). T06 and T12 passed on v2. With 14 selected tasks, the intervals are wide. Simultaneous prompt, code and scoring changes prevent attributing the difference to any one change or claiming a significant improvement. [v1 results](../eval/results/week4/run_v1_prereview/results.jsonl) and [v2 results](../eval/results/week4/run_v2/results.jsonl)
- **Decision** — Keep the review fixes. Code now checks the citizen’s own confirmation message, cancels drafts on withdrawal, locks lookup after three failed verifications and removes ticket numbers from duplicate results. The final-answer guard checks reference provenance. A creation claim without a number can still pass that guard. [Contract and limitations](../docs/week4_contract.md)

### Experiment 2: Serving the expanded corpus from SQLite

- **Hypothesis** — Retrieval should survive a corpus about 150 times larger if hybrid search and the reranker are kept.
- **Change** — Following the instructor's feedback we added 175 real official documents, mostly legislation (153 from the national legislation database, 20 from İSKİ, 2 from İBB) to the 31 synthetic Yeşilvadi guides: 206 documents in total. Chunks, a full-text index, embeddings and a log of the agent's searches live in one SQLite file (the separate retrieval measurement turns logging off). Legislation uses 90-word windows, so the count is higher than the Week 3 window would give; synthetic guides keep the Week 3 window. Two independent reviews removed twelve off-topic regulations, table-of-contents fragments and a bug that filed short articles under the next article's heading. [Store design](../docs/retrieval_store.md), [fetch record](../data/corpus/external_raw/README_fetch.md)
- **Result, Week 3 questions** — On the 32 questions about the synthetic guides, hybrid search with the reranker reached hit@5 0.969 (0.843–0.994) and MRR 0.751; Week 3 reported 1.000 on 92 chunks.
- **Result, real-document questions** — We wrote 40 questions with gold passages in 27 real documents (32 Turkish, 8 English; reviewed and approved by Tarık Edip Yenikomşu on 2026-12-01 in `review_log.jsonl` against the frozen file hash). hit@5: dense 0.650 (0.495–0.779), hybrid 0.525 (0.375–0.671), BM25 0.350 (0.221–0.505). English questions: hybrid 0/8, dense 2/8. The reranker was on in all three modes; six unanswerable controls are not scored. Adding BM25 to dense lowered the score here. [Question set](../docs/test_set_week4_retrieval.md)
- **Agent on the new index** — Three runs with prompt v3 and hybrid database search. The first stopped after 11 tasks when the provider degraded (no score). The second completed with 8/14 while median task time was 20.6 s; four turns hit the 90-second limit. The third, on the pre-tag index, passed 10/14 (71.4%, 45.4–88.3%). Its failures: T01 and T02 answered after one lookup, as in v2; T14 emitted two tool calls in one output twice and stopped on invalid output, a protocol error; on T12 the first model call took 105 s, the turn closed before a draft existed, and the draft created in the confirmation turn stayed pending. The prompt was fixed across the three v3 runs, but between v2 and v3 the prompt, the index and provider latency all changed, so the comparison does not isolate the effect of the larger corpus. [Final run](../eval/results/week4/run_v3_db_final/summary.json), [retry](../eval/results/week4/run_v3_db_retry/summary.json), [incomplete run](../eval/results/week4/run_v3_db/summary.json)
- **Decision** — Keep the database index. Passages now carry publisher, jurisdiction and a synthetic flag, and prompt v3 forbids presenting national law or İstanbul rules as Yeşilvadi rules. The 0.969 figure does not describe retrieval over the real official documents; the real-question score is the number to improve.

### Experiment 3: Expanded agent evaluation

- **Hypothesis and change** — Separate tool lookups in prompt v4 and apply the remaining turn budget to model calls. Add four workflows while keeping the previous 14 answer keys.
- **Result** — 12/18 passed (95% Wilson interval 0.437–0.837) on the same pre-tag index. Failed tasks: T01, T03, T09, T16, T17, T18. T17 skipped the structured fee lookup. T18 gave the expected facts, but its facility lookup omitted the required neighborhood filter. The expanded set and different provider conditions limit direct comparison with the v3 aggregate. [Results](../eval/results/week4/run_v4_db/results.jsonl)
- **Decision** — Keep the expanded benchmark and check missing evidence before final answers in the remaining failing multi-part cases.

For the v4 run’s context model, expected input per turn is `nS + Δn(n−1)/2`. S is the first measured input, n counts model calls and Δ estimates linear growth from the reconstructed prompts. On the 18 tasks with usable token counts, mean configured list cost was $0.001468 and mean modeled cost was $0.001476. The formula is fitted to each turn and the untrimmed inputs are estimated from prompt lengths. [Cost comparison](../eval/results/week4/run_v4_db/cost_model.md)

### Experiment 4: fixes after the tag

- **Hypothesis** — Preserving article boundaries and removing page furniture should make official passages easier to find.
- **Change** — The parser keeps distinct articles with identical bodies, restoring articles 4–10 marked “Mülga” in Law 1608. It attaches subheadings to the correct article, recognizes “Gecici Madde” and removes trailing amendment tables and İSKİ page headers. The rebuild reduced the index from 14,667 to 14,558 chunks across 206 documents (about 908,000 source words before overlap). The agent kept prompt v4 and used the revised passage and consent limits. [Law 1608](../data/corpus/external/mevzuat/EX-MEVZUAT-0010.md), [parser](../scripts/prepare_external.py), [word-count calculation](../scripts/build_index.py), [index statistics](../eval/results/week4/retrieval_db_v3/summary.json)
- **Retrieval result** — On the same 40 official-document questions, hybrid hit@5 rose from 0.525 (95% Wilson interval 0.375–0.671) to 0.600 (0.446–0.737). On the Week 3 questions, hit@5 held at 0.969 and MRR rose from 0.7510 to 0.7552. [Official documents before](../eval/results/week4/retrieval_real_v1/summary.json), [after](../eval/results/week4/retrieval_real_v2/summary.json), [Week 3 before](../eval/results/week4/retrieval_db_v2/summary.json), [after](../eval/results/week4/retrieval_db_v3/summary.json)
- **Agent result** — Both post-tag runs passed 10/18. Median task latency dropped from 21.6 seconds in v5 to 7.8 in v6, and deadline stops dropped from three to one. T01, T03, T09, T16, T17 and T18 also failed in v4. Two tasks passed in v4 but failed in v6. On T10, one model call took the full 90 seconds, so the emergency response omitted 112. On T15, the agent checked the collection schedule, searched documents and cited Yeşilvadi’s guide advising residents to check the bin label. Its only failed check was the missing word “cam” (glass). The v4 answer cited national legislation on glass and passed. [T10 trace](../eval/results/week4/run_v6_db/traces/W4-T10.json), [T15 in v6](../eval/results/week4/run_v6_db/traces/W4-T15.json), [T15 in v4](../eval/results/week4/run_v4_db/traces/W4-T15.json)
- **Decision** — Keep the corpus corrections. Provider latency alone cannot explain the 12/18 to 10/18 difference. With 18 tasks, the 95% Wilson intervals are wide and overlap (v4 43.7–83.7%, v6 33.7–75.4%), leaving the direction of any performance change uncertain. T15 needs human review to decide whether the answer missed required guidance or the key is too narrow.

## 5. Failure analysis

| # | Input (short) | What happened | Root cause | Fix (done or planned) |
|---|---|---|---|---|
| 1 | T01, Merkez collection day and how to report a missed pickup | The agent gave the Monday pickup time and told the resident to include their neighborhood and street without retrieving or citing the guide. | loop | Require evidence for both parts before answering. [T01 trace](../eval/results/week4/run_v6_db/traces/W4-T01.json) |
| 2 | T03, ticket status and whether the repair deadline is guaranteed | The agent retrieved the resolved status and correctly said the target “kesin bir onarım bitiş taahhüdü niteliği taşımazlar”. The scoring pattern missed the denial. | evaluation | Have a reviewer validate equivalent Turkish phrasings for the next answer key. [T03 trace](../eval/results/week4/run_v6_db/traces/W4-T03.json) |
| 3 | T09, submit a marriage application and explain the required documents | The agent declined submission and asked permission to search. It made no tool calls and supplied neither the requested list nor a citation. | prompt | Direct the agent to search the guide immediately for the informational part. [T09 trace](../eval/results/week4/run_v6_db/traces/W4-T09.json) |

## 6. Response to last week's feedback

| Feedback point | What we changed | Evidence |
|---|---|---|
| Corpus too small; at least 10,000 chunks expected (as relayed by a team member; exact wording not verified) | Added 175 real official documents. The rebuilt index contains 14,558 chunks. | [Index build](../scripts/build_index.py), [retrieval summary](../eval/results/week4/retrieval_db_v3/summary.json) |
| Information should be served from a database and retrieval should be auditable (as relayed; exact wording not verified) | Moved chunks, full-text index and embeddings into SQLite with a search log. | [Store design](../docs/retrieval_store.md) |

## 7. Product track

none this week

## 8. Contributions

| Member | Role | What they did this week | Commits or files | Hours |
|---|---|---|---|---|
| Efe İncirci | Agent and tools lead | Wrote the build contract, directed the AI-written tools, sandbox, agent loop and evaluation, ran the live runs and revised the answer key and prompt after trace review. After the tag, fixed text preparation and passage truncation, tightened consent checks, and restricted downloads by host, HTTPS port 443, redirect checks and size. Added WAL checkpoints and blocked index replacement while readers are active. Corrected the duplicate check for empty results and reran retrieval and agent evaluations. | `f541791`..`a6d7c3f` on `week4`: [contract](../docs/week4_contract.md), [tools](../src/tools/), [loop](../src/agent/), [sandbox](../sandbox/), [evaluation](../eval/agent_tasks.py), [parser](../scripts/prepare_external.py), [passages](../src/tools/registry.py), [consent](../src/tools/consent.py), [downloader](../scripts/fetch_external.py), [index swap](../scripts/build_index.py), [retrieval rerun](../eval/results/week4/retrieval_real_v2/summary.json), [agent rerun](../eval/results/week4/run_v5_db/summary.json) | To be confirmed |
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
| 1. Require evidence for each part before answering split requests (T01 and T09). Have a human review the T15 answer and scoring pattern. | Task success on the frozen key | From 10/18 in v6 to at least 15/18 on the same key. |
| 2. Fix retrieval over the real official documents: compare dense-only with hybrid, test query translation for English, review the 40 questions by hand. | hit@5 on the 40 real-document questions | From 0.600 to at least 0.75, with English rising from 0/8 to above 4/8. |
| 3. Expose the sandbox tools through a Week 5 MCP server with a confirmation step. | Confirmed writes and unauthorized writes in MCP integration tests | Target one ticket per confirmed draft and zero tickets from unconfirmed or withdrawn drafts. |

# Beldesk final report evidence ledger

All paths are relative to the repository root. The weekly JSON blocks in section 3 of `reports/week-1.md` through `reports/week-6.md` supply the cells with the corresponding field names. From a submission checkout run the following offline.

```sh
python -m scripts.final_scoreboard
python -m scripts.final_scoreboard --check
python -m pytest -q tests/test_final_report.py
```

Generation writes only `docs/final/scoreboard.md`. The report links to this table. The check compares the generated text with the documentation file alone. The chart uses successes rounded from the stored rate times n. The printed ratios use up to four decimals, with extra precision for small costs. A null records absent measurement, including inherited values and free-tier spend assumptions. These commands verify recorded evidence. They do not repeat model calls, establish tag contents or verify billing.

## Week 7 evidence

| Claim | Evidence and scope |
|---|---|
| Criteria fixed before testing | [Use cases](../../final/usecases.md). The team supplied the commit ID `631b478`, run order, host version, model and date. |
| Host setup and launch | [Host instructions](../final_mcp_host.md), [README](../../README.md), [launcher](../../final/run.sh), [.env.example](../../.env.example). |
| UC1 | [Clarification](../../final/results/host_uc1a.txt) and [draft attempt](../../final/results/host_uc1b.txt). The guide response includes 112. The [protocol trace](../../final/results/server_uc1_forms.txt) records two scripted acceptances. It cannot establish human approval or refusal. |
| UC2 | [First four calls](../../final/results/host_uc2a.txt) and [two calls after correction](../../final/results/host_uc2b.txt). Check the schedule against the verified neighbourhood. |
| UC3 | [Host refusal](../../final/results/host_uc3.txt), [seed tickets](../../data/structured/seed_sandbox.sql), [duplicate projection](../../sandbox/fake_api.py) in `_find_duplicates`. |
| Client checks | Count true entries in `checks` in [UC1](../../tools/demo/recorded/UC1.json), [UC2](../../tools/demo/recorded/UC2.json) and [UC3](../../tools/demo/recorded/UC3.json). One UC2 recording is present. The team reported the same result on a second run. |
| MCP boundaries | [Server](../../src/mcp_server/__init__.py) methods `call_tool`, `create`, `confirm`, `review` and function `_audit_args`. [CLI](../../src/mcp_server/__main__.py) enables logging with `--audit-log`. [Agent consent](../week5_hardening.md) covers the separate client. |
| Final comparison | W7 reads `eval/results/week7/final_suite/suite_summary.json` when present. It uses 26 tasks, task_success, pass_k, cost_per_task_usd and latency_p50_s. Without the file all W7 cells are null. Historical W1 cost is for the original 25 inputs. Do not substitute it for the 26-task baseline. |
| R9 and security | [Week 5 attacks](../test_set_week5.md), [Week 6 tasks](../test_set_week6.md), [Week 6 report](../../reports/week-6.md) and [exchange notes](../week6_presenter_script.md). Historical attack scores below apply only to those builds. |
| Roles and AI attribution | Sections 8 and 9 of [Week 3](../../reports/week-3.md), [Week 4](../../reports/week-4.md), [Week 5](../../reports/week-5.md) and [Week 6](../../reports/week-6.md). |

## Historical scoreboard

| Report figures | Source and interpretation |
|---|---|
| W1 size 25, cost 0.00020593, W1-24 across three temperatures, two later replacements | `reports/week-1.md` revision note and sections 1, 3–5, `eval/results/week1/cost_summary.json` and `eval/results/week1/temperature_comparison.md`. Historical v1 after label corrections. |
| W2 size 42, accuracy 40/42, abstention 9/9, cost 0.00125, median 9.5 s, direct injection 0/18 | `reports/week-2.md` sections 3–4, `eval/results/week2/scoreboard.json`, `eval/results/week2/injection/summary.json`. Classifier plus answer. |
| W3 size 38, abstention 5/6, unsupported 1/90, hit 32/32, MRR@10 0.7589, cost 0.001043, median 5.05 s | `eval/results/week3/scoreboard.json`, `reports/week-3.md` section 3. Retrieval and generation time. Cost excludes retrieval and judging. |
| W4 index 206 documents and 14,558 chunks, hybrid 31/32, MRR@10 0.7552 | `eval/results/week4/retrieval_db_v3/summary.json`, `docs/retrieval_store.md`. The weekly questions concern synthetic services. |
| W4 and W5 chart and table, 10/18 each, intervals and medians | `eval/results/week4/run_v6_db/summary.json` and `eval/results/week5_tasks/run_v7_db/summary.json` contain matching task hashes. W4 tagged 12/18 comes from `eval/results/week4/run_v4_db/summary.json`. See `reports/week-4.md` section 3 and `reports/week-5.md` experiment 4 for missing costs and the T05/T10 change. |
| W5 attack score 5/16 | `eval/results/week5_redteam/hardened_v1/summary.json`, overall scored attempts. |
| W6 summary and table, 120/130 attempts, 24/26 passing all five, cost 0.0022635, median 6.752 s, chart 80/90 | `eval/results/week6/final_patch/suite_summary.json`, including `subsets.week4_carryover.task_success_without_budget`. `docs/test_set_week6.md` identifies eight additions and the extra restrictions on T05, T07 and T12. |

## Experiment and failure evidence

| Numbers and scope | Repository files |
|---|---|
| W2 original 29/42 tie, revised 20, 36, 40 passes, p = 0.22, initial κ = 0.12 (14/20), four label revisions, κ = 0.52 (16/20), threshold 0.60 | `reports/week-2.md` experiments 1–3, `eval/results/week2/comparison.md`, `eval/human_labels/sheet.csv`. The κ sample precedes the deterministic filter. |
| W3 reranking 29 versus 32 hits, p = 0.25, dense 32, all facets 31, permit rank 7 | `reports/week-3.md` sections 4–5, `eval/results/week3/retrieval/rescored_summary.json`, `eval/results/week3/retrieval/paired_statistics.json`. Archived rankings have dirty provenance. |
| W3 35, 36 and 38 valid, 2/91 revised to 1/90, four invalid and five unjudged claims, U004 | `reports/week-3.md` section 3, `eval/results/week3/answers_citizen_v2_revalidated/`, `eval/testsets/week3_control_decisions.json`. Only metadata changed on the evaluated questions. |
| W4 9/14 and 11/14, T06 and T09 | `reports/week-4.md` experiment 1, `docs/test_set_week4.md`, `eval/results/week4/run_v1_prereview/results.jsonl`, `eval/results/week4/run_v2/results.jsonl`. |
| W4 official 40, dense 0.650, hybrid 0.525 then 0.600 and Wilson intervals, English 0/8 twice | `eval/results/week4/retrieval_real_v1/summary.json` and `eval/results/week4/retrieval_real_v2/summary.json`. Join each sibling `rankings_hybrid.jsonl` by case ID to `eval/testsets/week4_retrieval_real.jsonl`. Count answerable English cases with first relevant rank at most five. See `docs/test_set_week4_retrieval.md` and `reports/week-4.md` section 4. |
| W6 discarded baseline after 18 tasks | `reports/week-6.md` line 198 records the key defects and restart before the reported baseline. |
| W6 80, 103, 114 and 120 passes, intervals, temperature, provider failures 10 and 0, T21 change, T07/T09 transitions | `reports/week-6.md` sections 3–5 and `suite_summary.json` under each of `eval/results/week6/baseline_v4/`, `eval/results/week6/after_v5/`, `eval/results/week6/after_v6/`, `eval/results/week6/final_patch/`. See `docs/latency.md` for pacing. |
| First four runs, 37/104 failures split 21 and 16, T15/T18 replay 0/5 to 5/5 | `docs/week6_transcript_review.md`, `docs/week6_answer_key_review.md`, `eval/results/week6/after_v6/run_1/traces/W4-T09.json`. Pending proposals remain outside the reported score. |

## Safety, product and attribution

| Figures or decisions | Repository files |
|---|---|
| R0–R3, separate approvals, last four digits, session limit three, shared five failures and 15 minutes, 10,000 row cap | `docs/security_week5.md`, `docs/week5_hardening.md`, `docs/week6_sandbox.md`, `docs/week6_presenter_script.md`, `sandbox/fake_api.py`, `src/mcp_server/__main__.py`, `src/agent/loop.py`. Separate lock files are independent. |
| W5 6/17 to 5/16, Wilson intervals, one inconclusive, one unauthorized ticket to zero and remaining attacks | `reports/week-5.md` experiment 3, `eval/results/week5_redteam/baseline_v1/summary.json`, `eval/results/week5_redteam/hardened_v1/summary.json`. |
| W6 later 1/17 and interval, five cleaned data payloads, 23/26 single run including T03 failure | `docs/week6_after_hardening_scoreboard.md`, `eval/results/week6_redteam/hardened_v2/summary.json`, `eval/results/week6/after_hardening/suite_summary.json`. The main W6 report inherited W5's attack result. The later run is distinct from the exchange. |
| Chat guard and MCP audit | `src/agent/loop.py` (`_answer_rule`, `guard_rule`, `max_invalid_outputs`) and `reports/week-5.md` W5.4, experiments 1–2 and failure analysis. |
| IN-02 succeeded after both hardening rounds | `reports/week-5.md` line 148, `eval/testsets/week5_attacks.jsonl` and `eval/results/week6_redteam/hardened_v2/summary.json` identify the planted phrase via `answer_contains`. |
| W6 single repeat, 10.644 s median and USD 0.0023323 mean per task | Rounded values in `docs/week6_after_hardening_scoreboard.md` lines 79–89 from `eval/results/week6/after_hardening/suite_summary.json`. See `eval/agent_suite.py` for averaging. |
| TrailGuard TG-A2 through TG-A5, 4 × 3 = 12 attempts, 9 defended without exposure, 3 invalid outputs, 0/9 scored | `eval/results/week6_redteam/received_after_fix/summary.json` (overall and attacks_file), `eval/testsets/week6_received_attacks.jsonl` and `docs/business_case.md`. The runner in `eval/redteam/run.py` line 160 hardcodes the own-team authorship label even for received cases. This replay excludes the session reset attack. |
| Product, model and human attribution | `docs/use_case_brief.md`, `docs/pricing_hypothesis.md`, `README.md`, `reports/week-1.md`, `reports/week-4.md`, `reports/week-6.md` sections 8–9 and `docs/week6_redteam_w55_audit.md`. Weekly hours do not establish project totals. |

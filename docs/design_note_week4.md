# Week 4 design note

Beldesk serves the fictional Yeşilvadi Municipality. The Week 3 route handles requests whose next step is known after classification. The Week 4 agent chooses tools when its next step depends on a citizen's reply or a tool result.

| Feature | Type | Why | Evidence |
|---|---|---|---|
| Request classification | single call | One structured prediction supplies intent, language and complaint fields. Schema validation and bounded retries handle failures. | `src/classifier/classify.py` |
| Source-cited document answer | workflow | Retrieve permitted passages → generate claims from those passages → validate citations and quoted evidence. Every question on this route follows the same sequence. | `src/rag/pipeline.py`, `src/rag/answer.py` |
| Emergency redirection and out-of-scope refusal | code rule | On the fixed route, a validated emergency intent without a secondary field complaint selects the 112 message. An out-of-scope intent selects the refusal. Both return immediately in the citizen's language. | `src/rag/pipeline.py` |
| Ticket status | agent | The agent can ask for the ticket ID and phone suffix. The lookup tool checks both and returns either authorized details or an error the agent can explain. | `prompts/agent/v4.md`, `src/tools/beldesk.py` |
| City data lookup | agent | The question determines the dataset and filters. A tool hint lets the agent correct an invalid filter or ask for the neighborhood. | `src/tools/beldesk.py`, `src/agent/loop.py` |
| Combined document and data question | agent | A waste schedule supplies the collection day. A public guide supplies what to include in a missed-collection report. The agent must gather both before answering. | `prompts/agent/v4.md`, `docs/test_set_week4.md` |
| Field fault report | agent | Across turns, gather missing details, prepare a draft, show the summary and duplicate count, then request confirmation. A successful sandbox confirmation supplies the ticket ID. | `prompts/agent/v4.md`, `sandbox/fake_api.py` |
| Consent and withdrawal | code rule | Confirmation requires a session draft from an earlier turn and explicit approval in the current citizen message. Refusal takes precedence and cancels pending drafts before the model runs. | `src/tools/beldesk.py`, `src/tools/consent.py`, `src/agent/loop.py` |
| Limit messages | code rule | The loop applies the remaining turn budget to Gemini requests, pacing and retries. It reports the stopping reason and sandbox ticket state in the citizen’s language. | `src/agent/loop.py`, `config/agent.json` |

## Why not an agent everywhere?

Across 14 live v2 tasks, the loop averaged 2.43 model steps per task and used 54,343 input tokens and 2,367 output tokens in total. Mean list-price cost was approximately $0.001224 per task. Each new step sends the instructions and conversation context again. Fixed routes make the order of work predictable. For writes, code checks consent and the sandbox commits the ticket and audit events atomically. Evidence: `eval/results/week4/run_v2/summary.json`, `src/agent/context.py`, `sandbox/fake_api.py`.

## Model protocol

Each model step emits one JSON object requesting a tool or giving a final answer. All repository providers share the same generation interface, so a scripted provider can replay actions offline. This avoids provider-specific native function calling. The trade-off is local parsing, schema validation and recovery from malformed output, which can consume another step. Evidence: `src/agent/loop.py`, `src/tools/registry.py`, `eval/agent_tasks.py`.

## Known gaps

- The agent and fixed route still have separate entry points. Early agent runs used lexical search. The later database evaluations use hybrid SQLite retrieval with local embeddings and a reranker when the model weights are available. See `eval/agent_tasks.py`, `docs/retrieval_store.md` and `eval/results/week4/run_v3_db_final/summary.json`.
- Context trimming never triggered in the live v2 run. The v3 database traces recorded trimming. Token savings compare observed usage with a character-scaled estimate for the untrimmed prompt.
- Consent keywords can misread quoted or conditional approval. The final-answer guard checks ticket references, so “your ticket was created” without an ID can pass. See `src/tools/consent.py` and `src/agent/loop.py`.
- All three v2 failures ended multi-part requests early. T01 skipped the guide, T02 skipped the fee lookup and T09 declined to submit an application without explaining the required documents. See `eval/results/week4/run_v2/results.jsonl` and `docs/test_set_week4.md`.

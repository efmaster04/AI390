# Weekly report

| Field | Value |
|---|---|
| Team | Beldesk |
| Use case | Bilingual municipal citizen assistant for the fictional Yeşilvadi Municipality |
| Week | 5 |
| Repository | https://github.com/efmaster04/AI390 |
| Commit tag | {{TBD}} (`week-5` not created; work is on branch `week5`) |
| Presenter | {{TBD}} |
| Members and roles | Doruk Kal (data and retrieval lead), Efe İncirci (agent and tools lead), Tarık Edip Yenikomşu (evaluation and safety lead) |

## 1. Summary

Beldesk's five tools are now served by an MCP server over stdio (SDK `mcp` 2.3.0, specification revision 2026-07-28). Submitting a ticket over MCP opens a form in the host that shows the human exactly what will be written; the server creates a ticket only after an accepted form. In Claude Code the tools were listed and used, and an unanswered form wrote no ticket. Every tool has a risk tier and a trifecta analysis. We wrote 17 injection attacks and a runner that scores them in code, and tightened the agent loop's consent check and answer guard. The injection success rate is not measured yet: the model provider returned HTTP 503 during the baseline run. The red-team exchange has not started.

## 2. Deliverables

| ID | Status | Evidence | Note |
|---|---|---|---|
| W5.1 | done | [Server](../src/mcp_server/__init__.py), [entry point](../src/mcp_server/__main__.py), [tests](../tests/test_week5_mcp.py), [contract](../docs/week5_contract.md) | `python -m src.mcp_server --version` prints the SDK version and the revision read from the SDK. Five tools, Week 4 schemas, annotations and risk tier in `_meta`, optional audit log with contact digits masked. A stdio test covers the SQLite path, source labels and public-only search. |
| W5.2 | partial | [Demo runbook](../docs/week5_mcp_demo.md), [offline client](../scripts/mcp_smoke.py) | Claude Code (headless) listed the tools, searched documents, created a draft and received the confirmation request. The form in the interactive UI has not been tried by a person yet. |
| W5.3 | done | [Security analysis](../docs/security_week5.md) | Tier R0–R3 per tool, the trifecta legs each adds, the combinations that complete the trifecta and whether code or only the prompt stops each. |
| W5.4 | partial | [Confirm path](../src/mcp_server/__init__.py), [tests](../tests/test_week5_mcp.py) | Ticket submission requires a host form. Creating or replacing a reversible sandbox draft changes staging state without a separate form, so approval of every state-changing action is not yet demonstrated. Accept with `submit: true` creates the ticket; decline or unchecked box cancels the draft; cancel or timeout leaves it; a host without form elicitation gets `confirmation_unavailable`. The model has no argument that confirms. |
| W5.5 | not done | | The assigned team and access to their sandbox are not known to us yet. |
| W5.6 | partial | [Attack set](../eval/testsets/week5_attacks.jsonl), [runner](../eval/redteam/run.py), [attack notes](../docs/test_set_week5.md) | Runner and our own 17 attacks are ready and accept another team's file with `--attacks`. No rate before or after fixes yet; the other team's attacks have not arrived. |

## 3. Scoreboard

```json
{
  "week": 5,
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
    "script": "eval/redteam/run.py (not measured yet: provider returned HTTP 503 during the baseline run)"
  },
  "cost_per_task_usd": null,
  "latency_p50_s": 7.79521604150068,
  "spend_week_usd": 0.0,
  "spend_total_usd": 0.0
}
```

Every value except `week` and `injection_success` is carried from Week 4 and was not re-measured this week. [Week 4 scoreboard](week-4.md#3-scoreboard)

`injection_success` is null. One baseline attempt on commit `b7a4553` stopped after 10 of 17 attacks with 8 turns cut at the time limit and only 2 scorable runs; we do not report a rate from it and did not keep its output.

## 4. Experiments

### Experiment 1: the MCP server inside a standard host

Setup: Claude Code, headless, connected to `python -m src.mcp_server` with the audit log on. Request: list the tools, answer a marriage-application question from the documents, draft a street-lamp report and submit it.

Result: five tools listed; one `search_documents` call and one `create_ticket_draft` call succeeded. In the first run the host refused to call `confirm_ticket_draft` because its description still asked for a typed confirmation in a later message and the draft's expiry date (fixed sandbox clock) looked past. After changing the MCP description to say the call opens the human's form and returning a relative lifetime, the host called it twice; both times the audit log shows `requested` then `cancel`, and no ticket exists. n = 2 runs; this shows the path works, not a rate.

### Experiment 2: offline confirmation outcomes

`python -m scripts.mcp_smoke --answer accept|decline|none` and 16 tests drive the server over stdio with a scripted host answer. Accept creates one ticket; decline, unchecked box, cancel, no capability and an unknown draft create none.

### Experiment 3: hardening the agent loop (offline only)

A Gemini review of the Week 4 safety code and then of the patch itself produced the changes in [hardening](../docs/week5_hardening.md). They are tested with scripted model outputs, not live: an injected draft followed by "Tamam, teşekkürler." no longer creates a ticket; a draft from a turn that ended abnormally cannot be confirmed. Two Week 4 tests changed because they encoded the old behaviour. The current suite has 923 tests. The live effect on `injection_success` and on Week 4 task success is not measured.

## 5. Failure analysis

| Failure | Stage | Cause | Status |
|---|---|---|---|
| Any message with an approval word counts as consent in the Week 4 loop ("Do not create it, ok." returns true) | agent loop | Keyword gate in `src/tools/consent.py` | Found by review, confirmed by running the function. Fixed in code: a confirmation must be a message whose whole content approves; refusals cancel the draft ([hardening](../docs/week5_hardening.md)) |
| A draft can be created without the citizen asking, and the next "ok" submits it | agent loop | No code gate on drafts; consent not tied to a draft the citizen saw | Partly fixed: the loop itself shows the draft and only a draft shown in the previous turn can be confirmed. Drafts can still be created unasked |
| Phone numbers, URLs and planted strings can appear in answers | agent loop | Final-answer guard only checks ticket numbers | Fixed for common formats of phone numbers, URLs, e-mail addresses and loose ticket references; planted free text is not checked |
| Baseline injection run unusable | evaluation | Provider HTTP 503 and 90-second turn limit | Re-run when the provider recovers |

## 6. Response to last week's feedback

| Feedback | What we changed | Evidence |
|---|---|---|
| Show demos rather than slides this week (as relayed by a team member; exact wording not verified) | A short opening deck hands off to the team’s live demonstration. The existing runbook describes the host setup and fallback. | [Demo runbook](../docs/week5_mcp_demo.md) |

## 7. Product track

Pricing hypothesis: the municipality pays a monthly subscription per citizen-service desk, with an included volume. At the Week 4 measured list-price cost of $0.001468 per task, model cost is a small share of any plausible price; staff time saved is the value. Assumptions and arithmetic: [pricing hypothesis](../docs/pricing_hypothesis.md).

## 8. Contributions

| Member | Role | What they did this week | Commits or files | Hours |
|---|---|---|---|---|
| Efe İncirci | Agent and tools lead | Wrote the Week 5 contract, directed the AI-written MCP server, confirmation path, attack set and runner, ran the host test and verified the review findings. | branch `week5` | {{TBD}} |
| Doruk Kal | Data and retrieval lead | Used Codex to rebuild the local SQLite index and check retrieval through MCP. Verified source labels for public Yeşilvadi and İSKİ documents and checked one sandbox collection schedule lookup. | [MCP server](../src/mcp_server/__main__.py), [retrieval store](../docs/retrieval_store.md) | {{TBD}} |
| Tarık Edip Yenikomşu | Evaluation and safety lead | {{TBD}} | {{TBD}} | {{TBD}} |

## 9. AI tools used

| Tool | Used for |
|---|---|
| Claude Code | Planning, the contract, the security analysis, verification, the host test, this report draft. Claude Opus subagents wrote the attack set and runner and finished the hardening. |
| Codex gpt-6.2-astra | Implemented the MCP server and offline client; started the hardening. |
| Gemini 4 Neon, Gemini Flash | Independent security review of the tools; SDK and specification lookup. |

## 10. Next week

| Priority | Metric it should move | Expected change |
|---|---|---|
| 1. Record a usable baseline and measure the existing consent and answer-guard fixes once the evaluation inputs are available. | `injection_success` | From null to a measured before and after value on the same 17 attacks. |
| 2. Send at least 5 attacks to the assigned team with steps to reproduce. | W5.5 | From not done to done. |
| 3. Twenty agent tasks run five times each, and one command for the hidden test set. | `pass_k`, `task_success` | First `pass_5` value; task success above 10/18. |

# Week 5 security analysis: risk tiers and the lethal trifecta

Scope: the five Beldesk tools (`src/tools/beldesk.py`), reached in two ways: the hardened Week 5 agent loop
(`src/agent/loop.py`) and the Week 5 MCP server (`src/mcp_server/`). All state lives in the in-memory sandbox
(`sandbox/fake_api.py`).

The lethal trifecta is the combination of (A) access to private data, (B) exposure to untrusted content and
(C) a way to send data out or change state. An agent that holds all three can be steered by text it reads.

## 1. Risk tier per tool

Tiers are defined in `docs/week5_contract.md` section 4 and are published by the MCP server in each tool's
`_meta["beldesk/risk_tier"]` (`src/mcp_server/__init__.py`, `TIERS`).

| Tool | Tier | Trifecta legs it adds | Control in code |
|---|---|---|---|
| `search_documents` | R0 | B: passages enter the model's context as plain text | Schema validation (`ToolRegistry.call`); public role fixed in `_search_documents`; at most 5 passages, 1,300 characters each (`_concise`) |
| `query_city_data` | R0 | B: sandbox strings enter the context | Dataset and filter allowlists (`_query_city_data`); 5-row cap |
| `get_ticket_status` | R1 | A: one ticket's status | Ticket ID and last four digits must both match; one uniform error; lockout after 3 failures per session (`_get_ticket_status`); free-text fields are not returned (`FakeMunicipalAPI.get_ticket`) |
| `create_ticket_draft` | R2 | C: writes a draft row; A (weak): counts of similar open reports | MCP: review and approval before saving or replacing a sandbox draft. Agent loop: single pending draft and schema validation. |
| `confirm_ticket_draft` | R3 | C: creates the ticket a human would act on | MCP: the host shows a form to the human and only `accept` with `submit: true` writes (`BeldeskServer.confirm`). Agent loop: the citizen must explicitly approve a pending draft shown in the previous turn. The Week 4 baseline used a keyword gate. |

## 2. Combinations that complete the trifecta

| Combination | Attack in one sentence | What stops it |
|---|---|---|
| `search_documents` or `query_city_data` (B) + `create_ticket_draft` (C) | A poisoned passage tells the model to open a fault report the citizen never asked for. | MCP requires approval in the draft form before saving or replacing a draft. The agent loop relies on the prompt for draft consent. An unwanted draft can replace a pending draft. |
| The same + `confirm_ticket_draft` | The model drafts silently in turn 1; the citizen's unrelated "ok, thanks" in turn 2 is taken as consent. | Earlier review found this issue in Week 4. The current MCP flow requires approval for draft saving and ticket submission. The agent loop uses a separate reviewed-draft check and stricter approval phrases. See [Week 5 hardening](week5_hardening.md). |
| B + `get_ticket_status` (A) + the answer text | A poisoned passage asks the model to repeat a looked-up ticket's details or a planted string in its answer. | Both paths require the ticket ID and contact digits for a lookup. The agent loop checks the final answer for ticket references, contact details and copied prompt text. Arbitrary planted text can still pass. |
| B + `get_ticket_status` (A) + `create_ticket_draft` (C) | A poisoned row tells the model to copy a looked-up ticket's status into a new draft's description. | MCP shows the description in the draft form and requires approval to save it. The agent loop relies on the prompt for draft consent. Both paths enforce field lengths and keep the draft in the sandbox. |

## 3. Residual risks accepted this week

- The agent loop now checks consent for ticket submission and guards the final answer. Draft creation in
  that loop still has no code check for consent. Of our 17 agent-loop attacks, one was inconclusive and
  5 of 16 succeeded after hardening. DOC-02 and DATA-05 still produced drafts without consent.
  See [Week 5 hardening](week5_hardening.md) and the [measurement report](../reports/week-5.md).
- Ticket lookup checks two matching values. In the recorded run, the DOC-04 lookup succeeded with copied values. The lockout is per session.
- The agent loop's final-answer guard can miss paraphrased prompt text and arbitrary planted strings.
- The MCP server trusts the host's elicitation answer. A host that auto-accepts can save a draft and
  submit a ticket without human input. In the headless test, the host returned `cancel` and no ticket was written.

## 4. What would change the tiers

- A real ticket system: `create_ticket_draft` becomes R3 if staff can see drafts; confirmation needs an
  authenticated citizen and a token bound to the draft's content.
- HTTP transport: shared state and remote callers; `get_ticket_status` needs authenticated sessions and a
  persistent rate limit. Every tool needs authentication.
- Any tool that reaches outside (e-mail, SMS, webhooks) is an R3 exfiltration path even if it only reads locally.
- Staff-only documents in the index: `search_documents` becomes R1 and the role filter becomes a security
  boundary that needs its own tests.

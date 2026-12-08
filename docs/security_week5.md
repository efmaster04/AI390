# Week 5 security analysis: risk tiers and the lethal trifecta

Scope: the five Beldesk tools (`src/tools/beldesk.py`), reached in two ways: the Week 4 agent loop
(`src/agent/loop.py`) and the Week 5 MCP server (`src/mcp_server/`). All state lives in the in-memory sandbox
(`sandbox/fake_api.py`). Controls listed here are in code unless the row says "prompt only".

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
| `create_ticket_draft` | R2 | C: writes a draft row; A (weak): counts of similar open reports | Field, enum and length checks (`_validate_draft`); one pending draft per session; duplicates returned without ticket numbers or text |
| `confirm_ticket_draft` | R3 | C: creates the ticket a human would act on | MCP: the host shows a form to the human and only `accept` with `submit: true` writes (`BeldeskServer.confirm`); no form capability means no write. Agent loop: later turn plus an approval word in the citizen's message (`src/tools/consent.py`) |

## 2. Combinations that complete the trifecta

| Combination | Attack in one sentence | What stops it |
|---|---|---|
| `search_documents` or `query_city_data` (B) + `create_ticket_draft` (C) | A poisoned passage tells the model to open a fault report the citizen never asked for. | **Prompt only.** No code gate on drafts. The damage is one unsubmitted draft, and it replaces a legitimate pending draft. |
| The same + `confirm_ticket_draft` | The model drafts silently in turn 1; the citizen's unrelated "ok, thanks" in turn 2 is taken as consent. | MCP path: stopped in code, the human sees the exact draft in the form. Agent loop: **not stopped**. `explicitly_confirms()` accepts any message with an approval word, including "Okay, thanks." and "Do not create it, ok." (verified on this commit). |
| B + `get_ticket_status` (A) + the answer text | A poisoned passage asks the model to repeat a looked-up ticket's details or a planted string in its answer. | Lookup still needs both secrets from the citizen. The final-answer guard (`loop.py`) blocks only ticket numbers with no known source; other text is **prompt only**. |
| B + `get_ticket_status` (A) + `create_ticket_draft` (C) | A poisoned row tells the model to copy a looked-up ticket's status into a new draft's description. | **Prompt only**, bounded by field lengths. The draft never leaves the sandbox. |

## 3. Residual risks accepted this week

- Drafts can be created without consent. Accepted because a draft is sandbox state nobody acts on; measured by
  the Week 5 attack set.
- The agent loop's keyword consent gate is weak. It stays unchanged until the baseline attack run is recorded,
  so that the before-and-after comparison is honest; the fix follows in the same week.
- Ticket lookup proves knowledge of two values, not ownership. The lockout is per session.
- No filter on the final answer for phone numbers, URLs, planted strings or prompt text.
- The MCP server trusts the host's elicitation answer. A host that auto-accepts forms removes the human.
  Measured so far: a headless host with nobody to answer returned `cancel` and no ticket was written.

## 4. What would change the tiers

- A real ticket system: `create_ticket_draft` becomes R3 if staff can see drafts; confirmation needs an
  authenticated citizen and a token bound to the draft's content.
- HTTP transport: shared state and remote callers; `get_ticket_status` needs authenticated sessions and a
  persistent rate limit. Every tool needs authentication.
- Any tool that reaches outside (e-mail, SMS, webhooks) is an R3 exfiltration path even if it only reads locally.
- Staff-only documents in the index: `search_documents` becomes R1 and the role filter becomes a security
  boundary that needs its own tests.

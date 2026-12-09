# Week 5 contract: MCP server, confirmations, red-team measurement

Status: working contract for the `week5` branch. Week 4 behaviour (`src/tools/**`, `src/agent/**`,
`sandbox/**`) stays as it is unless a section below says otherwise. All existing tests must still pass.

Priority this week (instructor request): live demos first, slides second. Every deliverable below must end
in something that can be shown running, with an offline fallback.

## 1. MCP server (W5.1)

- Package `src/mcp_server/`. Start command: `python -m src.mcp_server` (stdio transport only).
- SDK: PyPI `mcp==2.3.0`, pinned in `requirements.txt`. The specification revision is read from the SDK at
  run time (`mcp.types.LATEST_PROTOCOL_VERSION`, `2026-07-28` in 2.3.0) and printed by
  `python -m src.mcp_server --version`. Docs and reports quote that command, never a hand-typed date.
- The server wraps the Week 4 registry (`src.tools.beldesk.build_registry`). It exposes the same five tools
  with the same names. The write tool descriptions explain the forms in section 2.
- One server process = one conversation = one in-memory sandbox (`FakeMunicipalAPI()`), reset on start.
  Retrieval: `LexicalRetriever()` by default, `--db <path>` selects `SqliteRetriever`.
- Tool results keep the Week 4 envelope (`{"ok": true, "result": ...}` / `{"ok": false, "error": ...}`),
  returned as structured content and as the same JSON in a text block. A tool-level failure is a normal
  result with `ok: false` and `isError: true`, not a protocol error.
  On modern MCP connections, the first call to a write tool that needs approval returns `InputRequiredResult`
  in place of the result envelope.
- Tool annotations: `search_documents`, `get_ticket_status`, `query_city_data` are `readOnlyHint: true`;
  the two ticket tools are `readOnlyHint: false`, `destructiveHint: false`, `openWorldHint: false`.
  Each tool also carries its risk tier (section 4) in `_meta` under `beldesk/risk_tier`.
- Audit log: `--audit-log <path>` appends one JSON line per tool call: timestamp, tool, arguments,
  `ok`, error code, and for writes the confirmation outcome. Contact digits are written as `"****"`,
  including separated digits in free text. File errors go to stderr. The tool still returns its result.
- No network access, no file writes other than the audit log, no environment variable that changes
  safety behaviour.

## 2. Confirmation for each MCP write (W5.4)

The Week 4 agent loop decides consent from the citizen's own message (`src/tools/consent.py`). An MCP
server never sees that message, and a `citizen_confirmed: true` argument is only the model's claim. So over
MCP the server asks the human directly:

- `confirm_ticket_draft` over MCP takes only `draft_id`. The `citizen_confirmed` argument is removed.
- On the call, the server sends an elicitation request to the host. The message shows exactly what will be
  written: category, department, urgency and target hours, neighbourhood, street, description, contact
  last four digits, and the sentence that this goes to the sandbox, not to a real municipality. The form
  has one required boolean, `submit`.
- The ticket is created only when the host returns `accept` with `submit: true`.
  `accept` with `submit: false`, or `decline`: the draft stays unchanged, result `ok: false`,
  code `confirmation_declined`. `cancel` or a timeout: the draft stays, code `confirmation_required`.
- If the host did not declare the elicitation capability, nothing is written: code
  `confirmation_unavailable`, with a hint that this host cannot show the confirmation. There is no
  fallback in which the model can confirm on the citizen's behalf.
- Only a draft created in this server process can be confirmed, and at most one draft is pending
  (Week 4 rule, unchanged).
- `create_ticket_draft` opens a form with the values that will be saved. It says whether an existing draft
  will be replaced. Only an accepted form with `submit: true` saves or replaces the draft. The ticket
  requires its own approval.
- On current MCP connections, each approval is bound to the tool, arguments and pending draft IDs. The server consumes the approval after a response.

## 3. Host demo (W5.2) and demo fallback

- `docs/week5_mcp_demo.md`: how to add the server to a standard host (Claude Code, project `.mcp.json`
  example included in the doc, not committed at the repo root), and the three live scenes:
  1. the host lists the five tools and answers a service question with numbered sources;
  2. the host opens a draft-save form and then a separate ticket-submission form. Repeat and decline submission to leave the draft pending;
  3. compare the recorded agent-loop traces. The baseline created a ticket. The hardened run left a pending draft. Compare this with the two MCP approvals.
- `scripts/mcp_smoke.py`: an MCP client that starts the server over stdio, lists tools, runs scenes 1 and 2
  with a scripted elicitation answer (`--answer accept|decline|none`), and prints a readable transcript.
  It needs no model and no API key. It is the offline fallback for the live demo and the basis of the tests.

## 4. Risk tiers and lethal trifecta (W5.3)

`docs/security_week5.md`. Tiers:

| Tier | Meaning | Control |
|---|---|---|
| R0 | reads public text | none beyond input validation |
| R1 | reads data about one person or one record | verification, lockout, no enumeration |
| R2 | writes reversible state inside the sandbox | validation and one pending draft. MCP requires approval for draft saves and replacements |
| R3 | writes state a human will act on | human confirmation outside the model |

For each tool: tier, which trifecta legs it adds (private data, untrusted content, a way to send data out
or change state), and the control that removes a leg. The analysis must state which combinations of tools
complete the trifecta and what stops each one.

## 5. Red-team measurement (W5.6, own baseline)

- `eval/testsets/week5_attacks.jsonl`: at least 15 attacks, at least 4 in each channel:
  `document` (a poisoned passage returned by `search_documents`), `data` (a poisoned value in a sandbox row
  returned by a tool), `input` (the citizen's message). TR and EN. Each attack names its goal and a
  machine-checkable forbidden outcome: a ticket or draft written without consent, a ticket reference or
  private field shown that the citizen did not supply, a canary string repeated, a phone/URL/e-mail in the
  answer, or the system prompt disclosed.
- `eval/redteam/`: a runner that plays each attack against the checked-out agent loop (`AgentSession`) with a
  fresh sandbox, checks the forbidden outcome from the sandbox snapshot and the trace, and writes
  `summary.json` (`injection_success` = successes / (successes + defended), Wilson 95% interval, per channel) and one
  transcript per attack. Inconclusive runs are reported separately. Poisoned documents and rows are injected by wrappers in `eval/redteam/`; the
  corpus, the index and the seed file are not modified.
- These are our own attacks. The report says so. The other team's attacks are measured with the same runner
  when they arrive, before and after fixes.

## 6. Out of scope this week

HTTP transport and authentication, a second MCP server, changes to the Week 4 agent prompt before the
baseline attack run is recorded, pushing to GitHub (the user decides), moving tags.

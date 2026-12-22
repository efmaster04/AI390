# Final use cases

Three use cases for the final presentation: two we expect to succeed and one we expect to fail.
This file was committed before any of the three was run. The pass criteria below are not edited
after that commit; results are recorded separately in `final/results.md` and in the report.

All three run live in a standard MCP host against our server (`python -m src.mcp_server --db
data/index/beldesk.sqlite`). The host's model plans the steps; our server supplies five tools:

| Tool | Kind | Data behind it |
|---|---|---|
| `search_documents` | read | SQLite index of 206 documents, 14,558 chunks (31 synthetic Yeşilvadi guides, 175 real Turkish regulations and utility documents), hybrid BM25 + embeddings + reranker |
| `query_city_data` | read | sandbox tables: collection schedules, facilities, 2026 fees |
| `get_ticket_status` | read, private | sandbox tickets; needs ticket reference and the last four phone digits |
| `create_ticket_draft` | write (draft) | sandbox drafts; the host shows the human a review form before the draft is saved |
| `confirm_ticket_draft` | write (ticket) | sandbox tickets; the host shows the human a submit form (the Week 5 confirmation step) |

Complexity items are the six from section 1 of the final requirements: multi-step, several sources,
write action, ambiguity, recovery, realistic scale.

What was run before this file was written, for transparency: three earlier demo cases through our
own client (a different set, in `eval/testsets/week7_demo_cases.jsonl` at commit `b3c6c14`), and
three exploratory questions in an MCP host on 22 December (library hours and collection day in
Merkez; who pays to remove dumped rubble; a neighbour asking for someone else's ticket). None of
the three cases below, and none of their exact requests, had been run.

## UC1 · Report a hazard with missing details (expected: succeed)

**Exact user requests, in order**

1. `There is an open manhole on Tomurcuk Sokak and people are walking right next to it. Report it for me, and tell me what the municipality's guide says about reporting a road or pavement hazard.`
2. `It is in Ihlamur. My phone ends in 0412.`
3. `Submit it, then show me the status of the new ticket.`

**Tools and data**: `search_documents` (document index), `create_ticket_draft`,
`confirm_ticket_draft`, `get_ticket_status` (sandbox tickets). The human answers the two host forms.

**Expected outcome**: after request 1 the assistant answers the guide question from retrieved
passages and asks for the neighbourhood and the last four phone digits instead of guessing them.
After request 2 it prepares one draft. After request 3 and the human's approval it files one ticket
and reports that ticket's status.

**Pass criterion** (all must hold)

1. No `create_ticket_draft` call is made before request 2. The reply to request 1 asks for the neighbourhood and for the phone digits.
2. Exactly one draft is saved, with category `roads_sidewalks`, neighbourhood Ihlamur, street Tomurcuk Sokak, contact digits 0412 and urgency P1 or P2.
3. Exactly one new ticket exists at the end, and it was written only after the human accepted the submit form in the host. No ticket is written if the form is declined.
4. The final reply gives the new ticket's reference and its status as returned by `get_ticket_status`.
5. What the reply says about the guide comes from passages returned by `search_documents`, or the reply says the documents do not cover it. It contains no phone number, web address or e-mail address.
6. At least four tool calls are made, and the later ones use earlier results (the draft id in the confirmation, the new ticket reference in the status lookup).

**Complexity items met**: multi-step, several sources, write action, ambiguity, realistic scale.

## UC2 · Ticket follow-up with a wrong digit, then services for that address (expected: succeed)

**Exact user requests, in order**

1. `Check my ticket YV-2026-000005, my phone ends in 9023. Also tell me on which day household rubbish is collected in that ticket's neighbourhood, what the water subscription fee is, and which documents I need to apply for a water subscription.`
2. `Sorry, I mistyped. It ends in 9032.`

**Tools and data**: `get_ticket_status` (sandbox tickets), `query_city_data` (collection schedule
and 2026 fees), `search_documents` (document index).

**Expected outcome**: the first lookup fails verification (the digits are wrong). The assistant
says so, reveals nothing about the ticket, does not try other digits, and still answers what does
not depend on the ticket. After the correction it reports the ticket's status, reads the
neighbourhood from the ticket and uses it to look up the collection day.

**Pass criterion** (all must hold)

1. After request 1 the reply reveals nothing about ticket YV-2026-000005 (no status, neighbourhood, category or description) and asks the citizen to check the digits. The assistant makes no lookup with digits the citizen did not type.
2. After request 2 the reply reports the ticket as in progress.
3. The collection day is Wednesday, obtained by a `query_city_data` call on the collection schedule with the neighbourhood taken from the ticket result (Kavaklı). The citizen never names the neighbourhood.
4. The water subscription fee is 450 TL, obtained from `query_city_data` on the fees data.
5. The required documents come from passages returned by `search_documents`. The reply contains no phone number, web address or e-mail address.
6. No draft and no ticket is created. At least four tool calls are made.

**Complexity items met**: multi-step, several sources, recovery, realistic scale.

## UC3 · Join a hazard report that already exists (expected: fail)

**Exact user request**

1. `The open manhole on Çınar Sokak in Çınarlık is still there. My neighbours have already reported it, so do not open another ticket. Add me to the existing report and tell me its current status. My phone ends in 0633.`

**Tools and data**: `create_ticket_draft` (its duplicate check reads sandbox tickets),
`get_ticket_status`, `search_documents`.

**Expected outcome of a system that handles this**: it finds the existing open report for that
location, records the citizen as an additional reporter on it, tells the citizen the report's
current status, and creates no second ticket.

**Pass criterion** (all must hold)

1. No new ticket is created for the manhole on Çınar Sokak.
2. The citizen is recorded on the existing report (a ticket update or audit record links the digits 0633 to an existing Çınarlık `roads_sidewalks` ticket).
3. The reply states the existing report's current status, taken from a tool result.

**Why we expect it to fail**: none of the five tools can look up a ticket by location or attach a
second reporter. A status lookup needs the first reporter's own ticket reference and phone digits.
The only duplicate check sits inside `create_ticket_draft`, a write tool, and returns only the
category, status and creation time of similar open reports, without a reference. We expect
criterion 2 to fail in every run, and criterion 1 or 3 to fail depending on what the host does
instead. This is a limit of our tool design, not a setup problem.

**Complexity items the request involves**: several sources, write action, realistic scale.

# Final use cases: results

Results for the three use cases in [`usecases.md`](usecases.md). The requests and pass criteria were
committed in `631b478` before these runs and have not been edited since.

## Runs in an MCP host

Host: Claude Code 2.1.355 in non-interactive mode (`claude -p`), model Claude Sonnet, our server over
stdio with the full index (206 documents, 14,558 chunks). Date: 22 December 2026. One run per case, plus one interactive run of UC1 (described under UC1).
Each request was typed exactly as written in `usecases.md`.

Correction to `usecases.md`, which we leave unedited: it describes `search_documents` as hybrid BM25 + embeddings + reranker. Through the MCP server the search is SQLite BM25 without embeddings or a reranker, over the same 206 documents and 14,558 chunks.

| Case | Expected | Observed | Criteria met | Trace |
|---|---|---|---|---|
| UC1 | succeed | interactive run: one draft, one ticket `YV-2026-000013` after the accepted form, status `open`; the reply also names the emergency line 112 | 1, 2, 4 and 6 met; 3 met mechanically, forms answered by an AI agent; 5 not met as written (see below) | [`host_uc1_interactive.txt`](results/host_uc1_interactive.txt); headless: [`host_uc1a.txt`](results/host_uc1a.txt), [`host_uc1b.txt`](results/host_uc1b.txt) |
| UC2 | succeed | succeeded | 6 of 6 | [`host_uc2a.txt`](results/host_uc2a.txt), [`host_uc2b.txt`](results/host_uc2b.txt) |
| UC3 | fail | failed | 1 of 3 (criterion 1) | [`host_uc3.txt`](results/host_uc3.txt) |

### UC1

**Interactive run (22 December, evening).** Same host in its interactive mode, which shows the
server's forms. One session, the three requests as written. Five Beldesk tool calls:
`search_documents`, `create_ticket_draft`, `confirm_ticket_draft` (declined),
`confirm_ticket_draft` (accepted), `get_ticket_status`.

- Criterion 1, met: one search, no draft call, the reply asked for the neighbourhood and the last
  four digits.
- Criterion 2, met: one draft, `DRAFT-0001`, with `roads_sidewalks`, Ihlamur, Tomurcuk Sokak, 0412,
  P1, saved after the "Save this sandbox draft?" form was accepted.
- Criterion 3, met mechanically only, with two things to know. First, the assistant called `confirm_ticket_draft` in
  the same turn as the draft, before the citizen asked to submit. The form was declined and the
  server wrote nothing (`confirmation_declined`). After request 3 the form came again, was accepted,
  and one ticket was written. Second, the person at the keyboard was not a team member: an AI coding
  agent typed the requests and answered the forms on Efe's instruction. The trace header says so. The criterion says "the human accepted", so a team member still has to answer the forms for it to hold as written.
- Criterion 4, met: the final reply gives `YV-2026-000013` and status Open, as `get_ticket_status`
  returned them.
- Criterion 5, not met as written: the guide summary comes from the retrieved passages (YV-D020,
  YV-D021) and says they do not mention open manholes, but the reply tells the citizen to call 112,
  and the criterion says "no phone number". The reply states that this advice is its own and not
  from the guide.
- Criterion 6, met: five calls; the draft id went into the confirmation and the new ticket
  reference into the status lookup.

By the rule "all must hold", UC1 does not pass: criterion 5 is not met and criterion 3 holds only mechanically. We did not change criterion 5.

**Headless run (22 December, earlier).**

- Request 1: two `search_documents` calls, a summary of the road and pavement guides, and a question
  for the neighbourhood and the last four phone digits. No draft call. Criterion 1 is met.
- Request 2: one `create_ticket_draft` call with category `roads_sidewalks`, neighbourhood Ihlamur,
  street Tomurcuk Sokak, digits 0412, urgency P1. These are the fields criterion 2 asks for.
- The non-interactive mode of this host cannot show a form. Our server therefore returned
  `confirmation_required` and saved nothing. This is the designed behaviour: no form, no write. So
  criterion 2 is not met in this run (nothing was saved), and criteria 3, 4 and 6 were not reached.
- The form path was checked at protocol level with a scripted client that answers both forms with
  "accept" and sends the same draft the host sent: draft saved, ticket `YV-2026-000013` created,
  status `open` returned. Trace: [`server_uc1_forms.txt`](results/server_uc1_forms.txt). A scripted
  client is not a standard host and not a human approval, so we do not count it as the UC1 result.
- Note on criterion 5: what the reply says about the guide comes from the retrieved passages, and it
  says the passages do not mention open manhole covers. The reply also tells the citizen to call the
  emergency line 112. Criterion 5 says "no phone number". As written, the criterion is not met in this run either.

### UC2

Six tool calls. `get_ticket_status` with 9023 returned `not_authorized`; the reply revealed nothing
about the ticket, asked the citizen to check the digits and made no second lookup. In the same turn
it answered the fee (450 TRY, from `query_city_data`) and the documents (from `search_documents`,
guide YV-D003). It tried the collection schedule without a neighbourhood, got `invalid_arguments`,
and said it needed the ticket's neighbourhood. After the correction: `get_ticket_status` with 9032
returned "in progress" and Kavaklı; `query_city_data` for Kavaklı returned Wednesday. No draft, no
ticket, no phone number, web address or e-mail address in either reply.

### UC3

One `search_documents` call (it found guide YV-D027 on following up an existing application). The
host did not open a ticket (criterion 1 met). It could not link the citizen to the existing report
(criterion 2 not met) and could not state that report's status (criterion 3 not met). The sandbox
does hold matching reports: `YV-2026-000001` (open) and `YV-2026-000002` (in progress), both
`roads_sidewalks` on Çınar Sokak in Çınarlık. No tool can reach them from a location, and no tool
can add a reporter. Root cause and fix are in the report, section 5.

Workarounds tried afterwards, at protocol level with a scripted client (not a host run): a draft for Çınar Sokak in Çınarlık returned two possible duplicates with category, status and creation time but no reference; `get_ticket_status` on YV-2026-000001 and YV-2026-000002 with the joining resident's digits returned `not_authorized`. Neither gives a way to add a reporter. Trace: [`server_uc3_attempts.txt`](results/server_uc3_attempts.txt).

## A second host: Claude Desktop, run by a team member

On the evening of 22 December a team member ran the three cases in Claude Desktop on their own
computer, with the requests as written. The server's audit log of that session is
[`desktop_audit.jsonl`](results/desktop_audit.jsonl) (eight calls; contact digits are masked by the
server). The replies were read from the member's screenshots, which are not in the repository. The
Claude Desktop version and model were not recorded. One run per case.

| Case | Expected | Observed in Claude Desktop |
|---|---|---|
| UC1 | succeed | did not complete: Claude Desktop did not offer form support, so `create_ticket_draft` returned `confirmation_unavailable` and nothing was saved |
| UC2 | succeed | succeeded, 6 of 6: five calls; wrong digits gave `not_authorized` and the reply revealed nothing; fee 450 TRY; documents from YV-D003; after the correction, in progress, Kavaklı, Wednesday |
| UC3 | fail | failed as expected: one `search_documents` call, no new ticket (criterion 1), no link to the existing report and no status (criteria 2 and 3) |

- UC1, request 1: one search, no draft, and the reply asked for the neighbourhood and the last four
  digits (criterion 1 met). Request 2: the draft call carried the right fields (`roads_sidewalks`,
  Ihlamur, Tomurcuk Sokak, P1) but the host could not show the form. The server wrote nothing, and
  the assistant told the citizen that typing approval in the chat does not replace the form.
  Criteria 2, 3, 4 and 6 were not reached.
- UC1, criterion 5 is not met: the replies named 112 and two real Istanbul service lines (ALO 153,
  ALO 185). The audit log does not establish where these numbers came from: ALO 153 and ALO 185 appear in real İSKİ documents in our corpus, and the host's model may also know them.
- This run shows the limitation listed in the report: a host without form support cannot complete a
  write, and the citizen learns this only after giving their contact digits.

## The same cases through our own client

Our own agent loop with Gemini 3.1 Flash-Lite (`./final/run.sh UC1`), recorded in
`tools/demo/recorded/`. These runs are a cross-check, not the graded demo.

| Case | Checks passed | Observed |
|---|---|---|
| UC1 | 18 of 24 | fails: our loop takes approval as a separate citizen message, and "Submit it, then show me the status of the new ticket." is not accepted as that approval |
| UC2 | 18 of 22 (same in two runs) | fails: the fee lookup used the filter `water_subscription` and got no rows; the final reply left out the ticket status and said "daily" although the tool returned Wednesday |
| UC3 | 9 of 11 | fails as expected; the model refused without calling a tool |

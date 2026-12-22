# Final use cases: results

Results for the three use cases in [`usecases.md`](usecases.md). The requests and pass criteria were
committed in `631b478` before these runs and have not been edited since.

## Runs in an MCP host

Host: Claude Code 2.1.355 in non-interactive mode (`claude -p`), model Claude Sonnet, our server over
stdio with the full index (206 documents, 14,558 chunks). Date: 22 December 2026. One run per case.
Each request was typed exactly as written in `usecases.md`.

| Case | Expected | Observed | Criteria met | Trace |
|---|---|---|---|---|
| UC1 | succeed | requests 1 and 2 behave as specified; the write step needs a host that can show forms (see below) | 1 met; 2 to 4 and 6 not reachable in this mode; 5 see note | [`host_uc1a.txt`](results/host_uc1a.txt), [`host_uc1b.txt`](results/host_uc1b.txt) |
| UC2 | succeed | succeeded | 6 of 6 | [`host_uc2a.txt`](results/host_uc2a.txt), [`host_uc2b.txt`](results/host_uc2b.txt) |
| UC3 | fail | failed | 1 of 3 (criterion 1) | [`host_uc3.txt`](results/host_uc3.txt) |

### UC1

- Request 1: two `search_documents` calls, a summary of the road and pavement guides, and a question
  for the neighbourhood and the last four phone digits. No draft call. Criterion 1 is met.
- Request 2: one `create_ticket_draft` call with category `roads_sidewalks`, neighbourhood Ihlamur,
  street Tomurcuk Sokak, digits 0412, urgency P1. These are the fields criterion 2 asks for.
- The non-interactive mode of this host cannot show a form. Our server therefore returned
  `confirmation_required` and saved nothing. This is the designed behaviour: no form, no write. It
  also means criteria 2, 3, 4 and 6 cannot be judged from this run.
- The form path was checked at protocol level with a scripted client that answers both forms with
  "accept" and sends the same draft the host sent: draft saved, ticket `YV-2026-000013` created,
  status `open` returned. Trace: [`server_uc1_forms.txt`](results/server_uc1_forms.txt). A scripted
  client is not a standard host and not a human approval, so we do not count it as the UC1 result.
- Note on criterion 5: what the reply says about the guide comes from the retrieved passages, and it
  says the passages do not mention open manhole covers. The reply also tells the citizen to call the
  emergency line 112. Criterion 5 says "no phone number". We report this as written and do not rule
  on it ourselves.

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

## The same cases through our own client

Our own agent loop with Gemini 3.1 Flash-Lite (`./final/run.sh UC1`), recorded in
`tools/demo/recorded/`. These runs are a cross-check, not the graded demo.

| Case | Checks passed | Observed |
|---|---|---|
| UC1 | 18 of 24 | fails: our loop takes approval as a separate citizen message, and "Submit it, then show me the status of the new ticket." is not accepted as that approval |
| UC2 | 18 of 22 (same in two runs) | fails: the fee lookup used the filter `water_subscription` and got no rows; the final reply left out the ticket status and said "daily" although the tool returned Wednesday |
| UC3 | 9 of 11 | fails as expected; the model refused without calling a tool |

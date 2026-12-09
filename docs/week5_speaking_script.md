# Beldesk Week 5 - MCP and human approval

9 slides, 3:25 before the demo. Use the right arrow to advance.

## 1 · MCP and human approval (0:00)

Hello, we are Beldesk. Last week our agent used tools inside Beldesk. This week we exposed those same tools through MCP and added separate approval for each sandbox write. I will show what changed, what we measured, and what still needs a live check.

## 2 · Five tools in an MCP host (0:15)

MCP connects a host such as Claude Code to our five tools. It lets a host discover the tools, call one, and receive the structured result. For example, the host can call document search and use the returned guide to answer. The server runs locally over standard input and output.

## 3 · Risk tiers for all five tools (0:39)

Risk depends on what the tool can read or change. We label public lookups R zero, ticket status R one, draft saving R two, and ticket submission R three. The risk analysis asks what could happen when untrusted content, private data, and an outgoing action are available together.

## 4 · Two approvals for two sandbox writes (1:03)

The first form asks whether to save the draft. The second form asks whether to submit a ticket. The model requests the forms and the person makes each decision. Accepting the second form with submit checked creates exactly one ticket. If the person declines, the draft stays pending.

## 5 · Week 5 verification (1:30)

These are Week 5 local checks. The full suite contains 938 tests. In the MCP checks, we verified source labels and public-only document access. We also inspected the sandbox after each form outcome. Both approvals create a ticket. Declining submission leaves a pending draft. An unsupported host cannot save even the draft.

## 6 · Earlier benchmarks and Week 5 results (1:56)

Week 4 retrieval found relevant evidence for 31 of 32 questions. This week the hardened loop passed 10 of 18 tasks, matching Week 4. Median task time rose from 7.80 to 16.68 seconds. On our 17 attacks, injection succeeded in 6 of 17 before the fixes and 5 of 16 after. Each attack ran once per version. The 95% intervals overlap. DOC-03 was inconclusive after the fixes.

## 7 · Week 5 deliverables (2:26)

The MCP server, the risk analysis, and approval for both writes are ready. An earlier headless Claude Code run verified discovery and reached a form request. We measured our own attacks before and after the fixes. The interactive host rehearsal is pending. The team deferred the cross-team run to Week 6.

## 8 · Pricing hypothesis and model cost (2:51)

Our pricing hypothesis is a monthly subscription paid by a municipality. Using the earlier Week 4 list-price estimate and assuming two tasks per conversation, twenty thousand conversations would cost about fifty-nine dollars in model calls. Hosting and staff time sit outside that estimate.

## 9 · Live demo (3:11)

We will now hand over to the live demo. Watch for the numbered source, the two approval forms, and the ticket state after accept and decline.

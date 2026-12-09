# Beldesk Week 5 - MCP and human approval

13 slides, 4:59 before the demo. Use the right arrow to advance.

## 1 · MCP and human approval (0:00)

Hello, we are Beldesk. Last week our agent used tools inside Beldesk. This week we exposed those same tools through MCP and added separate approval for each sandbox write. I will show what changed, what we measured, and what is still open.

## 2 · Five tools in an MCP host (0:15)

MCP connects a host such as Claude Code to our five tools. It lets a host discover the tools, call one, and receive the structured result. For example, the host can call document search and use the returned guide to answer. The server runs locally over standard input and output.

## 3 · Risk tiers for all five tools (0:39)

Risk depends on what the tool can read or change. We label public lookups R zero, ticket status R one, draft saving R two, and ticket submission R three. The risk analysis asks what could happen when untrusted content, private data, and an outgoing action are available together.

## 4 · Lethal trifecta: what stops each combination (1:03)

A search result or city record can contain an instruction. MCP asks the person to approve each write. The agent loop checks submission in code, but draft consent still depends on the prompt. Its answer check can also miss planted text.

## 5 · Two approvals for two sandbox writes (1:25)

The first form asks whether to save the draft. The second form asks whether to submit a ticket. The model requests the forms and the person makes each decision. Accepting the second form with submit checked creates exactly one ticket. If the person declines, the draft stays pending.

## 6 · Week 5 verification (1:52)

These are Week 5 local checks. The full suite contains 938 tests. In the MCP checks, we verified source labels and public-only document access. We also inspected the sandbox after each form outcome. Both approvals create a ticket. Declining submission leaves a pending draft. An unsupported host cannot save even the draft.

## 7 · Week 5 gaps: closed and open (2:18)

Four gaps from the start of the week are closed. We measured injection, re-ran the tasks, reviewed the approval code, and tried both forms in Claude Code. The cross-team exchange is still open and moves to Week 6.

## 8 · Scoreboard: Week 4 and Week 5 (2:40)

The loop passed 10/18 tasks in Week 4 and 10/18 in Week 5. Median time rose from 7.80 s to 16.68 s. Only Week 5 measured injection success. The intervals overlap. DOC-03 was inconclusive after the fixes.

## 9 · What failed and why (3:10)

The loop saved unwanted drafts and repeated planted text. Copied credentials also passed a lookup. On W4-T05, the timeout interrupted draft review. Showing the draft again gives the citizen a chance to approve it.

## 10 · Week 5 deliverables (3:38)

The MCP server, the risk analysis, and approval for both writes are ready. In interactive Claude Code both forms appeared. Accepting them created one ticket and declining created none. We measured our own attacks before and after the fixes. The team deferred the cross-team run to Week 6.

## 11 · Pricing hypothesis and model cost (4:03)

Our pricing hypothesis is a monthly subscription paid by a municipality. Using the earlier Week 4 list-price estimate and assuming two tasks per conversation, twenty thousand conversations would cost about fifty-nine dollars in model calls. Hosting and staff time sit outside that estimate.

## 12 · Next week: three priorities (4:23)

We will check draft consent and planted text, then run each attack three times. Once sandbox access arrives, we can finish the exchange and measure the other team’s attacks. We will show timed-out drafts again and run 20 tasks five times each.

## 13 · Live demo (4:45)

We will now hand over to the live demo. Watch for the numbered source, the two approval forms, and the ticket state after accept and decline.

# Beldesk Week 5 — MCP and human approval

4 slides, 1:40 before the demo. Use the right arrow to advance.

## 1 · MCP and human approval (0:00)

Hello, we are Beldesk. In Week 5 we connected our municipal tools to an MCP host. The main change is how we approve a ticket. The host shows a form, and a person makes the decision.

## 2 · Five tools in an MCP host (0:15)

MCP is the connection between the host and our tools. We expose five tools. Three read information, one prepares a draft, and one asks for ticket approval. Our local test returned Yeşilvadi and İSKİ documents with their source labels intact. The risk analysis looks at how untrusted content, private data, and a write action can combine.

## 3 · The host asks the person to approve (0:40)

The host form shows the report details and where the ticket will go. The model can request the form. The ticket is created only after the person accepts with submit checked. We verified acceptance and decline locally. If the host cannot display a form, the ticket remains unsubmitted.

## 4 · What we verified and what remains (1:10)

We verified local search and ticket behavior. The Claude Code headless check reached the form request. The interactive host still needs a rehearsal, and our cross-team security success rate has not been measured. Our pricing hypothesis is a monthly subscription per municipal desk, compared with the model cost we measured last week. We will now hand over to the live demo.

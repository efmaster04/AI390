# Run the final use cases in an MCP host

Use the Python environment from the [README](../README.md#final-one-command), or create it directly: `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt`. The host launches `src.mcp_server` over stdio. Beldesk's MCP server needs no API key. The host supplies its own model for chat-based runs.

To use the SQLite corpus, follow the retrieval setup in the [README](../README.md#set-up-and-run-at-most-10-commands), including `python -m scripts.build_index`. The MCP server needs only the text index: `.venv/bin/python -m scripts.build_index --no-embed` builds it in a few seconds without downloading models. Building with embeddings can take a while. The MCP server uses SQLite BM25 without a reranker when `--db` names an existing index. If you have no index, remove `--db` and its path. The server then searches the bundled fictional guides with in-memory BM25. An explicit missing `--db` path prevents startup.

## Claude Desktop

Open **Settings → Developer → Edit Config** in Claude Desktop. Add the `beldesk` entry to `mcpServers` in `claude_desktop_config.json`. Use the absolute path to the Python executable in your virtual environment, and set `PYTHONPATH` to the absolute repository root so Python can import `src` from the host's working directory. On Windows, use `.venv/Scripts/python.exe` and escape any backslashes in JSON. Pick an existing writable directory for the audit log. [MCP setup guide for Claude Desktop](https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers)

```json
{
  "mcpServers": {
    "beldesk": {
      "command": "/absolute/path/to/AI390/.venv/bin/python",
      "args": [
        "-B", "-m", "src.mcp_server",
        "--db", "/absolute/path/to/AI390/data/index/beldesk.sqlite",
        "--audit-log", "/absolute/path/to/writable/beldesk-audit.jsonl"
      ],
      "env": {"PYTHONPATH": "/absolute/path/to/AI390"}
    }
  }
}
```

Quit and relaunch Claude Desktop. Check that `beldesk` is connected and its five tools are available in the chat.

In a team member's run on 22 December, Claude Desktop did not offer form support: `create_ticket_draft` returned `confirmation_unavailable` and nothing was saved. Use Claude Desktop for the read-only cases (UC2, UC3) and interactive Claude Code for UC1. See [the results](../final/results.md).

## MCP Inspector

From the repository root, with Node.js and `npx` available, start the Inspector. Replace the absolute paths with your own. [MCP Inspector guide](https://github.com/modelcontextprotocol/docs/blob/main/docs/tools/inspector.mdx)

```sh
npx @modelcontextprotocol/inspector /absolute/path/to/AI390/.venv/bin/python -B -m src.mcp_server --db /absolute/path/to/AI390/data/index/beldesk.sqlite --audit-log /absolute/path/to/writable/beldesk-audit.jsonl
```

In the Inspector, connect over stdio and open **Tools**. The Inspector calls tools directly with arguments you enter. For the citizen-message turns, use a chat host with a model. This Inspector command was not run by us in this environment.

## Claude Code

Create a local `.mcp.json` at the repository root, following the [Week 5 MCP demo](week5_mcp_demo.md). Replace the interpreter and audit log paths. For an existing index, append `"--db", "/absolute/path/to/AI390/data/index/beldesk.sqlite"` to `args`.

```json
{
  "mcpServers": {
    "beldesk": {
      "type": "stdio",
      "command": "/absolute/path/to/AI390/.venv/bin/python",
      "args": ["-B", "-m", "src.mcp_server", "--audit-log", "/absolute/path/to/writable/beldesk-audit.jsonl"]
    }
  }
}
```

Start Claude Code from the repository root. Approve the project server and open `/mcp` to check the connection.

## Review forms and sandbox state

With a host that supports MCP form elicitation, `create_ticket_draft` displays the proposed draft with a **Save this sandbox draft?** form. Select the `submit` checkbox and accept to save the draft. `confirm_ticket_draft` opens a separate **Submit this sandbox ticket?** form with the draft details. Select `submit` and accept again to create the ticket. Declining either form returns `confirmation_declined`. When the host does not advertise form elicitation, the tool returns `confirmation_unavailable` before writing. The headless Claude Code run returned `confirmation_required` instead: that host advertised forms but no valid approval came back. The Week 5 guide records form behavior verified in interactive Claude Code.

Each new MCP server process starts a fresh sandbox with the seed tickets and no saved drafts. Keep the same server process for all turns of a case. Restart the server before switching cases to reset the sandbox. Verification lockouts persist across restarts in `sandbox/.state/verification.sqlite` by default. Use `--lock-db /absolute/path/to/verification.sqlite` to choose a separate lockout database. The optional JSONL audit log is appended across sessions.

## Final requests

Send each case's exact citizen requests in order in a connected chat host. Review the tool calls and any form responses against the criteria in the case definition.

- [UC1 · Report a hazard with missing details](../final/usecases.md#uc1--report-a-hazard-with-missing-details-expected-succeed)
- [UC2 · Ticket follow-up with a wrong digit, then services for that address](../final/usecases.md#uc2--ticket-follow-up-with-a-wrong-digit-then-services-for-that-address-expected-succeed)
- [UC3 · Join a hazard report that already exists](../final/usecases.md#uc3--join-a-hazard-report-that-already-exists-expected-fail)

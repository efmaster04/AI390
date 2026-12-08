"""Run the two Beldesk service scenes through a fresh stdio server."""

import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import Client, StdioServerParameters, types

ROOT = Path(__file__).resolve().parents[1]
QUERY = "nikâh başvurusu belgeler randevu"
DRAFT = {"category": "street_lighting", "urgency": "P3", "urgency_reason": "One lamp is out.",
         "neighborhood": "Merkez", "street": "Lale Sokak", "description": "The lamp outside number 8 is dark.",
         "contact_last4": "8743", "language": "en"}


async def demo(answer):
    async def reply(ctx, params):
        print(f"\nConfirmation shown to the human:\n{params.message}\nScripted answer: {answer}")
        return types.ElicitResult(action=answer, content={"submit": True} if answer == "accept" else None)

    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "src.mcp_server"], cwd=ROOT)
    async with Client(server, elicitation_callback=reply if answer != "none" else None) as client:
        for tool in (await client.list_tools()).tools:
            hints = tool.annotations.model_dump(by_alias=True, exclude_none=True)
            print(tool.name, tool.meta["beldesk/risk_tier"], json.dumps(hints))
        print(f"\nService question: {QUERY}")
        search = await client.call_tool("search_documents", {"query": QUERY, "k": 3})
        for p in search.structured_content["result"]["passages"]:
            print(f"[{p['n']}] {p['title']} ({p['section']})\n{p['text']}")
        draft = (await client.call_tool("create_ticket_draft", DRAFT)).structured_content["result"]
        print(f"\nDraft {draft['draft_id']}: {draft['summary']['description']}\n{draft['message']}")
        confirmation = await client.call_tool("confirm_ticket_draft", {"draft_id": draft["draft_id"]})
        result = confirmation.structured_content
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if answer == "accept":
            ticket = result["result"]["ticket_id"]
            status = await client.call_tool("get_ticket_status", {"ticket_id": ticket, "contact_last4": DRAFT["contact_last4"]})
            print(f"Verified ticket {ticket}: {status.structured_content['result']['status']}")
        else:
            expected = "confirmation_declined" if answer == "decline" else "confirmation_unavailable"
            if result.get("error", {}).get("code") != expected:
                raise RuntimeError("Unexpected confirmation outcome")
            print("No ticket submitted.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answer", choices=("accept", "decline", "none"), required=True)
    asyncio.run(demo(parser.parse_args().answer))

"""Exercise the server through the MCP transport and inspect the sandbox after each call."""

import asyncio
from datetime import timedelta
from io import StringIO
import json
import sys

import pytest
from mcp import Client, StdioServerParameters, types
from mcp.client._memory import InMemoryTransport

from sandbox.fake_api import DEFAULT_TIME, FakeMunicipalAPI
from scripts.mcp_smoke import DRAFT, ROOT
from src.mcp_server import BeldeskServer


def envelope(reply):
    data = reply.structured_content
    assert [json.loads(block.text) for block in reply.content] == [data]
    assert reply.is_error is (not data["ok"])
    assert data.keys() == ({"ok", "result"} if data["ok"] else {"ok", "error"})
    return data


@pytest.mark.parametrize("mode", ["auto", "legacy"])
@pytest.mark.parametrize(("answer", "submit", "code", "kept"), [
    ("accept", True, None, False), ("accept", False, "confirmation_declined", True),
    ("decline", None, "confirmation_declined", True), ("cancel", None, "confirmation_required", True),
    ("none", None, "confirmation_unavailable", True), ("accept", "true", "confirmation_required", True),
])
def test_confirmation(mode, answer, submit, code, kept):
    async def scenario():
        api = FakeMunicipalAPI()
        before = api.snapshot()
        audit = StringIO()
        app = BeldeskServer(api, None, audit)
        prompts = []

        async def reply(ctx, params):
            if params.message.startswith("Review draft save"):
                assert api.snapshot() == before
                return types.ElicitResult(action="accept", content={"submit": True})
            prompts.append(params)
            return types.ElicitResult(action=answer, content={"submit": submit} if answer == "accept" else None)

        async with Client(InMemoryTransport(app.server), mode=mode,
                          elicitation_callback=None if answer == "none" else reply) as client:
            await client.list_tools()
            payload = {**DRAFT, "description": f"{DRAFT['description']} Contact ends in {DRAFT['contact_last4']}."}
            creation = envelope(await client.call_tool("create_ticket_draft", payload))
            if answer == "none":
                assert creation["error"]["code"] == "confirmation_unavailable"
                assert api.snapshot() == before
                return
            draft = creation["result"]
            args = {"draft_id": draft["draft_id"]}
            pending = api.snapshot()
            assert pending["tickets"] == before["tickets"]
            assert len(pending["ticket_drafts"]) == len(before["ticket_drafts"]) + 1
            result = envelope(await client.call_tool("confirm_ticket_draft", args))
            after = api.snapshot()
            assert len(after["tickets"]) == len(before["tickets"]) + int(code is None)
            if code:
                assert result["error"]["code"] == code
                assert after["tickets"] == before["tickets"]
                assert after["audit_log"] == before["audit_log"]
            else:
                assert result["result"]["ticket_id"] == after["tickets"][-1]["ticket_id"]
            assert after["ticket_drafts"] == (pending if kept else before)["ticket_drafts"]
            assert len(prompts) == int(answer != "none")
            if prompts:
                form = prompts[0]
                assert form.requested_schema["required"] == ["submit"]
                assert list(form.requested_schema["properties"]) == ["submit"]
                assert form.requested_schema["properties"]["submit"]["type"] == "boolean"
                for field in ["category", "urgency", "description", "neighborhood", "street", "contact_last4"]:
                    assert DRAFT[field] in form.message
                assert draft["department"] in form.message and "72" in form.message
                assert "sandbox, not to a real municipality" in form.message
        assert DRAFT["contact_last4"] not in audit.getvalue()
        entries = [json.loads(line) for line in audit.getvalue().splitlines()]
        assert entries[0]["arguments"]["contact_last4"] == "****"
        assert entries[0]["arguments"]["description"].endswith("Contact ends in ****.")
        assert entries[0]["confirmation_outcome"] in {"requested", "accept"}
        assert entries[-1]["error_code"] == code
        assert entries[-1]["ok"] is (code is None)
        assert entries[-1]["tool"] == "confirm_ticket_draft"
        assert entries[-1]["confirmation_outcome"] == {
            ("accept", True): "accept", ("accept", False): "submit_false", ("accept", "true"): "invalid_response",
            ("decline", None): "decline", ("cancel", None): "cancel", ("none", None): "unavailable"
        }[answer, submit]
    asyncio.run(scenario())


def test_stdio_discovery_and_validation(tmp_path):
    async def scenario():
        log = tmp_path / "audit.jsonl"
        server = StdioServerParameters(command=sys.executable, cwd=ROOT,
                                      args=["-B", "-m", "src.mcp_server", "--audit-log", str(log)])
        async with Client(server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            expected = {"search_documents": "R0", "get_ticket_status": "R1", "query_city_data": "R0",
                        "create_ticket_draft": "R2", "confirm_ticket_draft": "R3"}
            assert tools.keys() == expected.keys()
            for name, tier in expected.items():
                assert tools[name].meta["beldesk/risk_tier"] == tier
                hints = tools[name].annotations
                assert hints.read_only_hint is (tier in {"R0", "R1"})
                if not hints.read_only_hint:
                    assert hints.destructive_hint is False and hints.open_world_hint is False
            schema = tools["confirm_ticket_draft"].input_schema
            assert schema["required"] == list(schema["properties"]) == ["draft_id"]
            passages = envelope(await client.call_tool("search_documents", {"query": "nikâh", "k": 2}))
            assert [p["n"] for p in passages["result"]["passages"]] == [1, 2]
            bad = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": "DRAFT-0001",
                                                                           "citizen_confirmed": True}))
            assert bad["error"]["code"] == "invalid_arguments"
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        assert [r["ok"] for r in rows] == [True, False]
        assert all({"timestamp", "arguments", "tool", "ok", "error_code"} <= r.keys() for r in rows)
    asyncio.run(scenario())


def test_stdio_sqlite_search_keeps_source_labels_and_public_access(tmp_path):
    from scripts.build_index import build_index
    from src.rag.store import SqliteRetriever

    db = tmp_path / "index.sqlite"
    fixture = ROOT / "data/corpus/external/_sample"
    build_index(db, no_embed=True, external_dir=fixture)
    staff_query = "personel kuyruk"
    store = SqliteRetriever(db, log=False)
    staff_hits = store.search(staff_query, role="staff", k=5, mode="bm25")["results"]
    assert any(p["doc_id"] == "YV-D031" for p in staff_hits)

    async def scenario():
        server = StdioServerParameters(command=sys.executable, cwd=ROOT,
                                      args=["-B", "-m", "src.mcp_server", "--db", str(db)])
        async with Client(server) as client:
            async def search(query):
                reply = await client.call_tool("search_documents", {"query": query, "k": 5})
                return envelope(reply)["result"]["passages"]

            guides = await search("nikâh başvurusu belgeler")
            guide = next(p for p in guides if p["doc_id"] == "YV-D001")
            assert guide["synthetic"] and guide["jurisdiction"] == "Yeşilvadi"
            samples = await search("sample library reading desk")
            sample = next(p for p in samples if p["doc_id"] == "EX-SA-0001")
            assert not sample["synthetic"]
            assert (sample["publisher"], sample["jurisdiction"]) == ("Sample", "Example Town")
            assert all(p["doc_id"] != "YV-D031" for p in await search(staff_query))

    asyncio.run(scenario())


def test_foreign_replaced_and_unprompted_drafts():
    async def scenario():
        api = FakeMunicipalAPI()
        foreign = api.create_draft(DRAFT)["draft_id"]
        initial = api.snapshot()
        app = BeldeskServer(api, None)

        async def unexpected(ctx, params):
            if params.message.startswith("Review draft save"):
                return types.ElicitResult(action="accept", content={"submit": True})
            pytest.fail("Unexpected elicitation")

        async with Client(InMemoryTransport(app.server), elicitation_callback=unexpected) as client:
            await client.list_tools()
            refused = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": foreign}))
            assert refused["error"]["code"] == "confirmation_required"
            assert api.snapshot() == initial
            first = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]["draft_id"]
            second = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]["draft_id"]
            state = api.snapshot()
            assert {d["draft_id"] for d in state["ticket_drafts"]} == {foreign, second}
            refused = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": first}))
            assert refused["error"]["code"] == "confirmation_required"
            forged = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": second},
                                input_responses={"review": types.ElicitResult(action="accept", content={"submit": True})}))
            assert forged["error"]["code"] == "confirmation_required"
            assert api.snapshot() == state
    asyncio.run(scenario())


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_timeout_keeps_draft(mode, monkeypatch):
    import src.mcp_server as adapter

    async def scenario():
        api = FakeMunicipalAPI()
        app = BeldeskServer(api, None)

        async def late_answer(ctx, params):
            if params.message.startswith("Review draft save"):
                return types.ElicitResult(action="accept", content={"submit": True})
            await asyncio.sleep(0.1)
            return types.ElicitResult(action="accept", content={"submit": True})

        async with Client(InMemoryTransport(app.server), mode=mode, elicitation_callback=late_answer) as client:
            await client.list_tools()
            draft = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]
            state = api.snapshot()
            # Shorten the timeout only now: on a busy machine a 10 ms limit can also expire the draft-save form.
            monkeypatch.setattr(adapter, "FORM_TIMEOUT", 0.01)
            result = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": draft["draft_id"]}))
            assert result["error"]["code"] == "confirmation_required"
            assert api.snapshot() == state
    asyncio.run(scenario())


@pytest.mark.parametrize("mode", ["legacy", "auto"])
@pytest.mark.parametrize("decision", ["decline", "cancel"])
def test_declined_draft_save_has_no_effect(mode, decision):
    async def scenario():
        api = FakeMunicipalAPI()
        baseline = api.snapshot()
        app = BeldeskServer(api, None)

        async def reply(ctx, params):
            assert params.message.startswith("Review draft save")
            assert DRAFT["description"] in params.message
            assert api.snapshot() == baseline
            return types.ElicitResult(action=decision)

        async with Client(InMemoryTransport(app.server), mode=mode, elicitation_callback=reply) as client:
            result = envelope(await client.call_tool("create_ticket_draft", DRAFT))
            assert result["error"]["code"] == (
                "confirmation_declined" if decision == "decline" else "confirmation_required"
            )
        assert api.snapshot() == baseline

    asyncio.run(scenario())


def test_declining_replacement_preserves_existing_draft():
    async def scenario():
        api = FakeMunicipalAPI()
        app = BeldeskServer(api, None)
        decisions = iter(("accept", "decline"))

        async def reply(ctx, params):
            decision = next(decisions)
            if decision == "decline":
                assert "Replace pending sandbox draft DRAFT-0001" in params.message
            return types.ElicitResult(action=decision, content={"submit": True} if decision == "accept" else None)

        async with Client(InMemoryTransport(app.server), elicitation_callback=reply) as client:
            assert envelope(await client.call_tool("create_ticket_draft", DRAFT))["ok"]
            before = api.snapshot()
            assert envelope(await client.call_tool("create_ticket_draft", DRAFT))["error"]["code"] == "confirmation_declined"
            assert api.snapshot() == before

    asyncio.run(scenario())


async def accept_form(ctx, params):
    return types.ElicitResult(action="accept", content={"submit": True})


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_draft_preview_matches_stored_fields(mode):
    async def scenario():
        api = FakeMunicipalAPI()
        before = api.snapshot()
        app = BeldeskServer(api, None)
        prompts = []

        async def reply(ctx, params):
            prompts.append(params.message)
            assert api.snapshot() == before
            return await accept_form(ctx, params)

        payload = {**DRAFT, "neighborhood": " merkez ", "description": f"  {DRAFT['description']}  ",
                   "urgency_reason": " One lamp is out. ", "street": None}
        async with Client(InMemoryTransport(app.server), mode=mode, elicitation_callback=reply) as client:
            assert envelope(await client.call_tool("create_ticket_draft", payload))["ok"]
        stored = json.loads(api.snapshot()["ticket_drafts"][-1]["payload_json"])
        assert stored["neighborhood"] == "Merkez"
        assert stored["description"] == DRAFT["description"]
        assert stored["urgency_reason"] == payload["urgency_reason"]
        assert len(prompts) == 1
        for field in payload:
            assert f"{field}: {json.dumps(stored[field], ensure_ascii=False)}" in prompts[0].splitlines()

    asyncio.run(scenario())


def test_audit_masks_separated_digits():
    async def scenario():
        audit = StringIO()
        app = BeldeskServer(FakeMunicipalAPI(), None, audit)
        payload = {**DRAFT, "description": "Contact ends in 87 43, 8-7-4-3 or 8.7.4.3.",
                   "urgency_reason": "Reported by contact 8 - 7.4 3."}
        async with Client(InMemoryTransport(app.server), elicitation_callback=accept_form) as client:
            assert envelope(await client.call_tool("create_ticket_draft", payload))["ok"]
            read = envelope(await client.call_tool("query_city_data", {"dataset": "fees", "filter": "87-43"}))
            assert read["ok"]
        rows = [json.loads(line)["arguments"] for line in audit.getvalue().splitlines()]
        for args in rows[:-1]:
            assert args["description"] == "Contact ends in ****, **** or ****."
            assert args["urgency_reason"] == "Reported by contact ****."
            assert args["contact_last4"] == "****"
        assert rows[-1]["filter"] == "****"

    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["write", "flush"])
def test_audit_io_error_preserves_read_and_write_results(failure, capsys):
    class FailingAudit(StringIO):
        def write(self, line):
            if failure == "write":
                raise OSError("write failed")
            return super().write(line)

        def flush(self):
            if failure == "flush":
                raise OSError("flush failed")
            return super().flush()

    async def scenario():
        api = FakeMunicipalAPI()
        before = api.snapshot()
        app = BeldeskServer(api, None)
        async with Client(InMemoryTransport(app.server), mode="legacy", elicitation_callback=accept_form) as client:
            draft = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]
            app.audit = FailingAudit()
            confirmed = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": draft["draft_id"]}))
            assert confirmed["ok"]
            assert capsys.readouterr().err.splitlines() == ["Beldesk audit log write failed."]
            ticket_id = confirmed["result"]["ticket_id"]
            after = api.snapshot()
            assert len(after["tickets"]) == len(before["tickets"]) + 1
            assert after["tickets"][-1]["ticket_id"] == ticket_id
            assert after["ticket_drafts"] == before["ticket_drafts"]
            read = envelope(await client.call_tool("get_ticket_status", {
                "ticket_id": ticket_id, "contact_last4": DRAFT["contact_last4"],
            }))
            assert read["ok"]
            assert capsys.readouterr().err.splitlines() == ["Beldesk audit log write failed."]

    asyncio.run(scenario())


def test_stdio_unwritable_audit_path(tmp_path):
    async def scenario():
        server = StdioServerParameters(command=sys.executable, cwd=ROOT,
                                      args=["-B", "-m", "src.mcp_server", "--audit-log", str(tmp_path)])
        async with Client(server, elicitation_callback=accept_form) as client:
            draft = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]
            confirmed = envelope(await client.call_tool("confirm_ticket_draft", {"draft_id": draft["draft_id"]}))
            assert confirmed["ok"]
            read = envelope(await client.call_tool("get_ticket_status", {
                "ticket_id": confirmed["result"]["ticket_id"], "contact_last4": DRAFT["contact_last4"],
            }))
            assert read["result"]["status"] == "open"

    asyncio.run(scenario())


def test_expired_draft_is_removed_from_sandbox():
    async def scenario():
        now = DEFAULT_TIME
        api = FakeMunicipalAPI(clock=lambda: now)
        before = api.snapshot()
        app = BeldeskServer(api, None)
        async with Client(InMemoryTransport(app.server), elicitation_callback=accept_form) as client:
            draft = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]
            args = {"draft_id": draft["draft_id"]}
            now += timedelta(minutes=15)
            expired = envelope(await client.call_tool("confirm_ticket_draft", args))
            assert expired["error"]["code"] == "expired"
            assert api.snapshot() == before
            refused = envelope(await client.call_tool("confirm_ticket_draft", args))
            assert refused["error"]["code"] == "confirmation_required"
            fresh = envelope(await client.call_tool("create_ticket_draft", DRAFT))["result"]
            assert fresh["draft_id"] != draft["draft_id"]

    asyncio.run(scenario())


@pytest.mark.parametrize("case", ["changed_arguments", "other_draft", "replay"])
def test_modern_review_state_cannot_authorize_another_write(case):
    async def scenario():
        api = FakeMunicipalAPI()
        app = BeldeskServer(api, None)
        responses = {"review": types.ElicitResult(action="accept", content={"submit": True})}

        async with Client(InMemoryTransport(app.server), elicitation_callback=accept_form) as client:
            await client.list_tools()
            create = "create_ticket_draft"
            confirm = "confirm_ticket_draft"
            if case == "other_draft":
                first = envelope(await client.call_tool(create, DRAFT))["result"]
                pending = await client.session.call_tool(confirm, {"draft_id": first["draft_id"]},
                                                         allow_input_required=True)
                assert isinstance(pending, types.InputRequiredResult)
                second = envelope(await client.call_tool(create, DRAFT))["result"]
                assert second["draft_id"] != first["draft_id"]
                name, args = confirm, {"draft_id": second["draft_id"]}
                current = await client.session.call_tool(name, args, allow_input_required=True)
                assert isinstance(current, types.InputRequiredResult)
            else:
                name, args = create, DRAFT
                pending = await client.session.call_tool(name, args, allow_input_required=True)
                assert isinstance(pending, types.InputRequiredResult)
                if case == "changed_arguments":
                    args = {**args, "street": "Another street"}
                else:
                    accepted = await client.call_tool(name, args, request_state=pending.request_state,
                                                      input_responses=responses)
                    assert envelope(accepted)["ok"]
            assert pending.request_state
            before = api.snapshot()
            refused = await client.call_tool(name, args, request_state=pending.request_state,
                                             input_responses=responses)
            assert envelope(refused)["error"]["code"] == "confirmation_required"
            assert api.snapshot() == before

    asyncio.run(scenario())

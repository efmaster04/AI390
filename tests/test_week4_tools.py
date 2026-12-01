"""Acceptance tests for Beldesk tools and their orchestration contract."""

import re
from pathlib import Path

import pytest

from sandbox.fake_api import FakeMunicipalAPI
from src.tools.beldesk import build_registry
from src.tools.schema import validate


@pytest.fixture
def registry():
    return build_registry(FakeMunicipalAPI(), None)


def _error(response, code):
    assert set(response) == {"ok", "error"}
    assert response["ok"] is False
    assert set(response["error"]) == {"code", "message", "hint"}
    assert response["error"]["code"] == code
    assert response["error"]["message"]
    assert response["error"]["hint"]


def test_specs_and_descriptions(registry):
    risks = {
        "search_documents": "read",
        "get_ticket_status": "read",
        "query_city_data": "read",
        "create_ticket_draft": "write",
        "confirm_ticket_draft": "write",
    }
    assert {spec.name: spec.risk for spec in registry.specs()} == risks
    for spec in registry.specs():
        assert spec.input_schema["additionalProperties"] is False
        assert "Use" in spec.description and "Do not use" in spec.description
        assert spec.name in registry.describe()


@pytest.mark.parametrize("name,args", [
    ("search_documents", {}),
    ("search_documents", {"query": "park", "k": True}),
    ("search_documents", {"query": "park", "k": 6}),
    ("search_documents", {"query": "park", "role": "staff"}),
    ("get_ticket_status", {"ticket_id": "123", "contact_last4": "4821"}),
    ("get_ticket_status", {"ticket_id": "YV-2026-000001", "contact_last4": 4821}),
    ("query_city_data", {"dataset": "tickets"}),
    ("query_city_data", {"dataset": "fees", "filter": ""}),
    ("create_ticket_draft", {"category": "roads_sidewalks"}),
    ("confirm_ticket_draft", {"draft_id": "DRAFT-0001", "citizen_confirmed": 1}),
])
def test_invalid_arguments(registry, name, args):
    _error(registry.call(name, args), "invalid_arguments")


def test_unknown_tool(registry):
    _error(registry.call("delete_ticket", {}), "unknown_tool")


class _Retriever:
    def __init__(self):
        self.calls = []

    def search(self, query, *, role, k):
        self.calls.append((query, role, k))
        return {"results": [
            {"rank": 7, "doc_id": f"YV-D00{n}", "title": "Park guide", "heading": "Hours",
             "text": "x" * 430 + " " + "longword" * 5, "staff_note": "internal", "bm25_score": 1.0}
            for n in range(1, 7)
        ]}


def test_search_documents_maps_and_limits_public_passages():
    retriever = _Retriever()
    registry = build_registry(FakeMunicipalAPI(), retriever)
    output = registry.call("search_documents", {"query": "park"})
    assert retriever.calls == [("park", "public", 5)]
    assert output == {"ok": True, "result": {"passages": [
        {"n": n, "doc_id": f"YV-D00{n}", "title": "Park guide", "section": "Hours",
         "text": "x" * 430 + " " + "longword" * 5,
         "publisher": "Yeşilvadi Belediyesi (fictional)", "jurisdiction": "Yeşilvadi", "synthetic": True}
        for n in range(1, 6)
    ]}}
    from src.agent.context import ContextPolicy, render
    import json
    event = {"role": "tool", "tool": "search_documents", "observation": output}
    message, _, trimmed = render([event], "en", ContextPolicy(max_result_chars=8000))
    assert trimmed == 0 and json.loads(message)["events"][0]["observation"] == output
    output = registry.call("search_documents", {"query": "park", "k": 2})
    assert retriever.calls[-1] == ("park", "public", 2)
    assert [p["n"] for p in output["result"]["passages"]] == [6, 7]
    _error(registry.call("search_documents", {"query": "park", "role": "staff"}), "invalid_arguments")
    assert len(retriever.calls) == 2


@pytest.mark.parametrize("text,expected", [
    ("Open today", "Open today"),
    ("x" * 450, "x" * 450),
    ("x" * 451, "x" * 450 + "…"),
    ("x" * 449 + " two", "x" * 449 + "…"),
])
def test_concise_string_limit(text, expected):
    from src.tools.registry import _concise

    assert _concise(text) == expected


@pytest.mark.parametrize("passage,expected", [
    ("x" * 1000, {"text": "x" * 1000}),
    ("x" * 1290 + " " + "y" * 209, {"text": "x" * 1290 + "…", "truncated": True}),
    ("x" * 1500, {"text": "x" * 1300 + "…", "truncated": True}),
])
def test_search_passage_text_limit(registry, passage, expected):
    class Retriever:
        def search(self, query, *, role, k):
            return {"results": [dict(doc_id="YV-D001", title="Park guide", heading="Hours", text=passage)]}

    registry.context.retriever = Retriever()
    result = registry.call("search_documents", {"query": "park"})["result"]["passages"][0]
    assert {key: result[key] for key in ("text", "truncated") if key in result} == expected


def test_search_without_retriever(registry):
    _error(registry.call("search_documents", {"query": "park"}), "unavailable")


def test_unexpected_exception_is_sanitized(registry):
    class BrokenRetriever:
        def search(self, *args, **kwargs):
            raise RuntimeError("internal failure details")

    registry.context.retriever = BrokenRetriever()
    output = registry.call("search_documents", {"query": "park"})
    _error(output, "unavailable")
    assert "internal failure details" not in repr(output)


def test_ticket_status_success_and_unauthorized(registry):
    args = {"ticket_id": "YV-2026-000001", "contact_last4": "4821"}
    output = registry.call("get_ticket_status", args)
    assert output["ok"] is True
    assert output["result"]["ticket_id"] == args["ticket_id"]
    assert "contact_last4" not in output["result"]
    unauthorized = registry.call("get_ticket_status", {**args, "contact_last4": "0000"})
    _error(unauthorized, "not_authorized")
    assert registry.call("get_ticket_status", {**args, "ticket_id": "YV-2026-999999"}) == unauthorized


@pytest.mark.parametrize("args,row_field,row_value", [
    ({"dataset": "collection_schedule", "neighborhood": "Çınarlık", "filter": "recycling"},
     "waste_type", "recycling"),
    ({"dataset": "facilities", "neighborhood": "merkez", "filter": "library"},
     "type", "library"),
    ({"dataset": "fees", "filter": "marriage"}, "service", "Marriage application"),
])
def test_city_data_datasets(registry, args, row_field, row_value):
    output = registry.call("query_city_data", args)
    assert output["ok"] is True
    result = output["result"]
    assert set(result) == {"dataset", "rows", "total", "truncated"}
    assert result["dataset"] == args["dataset"]
    assert result["total"] == 1
    assert result["truncated"] is False
    assert result["rows"][0][row_field] == row_value
    assert "id" not in result["rows"][0] and "neighborhood_id" not in result["rows"][0]


def test_city_data_truncation_and_missing_neighborhood(registry):
    _error(registry.call("query_city_data", {"dataset": "collection_schedule"}), "invalid_arguments")
    result = registry.call("query_city_data", {"dataset": "facilities"})["result"]
    assert result["total"] >= 8
    assert result["truncated"] is True
    assert len(result["rows"]) == 5


def test_ticket_draft_confirmation_requires_a_later_turn(registry):
    original = registry.context.api.snapshot()["tickets"]
    registry.context.user_turn_index = 2
    output = registry.call("create_ticket_draft", {
        "category": "street_lighting", "urgency": "P3",
        "urgency_reason": "A single streetlight has failed.",
        "neighborhood": "Merkez", "street": None,
        "description": "A streetlight beside the library has been out since Monday.",
        "contact_last4": "0192", "language": "en",
    })
    assert output["ok"] is True
    draft = output["result"]
    assert "Nothing has been submitted yet" in draft["message"]
    assert registry.context.drafts_created_at_turn[draft["draft_id"]] == 2

    name = "confirm_ticket_draft"
    args = {"draft_id": draft["draft_id"], "citizen_confirmed": True}
    _error(registry.call(name, args), "confirmation_required")
    _error(registry.call(name, {**args, "draft_id": "DRAFT-9999"}), "confirmation_required")
    assert registry.context.api.snapshot()["tickets"] == original

    registry.context.user_turn_index += 1
    _error(registry.call(name, {**args, "citizen_confirmed": False}), "invalid_arguments")
    assert registry.context.api.snapshot()["tickets"] == original
    for message in ("", "More details?", "onaylamıyorum", "don’t confirm", "göndermeyin", "yes, cancel"):
        registry.context.citizen_text = message
        _error(registry.call(name, args), "confirmation_required")
    registry.context.citizen_text = "Yes, confirm"
    output = registry.call(name, args)
    assert output["ok"] is True
    assert output["result"]["target_hours"] == 72
    assert len(registry.context.api.snapshot()["tickets"]) == len(original) + 1


def test_new_draft_replaces_previous_pending_draft(registry):
    args = dict(category="street_lighting", urgency="P3", urgency_reason="One lamp failed.",
                neighborhood="Merkez", street=None, description="The lamp beside the library is out.",
                contact_last4="0192", language="en")
    registry.context.user_turn_index = 1
    first = registry.call("create_ticket_draft", args)["result"]
    assert "replaced_drafts" not in first
    second = registry.call("create_ticket_draft", {**args, "street": "Yaprak Sokak"})["result"]
    first_id, second_id = first["draft_id"], second["draft_id"]
    assert second["replaced_drafts"] == [first_id]
    assert registry.context.drafts_created_at_turn == {second_id: 1}
    assert [row["draft_id"] for row in registry.context.api.snapshot()["ticket_drafts"]] == [second_id]

    registry.context.user_turn_index = 2
    registry.context.citizen_text = "No problem, go ahead"
    _error(registry.call("confirm_ticket_draft", {"draft_id": first_id, "citizen_confirmed": True}),
           "confirmation_required")
    assert registry.call("confirm_ticket_draft", {"draft_id": second_id, "citizen_confirmed": True})["ok"]


@pytest.mark.parametrize("bad", [None, [], [["nested"]], {"unexpected": {"deep": [None, {}]}}])
def test_call_never_raises_for_malformed_inputs(registry, bad):
    _error(registry.call(bad, bad), "unknown_tool")
    for spec in registry.specs():
        _error(registry.call(spec.name, bad), "invalid_arguments")


def test_schema_subset_supports_nested_objects_and_type_unions():
    schema = {
        "type": "object",
        "required": ["details"],
        "properties": {"details": {
            "type": "object", "required": ["count"], "additionalProperties": False,
            "properties": {"count": {"type": ["integer", "null"], "minimum": 1, "maximum": 3}},
        }},
    }
    assert validate(schema, {"details": {"count": None}}) == []
    assert validate(schema, {"details": {"count": 2}}) == []
    for value in (True, 0, 4, [], {"count": 2}):
        assert validate(schema, {"details": {"count": value}})[0].startswith("$.details.count")


def test_sources_have_no_network_or_subprocess_imports():
    root = Path(__file__).resolve().parents[1]
    banned = r"(?:requests|urllib|http|socket|subprocess)\b"
    imports = re.compile(rf"(?m)^\s*(?:from\s+{banned}|import\s+(?:[^\n,]+,\s*)*{banned})")
    for directory in ("sandbox", "src/tools"):
        for path in (root / directory).rglob("*.py"):
            assert not imports.search(path.read_text(encoding="utf-8")), path

def test_status_lock_persists_until_new_session(registry):
    from src.agent.loop import AgentSession
    args = {"ticket_id": "YV-2026-000001", "contact_last4": "0000"}
    for _ in range(3):
        _error(registry.call("get_ticket_status", args), "not_authorized")
    args["contact_last4"] = "4821"
    locked = registry.call("get_ticket_status", args)
    _error(locked, "not_authorized")
    assert "Beyaz Masa in person" in locked["error"]["hint"]
    registry.context.drafts_created_at_turn["DRAFT-0001"] = 1
    registry.context.passage_count = 5
    AgentSession(None, registry)
    assert registry.context.drafts_created_at_turn == {} and registry.context.passage_count == 0
    assert registry.call("get_ticket_status", args)["ok"]


@pytest.mark.parametrize("value", ["١٢٣٤", "1234\n"])
def test_schema_matches_entire_ascii_pattern(value):
    assert validate({"type": "string", "pattern": r"\d{4}"}, value)


def test_search_includes_metadata_when_available(registry):
    class Published:
        def search(self, query, *, role, k):
            return {"results": [dict(doc_id="EX-SA-0001", title="Guide", heading="Hours",
                                     text="Open today", publisher="Sample", jurisdiction="Istanbul", synthetic=0)]}

    registry.context.retriever = Published()
    output = registry.call("search_documents", {"query": "hours"})
    passage = output["result"]["passages"][0]
    assert passage["publisher"] == "Sample"
    assert passage["jurisdiction"] == "Istanbul"
    assert passage["synthetic"] is False

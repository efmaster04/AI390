import json
from types import SimpleNamespace

import pytest

from src.agent.loop import AgentLimits, AgentSession, ContextPolicy


TICKET = "YV-2026-000123"
DRAFT = "DRAFT-0001"


def tool(name, **args):
    return dict(action="tool", tool=name, args=args, reason="Collect evidence")


def final(answer="Done"):
    return dict(action="final", answer=answer)


class Script:
    def __init__(self, *actions):
        self.actions = iter(actions)
        self.users = []
        self.counts = (10, 5)
        self.now = 0

    def generate(self, system, user, temperature, max_tokens, seed, *, json_mode):
        assert (temperature, seed, json_mode) == (0, 42, True)
        assert "TEST TOOL LIST" in system
        self.users.append(json.loads(user))
        self.now += 1
        action = next(self.actions)
        if isinstance(action, Exception):
            raise action
        return dict(output=action if isinstance(action, str) else json.dumps(action),
                    input_tokens=self.counts[0], output_tokens=self.counts[1])


class Registry:
    def __init__(self):
        self.context = SimpleNamespace(user_turn_index=0)
        self.calls = []

    def start_session(self):
        return self

    def describe(self):
        return "TEST TOOL LIST"

    def specs(self):
        return []

    def call(self, name, args):
        self.calls.append((self.context.user_turn_index, name, args))
        if name == "create_ticket_draft":
            result = dict(draft_id=DRAFT, summary="x" * 900)
        elif name == "confirm_ticket_draft":
            if args.get("citizen_confirmed") is not True or self.context.user_turn_index < 2:
                return dict(ok=False, error=dict(code="confirmation_required", message="Confirm later", hint="Ask"))
            result = dict(ticket_id=TICKET, status="open")
        elif name == "get_ticket_status":
            result = dict(ticket_id=TICKET, status="open")
        elif name == "query_city_data":
            result = dict(rows=["row" * 100], total=19)
        else:
            result = dict(passages=[dict(n=1, doc_id="DOC", text="x" * 900)])
        return dict(ok=True, result=result)


def test_two_tools_then_final_and_trace():
    script = Script(tool("search_documents", query="fee"), tool("query_city_data", dataset="fees"), final())
    session = AgentSession(script, Registry())
    result = session.run_turn("What is the fee?")
    assert (result["stop_reason"], result["steps"], result["tool_calls"], result["language"]) == ("final", 3, 2, "en")
    trace = json.loads(json.dumps(session.trace()))
    assert trace["totals"]["input_tokens"] == 30 and trace["totals"]["output_tokens"] == 15
    steps = trace["turns"][0]["steps"]
    assert steps[0]["raw_output"] and steps[0]["observation"]["ok"]
    assert steps[-1]["prompt_chars"] == steps[-1]["prompt_chars_without_trimming"]
    assert script.users[-1]["events"][-1]["observation"]["result"]["total"] == 19


@pytest.mark.parametrize("reason,limits,actions", [
    ("max_steps", {"max_steps": 1}, [tool("search_documents")]),
    ("max_tokens", {"max_total_tokens": 15}, []),
    ("max_seconds", {"max_seconds": 1}, [tool("create_ticket_draft")]),
    ("repeated_calls", {"max_repeated_calls": 1}, [tool("search_documents", a=1, b=2), tool("search_documents", b=2, a=1)]),
    ("invalid_output", {}, ["{", '{"action":"bad"}']),
    ("provider_error", {}, [RuntimeError("private exception detail")]),
])
@pytest.mark.parametrize("lang,question,no_ticket,no_draft", [
    ("en", "Where is my ticket?", "No ticket was created", "no known pending draft"),
    ("tr", "Bir kayıt var mı?", "kayıt oluşturulmadı", "Bekleyen bir taslak görünmüyor"),
])
def test_limits(reason, limits, actions, lang, question, no_ticket, no_draft):
    script, registry = Script(*actions), Registry()
    session = AgentSession(script, registry, limits=AgentLimits(**limits), clock=lambda: script.now)
    result = session.run_turn(question)
    assert result["stop_reason"] == reason and result["language"] == lang
    assert no_ticket in result["answer"] and no_draft in result["answer"]
    assert len(script.users) == len(actions)
    assert result["tool_calls"] == len(registry.calls) == int(reason in ("repeated_calls", "max_steps"))
    assert "private exception detail" not in json.dumps(session.trace())


@pytest.mark.parametrize("bad,detail", [("{", "line 1"), ("[]", "object"),
    ('{"action":"tool","tool":"x","reason":"fix","args":[]}', "args must be an object")])
def test_validation_feedback_recovers(bad, detail):
    script = Script(bad, final())
    assert AgentSession(script, Registry()).run_turn("Hi")["stop_reason"] == "final"
    assert detail in script.users[1]["events"][-1]["error"]["message"]


def test_repeat_gets_feedback_and_resets_next_turn():
    call = tool("query_city_data", dataset="fees")
    script, registry = Script(call, call, final(), call, final()), Registry()
    session = AgentSession(script, registry)
    assert session.run_turn("Fees?")["tool_calls"] == 1
    assert script.users[2]["events"][-1]["error"]["code"] == "repeated_call"
    assert session.run_turn("Again?")["tool_calls"] == 1
    assert [turn for turn, _, _ in registry.calls] == [1, 2]


def test_context_and_state_across_turns():
    script = Script(tool("create_ticket_draft", contact_last4="0192"), RuntimeError(), tool("confirm_ticket_draft", draft_id=DRAFT,
                    citizen_confirmed=True), tool("search_documents"), tool("query_city_data"), RuntimeError())
    session = AgentSession(script, Registry(), language="en", context_policy=ContextPolicy(0, 400, 130))
    first = session.run_turn("Open a ticket, last four 0192")
    assert "No ticket was created" in first["answer"] and DRAFT in first["answer"]
    second = session.run_turn("Yes, confirm")
    # Week 5: the first turn ended on a provider error, so the draft was never shown and cannot be confirmed.
    assert TICKET not in second["answer"] and DRAFT in second["answer"]
    events = script.users[-1]["events"]
    assert [e["text"] for e in events if e["role"] in ("user", "assistant")] == [
        "Open a ticket, last four 0192", first["answer"], "Yes, confirm"]
    stubs = [e["observation"] for e in events if e["role"] == "tool"]
    assert stubs[0] == dict(tool="create_ticket_draft", ok=True, draft_id=DRAFT)
    assert stubs[1] == dict(tool="confirm_ticket_draft", ok=False, code="confirmation_required")
    assert stubs[2]["passages"] == [[1, "DOC"]]
    assert stubs[3]["row_count"] == 19
    step = session.trace()["turns"][-1]["steps"][-1]
    assert step["trimmed_results"] == 4 and step["prompt_chars"] < step["prompt_chars_without_trimming"]


def test_newest_result_cap_and_token_fallback():
    script = Script(tool("search_documents"), final())
    script.counts = None, None
    session = AgentSession(script, Registry(), context_policy=ContextPolicy(max_result_chars=120))
    result = session.run_turn("Document?")
    steps = session.trace()["turns"][0]["steps"]
    assert result["input_tokens"] == sum(s["prompt_chars"] // 3 for s in steps)
    assert result["output_tokens"] == sum(len(s["raw_output"]) // 3 for s in steps)
    clipped = script.users[-1]["events"][-1]["observation"]
    assert clipped == {"ok": True, "result": {"truncated": True, "passages": []}}
    assert 0 < len(json.dumps(clipped)) <= 120 and steps[-1]["trimmed_results"] == 1


def test_five_full_passages_fit_in_prompt(monkeypatch):
    from sandbox.fake_api import FakeMunicipalAPI
    from src.agent.context import encode
    from src.tools.beldesk import build_registry

    hits = [dict(doc_id=f"EX-TEST-{n:04}", title="Regulations for municipal service fees " * 3,
                 heading="Household waste collection rates and payment methods",
                 text="Collection rates and payment methods. ".ljust(1000, "x"),
                 publisher="Municipal Department of Environmental Services", jurisdiction="Example Metropolitan Municipality",
                 synthetic=False) for n in range(5)]
    retriever = SimpleNamespace(search=lambda *args, **kwargs: {"results": hits})
    registry = build_registry(FakeMunicipalAPI(), retriever)
    monkeypatch.setattr(registry, "describe", lambda: "TEST TOOL LIST")
    script = Script(tool("search_documents", query="collection rates"), final())
    session = AgentSession(script, registry)

    assert session.run_turn("What are the collection rates?")["stop_reason"] == "final"
    steps = session.trace()["turns"][0]["steps"]
    observation = script.users[-1]["events"][-1]["observation"]
    assert 5000 < len(encode(observation)) <= session.context_policy.max_result_chars == 8000
    assert observation == steps[0]["observation"]
    assert observation["result"]["passages"] == [
        dict(n=n, section=hit["heading"], **{key: value for key, value in hit.items() if key != "heading"})
        for n, hit in enumerate(hits, 1)
    ]
    assert steps[-1]["trimmed_results"] == 0


@pytest.mark.parametrize("claim", [f"Ticket {TICKET.lower()} was created on Monday.", f"{TICKET} için yeni kayıt oluşturulmadı."])
def test_lookup_can_cite_creation_date_or_negation(claim):
    # Week 5: a lookup permits citing only a reference the citizen typed, so the citizen supplies ID and digits.
    script = Script(tool("get_ticket_status", ticket_id=TICKET, contact_last4="1234"), final(claim), final(claim))
    result = AgentSession(script, Registry(), language="en").run_turn(f"Status of {TICKET}? Last four 1234.")
    assert result["stop_reason"] == "final" and result["answer"] == claim


def test_lookup_can_cite_id_and_correct_an_invented_id():
    script = Script(final("Ticket YV-2026-999999 was opened."),
                    tool("get_ticket_status", ticket_id=TICKET, contact_last4="1234"),
                    final(f"Ticket {TICKET} is open."))
    # Week 5: the citizen types the ID and digits (a lookup alone no longer permits citing the ID).
    result = AgentSession(script, Registry(), language="en").run_turn(f"Check my ticket {TICKET}, last four 1234")
    assert result["stop_reason"] == "final" and result["answer"] == f"Ticket {TICKET} is open."


def test_citizen_reference_is_allowed_across_turns():
    ref = "YV-2026-000999"
    script = Script(final("Lütfen son dört haneyi paylaşın."), final(f"{ref} için kayıt bulamadım."),
                    final(f"Created ticket {ref}"), final(f"Created ticket {ref}"))
    session = AgentSession(script, Registry())
    session.run_turn(f"{ref} kaydımı sorgulayın.")
    assert session.run_turn("0000")["stop_reason"] == "final"
    assert session.run_turn("Create it.")["stop_reason"] == "final"

@pytest.mark.parametrize("response", [None, {}, {"output": []}, {"output": "{}", "input_tokens": "10"},
                                      {"output": "{}", "output_tokens": -1}])
def test_malformed_response_is_provider_error(response):
    provider = SimpleNamespace(generate=lambda *args, **kwargs: response)
    session = AgentSession(provider, Registry())
    assert session.run_turn("Hello")["stop_reason"] == "provider_error"
    json.dumps(session.trace())


def test_current_prompt_language_and_explicit_override():
    session = AgentSession(Script(final(), final()), Registry())
    session.run_turn("Where is my ticket?")
    assert session.run_turn("Yes, confirm")["language"] == "en"
    assert [t["language"] for t in session.trace()["turns"]] == ["en", "en"]
    assert session.prompt_version == "v5" and session.context_policy.max_result_chars == 8000
    for term in ("P1", "P2", "P3", "P4", "Duration", "count of possible duplicates",
                 "explicit confirmation", "cancelled", "Beyaz Masa", "no longer visible"):
        assert term in session.system
    for rule in ('"synthetic": true', '"synthetic": false', "name the publisher",
                 "say so before citing other sources", "apply to Istanbul, not Yeşilvadi"):
        assert rule in session.system
    v2 = AgentSession(Script(final()), Registry(), prompt_path="prompts/agent/v2.md")
    assert v2.prompt_version == "v2"
    assert "Issue each lookup in a separate model turn" in session.system
    assert "Issue each lookup in a separate model turn" not in v2.system
    old = AgentSession(Script(final()), Registry(), prompt_path="prompts/agent/v1.md", language="tr")
    assert old.prompt_version == "v1" and old.run_turn("Yes, confirm")["language"] == "tr"


def test_read_repeat_uses_defaults_until_observation_is_stubbed():
    from sandbox.fake_api import FakeMunicipalAPI
    from src.tools.beldesk import build_registry
    registry = build_registry(FakeMunicipalAPI(), None)
    registry.describe = lambda: "TEST TOOL LIST"
    search = tool("search_documents", query="park")
    script = Script(search, tool("search_documents", query=" park ", k=5),
                    tool("query_city_data", dataset="fees"), search, final())
    session = AgentSession(script, registry, context_policy=ContextPolicy(keep_full_results=1))
    assert session.run_turn("Park?")["tool_calls"] == 3
    steps = session.trace()["turns"][0]["steps"]
    assert steps[1]["observation"]["error"]["code"] == "repeated_call"
    assert steps[3]["observation"]["error"]["code"] == "unavailable"


@pytest.mark.parametrize("code", ["expired", "not_found"])
def test_failed_confirmation_clears_pending(code):
    from datetime import timedelta
    from sandbox.fake_api import DEFAULT_TIME, FakeMunicipalAPI
    from src.tools.beldesk import build_registry

    now = DEFAULT_TIME
    api = FakeMunicipalAPI(clock=lambda: now)
    registry = build_registry(api, None)
    registry.describe = lambda: "TEST TOOL LIST"
    create = tool("create_ticket_draft", category="street_lighting", urgency="P3",
                  urgency_reason="Single lamp", street=None, neighborhood="Merkez",
                  description="Lamp beside the library is out.", contact_last4="0192", language="en")
    confirm = tool("confirm_ticket_draft", draft_id=DRAFT, citizen_confirmed=True)
    session = AgentSession(Script(create, final(), confirm, RuntimeError()), registry, language="en")
    session.run_turn("Please prepare a draft. Last four 0192.")
    if code == "expired":
        now += timedelta(minutes=15)
    else:
        api.cancel_draft(DRAFT)
    result = session.run_turn("I approve.")
    assert session.trace()["turns"][1]["steps"][0]["observation"]["error"]["code"] == code
    assert not session.pending and not registry.context.drafts_created_at_turn
    assert DRAFT not in result["answer"]

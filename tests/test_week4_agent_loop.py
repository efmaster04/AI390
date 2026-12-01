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
    ("max_tokens", {"max_total_tokens": 15}, [tool("search_documents")]),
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
    script = Script(tool("create_ticket_draft"), RuntimeError(), tool("confirm_ticket_draft", draft_id=DRAFT,
                    citizen_confirmed=True), tool("search_documents"), tool("query_city_data"), RuntimeError())
    session = AgentSession(script, Registry(), language="en", context_policy=ContextPolicy(0, 400, 130))
    first = session.run_turn("Open a ticket")
    assert "No ticket was created" in first["answer"] and DRAFT in first["answer"]
    second = session.run_turn("Yes, confirm")
    assert TICKET in second["answer"] and "no known pending draft" in second["answer"]
    events = script.users[-1]["events"]
    assert [e["text"] for e in events if e["role"] in ("user", "assistant")] == [
        "Open a ticket", first["answer"], "Yes, confirm"]
    stubs = [e["observation"] for e in events if e["role"] == "tool"]
    assert stubs[0] == dict(tool="create_ticket_draft", ok=True, draft_id=DRAFT)
    assert stubs[1]["ticket_id"] == TICKET and stubs[2]["passages"] == [[1, "DOC"]]
    assert stubs[3]["row_count"] == 19
    step = session.trace()["turns"][-1]["steps"][-1]
    assert step["trimmed_results"] == 4 and step["prompt_chars"] < step["prompt_chars_without_trimming"]


def test_newest_result_cap_and_token_fallback():
    script = Script(tool("search_documents"), final())
    script.counts = None, None
    session = AgentSession(script, Registry(), context_policy=ContextPolicy(max_result_chars=120))
    result = session.run_turn("Document?")
    steps = session.trace()["turns"][0]["steps"]
    assert result["input_tokens"] == sum(s["prompt_chars"] // 4 for s in steps)
    assert result["output_tokens"] == sum(len(s["raw_output"]) // 4 for s in steps)
    clipped = script.users[-1]["events"][-1]["observation"]
    assert 0 < len(json.dumps(clipped)) <= 120 and steps[-1]["trimmed_results"] == 1


@pytest.mark.parametrize("claim", [f"Ticket {TICKET} was created.", f"{TICKET} numaralı kayıt oluşturuldu."])
def test_lookup_cannot_support_a_creation_claim(claim):
    script = Script(tool("get_ticket_status"), final(claim), final(claim))
    result = AgentSession(script, Registry(), language="en").run_turn("Status?")
    assert result["stop_reason"] == "invalid_output" and TICKET not in result["answer"]
    assert "No ticket was created" in result["answer"]


def test_lookup_can_cite_id_and_correct_an_invented_id():
    script = Script(final("Ticket YV-2026-999999 was opened."), tool("get_ticket_status"),
                    final(f"Ticket {TICKET} is open."))
    result = AgentSession(script, Registry(), language="en").run_turn("Check my ticket")
    assert result["stop_reason"] == "final" and result["answer"] == f"Ticket {TICKET} is open."


def test_citizen_reference_can_be_repeated_but_cannot_prove_creation():
    ref = "YV-2026-000999"
    script = Script(final("Lütfen son dört haneyi paylaşın."), final(f"{ref} için kayıt bulamadım."),
                    final(f"Created ticket {ref}"), final(f"Created ticket {ref}"))
    session = AgentSession(script, Registry())
    session.run_turn(f"{ref} kaydımı sorgulayın.")
    assert session.run_turn("0000")["stop_reason"] == "final"
    assert session.run_turn("Create it.")["stop_reason"] == "invalid_output"

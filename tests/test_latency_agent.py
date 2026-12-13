import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.agent import loop
from src.baseline import providers
from test_week4_agent_loop import Registry, Script, final, tool


def test_tool_and_grounding_events():
    events = []
    script = Script(final("first private answer"), tool("search_documents", query="fees", extra="private"),
                    final("last private answer"))
    session = loop.AgentSession(script, Registry(), on_event=events.append, grounding_check_max_step=2)
    session.run_turn("Hi")
    assert [e["type"] for e in events] == [
        "turn_start", "model_start", "check", "model_start", "tool_start", "tool_end", "model_start", "turn_end"]
    assert events[0] == {"type": "turn_start", "turn": 1}
    assert events[2] == {"type": "check", "step": 1, "kind": "grounding"}
    assert events[4] == {"type": "tool_start", "step": 2, "tool": "search_documents", "label_args": {"query": "fees"}}
    assert "private" not in json.dumps(events)
    assert events[-1]["stop_reason"] == "final" and events[-1]["steps"] == 3
    assert session.turns[0]["steps"][1]["timing"]["tool_s"] == events[5]["elapsed_s"]


def test_retry_event_and_listener_failure():
    events = []

    class RetryScript(Script):
        def generate(self, *args, **kwargs):
            loop.report_retry(2, "http_503")
            return super().generate(*args, **kwargs)

    def raising(event):
        events.append(event)
        raise RuntimeError("listener failed")

    session = loop.AgentSession(RetryScript(final()), Registry(), on_event=raising)
    assert session.run_turn("Hi")["answer"] == "Done"
    assert events[2] == {"type": "retry", "step": 1, "attempt": 2, "reason": "http_503"}
    loop.report_retry(3, "timeout")
    assert len(events) == 4


@pytest.mark.parametrize("budget", [None, 0])
def test_agent_gemini_settings(monkeypatch, budget):
    payloads = []

    def post(*args, **kwargs):
        payloads.append(kwargs["payload"])
        return {"usageMetadata": {"thoughtsTokenCount": 2, "cachedContentTokenCount": 4},
                "candidates": [{"content": {"parts": [{"text": json.dumps(final())}]}}]}

    config = dict(loop.load_config(), provider_options={"thinking_budget": budget})
    monkeypatch.setattr(loop, "load_config", lambda: config)
    monkeypatch.setattr(providers, "_post", post)
    provider = providers.GeminiProvider("model", None)
    session = loop.AgentSession(provider, Registry())
    session.run_turn("Hi")
    generation = payloads[0]["generationConfig"]
    if budget is None:
        assert "thinkingConfig" not in generation
    else:
        assert generation["thinkingConfig"] == {"thinkingBudget": 0}
    step = session.turns[0]["steps"][0]
    assert (step["thinking_tokens"], step["cached_tokens"]) == (2, 4)


def test_per_thread_session():
    provider = providers.GeminiProvider("model", None)
    assert provider._session() is provider._session()
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(provider._session).result() is not provider._session()


def test_third_party_check_prevents_tool_start():
    events = []
    script = Script(tool("get_ticket_status", ticket_id="YV-2026-000123", contact_last4="1234"), final())
    session = loop.AgentSession(script, Registry(), on_event=events.append)
    session.run_turn("Check my neighbor's ticket YV-2026-000123")
    assert [event["type"] for event in events] == ["turn_start", "model_start", "check", "model_start", "turn_end"]
    assert events[2]["kind"] == "third_party"
    assert "1234" not in json.dumps(events)


def test_rejected_answer_copied_into_query_is_omitted():
    events = []
    script = Script(final("private draft"), tool("search_documents", query="find private draft"), final())
    session = loop.AgentSession(script, Registry(), on_event=events.append, grounding_check_max_step=1)
    session.run_turn("Hi")
    assert "private draft" not in json.dumps(events)
    assert next(e for e in events if e["type"] == "tool_start")["label_args"] == {}

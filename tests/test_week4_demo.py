"""Week 4 browser contract. Only loopback HTTP and the scripted model are used."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import json
import sqlite3
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from tools.demo.server import Demo, EXAMPLES, IDLE_SECONDS, SESSION_HEADER, Server


@contextmanager
def running(demo, code):
    with Server(0, demo, code) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def client(monkeypatch, capfd, tmp_path):
    sentinel = "fixture-private-value-8401"
    monkeypatch.setenv("GEMINI_API_KEY", sentinel)
    demo = Demo("scripted", "none", tmp_path / "missing", 30)
    with running(demo, "test-code") as url:
        def call(path, data=None, sid=None, *, code="test-code", media="application/json"):
            headers = {"Content-Type": media, "X-Demo-Code": code}
            if sid:
                headers[SESSION_HEADER] = sid
            req = Request(url + path, None if data is None else json.dumps(data).encode(), headers)
            try:
                response = urlopen(req, timeout=5)
            except HTTPError as exc:
                response = exc
            with response:
                raw = response.read().decode()
                assert sentinel not in raw
                assert response.headers["X-Content-Type-Options"] == "nosniff"
                assert response.headers["Cache-Control"] == "no-store"
                assert response.headers["Referrer-Policy"] == "no-referrer"
                assert "raw_output" not in raw
                assert "Demo fixture" not in raw
                return response.status, raw if path == "/" else json.loads(raw), response.headers
        yield call, demo
    out, err = capfd.readouterr()
    assert sentinel not in out + err
    assert "private-message-marker" not in out + err
    assert all(message not in out + err for examples in EXAMPLES.values() for _, message in examples)


def session(call):
    status, data, headers = call("/session", {})
    assert status == 201 and data == {}
    return headers[SESSION_HEADER]


def turn(call, sid, message):
    return call("/turn", {"message": message}, sid)[1]


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_two_turns_and_seed_lookup(client, lang):
    call, _ = client
    sid = session(call)
    lamp, confirm, lookup = [item[1] for item in EXAMPLES[lang][:3]]
    first = turn(call, sid, lamp)
    draft = first["sandbox"]["drafts"][0]
    assert first["sandbox"]["tickets"] == []
    assert first["language"] == lang and first["stop_reason"] == "final"
    assert first["steps"][0]["observation"]["draft_id"] == draft["id"]
    assert first["steps"][0]["risk"] == "write"
    second = turn(call, sid, confirm)
    ticket = second["sandbox"]["tickets"][0]
    assert ticket == dict(id=second["steps"][0]["observation"]["ticket_id"],
                          category="street_lighting", urgency="P3", target_hours=72)
    assert second["sandbox"]["drafts"] == [] and ticket["id"] in second["answer"]
    third = turn(call, sid, lookup)
    assert third["steps"][0]["risk"] == "read"
    assert third["steps"][0]["observation"]["status"] == "open"
    assert third["sandbox"] == second["sandbox"]
    assert third["usage"]["steps"] == 2 and third["mode_used"] == "none"


def test_isolation_and_reset(client):
    call, _ = client
    a, b = session(call), session(call)
    assert a != b
    turn(call, a, EXAMPLES["en"][0][1])
    empty = {"drafts": [], "tickets": []}
    assert turn(call, b, "Yes, confirm")["sandbox"] == empty
    assert turn(call, a, "Yes, confirm")["sandbox"]["tickets"]
    assert call("/reset", {}, a)[1]["sandbox"] == empty
    assert turn(call, a, "Yes, confirm")["sandbox"] == empty


def test_request_contract_and_privacy(client):
    call, _ = client
    sid = session(call)
    assert call("/")[0] == 200
    limits = call("/info")[1]["limits"]
    assert limits["max_steps"] > 0
    assert limits["max_seconds"] == 75 and limits["label"] == "demo limit"
    for path in ("/info", "/session", "/turn", "/reset"):
        assert call(path, None if path == "/info" else {}, code="wrong")[0] == 403
    assert call("/turn", {}, sid, media="text/plain")[0] == 415
    for message in ("x" * 601, " ", None):
        assert call("/turn", {"message": message}, sid)[0] == 400
    assert turn(call, "invalid", "private-message-marker")["error"] == "session"
    assert turn(call, sid, "private-message-marker")["stop_reason"] == "final"


def test_server_wide_budget_mid_turn(client):
    call, demo = client
    demo.counted.limit = 1
    a, b = session(call), session(call)
    partial = turn(call, a, EXAMPLES["tr"][0][1])
    assert partial["error"] == "budget" and partial["sandbox"]["drafts"]
    assert turn(call, b, "hello")["error"] == "budget"
    call("/reset", {}, a)
    assert turn(call, a, "hello")["error"] == "budget"
    assert demo.counted.calls == 1


def test_eviction_and_expiry(client):
    call, demo = client
    from tools.demo.server import EVICT_AFTER_SECONDS, MAX_SESSIONS
    oldest = session(call)
    for _ in range(MAX_SESSIONS - 1):
        newest = session(call)
    thread = demo.sessions[oldest].executor.submit(threading.current_thread).result()
    demo.sessions[oldest].touched -= EVICT_AFTER_SECONDS + 1   # only a long-idle session is replaced
    newest = session(call)
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert call("/reset", {}, oldest)[1]["error"] == "session"
    thread = demo.sessions[newest].executor.submit(threading.current_thread).result()
    demo.sessions[newest].touched -= IDLE_SECONDS
    assert call("/reset", {}, newest)[1]["error"] == "session"
    thread.join(timeout=2)
    assert not thread.is_alive()


def test_fictional_search_fallback(tmp_path):
    demo = Demo("scripted", "auto", tmp_path / "absent", 1)
    assert demo.info["mode_used"] == "bm25" and demo.info["chunk_count"] > 0
    assert demo.search.search("nikâh")["results"]


def test_sqlite_passage_trace_without_audit(tmp_path):
    from scripts.build_index import build_index
    from tools.demo.server import public_step

    db = tmp_path / "index.sqlite"
    build_index(db, no_embed=True, external_dir=tmp_path / "no-external-docs")
    demo = Demo("scripted", "auto", db, 1)
    assert demo.info["mode_used"] == "bm25"
    assert demo.info["chunk_count"] > 0
    agent = demo.new().agent
    args = {"query": "nikâh private-message-marker"}
    observation = agent.registry.call("search_documents", args)
    step = public_step(dict(action="tool", tool="search_documents", args=args, observation=observation),
                       agent.specs)
    passages = step["observation"]["passages"]
    assert passages and all(set(p) == {"n", "title", "publisher", "synthetic"} for p in passages)
    assert passages[0]["synthetic"] and passages[0]["publisher"]
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM retrieval_log").fetchone()[0] == 0


def test_full_server_keeps_active_sessions_and_caps_connections():
    import socket
    from tools.demo import server as demo_server

    demo = demo_server.Demo("scripted", "none", demo_server.DEFAULT_DB, 50)
    for _ in range(demo_server.MAX_SESSIONS):
        status, _, headers = demo.handle("/session", "", "")
        assert status == 201 and headers
    first = next(iter(demo.sessions))
    status, body, _ = demo.handle("/session", "", "")
    assert status == 429 and body["error"] == "busy" and first in demo.sessions
    demo.sessions[first].touched -= demo_server.EVICT_AFTER_SECONDS + 1
    status, _, _ = demo.handle("/session", "", "")
    assert status == 201 and first not in demo.sessions

    srv = demo_server.Server(0, demo, "code")
    import threading
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        socks = [socket.create_connection(srv.server_address, timeout=5) for _ in range(demo_server.MAX_CONNECTIONS + 6)]
        import time as _t
        _t.sleep(0.5)
        assert srv.connections._value == 0          # the cap is reached, extra sockets were refused
        for s in socks:
            s.close()
    finally:
        srv.shutdown()
        srv.server_close()


@contextmanager
def blocked_calls(monkeypatch, demo, message, count=1):
    entered = threading.Barrier(count + 1)
    release = threading.Event()
    generate = type(demo.script).generate

    def blocking_generate(self, system, user, *args, **kwargs):
        if json.loads(user)["events"][-1].get("text") == message:
            entered.wait(timeout=4)
            assert release.wait(timeout=5)
        return generate(self, system, user, *args, **kwargs)

    monkeypatch.setattr(type(demo.script), "generate", blocking_generate)
    try:
        yield entered
    finally:
        release.set()


def test_other_session_progresses_during_blocked_turn(client, monkeypatch):
    call, demo = client
    first = session(call)
    with ThreadPoolExecutor(1) as pool:
        with blocked_calls(monkeypatch, demo, "wait") as entered:
            slow = pool.submit(turn, call, first, "wait")
            entered.wait(timeout=4)
            other = session(call)
            assert turn(call, other, "hello")["stop_reason"] == "final"
            assert call("/reset", {}, other)[0] == 200
            assert not slow.done()
        assert slow.result()["stop_reason"] == "final"


def test_concurrent_turns_in_one_session_preserve_draft(client, monkeypatch):
    call, demo = client
    sid = session(call)
    draft, confirm = (item[1] for item in EXAMPLES["en"][:2])
    with blocked_calls(monkeypatch, demo, draft) as entered:
        first = demo.submit("/turn", sid, draft)
        entered.wait(timeout=4)
        second = demo.submit("/turn", sid, confirm)
        assert not second.running() and not second.done()
    assert first.result(timeout=3)[1]["sandbox"]["drafts"]
    panel = second.result(timeout=3)[1]["sandbox"]
    assert len(panel["tickets"]) == 1 and not panel["drafts"]


def test_seventh_turn_is_busy_and_slots_recover(client, monkeypatch):
    call, demo = client
    ids = [session(call) for _ in range(7)]
    with ThreadPoolExecutor(6) as pool:
        with blocked_calls(monkeypatch, demo, "wait", 6) as entered:
            jobs = [pool.submit(turn, call, sid, "wait") for sid in ids[:6]]
            entered.wait(timeout=4)
            assert call("/turn", {"message": "hello"}, ids[6])[:2] == (429, {"error": "busy"})
            assert call("/reset", {}, ids[6])[0] == 200
        assert all(job.result()["stop_reason"] == "final" for job in jobs)
    assert turn(call, ids[6], "hello")["stop_reason"] == "final"
    assert demo.counted.calls == 7


def test_concurrent_counted_provider_caps_calls():
    from src.baseline.providers import ProviderError
    from tools.demo.server import CountedProvider

    class Model:
        def generate(self):
            return True

    provider = CountedProvider(Model(), 4)
    start = threading.Barrier(12)

    def attempt(_):
        start.wait(timeout=3)
        try:
            return provider.generate_with_budget(2)
        except ProviderError:
            return False

    with ThreadPoolExecutor(12) as pool:
        assert sum(pool.map(attempt, range(12))) == provider.calls == 4


def test_state_is_private_and_control_timeout_cancels_queued_reset(client, monkeypatch):
    call, demo = client
    a, b = session(call), session(call)
    panel = turn(call, a, EXAMPLES["en"][0][1])["sandbox"]
    assert panel["drafts"]
    assert call("/state", sid=a)[:2] == (200, {"sandbox": panel})
    assert call("/state", sid=b)[1] == {"sandbox": {"drafts": [], "tickets": []}}
    assert call("/state", sid=a, code="wrong")[0] == 403
    assert call("/state")[0] == 404
    monkeypatch.setattr("tools.demo.server.CONTROL_TIMEOUT", 0.1)
    with blocked_calls(monkeypatch, demo, "wait") as entered:
        job = demo.submit("/turn", a, "wait")
        entered.wait(timeout=4)
        for path, data in (("/reset", {}), ("/state", None)):
            assert call(path, data, a)[:2] == (503, {"error": "busy"})
    assert job.result(timeout=2)[1]["sandbox"] == panel
    assert call("/state", sid=a)[1]["sandbox"] == panel


def test_quick_retry_recovers_from_overloaded_model():
    import pytest
    from src.baseline.providers import ProviderError
    from tools.demo.server import QuickRetryProvider

    class Flaky:
        def __init__(self, failures, retryable=True):
            self.failures, self.retryable, self.budgets = failures, retryable, []

        def generate_with_budget(self, seconds, *args, **kwargs):
            self.budgets.append(seconds)
            if self.failures:
                self.failures -= 1
                raise ProviderError("HTTP 503", retryable=self.retryable)
            return {"output": "{}", "input_tokens": 1, "output_tokens": 1}

    flaky = Flaky(2)
    quick = QuickRetryProvider(flaky, pause=0)
    assert quick.generate_with_budget(60, "s", "u", 0, 10, 42)["output"] == "{}"
    assert quick.retries == 2 and max(flaky.budgets) <= quick.attempt_seconds   # no attempt may eat the turn

    with pytest.raises(ProviderError):
        QuickRetryProvider(Flaky(99), attempts=3, pause=0).generate_with_budget(60, "s", "u", 0, 10, 42)
    fatal = Flaky(1, retryable=False)
    with pytest.raises(ProviderError):
        QuickRetryProvider(fatal, pause=0).generate_with_budget(60, "s", "u", 0, 10, 42)
    assert len(fatal.budgets) == 1                                             # a permanent error is not retried


def test_turn_stream_and_legacy_contract(tmp_path, monkeypatch):
    demo = Demo("scripted", "none", tmp_path / "missing", 30)
    with running(demo, "") as url:
        def post(path, payload, headers=None):
            req = Request(url + path, json.dumps(payload).encode(),
                          {"Content-Type": "application/json", **(headers or {})})
            return urlopen(req, timeout=5)

        def new_sid():
            with post("/session", {}) as response:
                return response.headers[SESSION_HEADER]

        with urlopen(url + "/info") as response:
            info = json.load(response)
        assert info["address"] == url.replace("127.0.0.1", "localhost")
        assert info["notice"] is None and info["lan"] is False
        message = {"message": EXAMPLES["tr"][0][1]}
        with post("/turn", message, {SESSION_HEADER: new_sid()}) as response:
            assert response.headers.get_content_type() == "text/event-stream"
            legacy = json.load(response)

        with post("/turn", message, {SESSION_HEADER: new_sid(), "X-Demo-Stream": "1"}) as response:
            assert response.headers["Content-Type"] == "application/x-ndjson; charset=utf-8"
            lines = response.readlines()
        assert all(line.endswith(b"\n") for line in lines)
        *events, result = map(json.loads, lines)
        assert result["event"] == "result" and result["body"].keys() == legacy.keys()
        assert all({"model_s", "tool_s"} <= step.keys() for step in result["body"]["steps"])
        model, start, end, last = events
        assert model == {"event": "status", "type": "model_start", "step": 1}
        assert last == dict(model, step=2)
        assert start == dict(model, type="tool_start", tool="create_ticket_draft", risk="write", label="")
        assert end.pop("elapsed_s") >= 0
        assert end == dict(model, type="tool_end", tool=start["tool"], ok=True)

        def broken(*args, **kwargs):
            raise RuntimeError("private-marker")

        from src.agent.loop import AgentSession
        monkeypatch.setattr(AgentSession, "run_turn", broken)
        with post("/turn", message, {SESSION_HEADER: new_sid(), "X-Demo-Stream": "1"}) as response:
            assert list(map(json.loads, response)) == [{"event": "result", "body": {"error": "server"}}]


def test_retry_reaches_only_current_worker_turn(tmp_path, monkeypatch):
    from queue import Queue
    from tools.demo.server import QuickRetryProvider, public_event
    from src.baseline.providers import ProviderError

    demo = Demo("scripted", "none", tmp_path / "missing", 30)
    barrier = threading.Barrier(2)
    generate = demo.counted.generate_with_budget
    local = threading.local()

    def flaky(*args, **kwargs):
        if not getattr(local, "tried", False):
            local.tried = True
            barrier.wait(timeout=3)
            raise ProviderError("HTTP 503", retryable=True)
        return generate(*args, **kwargs)

    monkeypatch.setattr(demo.counted, "generate_with_budget", flaky)
    try:
        jobs = []
        for _ in range(2):
            sid = demo.handle("/session", "", "")[2][SESSION_HEADER]
            agent = demo.sessions[sid].conversation.agent
            agent.provider = QuickRetryProvider(demo.counted, pause=0)
            events = Queue()
            jobs.append((demo.submit("/turn", sid, "hello", events), events))
        for job, events in jobs:
            assert job.result(timeout=5)[1]["stop_reason"] == "final"
            assert list(events.queue) == [
                dict(event="status", type="model_start", step=1),
                dict(event="status", type="retry", attempt=2, reason="http_503"),
            ]
    finally:
        demo.close()
    event = dict(type="tool_start", step=1, tool="search_documents",
                 label_args={"query": "a" * 150}, answer="private-marker")
    assert public_event(event, {}) == dict(event="status", type="tool_start", step=1,
                                           tool="search_documents", risk=None, label="a" * 80)


def test_live_progress_and_heartbeat_before_model_finishes(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.demo.server.HEARTBEAT_SECONDS", 0.05)
    demo = Demo("scripted", "none", tmp_path / "missing", 30)
    with running(demo, "") as url:
        sid = demo.handle("/session", "", "")[2][SESSION_HEADER]
        headers = {"Content-Type": "application/json", "X-Demo-Stream": "1", SESSION_HEADER: sid}
        req = Request(url + "/turn", b'{"message":"wait"}', headers)
        with blocked_calls(monkeypatch, demo, "wait") as entered:
            response = urlopen(req, timeout=3)
            with response:
                entered.wait(timeout=3)
                assert json.loads(response.readline()) == dict(event="status", type="model_start", step=1)
                assert json.loads(response.readline()) == {"event": "wait"}

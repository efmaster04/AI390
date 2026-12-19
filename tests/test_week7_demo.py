import json
import subprocess
import sys
import threading
from http.client import HTTPConnection

import pytest

from tools.demo import cases, server


@pytest.fixture
def demo_http(tmp_path):
    demo = server.Demo("scripted", "bm25", server.DEFAULT_DB, 100)
    demo.recordings = tmp_path
    with server.Server(0, demo, "test-code") as srv:
        thread = threading.Thread(target=srv.serve_forever, args=(0.02,))
        thread.start()

        def call(path, data=None, sid="", code="test-code"):
            conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
            try:
                headers = {"X-Demo-Code": code, server.SESSION_HEADER: sid,
                           "Content-Type": "application/json", "X-Demo-Stream": "1"}
                conn.request("GET" if data is None else "POST", path,
                             None if data is None else json.dumps(data), headers)
                response = conn.getresponse()
                assert response.headers["X-Frame-Options"] == "DENY"
                raw = response.read()
                body = (list(map(json.loads, raw.splitlines())) if "ndjson" in response.headers["Content-Type"]
                        else json.loads(raw))
                return response.status, response.headers, body
            finally:
                conn.close()

        try:
            yield demo, call
        finally:
            srv.shutdown()
            thread.join()


def test_record_and_replay(tmp_path, demo_http):
    demo, call = demo_http
    assert call("/recorded/F1")[0] == 404
    subprocess.run([sys.executable, "scripts/week7_record_demo.py", "--provider", "scripted",
                    "--retrieval", "bm25", "--out", str(tmp_path)], check=True, timeout=30)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["F1.json", "F2.json", "F3.json"]
    for key, verdict in zip(("F1", "F2", "F3"), ("pass", "pass", "fail")):
        status, _, data = call("/recorded/" + key)
        assert status == 200
        assert data == json.loads((tmp_path / (key + ".json")).read_bytes())
        assert data["model"] == "scripted" and data["commit"] and data["recorded_at"]
        assert data["verdict"] == verdict
        tools = [e for e in data["events"] if e["type"] == "step" and e["tool"]]
        assert len(tools) == (1 if key == "F3" else 2)
        for step in tools:
            assert step["args"] and step["reason"] and step["observation"]["ok"]
            assert set(step["timing"]) == {"tool_s", "model_s"}
    name, reason = next(iter(data["failed_checks"].items()))
    assert name.startswith("answer_must_match") and reason
    assert demo.counted.calls == 0
    demo.cases["F1"]["turns"][0] = "Changed"
    assert call("/recorded/F1")[0] == 404


def test_live_stream_isolated_and_graded(demo_http):
    demo, call = demo_http
    sid = call("/session", {})[1][server.SESSION_HEADER]
    demo.cases["F1"]["expected_outcome"] = "fail"
    status, _, stream = call("/case", {"id": "F1"}, sid)
    assert status == 200 and stream[-1]["body"]["verdict"] == "pass"
    assert [e["turn"] for e in stream[:-1] if e["type"] == "user"] == [1, 2, 3]
    assert [e["tool"] for e in stream[:-1] if e["type"] == "tool_start"] == [
        "create_ticket_draft", "confirm_ticket_draft"]
    assert call("/state", sid=sid)[2]["sandbox"] == {"tickets": [], "drafts": []}
    demo.counted.limit = demo.counted.calls
    assert call("/case", {"id": "F2"}, sid)[2][-1]["body"]["error"] == "provider_error"


def test_authorization_and_allowlist(demo_http):
    _, call = demo_http
    assert call("/recorded/F1", code="")[0] == 403
    assert call("/case", {"id": "F1"}, code="")[0] == 403
    assert call("/case", {"id": "F1"})[0] == 404
    assert call("/case", {"id": "../index"})[0] == 400
    assert call("/recorded/../index")[0] == 404


def test_source_contract():
    original = {task["id"]: task for task in map(json.loads, (cases.CASES.parent / "week6_tasks.jsonl")
                                                .read_bytes().splitlines())}
    for task in cases.load_cases().values():
        if task["source_task"] not in original:  # F3 comes from the real-legislation retrieval set
            assert task["source_task"] == "W4-RR-027" and task["gold"]
            continue
        source = original[task["source_task"]]
        for key in ("lang", "turns", "expected", "budget"):
            assert task[key] == source[key]

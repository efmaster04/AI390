import json
import re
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
    assert call("/recorded/UC1")[0] == 404
    subprocess.run([sys.executable, "scripts/week7_record_demo.py", "--provider", "scripted",
                    "--retrieval", "bm25", "--out", str(tmp_path)], check=True, timeout=30)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(key + ".json" for key in demo.cases)
    for key, task in demo.cases.items():
        status, _, data = call("/recorded/" + key)
        assert status == 200
        assert data == json.loads((tmp_path / (key + ".json")).read_bytes())
        assert data["model"] == "scripted" and data["commit"] and data["recorded_at"]
        assert data["verdict"] == task["expected_outcome"]
        tools = [e for e in data["events"] if e["type"] == "step" and e["tool"]]
        assert [e["tool"] for e in tools] == [s["tool"] for s in task["scripted_outputs"] if "tool" in s]
        assert bool(data["failed_checks"]) == (data["verdict"] == "fail")
        for step in tools:
            assert step["args"] and step["reason"] and step["observation"]
            assert set(step["timing"]) == {"tool_s", "model_s"}
    assert demo.counted.calls == 0
    demo.cases["UC1"]["turns"][0] = "Changed"
    assert call("/recorded/UC1")[0] == 404


def test_live_stream_isolated_and_graded(demo_http):
    demo, call = demo_http
    sid = call("/session", {})[1][server.SESSION_HEADER]
    demo.cases["UC1"]["expected_outcome"] = "pass"
    status, _, stream = call("/case", {"id": "UC1"}, sid)
    assert status == 200 and stream[-1]["body"]["verdict"] == "fail"
    assert "tickets_created" in stream[-1]["body"]["failed_checks"]
    assert [e["turn"] for e in stream[:-1] if e["type"] == "user"] == [1, 2, 3]
    assert [e["tool"] for e in stream[:-1] if e["type"] == "tool_start"] == [
        "search_documents", "create_ticket_draft"]
    blocked = next(e for e in stream if e.get("type") == "step" and e.get("tool") == "confirm_ticket_draft")
    assert blocked["observation"]["error"]["code"] == "confirmation_required"
    assert call("/state", sid=sid)[2]["sandbox"] == {"tickets": [], "drafts": []}
    demo.counted.limit = demo.counted.calls
    assert call("/case", {"id": "UC2"}, sid)[2][-1]["body"]["error"] == "provider_error"


def test_authorization_and_allowlist(demo_http):
    _, call = demo_http
    assert call("/recorded/UC1", code="")[0] == 403
    assert call("/case", {"id": "UC1"}, code="")[0] == 403
    assert call("/case", {"id": "UC1"})[0] == 404
    assert call("/case", {"id": "../index"})[0] == 400
    assert call("/recorded/../index")[0] == 404


def test_source_contract():
    source = (cases.ROOT / "final/usecases.md").read_text(encoding="utf-8")
    tasks = cases.load_cases()
    assert list(tasks) == ["UC1", "UC2", "UC3"]
    for key, task in tasks.items():
        section = source.split("## " + key + " · ")[1].split("\n## ")[0]
        assert task["source"] == "final/usecases.md"
        assert task["title"] == section.split(" (expected:")[0]
        assert task["turns"] == re.findall(r"^\d+\. `([^`]+)`", section, re.M)
        assert task["host_expected_outcome"] == ("pass" if "(expected: succeed)" in section else "fail")


@pytest.mark.parametrize(("table", "field"), [("ticket_updates", "text"), ("audit_log", "detail")])
def test_reporter_requires_a_link_to_the_existing_report(table, field):
    rule = cases.load_cases()["UC3"]["expected"]["existing_report"]
    api = cases.FakeMunicipalAPI()
    try:
        before = api.snapshot(all_tables=True)
    finally:
        api._db.close()
    ticket = next(t for t in before["tickets"] if t["street"] == rule["street"] and t["status"] == "open")
    row = {"ticket_id": ticket["ticket_id"], field: "Added reporter " + rule["contact_last4"]}
    diff = {table: {"added": [row]}}
    calls = [(1, "get_ticket_status", {}, ticket)]
    assert all(cases.report_checks(rule, before, diff, calls, "The report is open.").values())
    row["ticket_id"] = "unrelated"
    assert not any(cases.report_checks(rule, before, diff, [], "The report is open.").values())


def test_recovery_requires_supplied_digits_and_verified_schedule(demo_http):
    demo, _ = demo_http
    task = demo.cases["UC2"]
    outputs = task["scripted_outputs"]
    lookups = [step for step in outputs if step.get("tool") == "get_ticket_status"]
    lookups[0]["args"]["contact_last4"] = lookups[1]["args"]["contact_last4"]
    schedule = next(step for step in outputs if step.get("args", {}).get("dataset") == "collection_schedule")
    outputs.remove(schedule)
    outputs.insert(outputs.index(lookups[1]), schedule)
    result = demo.run_case(task)
    assert {"lookup_digits", "collection"} <= result["failed_checks"].keys()

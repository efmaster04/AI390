import json

from scripts.latency_report import summarize


def test_old_and_new_traces(tmp_path):
    old = {"turns": [{"steps": [{"elapsed_s": 4, "tool": "search_documents"}]}],
           "totals": {"elapsed_s": 10}, "result": {"provider_errors": 1}}
    new = {"turns": [{"steps": [{"elapsed_s": 2, "tool": "search_documents",
                                 "timing": {"model_s": 2, "tool_s": 3}}], "elapsed_s": 6}],
           "result": {"provider_errors": 0}}
    (tmp_path / "old.json").write_text(json.dumps(old))
    (tmp_path / ".hidden.jsonl").write_text(json.dumps({"trace": new}))
    stats = summarize(tmp_path)
    assert stats["error"]["tool"]["p50"] is None and stats["error"]["step"]["n"] == 0
    assert stats["clean"]["tool"]["p90"] == 3 and stats["clean"]["step"]["p50"] == 5
    assert stats["all"]["model"] == {"n": 2, "p50": 3, "p90": 3.8}
    assert stats["all"]["turn"]["p50"] == 8

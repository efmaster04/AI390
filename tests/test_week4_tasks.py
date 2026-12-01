import json
import re

import pytest

from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import ROOT, TICKET
from src.tools.beldesk import build_registry
from src.tools.lexical_retriever import LexicalRetriever


TASKS = [json.loads(line) for line in (ROOT / "eval/testsets/week4_tasks.jsonl").read_text(encoding="utf-8").splitlines()]


def test_balanced_unique_tasks():
    assert len({t["id"] for t in TASKS}) == len(TASKS) == 18
    multistep = {"W4-T14"}  # Requires two calls to the same tool for different datasets.
    multistep.update(t["id"] for t in TASKS if len(t["turns"]) > 1 or len(t["expected"]["required_tools"]) > 1)
    assert len(multistep) >= 10
    assert sorted(t["lang"] for t in TASKS) == ["en"] * 9 + ["tr"] * 9


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t["id"])
def test_task_schema_and_seed(task):
    api = FakeMunicipalAPI()
    names = {s.name for s in build_registry(api, None).specs()}
    state = api.snapshot(all_tables=True)
    ids = {t["ticket_id"] for t in state["tickets"]}
    assert set(task) == {"id", "lang", "turns", "type", "expected", "note"}
    assert task["note"].strip() and task["type"] and task["turns"]
    assert all(isinstance(t, str) and t.strip() for t in task["turns"])
    text = " ".join(task["turns"])
    assert set(TICKET.findall(text)) <= ids
    neighborhoods = {"01": "Merkez", "05": "Merkez", "06": "Yeşilova", "07": "Kavaklı",
                     "08": "Pınartepe", "12": "Çınarlık", "14": "Merkez"}
    neighborhood = neighborhoods.get(task["id"][-2:])
    if neighborhood:
        assert neighborhood in text and neighborhood in {r["name"] for r in state["neighborhoods"]}
    expected = task["expected"]
    assert expected["tickets_created"] in (0, 1)
    assert isinstance(expected["ticket_fields"], dict)
    assert expected["stop_reason"] == "final"
    assert {"required_tools", "forbidden_tools", "answer_must_match", "answer_must_not_match"} <= expected.keys()
    for rules in [expected, *expected.get("turn_checks", [])]:
        assert 1 <= rules.get("turn", 1) <= len(task["turns"])
        for key in ("required_tools", "forbidden_tools"):
            assert set(rules.get(key, [])) <= names
        for key in ("answer_must_match", "answer_must_not_match"):
            for pattern in rules.get(key, []):
                re.compile(pattern, re.I | re.S)
        for call in rules.get("calls", []):
            assert call["tool"] in names
            if call["tool"] == "get_ticket_status":
                args = call["args"]
                row = next(t for t in state["tickets"] if t["ticket_id"] == args["ticket_id"])
                assert (args["contact_last4"] == row["contact_last4"]) == ("error" not in call)


def test_bm25_filters_before_indexing_and_serves_tool():
    retriever = LexicalRetriever()
    private = retriever.search("kuyruk", role="staff", k=20)
    public = retriever.search("kuyruk", k=20)
    assert any(c.startswith("YV-D031") for c in private["candidate_passage_ids"])
    assert not any(c.startswith("YV-D031") for c in public["candidate_passage_ids"])
    assert all("public" in c.access for c in retriever.indices["public"][0])
    assert set(public) == {"role", "mode", "query", "rerank", "corpus_sha256", "index_sha256",
                           "candidate_passage_ids", "results", "timings_s"}
    registry = build_registry(FakeMunicipalAPI(), retriever)
    obs = registry.call("search_documents", dict(query="nikâh başvurusu"))
    assert obs["ok"] and obs["result"]["passages"][0]["doc_id"] == "YV-D001"


@pytest.mark.parametrize("dataset", ["facilities", "collection_schedule"])
def test_unknown_neighborhood_and_invalid_filters(dataset):
    api = FakeMunicipalAPI()
    registry = build_registry(api, None)
    args = dict(dataset=dataset, neighborhood="Unknown")
    error = registry.call("query_city_data", args)["error"]
    assert error["code"] == "not_found"
    assert all(n["name"] in error["hint"] for n in api.snapshot(all_tables=True)["neighborhoods"])
    obs = registry.call("query_city_data", dict(args, neighborhood="merkez", filter="missing"))
    assert obs["error"]["code"] == "invalid_arguments"
    values = ("park", "library", "social_center", "health_clinic", "recycling_point") if dataset == "facilities" else (
        "general", "recycling", "organic", "bulky")
    assert all(value in obs["error"]["hint"] and value in registry.describe() for value in values)

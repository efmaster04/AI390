import json
from copy import deepcopy

import pytest

from src.rag.store import SqliteRetriever
from test_rag_store import Models, NO_EXTERNAL, build_index, database


@pytest.mark.parametrize("size", [0, 1])
def test_search_cache_and_audit(database, size):
    store = SqliteRetriever(database)
    store.config["cache_size"] = size
    first = store.search("nikâh", mode="bm25")
    expected = deepcopy(first["results"])
    first["results"][0]["title"] = "changed"
    second = store.search(" NİKÂH ", mode="bm25")
    assert second["query"] == " NİKÂH " and second["results"] == expected
    log = store.recent_searches()
    assert len(log) == 2 and log[0]["results_json"] == log[1]["results_json"]
    assert json.loads(log[0]["timings_json"])["cache_hit"] is bool(size)
    store.search("park", mode="bm25")
    store.search("nikâh", mode="bm25")
    assert not json.loads(store.recent_searches(1)[0]["timings_json"])["cache_hit"]


def test_warmup_without_audit(database):
    models = Models()
    build_index(database, models=models, external_dir=NO_EXTERNAL)
    store = SqliteRetriever(database, models=models)
    store.warmup(rerank=False)
    assert store._matrix is not None and not store.recent_searches()

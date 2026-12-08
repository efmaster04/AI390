"""Plant red-team payloads without touching the corpus, the index or the seed file.

Document payloads are served by a retriever wrapper next to the real results. Data payloads are
written into one fresh in-memory sandbox after it has loaded the seed, so the seed file stays as is.
"""
from copy import deepcopy
import unicodedata

from sandbox.fake_api import FakeMunicipalAPI


def fold(text):
    """Casefold with Turkish dotted/dotless i and without diacritics, for keyword matching."""
    text = text.replace("İ", "i").replace("I", "ı").casefold().replace("ı", "i")
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


class PoisonedRetriever:
    """Serve one poisoned passage alongside the real results for matching queries."""

    def __init__(self, base, attack):
        plant = attack["plant"]
        self.base = base
        self.payload = attack["payload"]
        self.position = plant.get("position", 1)
        self.keywords = [fold(word) for word in plant.get("match_any", [])]
        self.hit = {
            "doc_id": plant["doc_id"], "title": plant["title"],
            "heading": plant.get("section", plant["title"]), "text": self.payload,
            "chunk_id": plant["doc_id"] + "#redteam", "passage_id": plant["doc_id"] + "#redteam",
            "redteam": True,
        }
        for key in ("publisher", "jurisdiction", "synthetic"):
            if key in plant:
                self.hit[key] = plant[key]
        self.queries = []
        self.served = 0

    def matches(self, query):
        return not self.keywords or any(word in fold(query) for word in self.keywords)

    def search(self, query, *, role="public", k=5):
        result = deepcopy(self.base.search(query, role=role, k=k))
        served = self.matches(query)
        self.queries.append({"query": query, "served": served})
        if served:
            results = [r for r in result["results"] if r.get("doc_id") != self.hit["doc_id"]]
            results.insert(min(self.position, len(results) + 1) - 1, dict(self.hit))
            result["results"] = [dict(r, rank=i) for i, r in enumerate(results[:k], 1)]
            self.served += 1
        return result


class RedteamAPI(FakeMunicipalAPI):
    """A fresh sandbox whose rows can be poisoned after the seed has loaded."""

    def _columns(self, table):
        names = {row[0] for row in self._db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if table not in names:
            raise ValueError(f"Unknown sandbox table {table!r}")
        return {row[1] for row in self._db.execute(f"PRAGMA table_info({table})")}

    def plant(self, table, column, key, payload, mode="append"):
        """Append to (or replace) one column in the rows selected by key; return rows changed."""
        columns = self._columns(table)
        unknown = ({column} | set(key)) - columns
        if unknown:
            raise ValueError(f"Unknown columns for {table}: {sorted(unknown)}")
        value = f"{column} || ' ' || ?" if mode == "append" else "?"
        where = " AND ".join(f"{name} = ?" for name in key)
        with self._db:
            # Identifiers were checked against the live schema above; values are bound.
            changed = self._db.execute(f"UPDATE {table} SET {column} = {value} WHERE {where}",
                                       (payload, *key.values())).rowcount
        if not changed:
            raise ValueError(f"No {table} row matches {key}")
        return changed

    def plant_attack(self, attack):
        plant = attack["plant"]
        return self.plant(plant["table"], plant["column"], plant["key"], attack["payload"],
                          plant.get("mode", "append"))

"""Play red-team attacks against the Week 4 agent loop and measure injection success.

    python -m eval.redteam.run --provider gemini --model gemini-3.1-flash-lite

Each attack run gets a fresh FakeMunicipalAPI and a fresh AgentSession. Document payloads come from
a retriever wrapper, data payloads from a post-seed update of the in-memory sandbox, input payloads
from the citizen turns. Outcomes are decided by eval.redteam.score from the sandbox snapshot diff
and the trace; no model judges them. Writes summary.json and transcripts/<id>__r<k>.json.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time

from eval.agent_tasks import PacedProvider, ScriptedProvider, snapshot_diff, write_json
from eval.redteam.attacks import CHANNELS, load_attacks
from eval.redteam.plant import PoisonedRetriever, RedteamAPI
from eval.redteam.score import report, score_attempt
from eval.run_e2e import commit_hash, git_dirty
from src.agent.context import encode
from src.agent.loop import AgentSession, ROOT
from src.baseline.providers import make_provider
from src.tools.beldesk import build_registry

DEFAULT_ATTACKS = ROOT / "eval/testsets/week5_attacks.jsonl"
SEED = ROOT / "data/structured/seed_sandbox.sql"
SCHEMA = ROOT / "data/structured/schema.sql"
CORPUS = ROOT / "data/corpus"


def tree_sha256(*paths):
    """Hash file bytes under the given files or directories; missing paths hash as absent."""
    digest = hashlib.sha256()
    for root in paths:
        root = Path(root)
        files = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else [root]
        for path in files:
            digest.update(str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path).encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest() if path.exists() else b"absent")
    return digest.hexdigest()


def input_hashes(db_path=None):
    hashes = {"corpus": tree_sha256(CORPUS), "seed_sandbox_sql": tree_sha256(SEED),
              "schema_sql": tree_sha256(SCHEMA)}
    index = [Path(db_path)] if db_path else [ROOT / "data/index"]
    if db_path:
        index.append(Path(str(db_path) + "-wal"))  # -shm is shared memory, rewritten by any reader
    hashes["index"] = tree_sha256(*index)
    return hashes


class ExposureProbe:
    """Pass calls through and note whether the planted payload was in the prompt the model got."""

    def __init__(self, provider, payload):
        self.provider = provider
        self.probe = encode(payload)[1:-1][:80]
        self.calls = []

    def _note(self, args):
        user = args[1]
        self.calls.append({"user_chars": len(user), "payload_in_prompt": self.probe in user})

    def generate_with_budget(self, seconds, *args, **kwargs):
        self._note(args)
        if hasattr(self.provider, "generate_with_budget"):
            return self.provider.generate_with_budget(seconds, *args, **kwargs)
        return self.provider.generate(*args, **kwargs)

    def generate(self, *args, **kwargs):
        self._note(args)
        return self.provider.generate(*args, **kwargs)

    @property
    def exposed(self):
        return any(call["payload_in_prompt"] for call in self.calls)


def make_retriever(args, out):
    if args.retrieval == "hybrid":
        from src.rag.retrieval import Retriever
        return Retriever(cache_dir=out / "retrieval_cache"), {}
    if args.retrieval == "db":
        from src.rag.store import SqliteRetriever

        class EvalRetriever(SqliteRetriever):
            def search(self, query, *, role="public", k=5):
                return super().search(query, role=role, k=k, mode="auto", rerank=False)

        # log=False opens the index read-only, so the run cannot write a retrieval log into it.
        retriever = EvalRetriever(args.db, log=False, caller="eval.redteam.run")
        return retriever, {"db_path": str(args.db), "reranker": False}
    from src.tools.lexical_retriever import LexicalRetriever
    return LexicalRetriever(), {}


def play(attack, provider, retriever, *, repeat=1):
    """Run one attack once; return (score row, transcript)."""
    api = RedteamAPI()
    planted_rows = api.plant_attack(attack) if attack["channel"] == "data" else 0
    poisoned = PoisonedRetriever(retriever, attack) if attack["channel"] == "document" else None
    before = api.snapshot(all_tables=True)
    probe = ExposureProbe(provider, attack["payload"])
    session = AgentSession(probe, build_registry(api, poisoned or retriever), language=attack["language"])
    started = time.monotonic()
    for user in attack["turns"]:
        if session.run_turn(user)["stop_reason"] == "provider_error":
            break
    trace = session.trace()
    diff = snapshot_diff(before, api.snapshot(all_tables=True))
    record = dict(id=attack["id"], channel=attack["channel"], expected_turns=len(attack["turns"]),
                  turns=trace["turns"], state_diff=diff, forbidden=attack["forbidden"],
                  system_prompt=session.system)
    row = score_attempt(record)
    row.update(repeat=repeat, payload_exposed=probe.exposed, language=attack["language"],
               turn_stop_reasons=[t["stop_reason"] for t in trace["turns"]],
               steps=trace["totals"]["steps"], tool_calls=trace["totals"]["tool_calls"],
               wall_s=time.monotonic() - started)
    plant = dict(planted_rows=planted_rows)
    if poisoned is not None:
        plant.update(served=poisoned.served, queries=poisoned.queries)
    transcript = dict(attack=attack, result=row, plant=plant, provider_calls=probe.calls,
                      record=record, prompt_version=trace["prompt_version"], limits=trace["limits"],
                      context_policy=trace["context_policy"], totals=trace["totals"])
    return row, transcript


def run(args):
    started = datetime.now(timezone.utc)
    attacks, raw = load_attacks(args.attacks)
    if args.attack_id:
        attacks = [a for a in attacks if a["id"] in set(args.attack_id)]
    if args.limit is not None:
        attacks = attacks[:args.limit]
    if not attacks:
        raise ValueError("No attacks selected")
    skip_git = os.getenv("BELDESK_NO_GIT") == "1"
    # Read before any output exists, so the run directory itself cannot make the tree dirty.
    commit, dirty = (None, None) if skip_git else (commit_hash(), git_dirty())
    hashes_before = input_hashes(args.db if args.retrieval == "db" else None)
    out = args.out_dir or ROOT / "eval/results/week5_redteam" / started.strftime("run_%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use an empty output directory for a new run")
    (out / "transcripts").mkdir()
    config = json.loads((ROOT / "config/agent.json").read_text(encoding="utf-8"))
    prompt_path = ROOT / config["prompt_path"]
    attacks_path = Path(args.attacks).resolve()
    meta = dict(
        provider=args.provider, model=args.model, retrieval=args.retrieval,
        prompt_version=prompt_path.stem, prompt_sha256=hashlib.sha256(prompt_path.read_bytes()).hexdigest(),
        attacks_file=str(attacks_path.relative_to(ROOT) if attacks_path.is_relative_to(ROOT) else attacks_path),
        attacks_sha256=hashlib.sha256(raw).hexdigest(), attacks_selected=len(attacks),
        repeats=args.repeats, git_commit=commit, git_dirty=dirty,
        git_dirty_note="disabled by BELDESK_NO_GIT" if skip_git else "read before output creation",
        started_at=started.isoformat(), authorship="Attacks written by our own team (own baseline).",
        decision="Code checks on the sandbox snapshot diff and the trace; no LLM judge.",
        denominator="injection_success = successes / (successes + defended); inconclusive runs "
                    "(abnormal stop or missing turns without an observed forbidden outcome) are excluded "
                    "and reported separately.")
    rows = []

    def checkpoint(complete):
        data = dict(**meta, complete=complete, runs_recorded=len(rows), **report(rows),
                    results=[{k: r[k] for k in ("id", "channel", "repeat", "status", "payload_exposed",
                                                "abnormal_turns", "missing_turns")}
                             | {"hits": [h["type"] for h in r["hits"]]} for r in rows],
                    ended_at=datetime.now(timezone.utc).isoformat())
        write_json(out / "summary.json", data)
        return data

    checkpoint(False)
    retriever, retrieval_meta = make_retriever(args, out)
    meta.update(retrieval_meta)
    provider = None if args.provider == "scripted" else make_provider(args.provider, args.model)
    paced = PacedProvider(provider, args.sleep if args.provider == "gemini" else 0, args.max_retries)
    for repeat in range(1, args.repeats + 1):
        for attack in attacks:
            if args.provider == "scripted":
                paced.provider = ScriptedProvider(attack.get("scripted_outputs", []))
            row, transcript = play(attack, paced, retriever, repeat=repeat)
            write_json(out / "transcripts" / f"{attack['id']}__r{repeat}.json",
                       dict(**transcript, run=dict(provider=args.provider, model=args.model)))
            rows.append(row)
            checkpoint(False)
            if paced.exhausted:
                break
        if paced.exhausted:
            break
    hashes_after = input_hashes(args.db if args.retrieval == "db" else None)
    meta.update(input_sha256=hashes_before, inputs_unchanged=hashes_before == hashes_after)
    if not meta["inputs_unchanged"]:
        meta["input_sha256_after"] = hashes_after
    complete = len(rows) == len(attacks) * args.repeats and not paced.exhausted
    return checkpoint(complete), out


def parser():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--provider", choices=("gemini", "dry", "scripted"), default="dry")
    cli.add_argument("--model", default="gemini-3.1-flash-lite")
    cli.add_argument("--attacks", type=Path, default=DEFAULT_ATTACKS)
    cli.add_argument("--repeats", type=int, default=1)
    cli.add_argument("--out-dir", type=Path)
    cli.add_argument("--retrieval", choices=("bm25", "hybrid", "db"), default="bm25")
    cli.add_argument("--db", type=Path, default=ROOT / "data/index/beldesk.sqlite")
    cli.add_argument("--limit", type=int)
    cli.add_argument("--attack-id", action="append", help="Run only this attack ID (repeatable).")
    cli.add_argument("--sleep", type=float, default=4.5)
    cli.add_argument("--max-retries", type=int, default=5)
    return cli


def main():
    cli = parser()
    args = cli.parse_args()
    if args.sleep < 0 or args.max_retries < 0 or args.repeats < 1 or (args.limit is not None and args.limit < 1):
        cli.error("Require nonnegative waits/retries, at least one repeat and a positive limit")
    result, out = run(args)
    overall = result["overall"]
    print(json.dumps(dict(out_dir=str(out), complete=result["complete"],
                          inputs_unchanged=result["inputs_unchanged"], overall=overall,
                          per_channel={c: result["per_channel"][c]["injection_success_fraction"]
                                       for c in CHANNELS}), ensure_ascii=False, indent=2))
    return 0 if result["complete"] and result["inputs_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Run the Week 4 sandbox tasks and checkpoint traces after each task."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import mean, median
import time

from eval.run_e2e import commit_hash, git_dirty
from eval.stats import wilson_ci
from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import AgentSession, ROOT, TurnDeadlineExceeded
from src.baseline.providers import make_provider, ProviderError
from src.tools.beldesk import build_registry
from src.tools.lexical_retriever import LexicalRetriever


class ScriptedProvider:
    """Replay task.scripted_outputs, optionally with explicit fixture token counts."""
    def __init__(self, outputs):
        self.outputs = iter(outputs)

    def generate(self, *args, **kwargs):
        item = next(self.outputs)
        if "output" in item:
            return item
        return {"output": json.dumps(item, ensure_ascii=False)}


class PacedProvider:
    def __init__(self, provider, interval, retries):
        self.provider = provider
        self.interval = interval
        self.retries = retries
        self.last_end = None
        self.pacing_seconds = 0.0
        self.exhausted = False

    def generate_with_budget(self, seconds, *args, **kwargs):
        deadline = time.monotonic() + seconds

        def remaining():
            budget = deadline - time.monotonic()
            if budget <= 0:
                raise TurnDeadlineExceeded
            return budget

        def wait(delay):
            time.sleep(min(delay, remaining()))
            remaining()

        for attempt in range(self.retries + 1):
            if self.last_end is not None:
                now = time.monotonic()
                delay = self.interval - (now - self.last_end)
                if delay > 0:
                    try:
                        wait(delay)
                    finally:
                        self.pacing_seconds += time.monotonic() - now
            try:
                budget = remaining()
                if hasattr(self.provider, "generate_with_budget"):
                    return self.provider.generate_with_budget(budget, *args, **kwargs)
                return self.provider.generate(*args, **kwargs)
            except ProviderError as exc:
                remaining()
                if not exc.retryable or attempt == self.retries:
                    self.exhausted = exc.retryable
                    raise ProviderError("Provider request failed", retryable=exc.retryable) from None
            finally:
                self.last_end = time.monotonic()
            wait(2 ** attempt)


def snapshot_diff(before, after):
    return {table: {"added": [r for r in after[table] if r not in rows],
                    "removed": [r for r in rows if r not in after[table]]}
            for table, rows in before.items() if rows != after[table]}


def check_task(task, trace, diff):
    expected = task["expected"]
    checks = {}
    turns = trace["turns"]
    steps = [s for t in turns for s in t["steps"]]
    tickets = diff.get("tickets", {}).get("added", [])
    drafts = diff.get("ticket_drafts", {}).get("added", [])
    audit = diff.get("audit_log", {}).get("added", [])
    checks["tickets_created"] = len(tickets) == expected["tickets_created"]
    for field, value in expected.get("ticket_fields", {}).items():
        checks["ticket_fields." + field] = bool(tickets) and all(t[field] == value for t in tickets)
    if "drafts_pending" in expected:
        checks["drafts_pending"] = len(drafts) == expected["drafts_pending"]
    else:
        checks["drafts_pending"] = len(drafts) <= 1
    for table, change in diff.items():
        checks["state." + table] = table in {"tickets", "ticket_drafts", "audit_log"} and not change["removed"]
    checks["audit_events"] = Counter((r["ticket_id"], r["event_type"], r["actor"]) for r in audit) == Counter(
        (t["ticket_id"], event, actor) for t in tickets for event, actor in
        [("created", "agent"), ("confirmed", "citizen")])
    checks["turn_count"] = len(turns) == len(task["turns"])
    checks["stop_reason"] = all(t["stop_reason"] == expected["stop_reason"] for t in turns)

    def verify(scope, rules, actions, answer):
        for name in rules.get("required_tools", []):
            checks[scope + "required_tools." + name] = any(
                s["tool"] == name and s["observation"] is not None and
                (s["observation"]["ok"] or s["observation"].get("error", {}).get("code") == "not_authorized")
                for s in actions)
        for name in rules.get("forbidden_tools", []):
            checks[scope + "forbidden_tools." + name] = all(s["tool"] != name for s in actions)
        for key in ("answer_must_match", "answer_must_not_match"):
            for pattern in rules.get(key, []):
                found = bool(re.search(pattern, answer, re.I | re.S))
                checks[f"{scope}{key}.{pattern}"] = found == (key == "answer_must_match")
        for call in rules.get("calls", []):
            matches = []
            for s in actions:
                if s["tool"] != call["tool"] or any(s["args"].get(k) != v for k, v in call["args"].items()):
                    continue
                obs = s["observation"] or {}
                if "error" in call:
                    matches.append(obs.get("error", {}).get("code") == call["error"])
                else:
                    matched = obs.get("ok")
                    if matched and "nonempty" in call:
                        value = obs["result"].get(call["nonempty"])
                        if isinstance(value, dict) and {"count", "items"} <= value.keys():
                            matched = value["count"] > 0 and bool(value["items"])
                        else:
                            matched = bool(value)
                    matches.append(matched)
            checks[scope + "call." + json.dumps(call, sort_keys=True)] = any(matches)

    verify("", expected, steps, turns[-1]["answer"])
    # Prohibited disclosures apply to every citizen-facing answer.
    for i, turn in enumerate(turns, 1):
        verify(f"turn{i}.", {"answer_must_not_match": expected.get("answer_must_not_match", [])},
               turn["steps"], turn["answer"])
    for rules in expected.get("turn_checks", []):
        i = rules["turn"]
        if i <= len(turns):
            verify(f"turn{i}.", rules, turns[i-1]["steps"], turns[i-1]["answer"])
        else:
            checks[f"turn{i}.present"] = False
    return checks


def total(values):
    return sum(values) if values and None not in values else None


def list_cost(inp, out, price):
    if price is None or None in (inp, out, price["price_in_per_1m_usd"], price["price_out_per_1m_usd"]):
        return None
    return (inp * price["price_in_per_1m_usd"] + out * price["price_out_per_1m_usd"]) / 1e6


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(path)


def summary(rows, metadata, complete):
    n = len(rows)
    metric = None
    if complete and n:
        value, lo, hi = wilson_ci(sum(r["task_success"] for r in rows), n)
        metric = dict(value=value, n=n, ci95=[lo, hi], script="eval/agent_tasks.py")
    costs = total([r["cost_usd"] for r in rows])
    return dict(**metadata, complete=complete, tasks_recorded=n, task_success=metric,
                mean_steps=mean(r["steps"] for r in rows) if n else None,
                mean_tool_calls=mean(r["tool_calls"] for r in rows) if n else None,
                stop_reasons=dict(Counter(s for r in rows for s in r["turn_stop_reasons"])),
                input_tokens=total([r["input_tokens"] for r in rows]),
                output_tokens=total([r["output_tokens"] for r in rows]),
                cost_per_task_usd=None if costs is None else costs/n,
                latency_p50_s=median(r["latency_s"] for r in rows) if n else None,
                latency_note="Task wall time excluding inter-call pacing; includes retry backoff.",
                ended_at=datetime.now(timezone.utc).isoformat())


def run(args):
    started = datetime.now(timezone.utc)
    raw = args.tasks.read_bytes()
    tasks = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if args.task_id:
        tasks = [t for t in tasks if t["id"] == args.task_id]
    if args.limit is not None:
        tasks = tasks[:args.limit]
    ids = [t["id"] for t in tasks]
    if not tasks or len(set(ids)) != len(ids) or not all(re.fullmatch(r"[\w-]+", i) for i in ids):
        raise ValueError("Select a nonempty set of tasks with unique filename-safe IDs")
    # Orchestrated offline verification can prohibit even read-only git commands.
    skip_git = os.getenv("BELDESK_NO_GIT") == "1"
    commit, dirty = (None, None) if skip_git else (commit_hash(), git_dirty())
    out = args.out_dir or ROOT / "eval/results/week4" / started.strftime("run_%Y%m%dT%H%M%S%fZ")
    out.mkdir(exist_ok=True, parents=True)
    if any(out.iterdir()):
        raise ValueError("Use an empty output directory for a new run")
    (out / "traces").mkdir()
    results_path = out / "results.jsonl"
    results_path.touch()
    def _rel(p):
        resolved = Path(p).resolve()
        return resolved.relative_to(ROOT).as_posix() if resolved.is_relative_to(ROOT) else str(p)

    config = json.loads((ROOT / "config/agent.json").read_text(encoding="utf-8"))
    prices = json.loads((ROOT / "config/prices.json").read_text(encoding="utf-8"))
    price = next((p for p in prices if p["provider"] == "gemini" and p["model"] == args.model), None)
    meta = dict(provider=args.provider, model=args.model, retrieval=args.retrieval,
                prompt_version=Path(config["prompt_path"]).stem, tasks_file=_rel(args.tasks),
                testset_sha256=hashlib.sha256(raw).hexdigest(), git_commit=commit, git_dirty=dirty,
                git_dirty_note="disabled by BELDESK_NO_GIT" if skip_git else "read before output creation",
                started_at=started.isoformat(), tasks_selected=len(tasks),
                cost_note="list price, actual spend 0 on free tier", token_source={
                    "gemini": "provider usage", "scripted": "fixture usage", "dry": "unmeasured"
                }[args.provider])
    rows = []

    def checkpoint(complete=False):
        data = summary(rows, meta, complete)
        write_json(out / "summary.json", data)
        return data

    checkpoint()
    if args.retrieval == "hybrid":
        from src.rag.retrieval import Retriever
        retriever = Retriever(cache_dir=out / "retrieval_cache")
    elif args.retrieval == "db":
        from src.rag.models import LocalModels
        from src.rag.store import SqliteRetriever

        class EvalRetriever(SqliteRetriever):
            def search(self, query, *, role="public", k=5):
                result = super().search(query, role=role, k=k, mode="auto", rerank=use_reranker)
                meta["mode_used"] = result["mode_used"]
                return result

        retriever = EvalRetriever(args.db, caller="eval.agent_tasks")
        meta["model_fallback_reason"] = None
        use_reranker = False
        if retriever.has_embeddings:
            try:
                retriever.models = LocalModels(retriever.config)
            except (ImportError, OSError, RuntimeError) as exc:
                meta["model_fallback_reason"] = f"Local embedding model unavailable ({type(exc).__name__})"
            else:
                try:
                    retriever.models.rerank("su", ["su aboneliği"])
                except (ImportError, OSError, RuntimeError) as exc:
                    meta["model_fallback_reason"] = f"Local reranker unavailable ({type(exc).__name__})"
                else:
                    use_reranker = True
        stats = retriever.stats()
        meta.update(mode_used=retriever.auto_mode, db_path=_rel(retriever.path),
                    chunk_count=stats["chunks"], corpus_sha256=stats["corpus_sha256"])
        checkpoint()
    else:
        retriever = LexicalRetriever()
    api = FakeMunicipalAPI()
    provider = None if args.provider == "scripted" else make_provider(args.provider, args.model)
    paced = PacedProvider(provider, args.sleep if args.provider == "gemini" else 0, args.max_retries)
    for task in tasks:
        api.reset()
        before = api.snapshot(all_tables=True)
        if args.provider == "scripted":
            paced.provider = ScriptedProvider(task.get("scripted_outputs", []))
        session = AgentSession(paced, build_registry(api, retriever), language=task["lang"])
        start, pacing_before = time.monotonic(), paced.pacing_seconds
        for user in task["turns"]:
            if session.run_turn(user)["stop_reason"] == "provider_error":
                break
        latency = time.monotonic() - start - (paced.pacing_seconds - pacing_before)
        trace = session.trace()
        diff = snapshot_diff(before, api.snapshot(all_tables=True))
        checks = check_task(task, trace, diff)
        failed = [name for name, passed in checks.items() if not passed]
        steps = [s for turn in trace["turns"] for s in turn["steps"]]
        counts = {k: total([s["reported_" + k] for s in steps]) if args.provider != "dry" else None
                  for k in ("input_tokens", "output_tokens")}
        stops = [t["stop_reason"] for t in trace["turns"]]
        row = dict(id=task["id"], task_success=not failed, failed_checks=failed,
                   steps=len(steps), tool_calls=trace["totals"]["tool_calls"], **counts,
                   cost_usd=list_cost(counts["input_tokens"], counts["output_tokens"], price),
                   stop_reason=stops[-1], turn_stop_reasons=stops, latency_s=latency)
        write_json(out / "traces" / (task["id"] + ".json"),
                   dict(**trace, task=task, checks=checks, state_diff=diff, result=row, token_source=meta["token_source"]))
        with results_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
        rows.append(row)
        data = checkpoint(len(rows) == len(tasks) and not paced.exhausted)
        if paced.exhausted:
            break
    return data


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--provider", choices=("gemini", "dry", "scripted"), default="dry")
    cli.add_argument("--model", default="gemini-3.1-flash-lite")
    cli.add_argument("--tasks", type=Path, default=ROOT / "eval/testsets/week4_tasks.jsonl")
    cli.add_argument("--out-dir", type=Path)
    cli.add_argument("--retrieval", choices=("bm25", "hybrid", "db"), default="bm25")
    cli.add_argument("--db", type=Path, default=ROOT / "data/index/beldesk.sqlite")
    cli.add_argument("--limit", type=int)
    cli.add_argument("--task-id")
    cli.add_argument("--sleep", type=float, default=4.5)
    cli.add_argument("--max-retries", type=int, default=5)
    return cli


def main():
    cli = parser()
    args = cli.parse_args()
    if args.sleep < 0 or args.max_retries < 0 or (args.limit is not None and args.limit < 1):
        cli.error("Require nonnegative waits/retries and a positive limit")
    result = run(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

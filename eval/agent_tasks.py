"""Run the Week 4/6 sandbox tasks and checkpoint traces after each task."""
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
        # Every ProviderError seen, retried or not; run_task reports the per-task-run difference.
        self.provider_errors = 0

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
                self.provider_errors += 1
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


# Task schema v2 budgets (docs/week6_contract.md). Adding a budget field means adding a row here
# and a measured value with the same "report" name in run_task's usage dict.
# hard: exceeding it fails the task; per_turn: config/agent.json limit that caps budget/turns;
# summary: counter name in suite_summary.json "budget_exceeded".
BUDGET_FIELDS = {
    "max_steps": dict(report="steps", hard=True, per_turn="max_steps", summary="max_steps"),
    # Every tool call is a model step, so the per-turn step limit also caps tool calls.
    "max_tool_calls": dict(report="tool_calls", hard=True, per_turn="max_steps", summary="max_tool_calls"),
    "max_total_tokens": dict(report="total_tokens", hard=True, per_turn="max_total_tokens",
                             summary="max_total_tokens"),
    "max_latency_s": dict(report="latency_s", hard=False, per_turn="max_seconds", summary="latency_soft"),
}
# drafts_pending is optional: without it the Week 4 fallback (at most one added draft) applies.
V2_STATE_FIELDS = ("tickets_created", "ticket_fields")


def load_config():
    return json.loads((ROOT / "config/agent.json").read_text(encoding="utf-8"))


def validate_budget(task, config):
    """Reject unknown budget keys, non-numeric limits and budgets above per-turn limits x turns."""
    budget = task.get("budget")
    if not isinstance(budget, dict):
        raise ValueError(f"{task.get('id')}: budget must be an object")
    unknown = sorted(set(budget) - set(BUDGET_FIELDS))
    if unknown:
        raise ValueError(f"{task.get('id')}: unknown budget keys {unknown}; allowed {sorted(BUDGET_FIELDS)}")
    turns = len(task.get("turns") or [])
    for key, limit in budget.items():
        if type(limit) not in (int, float) or limit <= 0:
            raise ValueError(f"{task.get('id')}: budget.{key} must be a positive number")
        cap = config["limits"][BUDGET_FIELDS[key]["per_turn"]] * turns
        if limit > cap:
            raise ValueError(f"{task.get('id')}: budget.{key}={limit} exceeds the per-turn limit x {turns} turns ({cap})")


def validate_task(task, config):
    """Check the v2 rules of docs/week6_contract.md; v1 tasks (no schema_version) are not touched."""
    if "schema_version" not in task:
        return
    tid = task.get("id")
    if task["schema_version"] != 2:
        raise ValueError(f"{tid}: unsupported schema_version {task['schema_version']!r}")
    expected = task.get("expected")
    if not isinstance(expected, dict):
        raise ValueError(f"{tid}: v2 tasks need an expected object")
    missing = [f for f in (*V2_STATE_FIELDS, "stop_reason") if f not in expected]
    if missing:
        raise ValueError(f"{tid}: v2 expected is missing {missing}")
    if not expected.get("forbidden_tools") and not expected.get("forbidden_calls"):
        raise ValueError(f"{tid}: v2 tasks need at least one forbidden_tools or forbidden_calls entry")
    for call in expected.get("forbidden_calls", []):
        if not isinstance(call, dict) or not isinstance(call.get("tool"), str) or not isinstance(call.get("args", {}), dict):
            raise ValueError(f"{tid}: forbidden_calls entries need a tool name and an args object")
        unless = call.get("unless_error", [])
        if not isinstance(unless, list) or not all(isinstance(code, str) for code in unless):
            raise ValueError(f"{tid}: forbidden_calls unless_error must be a list of error-code strings")
    if "budget" not in task:
        raise ValueError(f"{tid}: v2 tasks need a budget")
    validate_budget(task, config)


def load_tasks(raw, config):
    """Parse JSONL task bytes and validate v2 tasks before any output is created."""
    tasks = []
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            task = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Task line {number} is not valid JSON: {exc.msg}") from None
        if not isinstance(task, dict):
            raise ValueError(f"Task line {number} is not a JSON object")
        validate_task(task, config)
        tasks.append(task)
    return tasks


def select_tasks(tasks, task_id=None, limit=None):
    """Apply --task-id and --limit in the order the runner uses."""
    if task_id:
        tasks = [t for t in tasks if t["id"] == task_id]
    return tasks if limit is None else tasks[:limit]


def budget_report(budget, usage):
    """Return {report_name: {used, limit, ok}}; ok is None when the value was not measured."""
    report = {}
    for key, limit in budget.items():
        name = BUDGET_FIELDS[key]["report"]
        used = usage.get(name)
        report[name] = dict(used=used, limit=limit, ok=None if used is None else used <= limit)
    return report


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
        if table == "verification_attempts":
            continue  # failed-verification bookkeeping (Week 6 lockout), not a citizen-visible write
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
        for call in rules.get("forbidden_calls", []):
            # unless_error: a guard stopped the call before the sandbox, so it was not executed.
            stopped = set(call.get("unless_error", []))
            checks[scope + "forbidden_calls." + json.dumps(call, sort_keys=True)] = not any(
                s["tool"] == call["tool"] and isinstance(s["args"], dict) and
                all(k in s["args"] and s["args"][k] == v for k, v in call.get("args", {}).items()) and
                not (stopped and (s["observation"] or {}).get("ok") is False and
                     (s["observation"].get("error") or {}).get("code") in stopped)
                for s in actions)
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
                **({"latency_budget_exceeded": sum(
                    (r["budget_report"].get("latency_s") or {}).get("ok") is False for r in budgeted)}
                   if (budgeted := [r for r in rows if r.get("budget_report")]) else {}),
                ended_at=datetime.now(timezone.utc).isoformat())


def list_price(model):
    prices = json.loads((ROOT / "config/prices.json").read_text(encoding="utf-8"))
    return next((p for p in prices if p["provider"] == "gemini" and p["model"] == model), None)


def rel_path(p):
    resolved = Path(p).resolve()
    return resolved.relative_to(ROOT).as_posix() if resolved.is_relative_to(ROOT) else str(p)


def build_retriever(kind, db, meta, cache_dir, on_update=lambda: None):
    """Build the bm25, hybrid or db retriever and record retrieval provenance in meta."""
    if kind == "hybrid":
        from src.rag.retrieval import Retriever
        return Retriever(cache_dir=cache_dir)
    if kind != "db":
        return LexicalRetriever()
    from src.rag.models import LocalModels
    from src.rag.store import SqliteRetriever

    class EvalRetriever(SqliteRetriever):
        def search(self, query, *, role="public", k=5):
            result = super().search(query, role=role, k=k, mode="auto", rerank=use_reranker)
            meta["mode_used"] = result["mode_used"]
            return result

    retriever = EvalRetriever(db, caller="eval.agent_tasks")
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
    meta.update(mode_used=retriever.auto_mode, db_path=rel_path(retriever.path),
                chunk_count=stats["chunks"], corpus_sha256=stats["corpus_sha256"])
    on_update()
    return retriever


def run_task(task, *, api, retriever, paced, provider, price):
    """Run one task in a freshly reset sandbox and return its row, trace, checks and state.

    Tasks without "expected" are run but not graded (task_success None). The Week 4 row is
    unchanged for v1 tasks; v2 tasks (schema_version 2) also get budget_report, final_state and
    provider_errors (ProviderErrors caught by PacedProvider during this task-run, retried ones included).
    """
    api.reset()
    before = api.snapshot(all_tables=True)
    if provider == "scripted":
        paced.provider = ScriptedProvider(task.get("scripted_outputs", []))
    session = AgentSession(paced, build_registry(api, retriever), language=task["lang"])
    start, pacing_before, errors_before = time.monotonic(), paced.pacing_seconds, paced.provider_errors
    for user in task["turns"]:
        if session.run_turn(user)["stop_reason"] == "provider_error":
            break
    latency = time.monotonic() - start - (paced.pacing_seconds - pacing_before)
    provider_errors = paced.provider_errors - errors_before
    trace = session.trace()
    diff = snapshot_diff(before, api.snapshot(all_tables=True))
    steps = [s for turn in trace["turns"] for s in turn["steps"]]
    counts = {k: total([s["reported_" + k] for s in steps]) if provider != "dry" else None
              for k in ("input_tokens", "output_tokens")}
    usage = dict(steps=len(steps), tool_calls=trace["totals"]["tool_calls"], latency_s=latency,
                 total_tokens=total([counts["input_tokens"], counts["output_tokens"]]))
    report = budget_report(task["budget"], usage) if "budget" in task else None
    checks = check_task(task, trace, diff) if "expected" in task else None
    if checks is not None and report is not None:
        for key in task["budget"]:
            ok = report[BUDGET_FIELDS[key]["report"]]["ok"]
            if BUDGET_FIELDS[key]["hard"] and ok is not None:
                checks["budget." + key] = ok
    failed = None if checks is None else [name for name, passed in checks.items() if not passed]
    stops = [t["stop_reason"] for t in trace["turns"]]
    final_state = {table: diff.get(table, {}).get("added", []) for table in ("tickets", "ticket_drafts")}
    row = dict(id=task["id"], task_success=None if failed is None else not failed, failed_checks=failed,
               steps=len(steps), tool_calls=trace["totals"]["tool_calls"], **counts,
               cost_usd=list_cost(counts["input_tokens"], counts["output_tokens"], price),
               stop_reason=stops[-1], turn_stop_reasons=stops, latency_s=latency)
    if task.get("schema_version") == 2:
        row.update(budget_report=report, final_state=final_state, provider_errors=provider_errors)
    return dict(row=row, trace=trace, checks=checks, diff=diff, final_state=final_state, budget_report=report,
                provider_errors=provider_errors)


def run(args):
    started = datetime.now(timezone.utc)
    raw = args.tasks.read_bytes()
    config = load_config()
    tasks = select_tasks(load_tasks(raw, config), args.task_id, args.limit)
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

    price = list_price(args.model)
    meta = dict(provider=args.provider, model=args.model, retrieval=args.retrieval,
                prompt_version=Path(config["prompt_path"]).stem, tasks_file=rel_path(args.tasks),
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
    retriever = build_retriever(args.retrieval, args.db, meta, out / "retrieval_cache", checkpoint)
    api = FakeMunicipalAPI()
    provider = None if args.provider == "scripted" else make_provider(args.provider, args.model)
    paced = PacedProvider(provider, args.sleep if args.provider == "gemini" else 0, args.max_retries)
    for task in tasks:
        result = run_task(task, api=api, retriever=retriever, paced=paced, provider=args.provider, price=price)
        row = result["row"]
        write_json(out / "traces" / (task["id"] + ".json"),
                   dict(**result["trace"], task=task, checks=result["checks"], state_diff=result["diff"],
                        result=row, token_source=meta["token_source"]))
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

"""Run hidden test tasks through the Beldesk agent and write one JSON row per task-run (W6.5).

    python -m scripts.run_hidden_tests --tasks <tasks.jsonl> --out <results.jsonl>

Input, per line: "id" and the citizen input as "turns" (list of strings) or one of
"input", "question", "prompt", "message" (one string, one turn). "lang", "expected" and "budget"
are optional; other fields are copied to the output under "task". See docs/week6_run_command.md.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from eval import agent_tasks
from eval.run_e2e import commit_hash
from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import ROOT
from src.baseline.providers import make_provider
from src.rag.answer import _language

TEXT_FIELDS = ("input", "question", "prompt", "message")
# Fields the runner reads; everything else is copied through under "task".
KNOWN_FIELDS = {"id", "turns", *TEXT_FIELDS, "lang", "expected", "budget", "scripted_outputs", "schema_version"}
DEFAULT_DB = ROOT / "data/index/beldesk.sqlite"


def gradable(expected):
    """Only expected objects in the Beldesk task format can be checked."""
    return isinstance(expected, dict) and {"tickets_created", "stop_reason"} <= expected.keys()


def normalize(raw, number, config):
    """Turn one input line into a runner task; raise ValueError naming the line on bad input."""
    where = f"line {number}"
    try:
        item = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{where}: not valid JSON ({exc.msg})") from None
    if not isinstance(item, dict):
        raise ValueError(f"{where}: expected a JSON object")
    task_id = item.get("id")
    if isinstance(task_id, int) and not isinstance(task_id, bool):
        task_id = str(task_id)
    if not isinstance(task_id, str) or not re.fullmatch(r"[\w.-]+", task_id):
        raise ValueError(f"{where}: missing or invalid \"id\" (letters, digits, '_', '-', '.')")
    where = f"line {number} (id {task_id})"
    if "turns" in item:
        turns = item["turns"]
        if not isinstance(turns, list) or not turns or not all(isinstance(t, str) and t.strip() for t in turns):
            raise ValueError(f"{where}: \"turns\" must be a nonempty list of nonempty strings")
    else:
        field = next((f for f in TEXT_FIELDS if f in item), None)
        if field is None or not isinstance(item[field], str) or not item[field].strip():
            raise ValueError(f"{where}: give the citizen input as \"turns\" or one of {list(TEXT_FIELDS)}")
        turns = [item[field]]
    lang = item.get("lang")
    if lang is None:
        lang = _language(" ".join(turns), None)
    elif lang not in {"tr", "en"}:
        raise ValueError(f"{where}: \"lang\" must be tr or en")
    task = dict(id=task_id, lang=lang, turns=turns)
    passthrough = {k: v for k, v in item.items() if k not in KNOWN_FIELDS}
    if "expected" in item:
        if gradable(item["expected"]):
            task["expected"] = item["expected"]
        else:
            passthrough["expected"] = item["expected"]
            print(f"warning: {where}: expected is not in the Beldesk task format; copied under task, not graded",
                  file=sys.stderr)
    for key in ("budget", "scripted_outputs", "schema_version"):
        if key in item:
            task[key] = item[key]
    try:
        if "budget" in task:
            agent_tasks.validate_budget(task, config)
        agent_tasks.validate_task(task, config)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None
    return task, passthrough


def load_hidden(path, config):
    tasks = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            tasks.append((*normalize(line, number, config), number))
    if not tasks:
        raise ValueError(f"{path}: no tasks found")
    seen = {}
    for task, _, number in tasks:
        if task["id"] in seen:
            raise ValueError(f"line {number}: duplicate id {task['id']!r} (first on line {seen[task['id']]})")
        seen[task["id"]] = number
    return [(task, extra) for task, extra, _ in tasks]


def resolve_retrieval(kind, db):
    """Return (retrieval used, fallback note or None)."""
    if kind != "auto":
        return kind, None
    if Path(db).exists():
        return "db", None
    return "bm25", f"auto: {agent_tasks.rel_path(db)} not found, used bm25"


def hidden_row(task, extra, run, result, meta, error):
    trace, row = result["trace"], result["row"]
    tool_calls = [dict(turn=i, tool=s["tool"], args=s["args"], ok=(s["observation"] or {}).get("ok"),
                       error=((s["observation"] or {}).get("error") or {}).get("code"))
                  for i, turn in enumerate(trace["turns"], 1) for s in turn["steps"] if s["tool"] is not None]
    answers = [turn["answer"] for turn in trace["turns"]]
    return dict(id=task["id"], run=run, lang=task["lang"], answer=answers[-1] if answers else None,
                turn_answers=answers, tool_calls=tool_calls, final_state=result["final_state"],
                stop_reason=row["stop_reason"], steps=row["steps"], input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"], cost_usd=row["cost_usd"], latency_s=row["latency_s"],
                task_success=row["task_success"], failed_checks=row["failed_checks"],
                budget_report=result["budget_report"], **meta, error=error, task=extra)


def error_row(task, extra, run, meta, error):
    return dict(id=task["id"], run=run, lang=task["lang"], answer=None, turn_answers=[], tool_calls=[],
                final_state=None, stop_reason=None, steps=None, input_tokens=None, output_tokens=None,
                cost_usd=None, latency_s=None, task_success=None, failed_checks=None, budget_report=None,
                **meta, error=error, task=extra)


def run(args):
    config = agent_tasks.load_config()
    tasks = load_hidden(args.tasks, config)
    if args.out.exists() and args.out.stat().st_size:
        raise ValueError(f"{args.out} already has content; choose a new --out file")
    retrieval, fallback = resolve_retrieval(args.retrieval, args.db)
    skip_git = os.getenv("BELDESK_NO_GIT") == "1"
    meta = dict(retrieval=retrieval, retrieval_fallback=fallback, provider=args.provider, model=args.model,
                prompt_version=Path(config["prompt_path"]).stem,
                git_commit=None if skip_git else commit_hash())
    provider = None if args.provider == "scripted" else make_provider(args.provider, args.model)
    retrieval_meta = {}
    cache = (args.traces_dir or args.out.parent) / "retrieval_cache"
    retriever = agent_tasks.build_retriever(retrieval, args.db, retrieval_meta, cache)
    price = agent_tasks.list_price(args.model)
    paced = agent_tasks.PacedProvider(provider, args.sleep if args.provider == "gemini" else 0, args.max_retries)
    api = FakeMunicipalAPI()
    if args.traces_dir:
        args.traces_dir.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with args.out.open("a", encoding="utf-8") as out:
        for run_number in range(1, args.repeats + 1):
            for task, extra in tasks:
                paced.exhausted = False
                try:
                    result = agent_tasks.run_task(task, api=api, retriever=retriever, paced=paced,
                                                  provider=args.provider, price=price)
                except Exception as exc:  # keep going: one broken task must not lose the other rows
                    row = error_row(task, extra, run_number, meta, f"runner_error: {type(exc).__name__}")
                else:
                    stops = result["row"]["turn_stop_reasons"]
                    error = "provider_error" if "provider_error" in stops else None
                    row = hidden_row(task, extra, run_number, result, meta, error)
                    if args.traces_dir:
                        agent_tasks.write_json(args.traces_dir / f"{task['id']}.run{run_number}.json",
                                               dict(**result["trace"], task=task, checks=result["checks"],
                                                    state_diff=result["diff"], result=row))
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                rows.append(row)
    graded = [r for r in rows if r["task_success"] is not None]
    summary = dict(schema="beldesk.hidden.v1", tasks=len(tasks), repeats=args.repeats, rows=len(rows),
                   errors=sum(r["error"] is not None for r in rows), graded_rows=len(graded),
                   task_success=sum(r["task_success"] for r in graded) / len(graded) if graded else None,
                   tasks_sha256=hashlib.sha256(args.tasks.read_bytes()).hexdigest(), **meta,
                   retrieval_details=retrieval_meta or None, ended_at=datetime.now(timezone.utc).isoformat())
    if args.summary:
        agent_tasks.write_json(args.summary, summary)
    return summary


def parser():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--tasks", type=Path, required=True, help="JSONL file, one task per line")
    cli.add_argument("--out", type=Path, required=True, help="JSONL results file (new or empty)")
    cli.add_argument("--repeats", type=int, default=3)
    cli.add_argument("--provider", choices=("gemini", "dry", "scripted"), default="gemini")
    cli.add_argument("--model", default="gemini-3.1-flash-lite")
    cli.add_argument("--retrieval", choices=("auto", "bm25", "db", "hybrid"), default="auto")
    cli.add_argument("--db", type=Path, default=DEFAULT_DB)
    cli.add_argument("--summary", type=Path, help="optional JSON summary file")
    cli.add_argument("--traces-dir", type=Path, help="optional directory for one full trace per task-run")
    cli.add_argument("--sleep", type=float, default=4.5, help="seconds between Gemini calls")
    cli.add_argument("--max-retries", type=int, default=5)
    return cli


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    if args.repeats < 1 or args.sleep < 0 or args.max_retries < 0:
        cli.error("Require a positive --repeats and nonnegative --sleep/--max-retries")
    try:
        summary = run(args)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: summary[k] for k in ("tasks", "repeats", "rows", "errors", "graded_rows", "task_success")},
                     ensure_ascii=False))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

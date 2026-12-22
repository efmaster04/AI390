"""Week 1 sistem prompt'unu Week 6 görevlerinde araçsız ölç."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import time

from eval import agent_suite, agent_tasks
from src.baseline.providers import ProviderError, make_provider
from src.baseline.run import parser as baseline_parser

PROMPT = agent_tasks.ROOT / "prompts/baseline_v1.md"
TASKS = agent_tasks.ROOT / "eval/testsets/week6_tasks.jsonl"
SYSTEM = "week1_baseline_v1"
SEED = baseline_parser().get_default("seed")
MAX_OUTPUT = baseline_parser().get_default("max_output_tokens")


def run_task(task, paced, provider, system, price, seconds):
    # Week 6 dosyasında hazır yanıt yok. Bu durumda scripted da ağsız dry yanıtı verir.
    scripted = provider == "scripted" and "scripted_outputs" in task
    if provider == "scripted":
        paced.provider = (agent_tasks.ScriptedProvider(task["scripted_outputs"]) if scripted
                          else make_provider("dry", "dry"))
    turns, history = [], []
    start, waiting, errors = time.monotonic(), paced.pacing_seconds, paced.provider_errors
    for user in task["turns"]:
        # Week 1 sağlayıcısı tek metin alır. İlk soru aynen, devamı rol etiketleriyle gider.
        history.append({"role": "user", "content": user})
        message = json.dumps(history, ensure_ascii=False) if turns else user
        try:
            response = paced.generate_with_budget(seconds, system, message, 0, MAX_OUTPUT, SEED)
        except StopIteration:
            raise ValueError(f"{task['id']}: missing scripted output") from None
        answer = response["output"]
        history.append({"role": "assistant", "content": answer})
        step = dict(tool=None, args=None, observation=None)
        for key in ("input_tokens", "output_tokens"):
            step["reported_" + key] = response.get(key) if scripted or provider == "gemini" else None
        turns.append(dict(user=user, answer=answer, stop_reason="final", steps=[step]))

    latency = time.monotonic() - start - (paced.pacing_seconds - waiting)
    counts = {key: agent_tasks.total([t["steps"][0]["reported_" + key] for t in turns])
              for key in ("input_tokens", "output_tokens")}
    usage = dict(steps=len(turns), tool_calls=0, latency_s=latency,
                 total_tokens=agent_tasks.total(list(counts.values())))
    report = agent_tasks.budget_report(task.get("budget", {}), usage)
    # Araç yok, dolayısıyla sandbox durum farkı her zaman boş.
    trace = dict(turns=turns, totals=usage)
    checks = agent_tasks.check_task(task, trace, {})
    for key in task.get("budget", {}):
        field = agent_tasks.BUDGET_FIELDS[key]
        ok = report[field["report"]]["ok"]
        if field["hard"] and ok is not None:
            checks["budget." + key] = ok
    failed = [key for key, passed in checks.items() if not passed]
    row = dict(id=task["id"], task_success=not failed, failed_checks=failed,
               steps=len(turns), tool_calls=0, **counts, latency_s=latency,
               cost_usd=agent_tasks.list_cost(counts["input_tokens"], counts["output_tokens"], price),
               stop_reason="final", turn_stop_reasons=["final"] * len(turns),
               budget_report=report, provider_errors=paced.provider_errors - errors,
               final_state=dict(tickets=[], ticket_drafts=[]))
    return dict(**trace, task=task, checks=checks, state_diff={}, result=row)


def run_suite(args):
    config = agent_tasks.load_config()
    raw = args.tasks.read_bytes()
    tasks = agent_tasks.select_tasks(agent_tasks.load_tasks(raw, config), args.task_id, args.limit)
    ids = [task["id"] for task in tasks]
    if not ids or len(set(ids)) != len(ids) or not all(re.fullmatch(r"[\w-]+", i) for i in ids):
        raise ValueError("Select a nonempty set of tasks with unique filename-safe IDs")
    prompt = PROMPT.read_bytes()
    system = prompt.decode().strip()
    skip_git = os.getenv("BELDESK_NO_GIT") == "1"
    commit, dirty = (None, None) if skip_git else (agent_tasks.commit_hash(), agent_tasks.git_dirty())
    meta = dict(system=SYSTEM, prompt_version=PROMPT.stem, prompt_sha256=hashlib.sha256(prompt).hexdigest(),
                testset_sha256=hashlib.sha256(raw).hexdigest(), git_commit=commit, git_dirty=dirty,
                provider=args.provider, model=args.model, retrieval="none", chunk_count=0,
                temperature=0, seed=SEED, max_output_tokens=MAX_OUTPUT, task_ids=ids)
    out = args.out_dir
    provider = make_provider(args.provider, args.model) if args.provider != "scripted" else None
    paced = agent_tasks.PacedProvider(provider, args.sleep if args.provider == "gemini" else 0, args.max_retries)
    price = agent_tasks.list_price(args.model)
    runs = []
    errors = []
    for number in range(1, args.repeats + 1):
        path = out / f"run_{number}"
        summary_path = path / "summary.json"
        rows = []
        run_meta = dict(meta, started_at=datetime.now(timezone.utc).isoformat())
        if path.exists():
            saved = json.loads(summary_path.read_text(encoding="utf-8"))
            for key, value in meta.items():
                if key != "git_dirty" and saved.get(key) != value:
                    raise ValueError(f"{path}: incompatible {key}, use a new --out-dir")
            run_meta["started_at"] = saved["started_at"]
            previous = saved["provider_failures"]
            errors.extend(previous)
            if saved["complete"]:
                retained = agent_suite.read_run(path)
                agent_suite.check_provenance({path.name: retained}, meta)
                runs.append(retained)
                continue
            run_meta["git_dirty"] = agent_suite.combined_dirty([dirty, saved["git_dirty"]])
            # Yalnızca atomik olarak kaydedilen görevleri yeniden kullan.
            for task in tasks[:saved["tasks_recorded"]]:
                trace = json.loads((path / "traces" / f"{task['id']}.json").read_text(encoding="utf-8"))
                rows.append(trace["result"])
        else:
            (path / "traces").mkdir(parents=True)
            previous = []
        run_meta["provider_failures"] = previous

        def checkpoint():
            summary = agent_tasks.summary(rows, run_meta, len(rows) == len(tasks))
            agent_tasks.write_json(summary_path, summary)
            return summary

        summary = checkpoint()
        with (path / "results.jsonl").open("w", encoding="utf-8") as results:
            for row in rows:
                results.write(json.dumps(row, ensure_ascii=False) + "\n")
            for task in tasks[len(rows):]:
                before = paced.provider_errors
                try:
                    trace = run_task(task, paced, args.provider, system, price, config["limits"]["max_seconds"])
                except (ProviderError, agent_tasks.TurnDeadlineExceeded, TimeoutError) as exc:
                    failure = dict(run=number, id=task["id"], error=type(exc).__name__,
                                   attempts_failed=max(1, paced.provider_errors - before))
                    previous.append(failure)
                    errors.append(failure)
                    summary = checkpoint()
                    break
                agent_tasks.write_json(path / "traces" / f"{task['id']}.json", trace)
                rows.append(trace["result"])
                results.write(json.dumps(rows[-1], ensure_ascii=False) + "\n")
                results.flush()
                summary = checkpoint()
        runs.append((summary, rows))
        if not summary["complete"]:
            break

    data = agent_suite.suite_summary(runs, args.repeats)
    data["provenance"].update({key: value for key, value in meta.items() if key != "git_dirty"})
    data.update(system=SYSTEM, prompt_sha256=meta["prompt_sha256"], git_commit=commit,
                git_dirty=data["provenance"]["git_dirty"], provider_failures=errors,
                provider_failure_count=len(errors))
    agent_tasks.write_json(out / "suite_summary.json", data)
    return data


def main(argv=None):
    cli = agent_suite.parser()
    cli.description = __doc__
    cli.set_defaults(tasks=TASKS, retrieval=None)
    args = cli.parse_args(argv)
    if args.retrieval:
        cli.error("Week 1 has no retrieval")
    if not args.out_dir or args.repeats < 1 or args.sleep < 0 or args.max_retries < 0 or (
            args.limit is not None and args.limit < 1):
        cli.error("Require --out-dir, positive repeats/limit and nonnegative sleep/retries")
    try:
        data = run_suite(args)
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps({key: data[key] for key in ("complete", "tasks", "task_success", "pass_k",
                                                 "provider_failure_count")}, indent=2))
    return 0 if data["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

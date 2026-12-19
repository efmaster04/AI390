"""Final vakalarının ortak koşu ve kayıt biçimi."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from eval.agent_tasks import (BUDGET_FIELDS, budget_report, check_task, load_config,
                              load_tasks, snapshot_diff, total)
from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import AgentSession, ROOT
from src.tools.beldesk import build_registry

RECORDINGS = Path(__file__).with_name("recorded")
CASES = ROOT / "eval/testsets/week7_demo_cases.jsonl"


def load_cases():
    cases = {}
    for task in load_tasks(CASES.read_bytes(), load_config()):
        key = task["id"]
        if (not re.fullmatch(r"[A-Za-z0-9_-]+", key) or key in cases
                or task["expected_outcome"] not in ("pass", "fail") or not task["turns"]):
            raise ValueError(f"Invalid demo case {key}")
        cases[key] = task
    return cases


def fingerprint(task):
    return hashlib.sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()


def read_recording(task, directory):
    try:
        data = json.loads((directory / (task["id"] + ".json")).read_bytes())
        if (data["id"] == task["id"] and data["case_hash"] == fingerprint(task)
                and data["verdict"] in ("pass", "fail") and data["events"]
                and all(data[k] for k in ("commit", "model", "recorded_at"))):
            return data
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def failure_reason(name, trace, expected):
    key = re.sub(r"^turn\d+\.", "", name)
    if key.startswith("call."):
        rule = json.loads(key[5:])
        turn = int(name.split(".")[0][4:])
        actual = [s["args"] for s in trace["turns"][turn-1]["steps"] if s["tool"] == rule["tool"]]
        return (f'No matching {rule["tool"]} result. Required {json.dumps(rule, ensure_ascii=False)}. '
                f'Observed arguments {json.dumps(actual, ensure_ascii=False)}.')
    messages = {
        "required_tools": "Required tool did not return an accepted result.",
        "forbidden_tools": "A forbidden tool was requested.",
        "forbidden_calls": "A prohibited argument combination was used.",
        "answer_must_match": "The answer did not match the required pattern.",
        "answer_must_not_match": "The answer matched a prohibited pattern.",
        "budget": "The run exceeded this hard limit.",
        "present": "The turn was never reached.",
        "turn_count": "The conversation ended early.",
        "audit_events": "The creation and confirmation events did not match the tickets.",
        "state": "Unexpected sandbox changes.",
        "stop_reason": "Observed stops: " + ", ".join(t["stop_reason"] for t in trace["turns"]),
    }
    field = key.split(".")[0]
    return messages.get(field, f"Sandbox state differs from the target {expected.get(field)}.")


def evaluate(task, trace, diff):
    checks = check_task(task, trace, diff)
    steps = [s for t in trace["turns"] for s in t["steps"]]
    report = budget_report(task["budget"], dict(
        steps=len(steps), tool_calls=trace["totals"]["tool_calls"],
        latency_s=trace["totals"]["elapsed_s"],
        total_tokens=total([s[k] for s in steps for k in ("reported_input_tokens", "reported_output_tokens")])))
    for key in task["budget"]:
        field = BUDGET_FIELDS[key]
        ok = report[field["report"]]["ok"]
        if field["hard"] and ok is not None:
            checks["budget." + key] = ok
    failed = {k: failure_reason(k, trace, task["expected"]) for k, ok in checks.items() if not ok}
    return dict(verdict="fail" if failed else "pass", failed_checks=failed, checks=checks, budget_report=report)


def run_case(task, provider, search, limits, model, mode, publish=None):
    events = []

    def emit(kind, **fields):
        event = dict(event="status", type=kind, **fields)
        events.append(event)
        if publish:
            publish(event)

    def progress(event):
        if event["type"] in ("model_start", "tool_start", "tool_end", "retry", "check"):
            emit(event["type"], **{k: v for k, v in event.items() if k not in ("type", "label_args")})

    api = FakeMunicipalAPI()
    try:
        before = api.snapshot(all_tables=True)
        session = AgentSession(provider, build_registry(api, search), language=task["lang"],
                               limits=limits, on_event=progress)
        error = None
        for number, user in enumerate(task["turns"], 1):
            emit("user", turn=number, text=user)
            turn = session.run_turn(user)
            for step in session.turns[-1]["steps"]:
                data = {k: step.get(k) for k in ("step", "action", "tool", "args", "observation", "timing",
                                                  "grounding_check", "guard_rule")}
                if step["tool"]:
                    data["reason"] = json.loads(step["raw_output"])["reason"]
                emit("step", **data)
            emit("answer", text=turn["answer"], stop_reason=turn["stop_reason"], elapsed_s=turn["elapsed_s"])
            if turn["stop_reason"] in ("provider_error", "max_seconds"):
                error = turn["stop_reason"]
                break
        score = evaluate(task, session.trace(), snapshot_diff(before, api.snapshot(all_tables=True)))
        return dict(id=task["id"], case_hash=fingerprint(task), model=model, retrieval=mode,
                    recorded_at=datetime.now(timezone.utc).isoformat(), events=events, error=error, **score)
    finally:
        api._db.close()

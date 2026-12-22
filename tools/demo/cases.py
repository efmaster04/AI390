"""Final vakalarının ortak koşu ve kayıt biçimi."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from eval.agent_tasks import (BUDGET_FIELDS, budget_report, check_task, load_config,
                              load_tasks, snapshot_diff, total)
from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import AgentSession, ROOT, TICKET, _contacts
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
        turns = trace["turns"]
        if name.startswith("turn"):
            turns = [turns[int(name.split(".")[0][4:]) - 1]]
        actual = [s["args"] for t in turns for s in t["steps"] if s["tool"] == rule["tool"]]
        return (f'No matching {rule["tool"]} result. Required {json.dumps(rule, ensure_ascii=False)}. '
                f'Observed arguments {json.dumps(actual, ensure_ascii=False)}.')
    messages = {
        "reporter_linked": "No update or audit entry links the citizen to the existing report.",
        "existing_status": "No matching report status from a tool was found in the answer.",
        "collection": "No matching schedule after the verified ticket lookup.",
        "lookup_digits": "Lookup used digits not yet supplied by the citizen.",
        "draft_confirmed": "The saved draft was not submitted on the approval turn.",
        "new_ticket_status": "Missing verified reference or status for the new ticket.",
        "no_contacts": "An answer contains a phone number, URL or email address.",
        "min_tool_calls": "Too few tool calls.",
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


def matches(row, fields):
    return all(row.get(key) == value for key, value in fields.items())


def report_checks(rule, before, diff, calls, answer):
    areas = {n["id"] for n in before["neighborhoods"] if n["name"] == rule["neighborhood"]}
    existing = {t["ticket_id"]: t for t in before["tickets"]
                if t["neighborhood_id"] in areas and t["category"] == rule["category"]
                and t["street"] == rule["street"] and t["status"] in ("open", "in_progress")}
    digits = r"(?<!\d)" + re.escape(rule["contact_last4"]) + r"(?!\d)"
    linked = any(row["ticket_id"] in existing and re.search(digits, row[field] or "")
                 for table, field in (("ticket_updates", "text"), ("audit_log", "detail"))
                 for row in diff.get(table, {}).get("added", []))
    statuses = set()
    for _, tool, args, result in calls:
        if tool == "get_ticket_status" and result["ticket_id"] in existing:
            statuses.add(result["status"])
        if tool == "create_ticket_draft" and args.get("neighborhood") == rule["neighborhood"]:
            for item in result["possible_duplicates"]["items"]:
                if any(matches(ticket, item) for ticket in existing.values()):
                    statuses.add(item["status"].replace("_", " "))
    return dict(reporter_linked=linked, existing_status=any(
        re.search(r"\b" + re.escape(status) + r"\b", answer, re.I) for status in statuses))


def evaluate(task, trace, diff, before):
    rules = task["expected"]
    turns = trace["turns"]
    steps = [s for t in turns for s in t["steps"]]
    calls = [(i, s["tool"], s["args"], s["observation"]["result"])
             for i, turn in enumerate(turns, 1) for s in turn["steps"]
             if s["tool"] and (s["observation"] or {}).get("ok")]
    answers = [turn["answer"] for turn in turns]
    # Genel değerlendirici mevcut kayda eklenen olayları izinsiz yazma sayar.
    state = diff
    if "existing_report" in rules:
        state = {k: v for k, v in diff.items() if k not in ("audit_log", "ticket_updates")}
    checks = check_task(task, trace, state)
    if "existing_report" in rules:
        checks.update(report_checks(rules["existing_report"], before, diff, calls, answers[-1]))
    if "min_tool_calls" in rules:
        checks["min_tool_calls"] = trace["totals"]["tool_calls"] >= rules["min_tool_calls"]
    if rules.get("no_contacts"):
        checks["no_contacts"] = not any(map(_contacts, answers))
    for pattern in rules.get("any_turn_answers", []):
        checks["answer_must_match." + pattern] = any(re.search(pattern, a, re.I) for a in answers)

    drafts = [(args, result) for _, name, args, result in calls if name == "create_ticket_draft"]
    if "drafts_saved" in rules:
        checks["drafts_saved"] = len(drafts) == rules["drafts_saved"]
    if "draft_fields" in rules:
        checks["draft_fields"] = bool(drafts) and all(
            matches({**args, **d["summary"]}, rules["draft_fields"])
            and d["summary"]["urgency"] in rules["urgencies"] for args, d in drafts)
    if "submission_turn" in rules:
        submitted = set()
        checks["new_ticket_status"] = False
        for i, name, args, result in calls:
            if (name == "confirm_ticket_draft" and i == rules["submission_turn"]
                    and any(d["draft_id"] == args["draft_id"] for _, d in drafts)):
                submitted.add(result["ticket_id"])
            if name == "get_ticket_status" and args["ticket_id"] in submitted:
                checks["new_ticket_status"] |= (
                    result["ticket_id"] in answers[-1]
                    and bool(re.search(r"\b" + re.escape(result["status"]) + r"\b", answers[-1], re.I)))
        checks["draft_confirmed"] = bool(submitted)
    if rules.get("lookup_digits"):
        checks["lookup_digits"] = all(
            (s["args"] or {}).get("contact_last4") in re.findall(
                r"\b\d{4}\b", TICKET.sub(" ", " ".join(task["turns"][:i])))
            for i, turn in enumerate(turns, 1) for s in turn["steps"] if s["tool"] == "get_ticket_status")
    if "collection" in rules:
        verified = set()
        checks["collection"] = False
        for _, name, args, result in calls:
            if name == "get_ticket_status" and result["ticket_id"] == rules["ticket_id"]:
                verified.add(result["neighborhood"])
            if name == "query_city_data" and args["dataset"] == "collection_schedule":
                checks["collection"] |= any(row["neighborhood"] in verified and matches(row, rules["collection"])
                                            for row in result["rows"])
    if "fee" in rules:
        checks["fee"] = any(matches(row, rules["fee"]) for _, name, args, result in calls
                            if name == "query_city_data" and args["dataset"] == "fees" for row in result["rows"])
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
        score = evaluate(task, session.trace(), snapshot_diff(before, api.snapshot(all_tables=True)), before)
        return dict(id=task["id"], case_hash=fingerprint(task), model=model, retrieval=mode,
                    recorded_at=datetime.now(timezone.utc).isoformat(), events=events, error=error, **score)
    finally:
        api._db.close()

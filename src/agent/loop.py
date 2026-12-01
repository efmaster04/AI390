"""Bounded, synchronous tool loop for the Beldesk single-message provider."""
from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re
import time

from src.rag.answer import _language
from src.tools.consent import REFUSAL
from .context import ContextPolicy, render


ROOT = Path(__file__).resolve().parents[2]
TICKET = re.compile(r"YV-[0-9]{4}-[0-9]{6}", re.I)


class TurnDeadlineExceeded(Exception):
    """No time remains for another provider operation."""


@dataclass
class AgentLimits:
    max_steps: int = 8
    max_total_tokens: int = 24000
    max_seconds: float = 90.0
    max_output_tokens: int = 700
    max_invalid_outputs: int = 2
    max_repeated_calls: int = 2


def parse_action(raw):
    def reject_constant(value):
        raise ValueError(f"Invalid JSON constant {value}")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("JSON number exceeds the supported range")
        return number

    obj = json.loads(raw, parse_constant=reject_constant, parse_float=finite_float)
    if not isinstance(obj, dict):
        raise ValueError("Expected an action object")
    if obj.get("action") == "final":
        if set(obj) != {"action", "answer"} or not isinstance(obj["answer"], str) or not obj["answer"].strip():
            raise ValueError("A final action needs exactly action and a nonempty answer string")
    elif obj.get("action") == "tool":
        if set(obj) != {"action", "tool", "args", "reason"}:
            raise ValueError("A tool action needs exactly action, tool, args and reason")
        for field in ("tool", "reason"):
            if not isinstance(obj[field], str) or not obj[field].strip():
                raise ValueError(f"{field} must be a nonempty string")
        if not isinstance(obj["args"], dict):
            raise ValueError("args must be an object")
    else:
        raise ValueError("action must be tool or final")
    return obj


class AgentSession:
    def __init__(self, provider, registry, *, limits=None, context_policy=None,
                 prompt_path=None, clock=time.monotonic, language=None):
        config = json.loads((ROOT / "config/agent.json").read_text(encoding="utf-8"))
        if prompt_path is None:
            prompt_path = config["prompt_path"]
        path = ROOT / prompt_path
        self.system = path.read_text(encoding="utf-8") + "\nAvailable tools:\n" + registry.describe()
        self.prompt_version = path.stem
        self.provider, self.registry = provider, registry.start_session()
        self.specs = {spec.name: spec for spec in registry.specs()}
        self.limits = limits or AgentLimits(**config["limits"])
        self.context_policy = context_policy or ContextPolicy(**config["context_policy"])
        self.clock, self.language = clock, language
        self.messages = config["limit_messages"]
        self.state_messages = config["state_messages"]
        self.events = []
        self.turns = []
        self.totals = dict.fromkeys(("steps", "tool_calls", "input_tokens", "output_tokens", "elapsed_s"), 0)
        self.pending = set()
        self.confirmed = set()
        self.looked_up = set()
        self.citizen_ticket_ids = set()

    def _record_result(self, tool, args, obs, created):
        if obs["ok"]:
            result = obs["result"]
            if tool == "create_ticket_draft":
                self.pending.add(result["draft_id"])
            elif tool == "confirm_ticket_draft":
                self.pending.discard(args["draft_id"])
                created.append(result["ticket_id"])
                self.confirmed.add(result["ticket_id"].upper())
            elif tool == "get_ticket_status":
                self.looked_up.add(result["ticket_id"].upper())
        elif tool == "confirm_ticket_draft" and obs["error"]["code"] in {"expired", "not_found"}:
            self.pending.discard(args.get("draft_id"))

    def _stop_message(self, reason, lang, created):
        state = self.state_messages[lang]
        tickets = state["created"].format(ids=", ".join(created)) if created else state["none"]
        drafts = state["pending"].format(ids=", ".join(sorted(self.pending))) if self.pending else state["no_draft"]
        return " ".join((self.messages[lang][reason], tickets, drafts))

    def run_turn(self, user_text: str) -> dict:
        started = self.clock()
        self.citizen_ticket_ids.update(ref.upper() for ref in TICKET.findall(user_text))
        lang = _language(user_text, self.language)
        if self.language is None and re.fullmatch(r"\s*yes(?:[,\s]+confirm)?[.!]?\s*", user_text, re.I):
            lang = "en"
        self.language = lang
        context = self.registry.context
        context.user_turn_index = len(self.turns) + 1
        context.citizen_text = user_text
        steps = []
        turn = {"user": user_text, "steps": steps}
        self.turns.append(turn)
        self.events.append({"role": "user", "text": user_text})
        if self.pending and REFUSAL.search(user_text):
            cancelled = sorted(self.pending)
            for draft_id in cancelled:
                context.api.cancel_draft(draft_id)
                context.drafts_created_at_turn.pop(draft_id, None)
                self.pending.remove(draft_id)
            self.events.append({"role": "state", "cancelled_drafts": cancelled})
        seen = {}
        created = []
        repeats = invalid = input_tokens = output_tokens = tool_calls = 0
        limits = self.limits

        def resource_limit():
            if self.clock() - started >= limits.max_seconds:
                return "max_seconds"
            if input_tokens + output_tokens >= limits.max_total_tokens:
                return "max_tokens"
            return None

        while True:
            stop = resource_limit()
            if stop:
                break
            if len(steps) >= limits.max_steps:
                stop = "max_steps"
                break
            user, full_size, trimmed = render(self.events, lang, self.context_policy)
            step = {"step": len(steps) + 1, "prompt_chars": len(self.system) + len(user),
                    "prompt_chars_without_trimming": len(self.system) + full_size,
                    "trimmed_results": trimmed, "raw_output": None, "action": None,
                    "tool": None, "args": None, "observation": None, "input_tokens": 0,
                    "output_tokens": 0, "reported_input_tokens": None,
                    "reported_output_tokens": None, "elapsed_s": 0.0}
            stop = resource_limit()
            if stop:
                break
            steps.append(step)
            call_started = self.clock()
            try:
                remaining_tokens = limits.max_total_tokens - input_tokens - output_tokens
                args = (self.system, user, 0, min(limits.max_output_tokens, remaining_tokens), 42)
                budget = limits.max_seconds - (self.clock() - started)
                if budget <= 0:
                    raise TurnDeadlineExceeded
                if hasattr(self.provider, "generate_with_budget"):
                    response = self.provider.generate_with_budget(budget, *args, json_mode=True)
                else:
                    response = self.provider.generate(*args, json_mode=True)
                raw = response["output"]
                if not isinstance(raw, str):
                    raise ValueError("Expected provider output text")
                usage = {}
                for key, size in (("input_tokens", step["prompt_chars"]), ("output_tokens", len(raw))):
                    count = response.get(key)
                    if count is not None and (type(count) is not int or count < 0):
                        raise ValueError("Invalid provider token count")
                    usage["reported_" + key] = count
                    usage[key] = size // 4 if count is None else count
                step.update(raw_output=raw, **usage)
            except TurnDeadlineExceeded:
                stop = "max_seconds"
                break
            except Exception:
                stop = resource_limit() or "provider_error"
                break
            finally:
                step["elapsed_s"] = self.clock() - call_started
            input_tokens += step["input_tokens"]
            output_tokens += step["output_tokens"]
            stop = resource_limit()
            if stop:
                break
            try:
                action = parse_action(raw)
                step["action"] = action["action"]
                if action["action"] == "final":
                    answer = action["answer"]
                    allowed = self.confirmed | self.looked_up | self.citizen_ticket_ids
                    unsupported = {ref.upper() for ref in TICKET.findall(answer)} - allowed
                    if unsupported:
                        ticket = sorted(unsupported)[0]
                        raise ValueError(f"Unsupported ticket ID {ticket}. "
                                         "Only confirmation creates a ticket; lookup permits status only.")
                    stop = "final"
                    break
            except (ValueError, TypeError, RecursionError) as exc:
                invalid += 1
                detail = str(exc)[:300]
                obs = {"ok": False, "error": {"code": "invalid_output", "message": detail,
                       "hint": "Correct the reported error and return one JSON action."}}
                step["observation"] = obs
                self.events.append({"role": "validation", "error": obs["error"]})
                if invalid >= limits.max_invalid_outputs:
                    stop = "invalid_output"
                    break
                continue

            tool, args = action["tool"], action["args"]
            step.update(tool=tool, args=args)
            spec = self.specs.get(tool)
            normalized = {key: value.strip() if isinstance(value, str) else value for key, value in args.items()}
            if spec:
                for key, field in spec.input_schema["properties"].items():
                    if "default" in field:
                        normalized.setdefault(key, field["default"])
            signature = (tool, json.dumps(normalized, sort_keys=True, separators=(",", ":")))
            exact = (tool, json.dumps(args, sort_keys=True, separators=(",", ":")))
            previous = seen.get(exact, seen.get(signature))
            repeated = previous is not None
            if repeated and spec and spec.risk == "read":
                repeated = tool_calls - previous < self.context_policy.keep_full_results
            if repeated:
                repeats += 1
                obs = {"ok": False, "error": {"code": "repeated_call", "message": "Already executed this turn.",
                       "hint": "Use the earlier result or answer the citizen."}}
            else:
                stop = resource_limit()
                if stop:
                    break
                obs = self.registry.call(tool, args)
                tool_calls += 1
                if obs.get("error", {}).get("code") == "invalid_arguments":
                    seen[exact] = tool_calls
                else:
                    seen[signature] = tool_calls
                self._record_result(tool, args, obs, created)
            step["observation"] = obs
            if repeated:
                self.events.append({"role": "validation", "tool": tool, "args": args, "error": obs["error"]})
            else:
                self.events.append({"role": "tool", "tool": tool, "args": args, "observation": obs})
            if repeated and repeats >= limits.max_repeated_calls:
                stop = "repeated_calls"
                break

        if stop != "final":
            answer = self._stop_message(stop, lang, created)
        self.events.append({"role": "assistant", "text": answer})
        metrics = dict(steps=len(steps), tool_calls=tool_calls, input_tokens=input_tokens,
                       output_tokens=output_tokens, elapsed_s=self.clock() - started)
        for key, value in metrics.items():
            self.totals[key] += value
        turn.update(answer=answer, stop_reason=stop, language=lang)
        return dict(answer=answer, stop_reason=stop, language=lang, **metrics)

    def trace(self) -> dict:
        return deepcopy(dict(prompt_version=self.prompt_version, limits=asdict(self.limits),
                             context_policy=asdict(self.context_policy), turns=self.turns, totals=self.totals))

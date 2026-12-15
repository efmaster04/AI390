"""Register tools, validate calls, and return public result envelopes."""

import json
from copy import copy
from collections.abc import Callable
from dataclasses import dataclass, field

from sandbox.fake_api import ApiError, FakeMunicipalAPI
from src.tools.schema import validate

READ_TOOLS = frozenset({"search_documents", "query_city_data", "get_ticket_status"})

_ERROR_HINTS = {
    "unknown_tool": "Choose a tool by its exact name from the available tools.",
    "invalid_arguments": "Fix the arguments using the tool schema and ask for any missing details.",
    "not_found": "Check the reference before trying again.",
    "not_authorized": "Ask the citizen to verify the details they provided.",
    "confirmation_required": "Show the draft and wait for explicit confirmation in a later message.",
    "expired": "Create a fresh draft and ask the citizen to confirm it.",
    "unavailable": "Continue using other available tools or try this tool again later.",
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    risk: str
    handler: Callable[[dict, "ToolContext"], dict]


@dataclass
class ToolContext:
    api: FakeMunicipalAPI
    retriever: object | None
    user_turn_index: int = 0
    citizen_text: str = ""
    failed_verifications: int = 0
    passage_count: int = 0
    last_read_turn: int | None = None
    require_explicit: bool = False
    observe_city_text: Callable[[str], None] | None = None
    drafts_created_at_turn: dict = field(default_factory=dict)


def _error(code, message, hint=""):
    return {"ok": False, "error": {"code": code, "message": message, "hint": hint or _ERROR_HINTS[code]}}


def _concise(value, string_limit=450):
    if isinstance(value, dict):
        result = {key: _concise(item, 1300 if key == "text" else 450) for key, item in value.items()}
        passage = value.get("text")
        if isinstance(passage, str) and len(passage) > 1300:
            result["truncated"] = True
        return result
    if isinstance(value, list):
        return [_concise(item) for item in value[:5]]
    if isinstance(value, str) and len(value) > string_limit:
        boundary = value.rfind(" ", 0, string_limit)
        return value[:boundary if boundary != -1 else string_limit] + "…"
    return value


class ToolRegistry:
    """Expose tool descriptions and run validated tool calls."""

    def __init__(self, specs, context):
        self._specs = {spec.name: spec for spec in specs}
        self.context = context

    def start_session(self):
        session = copy(self)
        session.context = ToolContext(self.context.api, self.context.retriever)
        self.context = session.context
        return session

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def describe(self) -> str:
        return "\n".join(
            f"{spec.name} ({spec.risk}): {spec.description} "
            f"Arguments: {json.dumps(spec.input_schema, separators=(',', ':'))}"
            for spec in self._specs.values()
        )

    def call(self, name, args) -> dict:
        try:
            spec = self._specs.get(name) if isinstance(name, str) else None
            if spec is None:
                return _error("unknown_tool", "That tool is not registered.")
            if name == "create_ticket_draft" and isinstance(args, dict) and isinstance(args.get("description"), str):
                args = {**args, "description": args["description"].strip()}
            errors = validate(spec.input_schema, args)
            if errors:
                return _error("invalid_arguments", "The tool arguments are invalid.", " ".join(errors))
            if name in READ_TOOLS:
                context = self.context
                context.last_read_turn = context.user_turn_index
                if context.user_turn_index in context.drafts_created_at_turn.values():
                    context.require_explicit = True
            return {"ok": True, "result": _concise(spec.handler(args, self.context))}
        except ApiError as exc:
            code = exc.code
            if code == "ticket_not_found_or_not_authorized":
                code = "not_authorized"
            if code in _ERROR_HINTS:
                return _error(code, exc.message, exc.hint)
            return _error("unavailable", "The tool could not complete the request.")
        except Exception:
            return _error("unavailable", "The tool could not complete the request.")

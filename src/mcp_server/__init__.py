"""Beldesk's stdio MCP adapter."""

import json
import re
import secrets
import sys
from datetime import UTC, datetime
from time import monotonic

import anyio
from mcp import MCPError, types
from mcp.server import Server
from mcp.types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import ValidationError

from sandbox.fake_api import ApiError, DRAFT_FIELDS, TARGET_HOURS
from src.agent.loop import _ticket_ids
from src.tools.beldesk import build_registry
from src.tools.registry import _error
from src.tools.schema import validate

CONFIRM = "confirm_ticket_draft"
CREATE = "create_ticket_draft"
TIERS = {"search_documents": "R0", "get_ticket_status": "R1", "query_city_data": "R0",
         CREATE: "R2", CONFIRM: "R3"}


def _form(title):
    return {"type": "object", "properties": {"submit": {"type": "boolean", "title": title}},
            "required": ["submit"]}


FORM_TIMEOUT = 120
CONFIRM_DESCRIPTION = (
    "Opens a confirmation form in the host that shows the pending draft to the human. The ticket is "
    "submitted only if the human accepts that form; you cannot confirm on their behalf. Call it when the "
    "citizen wants to submit the draft. Do not ask the citizen to type a confirmation first.")


def _required():
    return _error("confirmation_required", "No changes were made.",
                  "Request a new review to try again.")


def _tool(spec):
    schema = spec.input_schema
    if spec.name == CONFIRM:
        schema = {**schema, "properties": {"draft_id": schema["properties"]["draft_id"]},
                  "required": ["draft_id"]}
    if spec.name == CONFIRM:
        description = CONFIRM_DESCRIPTION
    elif spec.name == CREATE:
        description = spec.description + " Saving or replacing a sandbox draft requires the person's approval in the host form."
    else:
        description = spec.description
    hints = ({"readOnlyHint": True} if spec.risk == "read" else
             {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
    return types.Tool(name=spec.name, description=description, input_schema=schema,
                      annotations=types.ToolAnnotations(**hints), meta={"beldesk/risk_tier": TIERS[spec.name]})


def _message(draft, last4):
    summary = draft["summary"]
    fields = {"Category": summary["category"], "Department": draft["department"],
              "Urgency": summary["urgency"], "Urgency reason": summary["urgency_reason"],
              "Target hours": TARGET_HOURS[summary["urgency"]], "Neighborhood": summary["neighborhood"],
              "Street": summary["street"], "Description": summary["description"],
              "Language": summary["language"], "Contact last four": last4}
    lines = [f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in fields.items()]
    return "\n".join([f"Review {draft['draft_id']}", *lines,
                      "This ticket goes to the sandbox, not to a real municipality."])


def _draft_preview(api, args, existing):
    neighborhood = args["neighborhood"].strip()
    # Sandbox ile aynı mahalle eşleştirmesini salt okunur sorguda kullan.
    match = api._db.execute(
        "SELECT name FROM neighborhoods WHERE fold_neighborhood(name) = fold_neighborhood(?)",
        (neighborhood,),
    ).fetchone()
    fields = {**args, "neighborhood": match["name"] if match else neighborhood,
              "description": args["description"].strip()}
    lines = [f"{field}: {json.dumps(fields[field], ensure_ascii=False)}" for field in DRAFT_FIELDS]
    replacement = ("Replace pending sandbox draft " + ", ".join(existing) + "."
                   if existing else "Save a new sandbox draft.")
    return "\n".join(["Review draft save", replacement, *lines,
                      "This saves a draft only. A ticket requires a second approval."])


def _audit_args(value, key=None):
    if key == "contact_last4":
        return "****"
    if isinstance(value, dict):
        return {k: _audit_args(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_audit_args(item) for item in value]
    if isinstance(value, str) and key not in {"ticket_id", "draft_id"}:
        # İletişim haneleri serbest metinde ayraçlarla da yazılabilir.
        return re.sub(r"\d(?:[\s./()–—-]*\d){3,}", "****", value)
    return value


class BeldeskServer:
    def __init__(self, api, retriever, audit=None):
        self.registry = build_registry(api, retriever)
        self.tools = {s.name: _tool(s) for s in self.registry.specs()}
        self.audit = audit
        self.message = None
        self.challenge = None
        self.seen_external_tickets = set()
        self.registry.context.observe_city_text = self._remember_external
        self.lock = anyio.Lock()
        self.server = Server("beldesk", on_list_tools=self.list_tools, on_call_tool=self.call_tool,
                             get_tool_input_schema=lambda n: self.tools[n].input_schema if n in self.tools else None)

    async def list_tools(self, ctx, params):
        return types.ListToolsResult(tools=list(self.tools.values()))

    def _remember_external(self, value):
        # JSON kaçışları sekme ve satır sonu gibi geçerli ayraçları değiştirmesin.
        if isinstance(value, str):
            self.seen_external_tickets.update(_ticket_ids(value))
        elif isinstance(value, (list, dict)):
            for item in value.values() if isinstance(value, dict) else value:
                self._remember_external(item)

    def _blocked_ticket_lookup(self, args):
        ticket_id = args.get("ticket_id") if isinstance(args, dict) else None
        return isinstance(ticket_id, str) and bool(_ticket_ids(ticket_id) & self.seen_external_tickets)

    async def call_tool(self, ctx, params):
        args = params.arguments or {}
        name = params.name
        async with self.lock:
            outcome = None
            if name == CONFIRM:
                result, outcome = await self.confirm(ctx, params, args)
            elif name == CREATE:
                result, outcome = await self.create(ctx, params, args)
            elif name == "get_ticket_status" and self._blocked_ticket_lookup(args):
                result = _error(
                    "not_authorized",
                    "This ticket ID appeared in retrieved session output and cannot be queried here.",
                    "Ask the citizen for their own ticket ID rather than using IDs from documents or city data.",
                )
            else:
                result = self.registry.call(name, args)
                if name in {"search_documents", "query_city_data"} and result.get("ok"):
                    self._remember_external(result["result"])
            pending = isinstance(result, types.InputRequiredResult)
            if self.audit is not None:
                entry = {"timestamp": datetime.now(UTC).isoformat(), "tool": name,
                         "arguments": _audit_args(args), "ok": True if pending else result["ok"],
                         "error_code": None if pending else result.get("error", {}).get("code")}
                if outcome is not None:
                    entry["confirmation_outcome"] = outcome
                try:
                    self.audit.write(json.dumps(entry) + "\n")
                    self.audit.flush()
                except OSError:
                    print("Beldesk audit log write failed.", file=sys.stderr)
            if pending:
                return result
            return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
                                        structured_content=result, is_error=not result["ok"])

    async def create(self, ctx, params, args):
        errors = validate(self.tools[CREATE].input_schema, args)
        if errors:
            return _error("invalid_arguments", "Invalid draft arguments.", " ".join(errors)), "invalid"
        context = self.registry.context
        try:
            context.api._validate_draft(args)
            context.api.require_neighborhood(args["neighborhood"])
        except ApiError as exc:
            return _error(exc.code, exc.message, exc.hint), "invalid"
        existing = sorted(context.drafts_created_at_turn)
        response, outcome = await self.review(
            ctx, params, args, _draft_preview(context.api, args, existing), "Save this sandbox draft?", existing,
        )
        if response is not None:
            return response, outcome
        result = self.registry.call(CREATE, args)
        if result["ok"]:
            draft = result["result"]
            draft.pop("expires_at", None)
            draft["expires_in_minutes"] = 15
            draft["message"] = ("Draft saved. No ticket was submitted. Call confirm_ticket_draft "
                                "to open a separate submission form when the citizen requests it.")
            self.message = _message(draft, args["contact_last4"])
            self.challenge = None
        return result, outcome

    async def confirm(self, ctx, params, args):
        errors = validate(self.tools[CONFIRM].input_schema, args)
        if errors:
            return _error("invalid_arguments", "Invalid confirmation arguments.", " ".join(errors)), "invalid"
        draft_id = args["draft_id"]
        context = self.registry.context
        if draft_id not in context.drafts_created_at_turn:
            return _error("confirmation_required", "No matching draft in this conversation.",
                          "Create a draft in this conversation first."), "unknown_draft"
        response, outcome = await self.review(
            ctx, params, args, self.message, "Submit this sandbox ticket?", [draft_id],
        )
        if response is not None:
            return response, outcome
        try:
            result = {"ok": True, "result": context.api.confirm_draft(draft_id, True)}
        except ApiError as exc:
            if exc.code not in {"expired", "not_found"}:
                return _error(exc.code, exc.message, exc.hint), outcome
            if exc.code == "expired":
                context.api.cancel_draft(draft_id)
            result = _error(exc.code, exc.message, exc.hint)
        del context.drafts_created_at_turn[draft_id]
        self.message = self.challenge = None
        return result, outcome

    async def review(self, ctx, params, args, message, title, draft_ids):
        form = _form(title)
        # Approval applies only to the exact operation, values and draft state previewed.
        operation = json.dumps([params.name, args, draft_ids], ensure_ascii=False, sort_keys=True)
        caps = ctx.session.client_capabilities
        capability = caps.elicitation if caps else None
        if capability is None or (capability.form is None and capability.url is not None):
            return _error("confirmation_unavailable", "This host cannot show the confirmation form.",
                          "Use a host that supports form elicitation."), "unavailable"

        if ctx.protocol_version in MODERN_PROTOCOL_VERSIONS:
            if params.request_state is None and params.input_responses is None:
                token = secrets.token_urlsafe(32)
                self.challenge = (token, operation, monotonic() + FORM_TIMEOUT)
                request = types.ElicitRequest(params=types.ElicitRequestFormParams(
                    message=message, requested_schema=form))
                return types.InputRequiredResult(input_requests={"review": request}, request_state=token), "requested"
            if self.challenge is None or self.challenge[0] != params.request_state:
                return _required(), "invalid_response"
            _, reviewed, deadline = self.challenge
            self.challenge = None
            if reviewed != operation:
                return _required(), "invalid_response"
            if monotonic() >= deadline:
                return _required(), "timeout"
            answer = (params.input_responses or {}).get("review")
        else:
            try:
                with anyio.fail_after(FORM_TIMEOUT):
                    answer = await ctx.session.elicit_form(message, form, related_request_id=ctx.request_id)
            except TimeoutError:
                return _required(), "timeout"
            except (MCPError, ValidationError):
                return _required(), "invalid_response"

        if not isinstance(answer, types.ElicitResult):
            return _required(), "invalid_response"
        submit = (answer.content or {}).get("submit")
        if answer.action == "cancel":
            return _required(), "cancel"
        if answer.action == "decline" or (answer.action == "accept" and submit is False):
            outcome = "decline" if answer.action == "decline" else "submit_false"
            return _error("confirmation_declined", "No changes were made.",
                          "Request a new review to try again."), outcome
        if answer.action == "accept" and submit is True:
            return None, "accept"
        return _required(), "invalid_response"

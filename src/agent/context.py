"""Render chronological events for a single-message provider."""
from dataclasses import dataclass
import json


@dataclass
class ContextPolicy:
    keep_full_results: int = 2
    max_result_chars: int = 1500
    stub_chars: int = 160

    def __post_init__(self):
        if min(self.keep_full_results, self.max_result_chars, self.stub_chars) < 0:
            raise ValueError("Context sizes must be nonnegative")


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def compact(event, budget):
    """Keep complete identifiers in priority order while they fit."""
    observation = event["observation"]
    result = observation.get("result", {})
    stub = {"tool": event["tool"], "ok": observation["ok"]}
    fields = {key: result[key] for key in ("draft_id", "ticket_id") if key in result}
    if "rows" in result:
        fields["row_count"] = result.get("total", len(result["rows"]))
    if "error" in observation:
        fields["code"] = observation["error"]["code"]
    for key, value in fields.items():
        if len(encode({**stub, key: value})) <= budget:
            stub[key] = value
    for passage in result.get("passages", []):
        refs = [*stub.get("passages", []), [passage["n"], passage["doc_id"]]]
        if len(encode({**stub, "passages": refs})) <= budget:
            stub["passages"] = refs
    return stub if len(encode(stub)) <= budget else None


def render(events, language, policy):
    remaining = sum("observation" in event for event in events)
    shown = []
    trimmed = 0
    for event in events:
        if "observation" in event:
            raw = encode(event["observation"])
            if remaining > policy.keep_full_results:
                event = {**event, "observation": compact(event, min(policy.stub_chars, policy.max_result_chars))}
                trimmed += 1
            elif len(raw) > policy.max_result_chars:
                # Clip only the payload. The outer message remains valid JSON.
                lo, hi = 0, min(len(raw), policy.max_result_chars)
                while lo < hi:
                    middle = (lo + hi + 1) // 2
                    if len(encode(raw[:middle])) <= policy.max_result_chars:
                        lo = middle
                    else:
                        hi = middle - 1
                event = {**event, "observation": raw[:lo]}
                trimmed += 1
            if event["observation"] is None or policy.max_result_chars < 2:
                event = {k: v for k, v in event.items() if k != "observation"}
            remaining -= 1
        shown.append(event)
    message = encode({"language": language, "events": shown})
    full_size = len(encode({"language": language, "events": events}))
    return message, full_size, trimmed

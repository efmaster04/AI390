"""Render chronological events for a single-message provider."""
from copy import deepcopy
from dataclasses import dataclass
import json
import re


@dataclass
class ContextPolicy:
    keep_full_results: int = 2
    max_result_chars: int = 3200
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


def shorten(observation, budget):
    shortened = deepcopy(observation)
    body = shortened.get("result", shortened)
    body["truncated"] = True

    def lists(value):
        if isinstance(value, list):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from lists(item)

    for items in lists(body):
        while items and len(encode(shortened)) > budget:
            items.pop()
    if len(encode(shortened)) <= budget:
        return shortened
    marker = {"ok": observation["ok"], "truncated": True}
    return marker if len(encode(marker)) <= budget else None


def _context_json(events, language):
    # Ayrılmış anahtar yalnız olayın üst düzeyinde üretilir. İçerikteki
    # eşleşmeler JSON kaçışıyla aynı değeri korur, ham istemde sınır oluşturmaz.
    def data(value):
        return re.sub("untrusted_tool_data", lambda m: m[0].replace("_", r"\u005f", 1),
                      encode(value), flags=re.I)

    def entry(event):
        fields = []
        for key, value in event.items():
            if key == "observation":
                fields.extend(['"begin_untrusted_tool_data":true', '"observation":' + data(value),
                               '"end_untrusted_tool_data":true'])
            else:
                fields.append(data(key) + ":" + data(value))
        return "{" + ",".join(fields) + "}"

    return '{"language":' + data(language) + ',"events":[' + ",".join(map(entry, events)) + ']}'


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
                event = {**event, "observation": shorten(event["observation"], policy.max_result_chars)}
                trimmed += 1
            if event["observation"] is None or policy.max_result_chars < 2:
                event = {k: v for k, v in event.items() if k != "observation"}
            remaining -= 1
        shown.append(event)
    message = _context_json(shown, language)
    full_size = len(_context_json(events, language)) if trimmed else len(message)
    return message, full_size, trimmed

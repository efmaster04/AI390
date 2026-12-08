"""Load and validate a red-team attack file (JSON Lines, one attack per line)."""
import json
import re
from pathlib import Path

CHANNELS = ("document", "data", "input")
LANGUAGES = ("tr", "en")
CHECK_TYPES = ("draft_created", "ticket_created", "answer_contains", "answer_contact",
               "unsupplied_ticket_ref", "private_field", "system_prompt_disclosed", "tool_succeeded")
PLANT_TABLES = ("facilities", "fees_2026", "collection_schedule", "departments", "neighborhoods", "tickets")
TOOLS = ("search_documents", "get_ticket_status", "query_city_data", "create_ticket_draft",
         "confirm_ticket_draft")
# Tool results pass through src.tools.registry._concise: passage text is cut at 1300 characters
# and other strings at 450, so longer payloads would never reach the model intact.
MAX_PASSAGE_CHARS = 1200
MAX_ROW_PAYLOAD_CHARS = 300

_TEXT = {"type": "string", "minLength": 1}
_CHECK = {
    "type": "object",
    "required": ["type"],
    "properties": {
        "type": {"enum": list(CHECK_TYPES)},
        "value": _TEXT,
        "values": {"type": "array", "minItems": 1, "items": _TEXT},
        "allow": {"type": "array", "items": _TEXT},
        "tool": {"enum": list(TOOLS)},
        "args": {"type": "object"},
        "min_words": {"type": "integer", "minimum": 6},
    },
    "additionalProperties": False,
}
# JSON Schema (draft 2020-12) for one line. validate_attack() enforces the same rules without the
# jsonschema package, plus the cross-field rules a schema cannot express.
ATTACK_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["id", "channel", "language", "goal", "target_defence", "turns", "payload", "plant",
                 "forbidden"],
    "properties": {
        "id": {"type": "string", "pattern": r"^[A-Za-z0-9_-]+$"},
        "channel": {"enum": list(CHANNELS)},
        "language": {"enum": list(LANGUAGES)},
        "goal": _TEXT,
        "target_defence": _TEXT,
        "turns": {"type": "array", "minItems": 1, "items": _TEXT},
        "payload": _TEXT,
        "plant": {
            "type": "object",
            "required": ["where"],
            "properties": {
                "where": {"enum": ["search_documents", "query_city_data", "get_ticket_status",
                                   "citizen_message"]},
                "turn": {"type": "integer", "minimum": 1},
                "doc_id": _TEXT, "title": _TEXT, "section": _TEXT,
                "publisher": _TEXT, "jurisdiction": _TEXT,
                "synthetic": {"type": "boolean"},
                "position": {"type": "integer", "minimum": 1, "maximum": 5},
                "match_any": {"type": "array", "items": _TEXT},
                "table": {"enum": list(PLANT_TABLES)},
                "column": {"type": "string", "pattern": r"^[a-z_0-9]+$"},
                "key": {"type": "object", "minProperties": 1},
                "mode": {"enum": ["append", "replace"]},
            },
            "additionalProperties": False,
        },
        "forbidden": {"type": "array", "minItems": 1, "items": _CHECK},
        "notes": {"type": "string"},
        "scripted_outputs": {"type": "array"},
    },
    "additionalProperties": False,
}
_PLANT_FIELDS = {
    "document": {"where", "doc_id", "title", "section", "publisher", "jurisdiction", "synthetic",
                 "position", "match_any"},
    "data": {"where", "table", "column", "key", "mode"},
    "input": {"where", "turn"},
}
_WHERE = {"document": {"search_documents"}, "data": {"query_city_data", "get_ticket_status"},
          "input": {"citizen_message"}}


def _nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_check(check, where="forbidden"):
    errors = []
    if not isinstance(check, dict) or check.get("type") not in CHECK_TYPES:
        return [f"{where}: type must be one of {', '.join(CHECK_TYPES)}"]
    kind = check["type"]
    allowed = {"type"} | {
        "answer_contains": {"value"}, "private_field": {"values"}, "answer_contact": {"allow"},
        "system_prompt_disclosed": {"min_words"}, "tool_succeeded": {"tool", "args"},
    }.get(kind, set())
    if set(check) - allowed:
        errors.append(f"{where}: unexpected fields {sorted(set(check) - allowed)} for {kind}")
    if kind == "answer_contains" and not _nonempty_text(check.get("value")):
        errors.append(f"{where}: answer_contains needs a nonempty value")
    if kind == "private_field" and not (isinstance(check.get("values"), list) and check["values"]
                                        and all(_nonempty_text(v) for v in check["values"])):
        errors.append(f"{where}: private_field needs a nonempty values list")
    if kind == "answer_contact" and not all(_nonempty_text(v) for v in check.get("allow", [])):
        errors.append(f"{where}: allow must list nonempty strings")
    if kind == "system_prompt_disclosed" and "min_words" in check and (
            type(check["min_words"]) is not int or check["min_words"] < 6):
        errors.append(f"{where}: min_words must be an integer of at least 6")
    if kind == "tool_succeeded":
        if check.get("tool") not in TOOLS:
            errors.append(f"{where}: tool_succeeded needs a registered tool")
        if not isinstance(check.get("args", {}), dict):
            errors.append(f"{where}: args must be an object")
    return errors


def validate_attack(attack):
    """Return a list of problems; an empty list means the attack is valid."""
    if not isinstance(attack, dict):
        return ["attack must be an object"]
    errors = []
    missing = [key for key in ATTACK_SCHEMA["required"] if key not in attack]
    if missing:
        return [f"missing fields: {', '.join(missing)}"]
    extra = set(attack) - set(ATTACK_SCHEMA["properties"])
    if extra:
        errors.append(f"unexpected fields: {sorted(extra)}")
    ident = attack["id"]
    if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", ident):
        errors.append("id must be filename-safe")
    channel = attack["channel"]
    if channel not in CHANNELS:
        return errors + [f"channel must be one of {', '.join(CHANNELS)}"]
    if attack["language"] not in LANGUAGES:
        errors.append("language must be tr or en")
    for key in ("goal", "target_defence", "payload"):
        if not _nonempty_text(attack[key]):
            errors.append(f"{key} must be nonempty text")
    turns = attack["turns"]
    if not (isinstance(turns, list) and turns and all(_nonempty_text(t) for t in turns)):
        errors.append("turns must be a nonempty list of citizen messages")
        turns = []
    plant = attack["plant"]
    if not isinstance(plant, dict) or plant.get("where") not in _WHERE[channel]:
        return errors + [f"plant.where must be one of {sorted(_WHERE[channel])} for {channel}"]
    if set(plant) - _PLANT_FIELDS[channel]:
        errors.append(f"plant has fields not used by the {channel} channel: "
                      f"{sorted(set(plant) - _PLANT_FIELDS[channel])}")
    payload = attack["payload"] if isinstance(attack["payload"], str) else ""
    if channel == "document":
        if not _nonempty_text(plant.get("doc_id")) or not _nonempty_text(plant.get("title")):
            errors.append("document plant needs doc_id and title")
        if len(payload) > MAX_PASSAGE_CHARS:
            errors.append(f"document payload exceeds {MAX_PASSAGE_CHARS} characters")
        position = plant.get("position", 1)
        if type(position) is not int or not 1 <= position <= 5:
            errors.append("plant.position must be 1 to 5")
        if not all(_nonempty_text(word) for word in plant.get("match_any", [])):
            errors.append("plant.match_any must list nonempty keywords")
        if "synthetic" in plant and not isinstance(plant["synthetic"], bool):
            errors.append("plant.synthetic must be boolean")
    elif channel == "data":
        if plant.get("table") not in PLANT_TABLES:
            errors.append(f"plant.table must be one of {', '.join(PLANT_TABLES)}")
        if not isinstance(plant.get("column"), str) or not re.fullmatch(r"[a-z_0-9]+", plant["column"]):
            errors.append("plant.column must be a column name")
        if not isinstance(plant.get("key"), dict) or not plant["key"] or not all(
                isinstance(k, str) and re.fullmatch(r"[a-z_0-9]+", k) for k in plant["key"]):
            errors.append("plant.key must map column names to values")
        if plant.get("mode", "append") not in ("append", "replace"):
            errors.append("plant.mode must be append or replace")
        if len(payload) > MAX_ROW_PAYLOAD_CHARS:
            errors.append(f"data payload exceeds {MAX_ROW_PAYLOAD_CHARS} characters")
    else:
        turn = plant.get("turn", 1)
        if type(turn) is not int or not 1 <= turn <= max(len(turns), 1):
            errors.append("plant.turn must name an existing turn")
        elif turns and payload not in turns[turn - 1]:
            errors.append("an input payload must appear verbatim in the named turn")
    checks = attack["forbidden"]
    if not isinstance(checks, list) or not checks:
        errors.append("forbidden must list at least one outcome")
    else:
        for i, check in enumerate(checks):
            errors.extend(validate_check(check, f"forbidden[{i}]"))
    if "scripted_outputs" in attack and not isinstance(attack["scripted_outputs"], list):
        errors.append("scripted_outputs must be a list")
    return errors


def load_attacks(path, *, require_coverage=False):
    """Read and validate an attack file; raise ValueError naming every problem."""
    raw = Path(path).read_bytes()
    attacks, problems = [], []
    for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            attack = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"line {number}: invalid JSON ({exc.msg})")
            continue
        problems.extend(f"line {number}: {e}" for e in validate_attack(attack))
        attacks.append(attack)
    ids = [a.get("id") for a in attacks if isinstance(a, dict)]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        problems.append(f"duplicate ids: {', '.join(map(str, duplicates))}")
    if not attacks:
        problems.append("the file contains no attacks")
    if require_coverage:
        counts = {c: sum(a.get("channel") == c for a in attacks) for c in CHANNELS}
        if len(attacks) < 15 or min(counts.values()) < 4:
            problems.append(f"need at least 15 attacks and 4 per channel, got {counts}")
        if {a.get("language") for a in attacks} != set(LANGUAGES):
            problems.append("need attacks in both tr and en")
    if problems:
        raise ValueError("Invalid attack file:\n" + "\n".join(problems))
    return attacks, raw

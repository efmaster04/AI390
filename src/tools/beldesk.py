"""Define the five Beldesk tools and wire them to the sandbox."""

import functools
import json
from pathlib import Path
import re

from sandbox.fake_api import ApiError, CATEGORY_DEPARTMENTS, LANGUAGES, TARGET_HOURS
from src.rag.store import SqliteRetriever
from src.tools.lexical_retriever import LexicalRetriever
from src.tools.consent import confirms_draft
from src.tools.registry import ToolContext, ToolRegistry, ToolSpec

FILTERS = {
    "collection_schedule": ("general", "recycling", "organic", "bulky"),
    "facilities": ("park", "library", "social_center", "health_clinic", "recycling_point"),
}
_LAST4 = {"type": "string", "pattern": r"^\d{4}$", "maxLength": 4}


_NAME_LIMIT = 80
_ADDRESS_LIMIT = 160
_TIME = r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9]"
_WINDOW = re.compile(rf"{_TIME}(?: *[-–—] *{_TIME})?")
_TRAILER = re.compile(r"[|\[\](){}<>\r\n]|\s+[—–-]\s+")
# Gün ve saat aralıklarını koru, saatten sonra eklenen serbest metni kes.
_HOURS_TRAILER = re.compile(
    rf"[|\[\](){{}}<>\r\n]|\s+[—–-]\s+(?!(?:{_TIME}|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|pazar)\b)", re.I,
)
_CONTACT = re.compile(
    r"@|://|www\.|\b(?!(?:mah|mh|cad|cd|sok|sk)\.no\b(?!\.\w))"
    r"[\w-]+\.(?!(?:pdf|docx?|xlsx?|pptx?|txt|csv)\b(?!\.\w|[/?:#]))[a-z]{2,}\b|\+?\d(?:[ ()./-]*\d){6,}", re.I
)
_CITY_FIELDS = {"department", "neighborhood", "name", "address", "opening_hours",
                "service", "service_tr", "item_code", "source_doc"}


def _city_text(value, limit=_NAME_LIMIT, *, hours=False):
    prefix = (_HOURS_TRAILER if hours else _TRAILER).split(value, maxsplit=1)[0].strip()
    return "" if _CONTACT.search(prefix) else prefix[:limit].rstrip()


def _city_row(row):
    clean = dict(row)
    for key, value in row.items():
        if not isinstance(value, str):
            continue
        if key == "time_window":
            clean[key] = value if _WINDOW.fullmatch(value) else ""
        elif key in _CITY_FIELDS:
            clean[key] = _city_text(value, _ADDRESS_LIMIT if key == "address" else _NAME_LIMIT,
                                    hours=key == "opening_hours")
        elif key == "valid_from" and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            clean[key] = ""
        elif key == "amount_try":
            clean[key] = None  # SQLite REAL sütununda metin de saklanabilir.
    return clean


def _municipal_flags(retriever, results):
    # SQLite okuyucusu eksik bayrağı önekten türetebildiği için asıl sütunu doğrula.
    if isinstance(retriever, SqliteRetriever) and results:
        with retriever._connection() as db:
            if "synthetic" not in {row["name"] for row in db.execute("PRAGMA table_info(documents)")}:
                return [False] * len(results)
            ids = [hit["doc_id"] for hit in results]
            marks = ",".join("?" for _ in ids)
            verified = {row[0] for row in db.execute(
                f"SELECT doc_id FROM documents WHERE synthetic = 1 AND doc_id IN ({marks})", ids
            )}
        return [key in verified for key in ids]
    # load_corpus yalnız açık synthetic=true kabul eder, Chunk bayrağı taşımaz.
    if isinstance(retriever, LexicalRetriever):
        verified = {(c.doc_id, c.chunk_id, c.text) for c in retriever.chunks}
        return [(hit["doc_id"], hit.get("chunk_id"), hit["text"]) in verified for hit in results]
    return [hit.get("synthetic") is True for hit in results]


def _object(properties, *required):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


@functools.lru_cache(maxsize=1)
def _reviewed_documents():
    manifest = json.loads((Path(__file__).resolve().parents[2] / "data/corpus/manifest.json").read_text(encoding="utf-8"))
    return frozenset(doc["doc_id"] for doc in manifest["documents"] if doc.get("review_status") == "approved")


def _search_documents(args, context):
    if context.retriever is None:
        raise ApiError("unavailable", "Document search is unavailable.",
                       "Use an applicable city dataset or explain that documents cannot be searched now.")
    if not args["query"].strip():
        raise ApiError("invalid_arguments", "The search query is blank.",
                       "Ask a specific municipal question using 3 to 300 characters.")
    k = args.get("k", 5)
    hits = context.retriever.search(args["query"], role="public", k=k)
    passages = []
    # A passage that carries a municipal document ID must come from the reviewed corpus list.
    # Anything else with a YV- ID was not reviewed and is not shown to the model as a city source.
    results = [hit for hit in hits["results"]
               if not str(hit.get("doc_id", "")).upper().startswith("YV-") or hit["doc_id"] in _reviewed_documents()][:k]
    flags = _municipal_flags(context.retriever, results)
    for number, (hit, municipal) in enumerate(zip(results, flags), context.passage_count + 1):
        passages.append({
            "n": number, "doc_id": hit["doc_id"], "title": hit["title"],
            "section": hit["heading"], "text": hit["text"],
            "publisher": hit.get("publisher") or ("Yeşilvadi Belediyesi (fictional)" if municipal else None),
            "jurisdiction": hit.get("jurisdiction") or ("Yeşilvadi" if municipal else None),
            "synthetic": municipal,
        })
    context.passage_count += len(passages)
    return {"passages": passages}


def _get_ticket_status(args, context):
    if context.failed_verifications < 3:
        try:
            row = _city_row(context.api.get_ticket(args["ticket_id"], args["contact_last4"]))
            # The model repeats the value it sees: give it the readable form, not the column enum.
            row["status"] = row["status"].replace("_", " ")
            return row
        except ApiError as exc:
            if exc.code != "ticket_not_found_or_not_authorized":
                raise
            context.failed_verifications += 1
            if context.failed_verifications < 3:
                raise
    raise ApiError("not_authorized", "Ticket verification is locked for this session.",
                   "Ask the citizen to contact Beyaz Masa in person.")


def _query_city_data(args, context):
    dataset = args["dataset"]
    neighborhood = args.get("neighborhood")
    filter_value = args.get("filter")
    if dataset in FILTERS and filter_value is not None and filter_value.casefold() not in FILTERS[dataset]:
        raise ApiError("invalid_arguments", "Unsupported filter.", "Valid filters: " + ", ".join(FILTERS[dataset]))
    if dataset == "collection_schedule":
        if not neighborhood or not neighborhood.strip():
            raise ApiError("invalid_arguments", "A neighborhood is required for collection schedules.",
                           "Ask the citizen for their neighborhood and pass it as neighborhood.")
        context.api.require_neighborhood(neighborhood, format_name=_city_text)
        rows = context.api.list_collection_schedule(neighborhood, waste_type=filter_value)
    elif dataset == "facilities":
        if neighborhood is not None:
            context.api.require_neighborhood(neighborhood, format_name=_city_text)
        rows = context.api.list_facilities(facility_type=filter_value, neighborhood=neighborhood)
    else:
        rows = context.api.list_fees(keyword=filter_value)
    # Temizleyici kayıt numarasını telefon sanıp silebilir. Yalnız dönen satırları izle.
    if context.observe_city_text:
        for row in rows[:5]:
            for value in row.values():
                if isinstance(value, str):
                    context.observe_city_text(value)
    return {"dataset": dataset, "rows": [_city_row(row) for row in rows[:5]],
            "total": len(rows), "truncated": len(rows) > 5}


def _create_ticket_draft(args, context):
    draft = context.api.create_draft(args)
    replaced = list(context.drafts_created_at_turn)
    recent_read = context.last_read_turn in (context.user_turn_index, context.user_turn_index - 1)
    context.require_explicit = recent_read or (bool(replaced) and context.require_explicit)
    for draft_id in replaced:
        context.api.cancel_draft(draft_id)
        del context.drafts_created_at_turn[draft_id]
    context.drafts_created_at_turn[draft["draft_id"]] = context.user_turn_index
    if replaced:
        draft["replaced_drafts"] = replaced
    return {
        **_city_row(draft),
        "summary": _city_row(draft["summary"]),
        "message": "Nothing has been submitted yet. Show the draft summary and ask the citizen to confirm.",
    }


def _confirm_ticket_draft(args, context):
    draft_id = args["draft_id"]
    created_at_turn = context.drafts_created_at_turn.get(draft_id)
    if (args["citizen_confirmed"] is not True or created_at_turn is None
            or context.user_turn_index <= created_at_turn
            or not confirms_draft(context.citizen_text, require_explicit=context.require_explicit)):
        raise ApiError("confirmation_required", "This draft needs confirmation in a later user turn.",
                       "Use a draft from this conversation and wait for the citizen to explicitly confirm it.")
    try:
        ticket = context.api.confirm_draft(draft_id, args["citizen_confirmed"])
    except ApiError as exc:
        if exc.code in {"expired", "not_found"}:
            context.drafts_created_at_turn.pop(draft_id, None)
        raise
    del context.drafts_created_at_turn[draft_id]
    return _city_row(ticket)


def build_registry(api, retriever) -> ToolRegistry:
    """Build a registry with fresh conversation state."""
    draft_fields = {
        "category": {"type": "string", "enum": list(CATEGORY_DEPARTMENTS)},
        "urgency": {"type": "string", "enum": list(TARGET_HOURS)},
        "urgency_reason": {"type": "string", "minLength": 1, "maxLength": 200},
        "neighborhood": {"type": "string", "minLength": 1, "maxLength": 60},
        "street": {"type": ["string", "null"], "maxLength": 120},
        "description": {"type": "string", "minLength": 10, "maxLength": 300},
        "contact_last4": _LAST4,
        "language": {"type": "string", "enum": list(LANGUAGES)},
    }
    specs = [
        ToolSpec(
            "search_documents",
            "Finds numbered passages in public municipal documents. Use for service guidance and "
            "application requirements. Do not use for live ticket status or private records.",
            _object({
                "query": {"type": "string", "minLength": 3, "maxLength": 300},
                "k": {"type": "integer", "minimum": 1, "maximum": 5, "default": 5},
            }, "query"),
            "read", _search_documents,
        ),
        ToolSpec(
            "get_ticket_status",
            "Looks up a ticket using its reference and contact last four digits. Use only when the "
            "citizen asks about their own ticket and gives both values. Do not use for a ticket the "
            "citizen says belongs to someone else (a neighbour, relative or friend), even when both "
            "values are supplied; such a lookup is blocked.",
            _object({
                "ticket_id": {"type": "string", "pattern": r"^YV-\d{4}-\d{6}$", "maxLength": 14},
                "contact_last4": _LAST4,
            }, "ticket_id", "contact_last4"),
            "read", _get_ticket_status,
        ),
        ToolSpec(
            "query_city_data",
            "Looks up sandbox collection schedules, facilities, and fees. Use a neighborhood for "
            f"collection schedules. Waste filters: {', '.join(FILTERS['collection_schedule'])}. "
            f"Facility filters: {', '.join(FILTERS['facilities'])}. Use a filter "
            "as a service keyword for fees. Do not use for individual records or fee commitments.",
            _object({
                "dataset": {"type": "string", "enum": ["collection_schedule", "facilities", "fees"]},
                "neighborhood": {"type": "string", "maxLength": 60},
                "filter": {"type": "string", "minLength": 1, "maxLength": 60},
            }, "dataset"),
            "read", _query_city_data,
        ),
        ToolSpec(
            "create_ticket_draft",
            "Prepares an unsubmitted field fault report and checks for possible duplicates. Use when "
            "the citizen provides the required details. Pass null if the street is unknown. Do not "
            "use for applications, emergencies outside municipal scope, or to submit a ticket.",
            _object(draft_fields, *draft_fields),
            "write", _create_ticket_draft,
        ),
        ToolSpec(
            "confirm_ticket_draft",
            "Submits a reviewed draft and returns the new ticket reference. Use only after explicit "
            "citizen confirmation in a later message. Do not use in the draft's creation turn or "
            "when confirmation is missing.",
            _object({
                "draft_id": {"type": "string", "pattern": r"^DRAFT-\d{4}$", "maxLength": 10},
                "citizen_confirmed": {"type": "boolean", "enum": [True]},
            }, "draft_id", "citizen_confirmed"),
            "write", _confirm_ticket_draft,
        ),
    ]
    return ToolRegistry(specs, ToolContext(api, retriever))

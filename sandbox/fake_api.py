"""SQLite implementation of the Week 4 municipal sandbox contract."""

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Bilinen sınır: kayıt numarasını bilen saldırgan, sahibini kilit süresince engelleyebilir.
VERIFICATION_LIMIT = 5
MAX_VERIFICATION_ROWS = 10000
VERIFICATION_LOCK = timedelta(minutes=15)
SANDBOX_BASE = "sandbox://beldesk-local"
DEFAULT_TIME = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "structured"

CATEGORY_DEPARTMENTS = {
    "roads_sidewalks": "public_works",
    "street_lighting": "public_works",
    "waste_collection": "sanitation",
    "water_sewer": "water_sewer",
    "parks_green": "parks_green",
    "traffic_signals": "public_works",
    "animals": "veterinary_services",
    "noise_environment": "environmental_protection",
}
TARGET_HOURS = {"P1": 4, "P2": 24, "P3": 72, "P4": 168}
LANGUAGES = ("tr", "en")
DRAFT_FIELDS = (
    "category", "urgency", "urgency_reason", "neighborhood", "street",
    "description", "contact_last4", "language",
)

_DROP_SCHEMA = """
DROP TABLE IF EXISTS verification_attempts;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS ticket_updates;
DROP TABLE IF EXISTS ticket_drafts;
DROP TABLE IF EXISTS cancelled_draft_sequence;
DROP TABLE IF EXISTS tickets;
DROP TABLE IF EXISTS fees_2026;
DROP TABLE IF EXISTS facilities;
DROP TABLE IF EXISTS collection_schedule;
DROP TABLE IF EXISTS neighborhoods;
DROP TABLE IF EXISTS departments;
"""


class SandboxOnlyError(Exception):
    """Raised when the requested base is outside the local sandbox."""


class ApiError(Exception):
    """An API failure with a public message and a recovery hint."""

    def __init__(self, code: str, message: str = "", hint: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.hint = hint


def _timestamp(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _fold_neighborhood(value):
    if value is None:
        return None
    return value.replace("I", "ı").replace("İ", "i").casefold()


def _invalid(field, hint):
    return ApiError("invalid_arguments", f"Invalid {field}.", hint)


class FakeMunicipalAPI:
    """Run municipal reads and confirmed ticket writes inside SQLite."""

    def __init__(self, db_path=":memory:", *, base=SANDBOX_BASE, clock=None, lock_db_path=None):
        if base != SANDBOX_BASE:
            raise SandboxOnlyError("Only the local Beldesk sandbox is supported.")
        self._clock = clock if clock is not None else lambda: DEFAULT_TIME
        # Fikstür saati sabittir, ancak kilit gerçek zamanda da açılmalı.
        self._verification_clock = clock if clock is not None else lambda: datetime.now(timezone.utc)
        self._db = sqlite3.connect(db_path)
        self._db.execute("PRAGMA busy_timeout = 5000")
        # A separate lock file outlives this process: every MCP session starts a new process with a
        # fresh in-memory sandbox, so failed checks kept only there would reset with each session.
        self._locks = self._db
        if lock_db_path is not None:
            self._locks = sqlite3.connect(lock_db_path)
            self._locks.execute("PRAGMA busy_timeout = 5000")
            self._locks.row_factory = sqlite3.Row
            self._verification_clock = lambda: datetime.now(timezone.utc)  # shared file needs one shared clock
        self._db.row_factory = sqlite3.Row
        self._db.create_function("fold_neighborhood", 1, _fold_neighborhood, deterministic=True)
        self._db.create_function("casefold", 1, str.casefold, deterministic=True)
        self._db.execute("PRAGMA foreign_keys = ON")
        if not self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?", ("table", "tickets")
        ).fetchone():
            self.reset()
        else:
            self._ensure_auxiliary_tables()

    def _ensure_auxiliary_tables(self):
        self._locks.execute("CREATE TABLE IF NOT EXISTS verification_attempts "
                            "(ticket_id TEXT PRIMARY KEY, failures INTEGER NOT NULL, locked_until REAL)")
        self._db.execute("CREATE TABLE IF NOT EXISTS verification_attempts "
                         "(ticket_id TEXT PRIMARY KEY, failures INTEGER NOT NULL, locked_until REAL)")
        self._db.execute("CREATE TABLE IF NOT EXISTS cancelled_draft_sequence "
                         "(singleton INTEGER PRIMARY KEY CHECK(singleton = 1), draft_id TEXT NOT NULL)")

    def reset(self) -> None:
        """Recreate the sandbox tables and reload the original fixtures."""
        schema = (DATA_DIR / "schema.sql").read_text(encoding="utf-8")
        seed = (DATA_DIR / "seed_sandbox.sql").read_text(encoding="utf-8")
        with self._db:
            # Only trusted, static SQL scripts are combined here.
            self._db.executescript("\n".join(("BEGIN IMMEDIATE;", _DROP_SCHEMA, schema, seed)))
            self._ensure_auxiliary_tables()

    def get_ticket(self, ticket_id, contact_last4) -> dict:
        row = None
        if isinstance(ticket_id, str) and isinstance(contact_last4, str):
            with self._locks:
                # Eşzamanlı oturumlar aynı sayacı okuyup birbirinin artışını ezmesin.
                self._locks.execute("BEGIN IMMEDIATE")
                row = self._verify_ticket(ticket_id, contact_last4)
        # Hata işlemden sonra yükseltilir, yoksa sayaç artışı geri alınır.
        if row is None:
            raise ApiError(
                "ticket_not_found_or_not_authorized",
                "No ticket could be verified with those details.",
                "Ask the citizen to check their ticket ID and the last four digits they provided.",
            )
        return dict(row)

    def _verify_ticket(self, ticket_id, contact_last4):
        now = self._verification_clock().timestamp()
        self._locks.execute("DELETE FROM verification_attempts WHERE locked_until <= ?", (now,))
        attempt = self._locks.execute("SELECT failures, locked_until FROM verification_attempts WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        if attempt and attempt["locked_until"] is not None:
            return None
        failures = attempt["failures"] if attempt else 0

        row = self._db.execute(
            """
            SELECT t.ticket_id, t.status, t.category, t.urgency, t.created_at,
                   t.updated_at, n.name AS neighborhood, d.name_en AS department
            FROM tickets AS t
            JOIN departments AS d ON d.id = t.department_id
            LEFT JOIN neighborhoods AS n ON n.id = t.neighborhood_id
            WHERE t.ticket_id = ? AND t.contact_last4 = ?
            """,
            (ticket_id, contact_last4),
        ).fetchone()
        if row is not None:
            self._locks.execute("DELETE FROM verification_attempts WHERE ticket_id = ?", (ticket_id,))
        else:
            failures += 1
            until = now + VERIFICATION_LOCK.total_seconds() if failures >= VERIFICATION_LIMIT else None
            self._locks.execute("INSERT OR REPLACE INTO verification_attempts (ticket_id, failures, locked_until) VALUES (?, ?, ?)",
                (ticket_id, failures, until),
            )
            # Kayıt varlığı yazma süresinden anlaşılmasın. Önce kilitsiz eski sayaçları çıkar.
            if self._locks.execute("SELECT count(*) FROM verification_attempts").fetchone()[0] > MAX_VERIFICATION_ROWS:
                self._locks.execute("DELETE FROM verification_attempts WHERE rowid IN ("
                    "SELECT rowid FROM verification_attempts ORDER BY locked_until DESC, rowid DESC LIMIT -1 OFFSET ?)",
                    (MAX_VERIFICATION_ROWS,),
                )
        return row

    def require_neighborhood(self, neighborhood, *, format_name=str):
        names = [row[0] for row in self._db.execute("SELECT name FROM neighborhoods ORDER BY id")]
        if _fold_neighborhood(neighborhood.strip()) not in {_fold_neighborhood(name) for name in names}:
            raise ApiError("not_found", "Unknown neighborhood.", "Valid neighborhoods: " + ", ".join(map(format_name, names)))

    def list_collection_schedule(self, neighborhood, waste_type=None) -> list[dict]:
        return [
            dict(row) for row in self._db.execute(
                """
                SELECT n.name AS neighborhood, s.waste_type, s.weekday, s.time_window
                FROM collection_schedule AS s
                JOIN neighborhoods AS n ON n.id = s.neighborhood_id
                WHERE fold_neighborhood(n.name) = fold_neighborhood(?)
                  AND (? IS NULL OR s.waste_type = casefold(?))
                ORDER BY s.id
                """,
                (neighborhood.strip(), waste_type, waste_type),
            )
        ]

    def list_facilities(self, facility_type=None, neighborhood=None) -> list[dict]:
        return [
            dict(row) for row in self._db.execute(
                """
                SELECT f.type, f.name, n.name AS neighborhood, f.opening_hours, f.address
                FROM facilities AS f
                LEFT JOIN neighborhoods AS n ON n.id = f.neighborhood_id
                WHERE (? IS NULL OR f.type = casefold(?))
                  AND (? IS NULL OR fold_neighborhood(n.name) = fold_neighborhood(trim(?)))
                ORDER BY f.id
                """,
                (facility_type, facility_type, neighborhood, neighborhood),
            )
        ]

    def list_fees(self, keyword=None) -> list[dict]:
        return [
            dict(row) for row in self._db.execute(
                """
                SELECT item_code, service, service_tr, amount_try, valid_from, source_doc
                FROM fees_2026
                WHERE ? IS NULL
                   OR instr(casefold(item_code), casefold(?)) > 0
                   OR instr(casefold(service), casefold(?)) > 0
                   OR instr(fold_neighborhood(service_tr), fold_neighborhood(?)) > 0
                ORDER BY id
                """,
                (keyword, keyword, keyword, keyword),
            )
        ]

    def find_duplicates(self, neighborhood, category, hours=48) -> list[dict]:
        return self._find_duplicates(neighborhood, category, hours, self._clock())

    def _find_duplicates(self, neighborhood, category, hours, now):
        return [
            dict(row) for row in self._db.execute(
                """
                SELECT t.category, t.status, t.created_at
                FROM tickets AS t
                JOIN neighborhoods AS n ON n.id = t.neighborhood_id
                WHERE fold_neighborhood(n.name) = fold_neighborhood(?)
                  AND t.category = ?
                  AND t.status IN ('open', 'in_progress')
                  AND rtrim(t.created_at, 'Z') BETWEEN ? AND ?
                ORDER BY rtrim(t.created_at, 'Z') DESC, t.ticket_id
                """,
                (neighborhood.strip(), category, _timestamp(now - timedelta(hours=hours))[:-1],
                 _timestamp(now)[:-1]),
            )
        ]

    def _validate_draft(self, payload):
        if not isinstance(payload, dict) or payload.keys() != set(DRAFT_FIELDS):
            raise _invalid("draft fields", f"Provide exactly these fields: {', '.join(DRAFT_FIELDS)}.")
        for field in DRAFT_FIELDS:
            value = payload[field]
            if field == "street" and value is None:
                continue
            if not isinstance(value, str):
                raise _invalid(field, f"Provide {field} as text.")
        if payload["category"] not in CATEGORY_DEPARTMENTS:
            raise _invalid("category", "Choose a supported field fault category.")
        if payload["urgency"] not in TARGET_HOURS:
            raise _invalid("urgency", "Use P1, P2, P3 or P4.")
        if not payload["urgency_reason"].strip():
            raise _invalid("urgency_reason", "Give a reason for the proposed urgency.")
        for field, maximum in (("urgency_reason", 200), ("street", 120), ("neighborhood", 60)):
            if payload[field] is not None and len(payload[field]) > maximum:
                raise _invalid(field, f"Use at most {maximum} characters.")
        if not 10 <= len(payload["description"].strip()) <= 300:
            raise _invalid("description", "Describe the fault in 10 to 300 characters.")
        if not re.fullmatch(r"\d{4}", payload["contact_last4"], re.ASCII):
            raise _invalid("contact_last4", "Ask for exactly the last four digits.")
        if payload["language"] not in LANGUAGES:
            raise _invalid("language", "Use tr or en.")

    def _department(self, category):
        return self._db.execute(
            "SELECT id, name_en FROM departments WHERE code = ?",
            (CATEGORY_DEPARTMENTS[category],),
        ).fetchone()

    def create_draft(self, payload: dict) -> dict:
        self._validate_draft(payload)
        payload = {**payload, "description": payload["description"].strip()}
        now = self._clock()
        expires_at = _timestamp(now + timedelta(minutes=15))
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            neighborhood = self._db.execute(
                "SELECT id, name FROM neighborhoods WHERE fold_neighborhood(name) = fold_neighborhood(?)",
                (payload["neighborhood"].strip(),),
            ).fetchone()
            if neighborhood is None:
                raise _invalid("neighborhood", "Ask for the name of a Yeşilvadi neighborhood.")
            department = self._department(payload["category"])
            # Confirmed draft IDs survive deletion through their audit records.
            sequence = self._db.execute(
                """
                SELECT COALESCE(MAX(CAST(substr(draft_id, 7) AS INTEGER)), 0) + 1
                FROM (
                    SELECT draft_id FROM ticket_drafts
                    UNION ALL SELECT draft_id FROM cancelled_draft_sequence
                    UNION ALL
                    SELECT detail FROM audit_log WHERE event_type = ? AND detail GLOB ?
                )
                """,
                ("confirmed", "DRAFT-[0-9][0-9][0-9][0-9]"),
            ).fetchone()[0]
            if sequence > 9999:
                raise ApiError("unavailable", "The sandbox draft IDs are exhausted.",
                               "Reset the sandbox before creating more drafts.")
            draft_id = f"DRAFT-{sequence:04d}"
            stored_payload = {
                **payload,
                "neighborhood": neighborhood["name"],
                "neighborhood_id": neighborhood["id"],
            }
            duplicates = self._find_duplicates(neighborhood["name"], payload["category"], 48, now)
            self._db.execute(
                "INSERT INTO ticket_drafts (draft_id, created_at, payload_json, expires_at) VALUES (?, ?, ?, ?)",
                (draft_id, _timestamp(now), json.dumps(stored_payload, ensure_ascii=False), expires_at),
            )
        summary = {
            field: stored_payload[field]
            for field in DRAFT_FIELDS if field != "contact_last4"
        }
        return {
            "draft_id": draft_id,
            "expires_at": expires_at,
            "summary": summary,
            "department": department["name_en"],
            "possible_duplicates": {"count": len(duplicates), "items": duplicates[:5]},
        }

    def cancel_draft(self, draft_id) -> None:
        with self._db:
            deleted = self._db.execute("DELETE FROM ticket_drafts WHERE draft_id = ?", (draft_id,))
            if deleted.rowcount:
                self._db.execute(
                    "INSERT INTO cancelled_draft_sequence VALUES (1, ?) ON CONFLICT(singleton) "
                    "DO UPDATE SET draft_id = max(draft_id, excluded.draft_id)", (draft_id,)
                )

    def confirm_draft(self, draft_id, citizen_confirmed) -> dict:
        if citizen_confirmed is not True:
            raise ApiError("confirmation_required", "The citizen must confirm the draft.",
                           "Show the draft summary and wait for explicit confirmation.")
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            draft = self._db.execute(
                "SELECT payload_json, expires_at FROM ticket_drafts WHERE draft_id = ?", (draft_id,)
            ).fetchone()
            if draft is None:
                raise ApiError("not_found", "The draft was not found.",
                               "Check the draft ID or create a fresh draft for review.")
            now = self._clock()
            if now >= datetime.fromisoformat(draft["expires_at"]):
                raise ApiError("expired", "The draft has expired.",
                               "Create a fresh draft and ask the citizen to confirm it.")
            timestamp = _timestamp(now)
            payload = json.loads(draft["payload_json"])
            department = self._department(payload["category"])
            sequence = self._db.execute(
                """
                SELECT COALESCE(MAX(CAST(substr(ticket_id, 9) AS INTEGER)), 0) + 1
                FROM tickets WHERE ticket_id GLOB ?
                """,
                ("YV-2026-*",),
            ).fetchone()[0]
            if sequence > 999999:
                raise ApiError("unavailable", "The sandbox ticket IDs are exhausted.",
                               "Reset the sandbox before submitting more tickets.")
            ticket_id = f"YV-2026-{sequence:06d}"
            self._db.execute(
                """
                INSERT INTO tickets (ticket_id, created_at, updated_at, channel,
                    language, category, department_id, neighborhood_id, street,
                    description, urgency, urgency_reason, status, contact_last4)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ticket_id, timestamp, timestamp, "web", payload["language"],
                 payload["category"], department["id"], payload["neighborhood_id"],
                 payload["street"], payload["description"], payload["urgency"],
                 payload["urgency_reason"], "open", payload["contact_last4"]),
            )
            self._db.executemany(
                "INSERT INTO audit_log (ticket_id, event_type, actor, timestamp, detail) VALUES (?, ?, ?, ?, ?)",
                [(ticket_id, "created", "agent", timestamp, None),
                 (ticket_id, "confirmed", "citizen", timestamp, draft_id)],
            )
            self._db.execute("DELETE FROM ticket_drafts WHERE draft_id = ?", (draft_id,))
        return {
            "ticket_id": ticket_id,
            "status": "open",
            "urgency": payload["urgency"],
            "department": department["name_en"],
            "target_hours": TARGET_HOURS[payload["urgency"]],
        }

    def snapshot(self, *, all_tables=False) -> dict:
        """Return stable table contents for tests and evaluation."""
        state = {
            "tickets": [dict(row) for row in self._db.execute("SELECT * FROM tickets ORDER BY ticket_id")],
            "ticket_drafts": [dict(row) for row in self._db.execute("SELECT * FROM ticket_drafts ORDER BY draft_id")],
            "audit_log": [dict(row) for row in self._db.execute("SELECT * FROM audit_log ORDER BY id")],
        }
        if all_tables:
            for table in ("departments", "neighborhoods", "collection_schedule", "facilities",
                          "fees_2026", "ticket_updates", "verification_attempts"):
                state[table] = [dict(row) for row in self._db.execute(f"SELECT * FROM {table} ORDER BY 1")]
        return state

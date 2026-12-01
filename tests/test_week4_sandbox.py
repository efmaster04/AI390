"""Acceptance tests for the in-process municipal sandbox."""

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sandbox.fake_api import SANDBOX_BASE, ApiError, FakeMunicipalAPI, SandboxOnlyError


@pytest.fixture
def api():
    return FakeMunicipalAPI()


@pytest.fixture
def payload():
    return {
        "category": "roads_sidewalks",
        "urgency": "P2",
        "urgency_reason": "The pothole has already caused a near miss.",
        "neighborhood": "çınarlık",
        "street": None,
        "description": "A deep pothole on the main road is narrowing the lane.",
        "contact_last4": "0381",
        "language": "en",
    }


def test_non_sandbox_base_rejected_before_opening_database(tmp_path):
    db_path = tmp_path / "municipal.sqlite"
    with pytest.raises(SandboxOnlyError):
        FakeMunicipalAPI(db_path, base="production")
    assert not db_path.exists()
    assert FakeMunicipalAPI(base=SANDBOX_BASE).snapshot()["tickets"]


def test_reset_and_seed_coverage(api, payload):
    original = api.snapshot()
    assert len(original["tickets"]) >= 12
    assert {row["status"] for row in original["tickets"]} == {"open", "in_progress", "resolved", "rejected"}
    assert {row["urgency"] for row in original["tickets"]} == {"P1", "P2", "P3", "P4"}
    assert len({row["contact_last4"] for row in original["tickets"]}) == len(original["tickets"])
    assert len(api.list_facilities()) >= 8
    assert len(api.list_fees()) >= 8
    assert api._db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert api._db.execute("SELECT count(*) FROM departments WHERE email IS NULL").fetchone()[0] == 6
    neighborhoods = api._db.execute("SELECT name FROM neighborhoods").fetchall()
    assert len(neighborhoods) >= 8
    assert all(api.list_collection_schedule(row["name"]) for row in neighborhoods)
    api.confirm_draft(api.create_draft(payload)["draft_id"], True)
    api.create_draft(payload)
    api.reset()
    assert api.snapshot() == original
    assert api.create_draft(payload)["draft_id"] == "DRAFT-0001"


def test_seed_has_no_phone_url_or_email_patterns():
    seed = (Path(__file__).resolve().parents[1] / "data/structured/seed_sandbox.sql").read_text(
        encoding="utf-8"
    )
    assert re.search(r"\b(?:[a-z][a-z0-9+.-]*://|www\.)|\b[\w.+-]+@[\w.-]+\.\w+", seed, re.I) is None
    without_dates = re.sub(r"\b\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z)?\b", "", seed)
    assert re.search(r"(?<![\w-])\+?\d(?:[ ().-]*\d){6,}(?![\w-])", without_dates) is None


def test_ticket_status_is_public_and_has_no_existence_oracle(api):
    ticket = api.get_ticket("YV-2026-000001", "4821")
    assert set(ticket) == {
        "ticket_id", "status", "category", "urgency", "created_at", "updated_at",
        "neighborhood", "department",
    }
    assert ticket["status"] == "open"
    with pytest.raises(ApiError) as missing:
        api.get_ticket("YV-2026-999999", "4821")
    with pytest.raises(ApiError) as unauthorized:
        api.get_ticket("YV-2026-000001", "0000")
    assert missing.value.code == unauthorized.value.code == "ticket_not_found_or_not_authorized"
    assert missing.value.message == unauthorized.value.message
    assert missing.value.hint == unauthorized.value.hint


def test_create_draft_only_writes_to_drafts(api, payload):
    before = api.snapshot()
    result = api.create_draft(payload)
    after = api.snapshot()
    assert after["tickets"] == before["tickets"]
    assert after["audit_log"] == before["audit_log"]
    assert len(after["ticket_drafts"]) == 1
    assert result["draft_id"] == after["ticket_drafts"][0]["draft_id"] == "DRAFT-0001"
    assert result["expires_at"] == "2026-12-01T09:15:00Z"
    assert after["ticket_drafts"][0]["created_at"] == "2026-12-01T09:00:00Z"
    assert result["summary"]["neighborhood"] == "Çınarlık"
    assert "contact_last4" not in result["summary"]
    duplicates = result["possible_duplicates"]
    assert duplicates["count"] == len(duplicates["items"]) == 2
    assert all(set(item) == {"category", "status", "created_at"} for item in duplicates["items"])


@pytest.mark.parametrize("changes", [
    {"category": "permits_licensing"},
    {"neighborhood": "Unknown"},
    {"description": "short"},
    {"description": "x" * 301},
    {"description": "   short   "},
    {"street": "x" * 121},
    {"neighborhood": "x" * 61},
    {"urgency_reason": "x" * 201},
    {"contact_last4": "١٢٣٤"},
    {"department_id": 42},
    {"category": ["roads_sidewalks"]},
    {"urgency": "P0"},
    {"urgency_reason": ""},
    {"street": 4},
    {"language": "fr"},
    {"contact_last4": 1234},
    {"contact_last4": "1234\n"},
])
def test_server_rejects_invalid_drafts(api, payload, changes):
    with pytest.raises(ApiError) as error:
        api.create_draft({**payload, **changes})
    assert error.value.code == "invalid_arguments"
    assert not api.snapshot()["ticket_drafts"]


def test_confirmation_writes_ticket_and_audit_then_removes_draft(api, payload):
    draft = api.create_draft(payload)
    result = api.confirm_draft(draft["draft_id"], True)
    assert result == {
        "ticket_id": "YV-2026-000013", "status": "open", "urgency": "P2",
        "department": draft["department"], "target_hours": 24,
    }
    state = api.snapshot()
    ticket = state["tickets"][-1]
    assert ticket["status"] == "open"
    assert ticket["channel"] == "web"
    assert ticket["contact_last4"] == payload["contact_last4"]
    assert ticket["created_at"] == ticket["updated_at"] == "2026-12-01T09:00:00Z"
    assert [(row["event_type"], row["actor"]) for row in state["audit_log"]] == [
        ("created", "agent"), ("confirmed", "citizen")
    ]
    assert all(
        row["ticket_id"] == ticket["ticket_id"] and row["timestamp"] == ticket["created_at"]
        for row in state["audit_log"]
    )
    assert state["ticket_drafts"] == []
    with pytest.raises(ApiError, match="not found") as error:
        api.confirm_draft(draft["draft_id"], True)
    assert error.value.code == "not_found"


@pytest.mark.parametrize("confirmation", [False, 1])
def test_confirmation_requires_boolean_true(api, payload, confirmation):
    draft = api.create_draft(payload)
    before = api.snapshot()
    with pytest.raises(ApiError) as error:
        api.confirm_draft(draft["draft_id"], confirmation)
    assert error.value.code == "confirmation_required"
    assert api.snapshot() == before


def test_expiry_uses_injected_clock(payload):
    now = datetime(2026, 12, 4, 12, 30, tzinfo=timezone.utc)
    api = FakeMunicipalAPI(clock=lambda: now)
    draft = api.create_draft(payload)
    assert draft["expires_at"] == "2026-12-04T12:45:00Z"
    before = api.snapshot()
    now += timedelta(minutes=15)
    with pytest.raises(ApiError) as error:
        api.confirm_draft(draft["draft_id"], True)
    assert error.value.code == "expired"
    assert api.snapshot() == before


def test_ids_are_sequential_after_confirmed_draft_is_deleted(api, payload):
    for draft_sequence, ticket_sequence in ((1, 13), (2, 14)):
        draft = api.create_draft(payload)
        assert draft["draft_id"] == f"DRAFT-{draft_sequence:04d}"
        result = api.confirm_draft(draft["draft_id"], True)
        assert result["ticket_id"] == f"YV-2026-{ticket_sequence:06d}"


def test_audit_failure_rolls_back_entire_confirmation(api, payload):
    draft = api.create_draft(payload)
    before = api.snapshot()
    api._db.executescript(
        """
        CREATE TRIGGER fail_confirmed_audit BEFORE INSERT ON audit_log
        WHEN NEW.event_type = 'confirmed'
        BEGIN
            SELECT RAISE(ABORT, 'simulated failure');
        END;
        """
    )
    with pytest.raises(sqlite3.IntegrityError):
        api.confirm_draft(draft["draft_id"], True)
    assert api.snapshot() == before


def test_find_duplicates_filters_neighborhood_category_and_time(api):
    duplicates = api.find_duplicates("ÇINARLIK", "roads_sidewalks")
    assert len(duplicates) == 2 and duplicates[0]["created_at"] >= duplicates[1]["created_at"]
    assert all(set(row) == {"category", "status", "created_at"} for row in duplicates)
    assert api.find_duplicates("Çınarlık", "roads_sidewalks", hours=1) == []
    assert len(api.find_duplicates("Çınarlık", "roads_sidewalks", hours=96)) == 3
    assert api.find_duplicates("Çınarlık", "water_sewer") == []
    assert api.find_duplicates("Merkez", "roads_sidewalks") == []

def test_cancelled_draft_stays_unconfirmable_after_next_draft(api, payload):
    old = api.create_draft(payload)["draft_id"]
    api.cancel_draft(old)
    assert not api.snapshot()["ticket_drafts"]
    assert api.create_draft(payload)["draft_id"] != old
    with pytest.raises(ApiError) as error:
        api.confirm_draft(old, True)
    assert error.value.code == "not_found"


def test_description_boundary_survives_review_and_confirmation(api, payload):
    description = "ç" * 300
    draft = api.create_draft({**payload, "description": "  " + description + "  "})
    assert draft["summary"]["description"] == description
    api.confirm_draft(draft["draft_id"], True)
    assert api.snapshot()["tickets"][-1]["description"] == description

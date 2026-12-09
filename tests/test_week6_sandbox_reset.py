"""Sandbox reset proof (W6.1)."""

import json

from sandbox.fake_api import FakeMunicipalAPI
from sandbox.reset_check import DRAFT, main


def test_main_reports_reset_ok(tmp_path, capsys):
    out = tmp_path / "check.json"
    assert main(["--json-out", str(out)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["reset_ok"] is True
    assert printed["seed_hash"] == printed["after_reset_hash"] != printed["after_write_hash"]
    assert printed["first_ticket_id"] == printed["ticket_id_after_reset"]
    assert json.loads(out.read_text(encoding="utf-8")) == printed


def test_reset_restores_seed_snapshot():
    api = FakeMunicipalAPI()
    seed = api.snapshot(all_tables=True)
    api.confirm_draft(api.create_draft(dict(DRAFT))["draft_id"], True)
    api.create_draft(dict(DRAFT))
    assert api.snapshot(all_tables=True) != seed
    api.reset()
    assert api.snapshot(all_tables=True) == seed


def test_instances_do_not_share_state():
    first, second = FakeMunicipalAPI(), FakeMunicipalAPI()
    before = second.snapshot(all_tables=True)
    first.confirm_draft(first.create_draft(dict(DRAFT))["draft_id"], True)
    assert second.snapshot(all_tables=True) == before
    assert first.snapshot()["tickets"] != second.snapshot()["tickets"]


def test_reset_restores_audit_log_row_count():
    api = FakeMunicipalAPI()
    initial = len(api.snapshot()["audit_log"])
    api.confirm_draft(api.create_draft(dict(DRAFT))["draft_id"], True)
    assert len(api.snapshot()["audit_log"]) > initial
    api.reset()
    assert len(api.snapshot()["audit_log"]) == initial

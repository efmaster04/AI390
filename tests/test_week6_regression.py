"""Tests for the regression runner (W6.6). Never runs the full suite."""

import json
import os
import subprocess
import sys
from pathlib import Path

from scripts.week6_regression import group_of, parse_junit

ROOT = Path(__file__).resolve().parents[1]

JUNIT = """<?xml version="1.0"?>
<testsuites><testsuite name="pytest">
<testcase classname="tests.test_week3_a" name="test_ok" time="0.1"/>
<testcase classname="tests.test_week3_a" name="test_bad" time="0.1"><failure message="x"/></testcase>
<testcase classname="tests.test_week5_mcp.TestThing" name="test_skip"><skipped message="s"/></testcase>
<testcase classname="tests.test_core_thing" name="test_err"><error message="e"/></testcase>
<testcase classname="tests.test_core_thing" name="test_fine"/>
</testsuite></testsuites>
"""


def test_group_of():
    assert group_of("tests/test_week3_calibration.py") == "week3"
    assert group_of("tests/test_week5_mcp.py") == "week5"
    assert group_of("tests/test_week12_x.py") == "week12"
    assert group_of("tests/test_agent_loop.py") == "core"


def test_parse_junit_counts_and_ids(tmp_path):
    path = tmp_path / "j.xml"
    path.write_text(JUNIT, encoding="utf-8")
    groups, failed = parse_junit(path)
    assert groups["week3"] == {"passed": 1, "failed": 1, "errors": 0, "skipped": 0}
    assert groups["week5"] == {"passed": 0, "failed": 0, "errors": 0, "skipped": 1}
    assert groups["core"] == {"passed": 1, "failed": 0, "errors": 1, "skipped": 0}
    assert failed == ["tests/test_week3_a.py::test_bad", "tests/test_core_thing.py::test_err"]


def test_small_real_run(tmp_path):
    out = tmp_path / "regression.json"
    env = {**os.environ, "BELDESK_NO_GIT": "1"}
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.week6_regression", "--out", str(out),
         "--tests", "tests/test_week6_sandbox_reset.py"],
        cwd=ROOT, env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "beldesk.regression.v1"
    assert data["git_commit"] is None and data["git_dirty"] is None
    assert data["groups"]["week6"]["failed"] == 0
    assert data["totals"]["passed"] > 0 and data["failed_tests"] == []
    assert data["pytest_exit_code"] == 0
    assert proc.stdout.strip().splitlines()[-1].startswith("regression: ")

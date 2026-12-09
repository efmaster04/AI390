"""Run the offline test suite once and write a grouped regression summary.

Usage: ``python -m scripts.week6_regression --out FILE [--tests PATH ...] [--pytest-args "..."]``
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPLORER = ROOT / "docs" / "baseline_explorer.html"
SCHEMA = "beldesk.regression.v1"
COUNTS = ("passed", "failed", "errors", "skipped")


def group_of(file_name):
    """Map a test file path or name to 'week<N>' or 'core'."""
    match = re.match(r"test_week(\d+)", Path(file_name).name)
    return f"week{match.group(1)}" if match else "core"


def _empty():
    return dict.fromkeys(COUNTS, 0)


def _test_file(case):
    classname = case.get("classname", "")
    parts = classname.split(".")
    # classname looks like tests.test_x or tests.test_x.TestClass
    for index, part in enumerate(parts):
        if part.startswith("test_"):
            return "/".join(parts[: index + 1]) + ".py", parts[index + 1:]
    return classname, []


def parse_junit(path):
    """Return (groups, failed_test_ids) from a junit XML file."""
    groups, failed = {}, []
    for case in ET.parse(path).getroot().iter("testcase"):
        file_path, rest = _test_file(case)
        counts = groups.setdefault(group_of(file_path), _empty())
        if case.find("error") is not None:
            kind = "errors"
        elif case.find("failure") is not None:
            kind = "failed"
        elif case.find("skipped") is not None:
            kind = "skipped"
        else:
            kind = "passed"
        counts[kind] += 1
        if kind in ("failed", "errors"):
            failed.append("::".join([file_path, *rest, case.get("name", "")]))
    return groups, failed


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def git_state():
    if os.environ.get("BELDESK_NO_GIT") == "1":
        return None, None
    try:
        return _git("rev-parse", "HEAD").strip(), bool(_git("status", "--porcelain").strip())
    except (OSError, subprocess.CalledProcessError):
        return None, None


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--tests", nargs="*", default=[])
    parser.add_argument("--pytest-args", default="")
    args = parser.parse_args(argv)

    commit, dirty = git_state()  # read before pytest touches the tree
    saved = EXPLORER.read_bytes() if EXPLORER.exists() else None
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    begin = time.monotonic()
    with tempfile.TemporaryDirectory() as tmpdir:
        junit = Path(tmpdir) / "junit.xml"
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                   f"--junitxml={junit}", *shlex.split(args.pytest_args), *args.tests]
        try:
            proc = subprocess.run(command, cwd=ROOT)
            exit_code = proc.returncode
        finally:
            if saved is not None:
                EXPLORER.write_bytes(saved)
        wall = round(time.monotonic() - begin, 2)
        result = {
            "schema": SCHEMA, "git_commit": commit, "git_dirty": dirty,
            "started_at": started, "wall_time_s": wall,
        }
        if not junit.exists():
            result.update(error="pytest produced no junit file", pytest_exit_code=exit_code,
                          command=command)
            write_json(args.out, result)
            print("regression: pytest did not produce results", file=sys.stderr)
            return 2
        groups, failed = parse_junit(junit)

    totals = _empty()
    for counts in groups.values():
        for key in COUNTS:
            totals[key] += counts[key]
    result.update(totals=totals, groups=groups, failed_tests=failed,
                  pytest_exit_code=exit_code, command=command)
    write_json(args.out, result)
    print(f"regression: {totals['passed']} passed, {totals['failed'] + totals['errors']} failed, "
          f"{totals['skipped']} skipped across {len(groups)} groups")
    return 1 if (totals["failed"] or totals["errors"] or exit_code not in (0,)) else 0


if __name__ == "__main__":
    sys.exit(main())

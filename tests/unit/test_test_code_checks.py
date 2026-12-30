"""Tests for the scan's test-code checks (LCN-9 item 12).

The Kiro Rails save hook runs `lacuna scan --file <test>` and promises hints
on missing assertions, but the scan ran no test-code checks: a test with a
5-second sleep, a live HTTP call and no assertion produced no hints. These
tests pin the three ast checks that now run inside the scan.
"""

from __future__ import annotations

import json
from pathlib import Path

from lacuna_mcp_server.tools.gap_detector import _findings
from lacuna_mcp_server.tools.test_code_checks import _check_test_code

BAD_TEST = """\
import time
import requests


def test_fetch():
    time.sleep(5)
    requests.get("https://api.example.com/users")
"""

GOOD_TEST = """\
import pytest


def test_add():
    assert 1 + 1 == 2


def test_raises():
    with pytest.raises(ValueError):
        int("x")


class TestThing:
    def test_mocked(self, mocker):
        client = mocker.Mock()
        client.get("https://api.example.com/users")
        client.get.assert_called_once()
"""


def _run(tmp_path: Path, text: str, rel: str = "tests/test_api.py") -> set[tuple[str, str, str]]:
    """Write one test file, run the checks, return (rule, file:line, title)."""
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    _check_test_code(str(tmp_path), [rel])
    return {(f.rule_id, f.location, f.title) for f in _findings.values()}


def test_bad_test_gets_all_three_findings(tmp_path: Path) -> None:
    found = {(rule, loc) for rule, loc, title in _run(tmp_path, BAD_TEST) if "test_fetch" in title}
    assert found == {
        ("lacuna-no-assertion", "tests/test_api.py:5"),
        ("lacuna-hardcoded-sleep", "tests/test_api.py:6"),
        ("lacuna-real-http-requests", "tests/test_api.py:7"),
    }


def test_good_tests_get_none(tmp_path: Path) -> None:
    assert _run(tmp_path, GOOD_TEST) == set()


def test_sleep_zero_and_variable_sleep_are_not_flagged(tmp_path: Path) -> None:
    text = "import time\n\ndef test_x(delay):\n    time.sleep(0)\n    time.sleep(delay)\n    assert True\n"
    assert _run(tmp_path, text) == set()


def test_unparsable_and_non_python_files_are_skipped(tmp_path: Path) -> None:
    assert _run(tmp_path, "def test_x(:\n") == set()
    assert _run(tmp_path, "it('x', () => {})\n", rel="src/a.test.ts") == set()


def test_scan_reports_test_code_findings(tmp_path: Path) -> None:
    """End to end: `lacuna scan` writes the three findings for a bad test."""
    from lacuna_mcp_server.scan import run_scan

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_api.py").write_text(BAD_TEST)
    run_scan(str(tmp_path))
    doc = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
    rules = {f["rule_id"] for f in doc["findings"]}
    assert {"lacuna-no-assertion", "lacuna-hardcoded-sleep", "lacuna-real-http-requests"} <= rules

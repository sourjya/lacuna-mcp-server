"""Tests for lacuna_mcp_server.utils.comprehensive_exporter.

Covers JSON and Markdown export to .lacuna/ directory.
"""

import json
from pathlib import Path

import pytest

from lacuna_mcp_server.tools.gap_detector import _add_finding, _clear_findings
from lacuna_mcp_server.tools.scoring_engine import _reset_weights, _score_all_findings
from lacuna_mcp_server.utils.comprehensive_exporter import (
    _export_audit_report,
    _export_findings_json,
)


@pytest.fixture(autouse=True)
def _reset():
    _clear_findings()
    _reset_weights()
    yield
    _clear_findings()
    _reset_weights()


def _seed() -> None:
    _add_finding("unit", "Missing test", "No test for app.py", "missing", risk=4)
    _add_finding("integration", "Weak API test", "Shallow assertions", "weak", risk=2)
    _score_all_findings()


# ──────────────────────────────────────────────
# export_audit_report (JSON + Markdown)
# ──────────────────────────────────────────────


class TestExportAuditReport:
    def test_creates_lacuna_dir(self, tmp_path: Path) -> None:
        _seed()
        _export_audit_report(str(tmp_path))
        assert (tmp_path / ".lacuna").is_dir()

    def test_creates_json_file(self, tmp_path: Path) -> None:
        _seed()
        _export_audit_report(str(tmp_path))
        json_files = list((tmp_path / ".lacuna").glob("audit_report_*.json"))
        assert len(json_files) >= 1

    def test_creates_markdown_file(self, tmp_path: Path) -> None:
        _seed()
        _export_audit_report(str(tmp_path))
        md_files = list((tmp_path / ".lacuna").glob("audit_report_*.md"))
        assert len(md_files) >= 1

    def test_json_is_valid(self, tmp_path: Path) -> None:
        _seed()
        _export_audit_report(str(tmp_path))
        json_file = list((tmp_path / ".lacuna").glob("audit_report_*.json"))[0]
        data = json.loads(json_file.read_text())
        assert "findings" in data
        assert len(data["findings"]) == 2

    def test_json_has_metadata(self, tmp_path: Path) -> None:
        _seed()
        _export_audit_report(str(tmp_path))
        json_file = list((tmp_path / ".lacuna").glob("audit_report_*.json"))[0]
        data = json.loads(json_file.read_text())
        assert "run_metadata" in data
        assert "timestamp" in data["run_metadata"]

    def test_markdown_has_findings(self, tmp_path: Path) -> None:
        _seed()
        _export_audit_report(str(tmp_path))
        md_file = list((tmp_path / ".lacuna").glob("audit_report_*.md"))[0]
        content = md_file.read_text()
        assert "Missing test" in content

    def test_returns_confirmation(self, tmp_path: Path) -> None:
        _seed()
        result = _export_audit_report(str(tmp_path))
        assert isinstance(result, str)
        assert ".lacuna" in result

    def test_empty_findings(self, tmp_path: Path) -> None:
        result = _export_audit_report(str(tmp_path))
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# export_findings_json (findings-only for CI diffing)
# ──────────────────────────────────────────────


class TestExportFindingsJson:
    def test_creates_json_file(self, tmp_path: Path) -> None:
        _seed()
        _export_findings_json(str(tmp_path))
        json_files = list((tmp_path / ".lacuna").glob("findings_*.json"))
        assert len(json_files) >= 1

    def test_json_contains_findings(self, tmp_path: Path) -> None:
        _seed()
        _export_findings_json(str(tmp_path))
        json_file = list((tmp_path / ".lacuna").glob("findings_*.json"))[0]
        data = json.loads(json_file.read_text())
        assert isinstance(data, list)
        assert len(data) == 2

    def test_returns_confirmation(self, tmp_path: Path) -> None:
        _seed()
        result = _export_findings_json(str(tmp_path))
        assert isinstance(result, str)

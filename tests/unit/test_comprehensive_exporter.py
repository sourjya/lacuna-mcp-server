"""Tests for lacuna_mcp_server.utils.comprehensive_exporter.

Covers JSON and Markdown export to .lacuna/ directory.
"""

import json
from pathlib import Path

from lacuna_mcp_server.tools.gap_detector import _add_finding
from lacuna_mcp_server.utils.comprehensive_exporter import (
    _export_audit_report,
    _export_findings_json,
)
from tests.conftest import rank_gap_findings


def _seed() -> None:
    _add_finding("unit", "Missing test", "No test for app.py", "missing", risk=4)
    _add_finding("integration", "Weak API test", "Shallow assertions", "weak", risk=2)
    rank_gap_findings()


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


class TestV2TierExport:
    """Exports tier findings by R-QPS v2 tier (LCN-15)."""

    def test_remediation_plan_uses_v2_tiers(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.tools.gap_detector import _findings

        _add_finding("unit", "Now gap", "s", "missing")
        _add_finding("unit", "Check gap", "s", "missing")
        now, check = list(_findings.values())
        now.tier, now.exposure = "NOW", 20
        check.tier, check.exposure = "CHECK", 16
        _export_audit_report(str(tmp_path))
        report = json.loads(next((tmp_path / ".lacuna").glob("audit_report_*.json")).read_text())
        plan = report["remediation_plan"]
        assert [e["id"] for e in plan["now"]] == [now.id]
        assert [e["id"] for e in plan["check"]] == [check.id]
        assert plan["now"][0]["exposure"] == 20
        assert [i["item"] for i in report["pr_checklist"]] == [f"{now.id}: Now gap"]
        markdown = next((tmp_path / ".lacuna").glob("audit_report_*.md")).read_text()
        assert f"{now.id}: Now gap [NOW]" in markdown

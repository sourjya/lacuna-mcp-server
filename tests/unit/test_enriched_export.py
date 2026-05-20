"""Tests for enriched export schema (spec-22).

Covers: schema_version in run_metadata, detected_stack, inventory section,
remediation_plan section, pr_checklist section in JSON export.
"""

import json
from pathlib import Path

from lacuna_mcp_server.models.project_models import Language, TestRunner
from lacuna_mcp_server.tools import test_inventory as inv_mod
from lacuna_mcp_server.tools.gap_detector import _add_finding
from lacuna_mcp_server.tools.project_context import _project_context
from lacuna_mcp_server.tools.scoring_engine import _score_all_findings
from lacuna_mcp_server.utils.comprehensive_exporter import _export_audit_report

# ──────────────────────────────────────────────
# Schema version
# ──────────────────────────────────────────────


class TestSchemaVersion:
    """Verify schema_version field in run_metadata."""

    def test_export_has_schema_version(self, tmp_path: Path) -> None:
        """Exported JSON should include schema_version in run_metadata."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        assert len(json_files) == 1
        data = json.loads(json_files[0].read_text())
        assert "schema_version" in data["run_metadata"]
        assert data["run_metadata"]["schema_version"] == "2.0"


# ──────────────────────────────────────────────
# Detected stack
# ──────────────────────────────────────────────


class TestDetectedStack:
    """Verify detected_stack in run_metadata."""

    def test_export_has_detected_stack(self, tmp_path: Path) -> None:
        """Exported JSON should include detected_stack from project context."""
        _project_context.languages = [Language.PYTHON]
        _project_context.test_runners = [TestRunner.PYTEST]
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        stack = data["run_metadata"]["detected_stack"]
        assert Language.PYTHON.value in stack["languages"]
        assert TestRunner.PYTEST.value in stack["test_runners"]

    def test_detected_stack_empty_when_no_context(self, tmp_path: Path) -> None:
        """detected_stack should have empty arrays when no context set."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        stack = data["run_metadata"]["detected_stack"]
        assert stack["languages"] == []


# ──────────────────────────────────────────────
# Inventory section
# ──────────────────────────────────────────────


class TestInventorySection:
    """Verify inventory top-level object in export."""

    def test_export_has_inventory(self, tmp_path: Path) -> None:
        """Exported JSON should include inventory section."""
        inv_mod._inventory_summary.source_roots = ["src/"]
        inv_mod._inventory_summary.test_roots = ["tests/"]
        inv_mod._inventory_summary.ci_files = [".github/workflows/ci.yml"]
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        assert "inventory" in data
        assert data["inventory"]["source_roots"] == ["src/"]
        assert data["inventory"]["test_roots"] == ["tests/"]
        assert data["inventory"]["ci_files"] == [".github/workflows/ci.yml"]

    def test_inventory_empty_when_no_scan(self, tmp_path: Path) -> None:
        """inventory should have empty arrays when no scan was run."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        assert data["inventory"]["source_roots"] == []


# ──────────────────────────────────────────────
# Remediation plan section
# ──────────────────────────────────────────────


class TestRemediationPlanSection:
    """Verify remediation_plan top-level object in export."""

    def test_export_has_remediation_plan(self, tmp_path: Path) -> None:
        """Exported JSON should include remediation_plan with tiers."""
        _add_finding("unit", "high", "summary", "missing", risk=5)
        _add_finding("unit", "low", "summary", "missing", risk=1)
        f = list(__import__("lacuna_mcp_server.tools.gap_detector", fromlist=["_findings"])._findings.values())[0]
        f.usage = 5
        f.complexity = 5
        f.testability = 5
        f.roi = 5
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        assert "remediation_plan" in data
        assert "now" in data["remediation_plan"]
        assert "next" in data["remediation_plan"]
        assert "later" in data["remediation_plan"]


# ──────────────────────────────────────────────
# PR checklist section
# ──────────────────────────────────────────────


class TestPRChecklistSection:
    """Verify pr_checklist top-level object in export."""

    def test_export_has_pr_checklist(self, tmp_path: Path) -> None:
        """Exported JSON should include pr_checklist array."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        assert "pr_checklist" in data
        assert isinstance(data["pr_checklist"], list)


# ──────────────────────────────────────────────
# Audit mode in metadata
# ──────────────────────────────────────────────


class TestAuditMode:
    """Verify audit_mode in run_metadata."""

    def test_export_has_audit_mode(self, tmp_path: Path) -> None:
        """Exported JSON should include audit_mode from project context."""
        _add_finding("unit", "test", "summary", "missing", risk=3)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        assert "audit_mode" in data["run_metadata"]

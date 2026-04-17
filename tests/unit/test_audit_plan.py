"""Tests for lacuna_mcp_server.tools.audit_plan.

Covers the master plan generation tool that returns the full
phased audit plan and detects code in the target directory.
"""

from pathlib import Path

from lacuna_mcp_server.tools.audit_plan import _get_test_gap_audit_plan


class TestGetTestGapAuditPlan:
    def test_returns_markdown(self) -> None:
        result = _get_test_gap_audit_plan()
        assert isinstance(result, str)
        assert "#" in result

    def test_mentions_all_phases(self) -> None:
        """Should reference all 8 audit phases."""
        result = _get_test_gap_audit_plan()
        for phase in ["Phase 1", "Phase 2", "Phase 3", "Phase 4", "Phase 5", "Phase 6", "Phase 7", "Phase 8"]:
            assert phase in result, f"Missing {phase}"

    def test_lists_tools(self) -> None:
        """Should mention key tools for each phase."""
        result = _get_test_gap_audit_plan()
        assert "set_project_context" in result
        assert "run_inventory_scan" in result
        assert "detect_gaps" in result
        assert "export_audit_report" in result

    def test_detects_code_in_directory(self, tmp_path: Path) -> None:
        """Should note when code is detected in the target directory."""
        (tmp_path / "app.py").write_text("pass")
        result = _get_test_gap_audit_plan(str(tmp_path))
        assert "code detected" in result.lower() or "found" in result.lower()

    def test_handles_empty_directory(self, tmp_path: Path) -> None:
        """Should work even with no code files."""
        result = _get_test_gap_audit_plan(str(tmp_path))
        assert isinstance(result, str)

    def test_includes_getting_started(self) -> None:
        """Should include a getting started section."""
        result = _get_test_gap_audit_plan()
        assert "start" in result.lower()

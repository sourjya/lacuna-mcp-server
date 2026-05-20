"""Tests for suggested_test_templates in export.

Covers: templates accumulate when suggest_test_skeleton is called,
and appear in the exported JSON.
"""

import json
from pathlib import Path

from lacuna_mcp_server.models.project_models import Language
from lacuna_mcp_server.tools.gap_detector import _add_finding
from lacuna_mcp_server.tools.project_context import _project_context
from lacuna_mcp_server.tools.scoring_engine import _score_all_findings
from lacuna_mcp_server.tools.suggest_mode import _suggest_test_skeleton, _suggested_templates
from lacuna_mcp_server.utils.comprehensive_exporter import _export_audit_report


class TestSuggestedTemplatesExport:
    """Test that suggested templates appear in export."""

    def test_template_accumulated_on_suggest(self) -> None:
        """Calling suggest_test_skeleton should accumulate a template."""
        _project_context.languages = [Language.PYTHON]
        _add_finding("unit", "No test for auth.py", "Missing test", "missing", risk=3)
        from lacuna_mcp_server.tools.gap_detector import _findings

        fid = list(_findings.keys())[0]
        _suggest_test_skeleton(fid)
        assert len(_suggested_templates) >= 1

    def test_template_in_export(self, tmp_path: Path) -> None:
        """Export should include suggested_test_templates."""
        _project_context.languages = [Language.PYTHON]
        _add_finding("unit", "No test for auth.py", "Missing test", "missing", risk=3)
        from lacuna_mcp_server.tools.gap_detector import _findings

        fid = list(_findings.keys())[0]
        _suggest_test_skeleton(fid)
        _score_all_findings()
        _export_audit_report(str(tmp_path))
        json_files = list(tmp_path.glob(".lacuna/audit_report_*.json"))
        data = json.loads(json_files[0].read_text())
        assert "suggested_test_templates" in data
        assert len(data["suggested_test_templates"]) >= 1
        assert "name" in data["suggested_test_templates"][0]

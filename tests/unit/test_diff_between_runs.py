"""Tests for lacuna_mcp_server.tools.diff_between_runs.

Covers loading previous run data, comparing findings between runs,
and generating delta reports showing new, resolved, and changed findings.
"""

import json
from pathlib import Path

from lacuna_mcp_server.tools.diff_between_runs import (
    _compare_runs,
    _load_previous_findings,
)
from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings
from tests.conftest import rank_gap_findings


def _make_previous_run(tmp_path: Path) -> Path:
    """Create a fake previous findings JSON file."""
    lacuna = tmp_path / ".lacuna"
    lacuna.mkdir()
    findings = [
        {
            "id": "TG-001",
            "category": "unit",
            "title": "Old finding still present",
            "summary": "s",
            "gap_type": "missing",
            "tier": "NEXT",
            "confidence": "medium",
        },
        {
            "id": "TG-002",
            "category": "unit",
            "title": "Old finding now resolved",
            "summary": "s",
            "gap_type": "weak",
            "tier": "LATER",
            "confidence": "low",
        },
    ]
    path = lacuna / "findings_20260416_120000.json"
    path.write_text(json.dumps(findings))
    return path


# ──────────────────────────────────────────────
# load_previous_findings
# ──────────────────────────────────────────────


class TestLoadPreviousFindings:
    def test_loads_json_file(self, tmp_path: Path) -> None:
        path = _make_previous_run(tmp_path)
        result = _load_previous_findings(str(path))
        assert isinstance(result, str)
        assert "2" in result  # 2 findings loaded

    def test_returns_error_for_missing_file(self) -> None:
        result = _load_previous_findings("/nonexistent.json")
        assert "error" in result.lower()

    def test_returns_error_for_invalid_json(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.json"
        bad.write_text("not json")
        result = _load_previous_findings(str(bad))
        assert "error" in result.lower()


# ──────────────────────────────────────────────
# compare_runs
# ──────────────────────────────────────────────


class TestCompareRuns:
    def test_identifies_new_findings(self, tmp_path: Path) -> None:
        """Findings in current run but not in previous should be 'new'."""
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))

        # Current run has a finding not in previous
        _add_finding("integration", "Brand new gap", "s", "missing")
        rank_gap_findings()

        result = _compare_runs()
        assert "new" in result.lower()

    def test_identifies_resolved_findings(self, tmp_path: Path) -> None:
        """Findings in previous run but not in current should be 'resolved'."""
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))

        # Current run has only TG-001 equivalent, TG-002 is gone
        _add_finding("unit", "Old finding still present", "s", "missing")
        rank_gap_findings()

        result = _compare_runs()
        assert "resolved" in result.lower()

    def test_identifies_unchanged(self, tmp_path: Path) -> None:
        """Findings present in both runs should be noted."""
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))

        _add_finding("unit", "Old finding still present", "s", "missing")
        rank_gap_findings()

        result = _compare_runs()
        assert isinstance(result, str)

    def test_no_previous_run(self) -> None:
        """Should handle comparison when no previous run is loaded."""
        _add_finding("unit", "t", "s", "missing")
        result = _compare_runs()
        assert "no previous" in result.lower() or "first run" in result.lower()

    def test_returns_markdown(self, tmp_path: Path) -> None:
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))
        _add_finding("unit", "t", "s", "missing")
        rank_gap_findings()
        result = _compare_runs()
        assert "#" in result


class TestTierDelta:
    """LCN-15: persisting findings show their v2 tier and any tier move."""

    def test_persisting_finding_shows_tier_move(self, tmp_path: Path) -> None:
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))
        _add_finding("unit", "Old finding still present", "s", "missing")
        list(_findings.values())[0].tier = "NOW"
        result = _compare_runs()
        assert "(tier: NOW (was NEXT))" in result

    def test_unchanged_tier_shows_no_move(self, tmp_path: Path) -> None:
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))
        _add_finding("unit", "Old finding still present", "s", "missing")
        list(_findings.values())[0].tier = "NEXT"
        result = _compare_runs()
        assert "(tier: NEXT)" in result
        assert "was" not in result

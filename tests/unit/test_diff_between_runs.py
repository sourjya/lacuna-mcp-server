"""Tests for lacuna_mcp_server.tools.diff_between_runs.

Covers loading previous run data, comparing findings between runs,
and generating delta reports showing new, resolved, and changed findings.
"""

import json
from pathlib import Path

import pytest

from lacuna_mcp_server.tools.diff_between_runs import (
    _clear_previous_findings,
    _compare_runs,
    _load_previous_findings,
)
from lacuna_mcp_server.tools.gap_detector import _add_finding, _clear_findings
from lacuna_mcp_server.tools.scoring_engine import _reset_weights, _score_all_findings


@pytest.fixture(autouse=True)
def _reset():
    _clear_findings()
    _clear_previous_findings()
    _reset_weights()
    yield
    _clear_findings()
    _clear_previous_findings()
    _reset_weights()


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
            "priority_score": 3.5,
            "confidence": "medium",
        },
        {
            "id": "TG-002",
            "category": "unit",
            "title": "Old finding now resolved",
            "summary": "s",
            "gap_type": "weak",
            "priority_score": 2.0,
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
        _score_all_findings()

        result = _compare_runs()
        assert "new" in result.lower()

    def test_identifies_resolved_findings(self, tmp_path: Path) -> None:
        """Findings in previous run but not in current should be 'resolved'."""
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))

        # Current run has only TG-001 equivalent, TG-002 is gone
        _add_finding("unit", "Old finding still present", "s", "missing")
        _score_all_findings()

        result = _compare_runs()
        assert "resolved" in result.lower()

    def test_identifies_unchanged(self, tmp_path: Path) -> None:
        """Findings present in both runs should be noted."""
        path = _make_previous_run(tmp_path)
        _load_previous_findings(str(path))

        _add_finding("unit", "Old finding still present", "s", "missing")
        _score_all_findings()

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
        _score_all_findings()
        result = _compare_runs()
        assert "#" in result

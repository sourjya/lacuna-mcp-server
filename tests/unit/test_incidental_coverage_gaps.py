"""Tests for incidental coverage integration in gap detection.

Covers: _detect_incidental_coverage sub-detector that uses per-test
coverage data to find files covered only as side effects of unrelated tests.
"""

import json
from pathlib import Path

from lacuna_mcp_server.tools.coverage_analyzer import (
    _ingest_per_test_coverage,
    _source_to_test_map,
)
from lacuna_mcp_server.tools.gap_detector import _detect_gaps, _findings

# Sample coverage data where src/db.py is covered only by auth tests
SAMPLE_COVERAGE = {
    "meta": {"version": "7.5.0", "show_contexts": True},
    "files": {
        "src/auth.py": {
            "executed_lines": [1, 2, 3],
            "contexts": {
                "1": ["tests/test_auth.py::test_login|run"],
                "2": ["tests/test_auth.py::test_login|run"],
                "3": ["tests/test_auth.py::test_login|run"],
            },
        },
        "src/db.py": {
            "executed_lines": [5, 6, 7],
            "contexts": {
                "5": ["tests/test_auth.py::test_login|run"],
                "6": ["tests/test_auth.py::test_login|run"],
                "7": ["tests/test_auth.py::test_login|run"],
            },
        },
    },
}


class TestIncidentalCoverageGapDetection:
    """Test that detect_gaps raises findings for incidentally covered files."""

    def test_detects_incidental_coverage_as_weak(self, tmp_path: Path) -> None:
        """Files covered only by non-targeting tests should get WEAK findings."""
        # Ingest per-test data
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE))
        _ingest_per_test_coverage(str(report))

        # Set up source-to-test map (auth.py has a mapped test, db.py does not)
        _source_to_test_map["src/auth.py"] = ["tests/test_auth.py"]
        # db.py has no entry in _source_to_test_map -> it's unmapped AND incidental

        # Run gap detection
        _detect_gaps()

        # Should have a finding about incidental coverage on db.py
        incidental_findings = [
            f for f in _findings.values()
            if "incidental" in f.title.lower() or "incidental" in f.summary.lower()
        ]
        assert len(incidental_findings) >= 1
        assert any("db.py" in f.title or "db.py" in f.summary for f in incidental_findings)

    def test_no_incidental_finding_when_no_per_test_data(self) -> None:
        """Should not raise incidental findings when per-test data is absent."""
        _detect_gaps()
        incidental_findings = [
            f for f in _findings.values()
            if "incidental" in f.title.lower() or "incidental" in f.summary.lower()
        ]
        assert len(incidental_findings) == 0

    def test_targeted_coverage_not_flagged(self, tmp_path: Path) -> None:
        """Files covered by tests that target them should NOT be flagged."""
        report = tmp_path / "coverage.json"
        report.write_text(json.dumps(SAMPLE_COVERAGE))
        _ingest_per_test_coverage(str(report))

        # auth.py is covered by test_auth -> targeted, not incidental
        _source_to_test_map["src/auth.py"] = ["tests/test_auth.py"]

        _detect_gaps()

        incidental_findings = [
            f for f in _findings.values()
            if "incidental" in f.title.lower() and "auth.py" in f.title
        ]
        assert len(incidental_findings) == 0

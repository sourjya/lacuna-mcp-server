"""Tests for lacuna_mcp_server.tools.gap_detector.

Covers detect_gaps auto-detection, CRUD operations on findings,
and listing with filters.
"""


import pytest

from lacuna_mcp_server.tools.gap_detector import (
    _add_finding,
    _clear_findings,
    _delete_finding,
    _detect_gaps,
    _findings,
    _get_finding,
    _list_findings,
    _update_finding,
)


@pytest.fixture(autouse=True)
def _reset():
    _clear_findings()
    yield
    _clear_findings()


# ──────────────────────────────────────────────
# CRUD operations
# ──────────────────────────────────────────────


class TestAddFinding:
    def test_adds_finding(self) -> None:
        result = _add_finding(
            category="unit",
            title="Missing test for app.py",
            summary="No unit test exists",
            gap_type="missing",
        )
        assert isinstance(result, str)
        assert len(_findings) == 1

    def test_generates_stable_id(self) -> None:
        _add_finding("unit", "t1", "s1", "missing")
        _add_finding("unit", "t2", "s2", "weak")
        ids = list(_findings.keys())
        assert ids[0].startswith("TG-")
        assert ids[1].startswith("TG-")
        assert ids[0] != ids[1]

    def test_accepts_optional_fields(self) -> None:
        _add_finding(
            category="integration",
            title="Weak API test",
            summary="Shallow assertions",
            gap_type="weak",
            risk=4,
            confidence="high",
            recommended_action="Add response body assertions",
        )
        f = list(_findings.values())[0]
        assert f.risk == 4
        assert f.confidence.value == "high"
        assert f.recommended_action == "Add response body assertions"


class TestGetFinding:
    def test_returns_finding(self) -> None:
        _add_finding("unit", "t", "s", "missing")
        fid = list(_findings.keys())[0]
        result = _get_finding(fid)
        assert "t" in result
        assert isinstance(result, str)

    def test_returns_error_for_unknown_id(self) -> None:
        result = _get_finding("TG-999")
        assert "not found" in result.lower() or "error" in result.lower()


class TestUpdateFinding:
    def test_updates_fields(self) -> None:
        _add_finding("unit", "original", "s", "missing")
        fid = list(_findings.keys())[0]
        result = _update_finding(fid, title="updated title", risk=5)
        assert isinstance(result, str)
        assert _findings[fid].title == "updated title"
        assert _findings[fid].risk == 5

    def test_returns_error_for_unknown_id(self) -> None:
        result = _update_finding("TG-999", title="x")
        assert "not found" in result.lower()


class TestDeleteFinding:
    def test_deletes_finding(self) -> None:
        _add_finding("unit", "t", "s", "missing")
        fid = list(_findings.keys())[0]
        result = _delete_finding(fid)
        assert isinstance(result, str)
        assert len(_findings) == 0

    def test_returns_error_for_unknown_id(self) -> None:
        result = _delete_finding("TG-999")
        assert "not found" in result.lower()


class TestListFindings:
    def test_empty(self) -> None:
        result = _list_findings()
        assert isinstance(result, str)

    def test_lists_all(self) -> None:
        _add_finding("unit", "t1", "s1", "missing")
        _add_finding("integration", "t2", "s2", "weak")
        result = _list_findings()
        assert "t1" in result
        assert "t2" in result

    def test_filter_by_category(self) -> None:
        _add_finding("unit", "t1", "s1", "missing")
        _add_finding("integration", "t2", "s2", "weak")
        result = _list_findings(category="unit")
        assert "t1" in result
        assert "t2" not in result

    def test_filter_by_gap_type(self) -> None:
        _add_finding("unit", "t1", "s1", "missing")
        _add_finding("unit", "t2", "s2", "weak")
        result = _list_findings(gap_type="weak")
        assert "t2" in result
        assert "t1" not in result


class TestClearFindings:
    def test_clears_all(self) -> None:
        _add_finding("unit", "t", "s", "missing")
        _clear_findings()
        assert len(_findings) == 0

    def test_returns_confirmation(self) -> None:
        result = _clear_findings()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# detect_gaps auto-detection
# ──────────────────────────────────────────────


class TestDetectGaps:
    def test_detects_unmapped_source_files(self) -> None:
        """Source files with no test mapping should generate MISSING findings."""
        from lacuna_mcp_server.tools.test_inventory import (
            _add_source_entry,
            _clear_inventory,
        )

        _clear_inventory()
        _add_source_entry("src/orphan.py", "Python", 100)
        result = _detect_gaps()
        assert isinstance(result, str)
        # Should have at least one finding for the unmapped file
        missing = [f for f in _findings.values() if f.gap_type.value == "missing"]
        assert len(missing) >= 1
        _clear_inventory()

    def test_detects_low_coverage_files(self) -> None:
        """Files with low coverage should generate findings."""
        from lacuna_mcp_server.tools.coverage_analyzer import (
            FileCoverage,
            _clear_coverage_data,
            _file_coverages,
        )

        _clear_coverage_data()
        _file_coverages["src/bad.py"] = FileCoverage("src/bad.py", line_rate=0.2, branch_rate=0.1)
        _detect_gaps()
        assert len(_findings) >= 1
        _clear_coverage_data()

    def test_returns_summary(self) -> None:
        result = _detect_gaps()
        assert isinstance(result, str)
        assert "#" in result or "finding" in result.lower() or "0" in result

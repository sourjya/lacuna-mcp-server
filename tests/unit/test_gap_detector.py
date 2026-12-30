"""Tests for lacuna_mcp_server.tools.gap_detector.

Covers detect_gaps auto-detection, CRUD operations on findings,
and listing with filters.
"""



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
        from lacuna_mcp_server.models.coverage_models import FileCoverage
        from lacuna_mcp_server.tools.coverage_analyzer import (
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



# ──────────────────────────────────────────────
# Behaviour tests for _detect_weak_branch_coverage (LCN-12 item 9:
# the function could be emptied and the full suite still passed)
# ──────────────────────────────────────────────


class TestWeakBranchCoverageBehaviour:
    """High line coverage with low branch coverage is a WEAK finding."""

    def _run(self, **files: tuple[float, float]) -> list:
        from lacuna_mcp_server.models.coverage_models import FileCoverage
        from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages
        from lacuna_mcp_server.tools.gap_detector import _detect_weak_branch_coverage, _findings

        for path, (line_rate, branch_rate) in files.items():
            _file_coverages[path] = FileCoverage(path, line_rate=line_rate, branch_rate=branch_rate)
        _detect_weak_branch_coverage()
        return list(_findings.values())

    def test_flags_high_line_low_branch(self) -> None:
        findings = self._run(a=(0.9, 0.3))
        assert len(findings) == 1
        finding = findings[0]
        assert finding.rule_id == "lacuna-weak-branches"
        assert finding.gap_type.value == "weak"
        assert finding.risk == 3
        assert finding.evidence.files == ["a"]

    def test_boundaries_are_inclusive_line_exclusive_branch(self) -> None:
        # 70% line counts; 50% branch does not.
        assert len(self._run(at_line=(0.7, 0.49))) == 1

    def test_ignores_branch_at_threshold(self) -> None:
        assert self._run(ok=(0.9, 0.5)) == []

    def test_ignores_low_line_coverage(self) -> None:
        assert self._run(low=(0.69, 0.1)) == []

    def test_ignores_missing_branch_data(self) -> None:
        assert self._run(nobranch=(0.95, -1.0)) == []


# ──────────────────────────────────────────────
# LCN-9 item 10: "no test" skips files with nothing to test
# ──────────────────────────────────────────────


class TestUnmappedSkipsNonCode:
    """lacuna-unmapped-source must not fire on files with nothing to test."""

    def _unmapped(self, tmp_path, files: dict[str, str]) -> set[str]:
        from lacuna_mcp_server.tools.gap_detector import _detect_unmapped_sources
        from lacuna_mcp_server.tools.project_context import _set_project_context
        from lacuna_mcp_server.tools.test_inventory import _add_source_entry

        _set_project_context(description="t", repo_root=str(tmp_path))
        for rel, text in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            _add_source_entry(rel, "Python", len(text.splitlines()))
        _detect_unmapped_sources()
        return {f.evidence.files[0] for f in _findings.values() if f.rule_id == "lacuna-unmapped-source"}

    def test_real_module_is_flagged(self, tmp_path) -> None:
        assert self._unmapped(tmp_path, {"pkg/logic.py": "def add(a, b):\n    return a + b\n"}) == {"pkg/logic.py"}

    def test_init_with_only_imports_is_skipped(self, tmp_path) -> None:
        text = '"""Package."""\nfrom .logic import add\n__all__ = ["add"]\n'
        assert self._unmapped(tmp_path, {"pkg/__init__.py": text}) == set()

    def test_conftest_is_skipped(self, tmp_path) -> None:
        text = "import pytest\n\n@pytest.fixture\ndef db():\n    return 1\n"
        assert self._unmapped(tmp_path, {"conftest.py": text}) == set()

    def test_tests_docs_examples_folders_are_skipped(self, tmp_path) -> None:
        code = "def run():\n    return 1\n"
        files = {"tests/helpers.py": code, "docs/conf.py": code, "examples/demo.py": code}
        assert self._unmapped(tmp_path, files) == set()

    def test_init_with_logic_is_flagged(self, tmp_path) -> None:
        text = "def setup():\n    return 1\n"
        assert self._unmapped(tmp_path, {"pkg/__init__.py": text}) == {"pkg/__init__.py"}

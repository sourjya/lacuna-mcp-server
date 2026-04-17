"""Tests for lacuna_mcp_server.tools.coverage_analyzer.

Covers FileCoverage dataclass, Cobertura XML parsing, LCOV parsing,
format auto-detection, static test-to-code mapping, and query tools.
"""

from pathlib import Path
from textwrap import dedent

import pytest

from lacuna_mcp_server.tools.coverage_analyzer import (
    FileCoverage,
    _build_static_test_map,
    _clear_coverage_data,
    _file_coverages,
    _get_coverage_summary,
    _ingest_coverage_report,
    _list_uncovered_files,
    _list_weakly_covered_files,
    _parse_cobertura_xml,
    _parse_lcov,
    _source_to_test_map,
    _test_to_source_map,
)

# ──────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset():
    _clear_coverage_data()
    yield
    _clear_coverage_data()


COBERTURA_XML = dedent("""\
    <?xml version="1.0" ?>
    <coverage version="5.5" timestamp="1234" lines-valid="100" lines-covered="85"
              line-rate="0.85" branches-valid="20" branches-covered="14" branch-rate="0.70">
      <packages>
        <package name="src">
          <classes>
            <class name="app.py" filename="src/app.py" line-rate="0.90" branch-rate="0.80" complexity="0">
              <lines>
                <line number="1" hits="1"/>
                <line number="2" hits="1"/>
                <line number="3" hits="0"/>
                <line number="4" hits="1"/>
                <line number="5" hits="1"/>
                <line number="6" hits="1"/>
                <line number="7" hits="1"/>
                <line number="8" hits="1"/>
                <line number="9" hits="1"/>
                <line number="10" hits="0"/>
              </lines>
            </class>
            <class name="utils.py" filename="src/utils.py" line-rate="0.50" branch-rate="0.30" complexity="0">
              <lines>
                <line number="1" hits="1"/>
                <line number="2" hits="0"/>
              </lines>
            </class>
          </classes>
        </package>
      </packages>
    </coverage>
""")

LCOV_DATA = dedent("""\
    TN:test_name
    SF:src/app.py
    DA:1,1
    DA:2,1
    DA:3,0
    DA:4,1
    LF:4
    LH:3
    end_of_record
    TN:
    SF:src/utils.py
    DA:1,1
    DA:2,0
    DA:3,0
    LF:3
    LH:1
    end_of_record
""")


# ──────────────────────────────────────────────
# FileCoverage dataclass
# ──────────────────────────────────────────────


class TestFileCoverage:
    """Tests for the FileCoverage dataclass."""

    def test_creation(self) -> None:
        fc = FileCoverage(
            file_path="src/app.py",
            line_rate=0.85,
            branch_rate=0.70,
            lines_covered=85,
            lines_total=100,
            branches_covered=14,
            branches_total=20,
        )
        assert fc.file_path == "src/app.py"
        assert fc.line_rate == 0.85

    def test_defaults(self) -> None:
        fc = FileCoverage(file_path="f.py", line_rate=0.5, branch_rate=-1.0)
        assert fc.lines_covered == 0
        assert fc.branches_total == 0


# ──────────────────────────────────────────────
# Cobertura XML parser
# ──────────────────────────────────────────────


class TestCoberturaParser:
    """Tests for _parse_cobertura_xml()."""

    def test_parses_file_coverages(self) -> None:
        result = _parse_cobertura_xml(COBERTURA_XML)
        assert len(result) == 2

    def test_extracts_line_rate(self) -> None:
        result = _parse_cobertura_xml(COBERTURA_XML)
        app = next(fc for fc in result if "app.py" in fc.file_path)
        assert app.line_rate == pytest.approx(0.90)

    def test_extracts_branch_rate(self) -> None:
        result = _parse_cobertura_xml(COBERTURA_XML)
        app = next(fc for fc in result if "app.py" in fc.file_path)
        assert app.branch_rate == pytest.approx(0.80)

    def test_counts_lines_from_hits(self) -> None:
        """Should count covered/total lines from <line> elements."""
        result = _parse_cobertura_xml(COBERTURA_XML)
        app = next(fc for fc in result if "app.py" in fc.file_path)
        assert app.lines_total == 10
        assert app.lines_covered == 8

    def test_extracts_filename(self) -> None:
        result = _parse_cobertura_xml(COBERTURA_XML)
        paths = {fc.file_path for fc in result}
        assert "src/app.py" in paths
        assert "src/utils.py" in paths


# ──────────────────────────────────────────────
# LCOV parser
# ──────────────────────────────────────────────


class TestLcovParser:
    """Tests for _parse_lcov()."""

    def test_parses_file_coverages(self) -> None:
        result = _parse_lcov(LCOV_DATA)
        assert len(result) == 2

    def test_extracts_line_counts(self) -> None:
        result = _parse_lcov(LCOV_DATA)
        app = next(fc for fc in result if "app.py" in fc.file_path)
        assert app.lines_total == 4
        assert app.lines_covered == 3

    def test_computes_line_rate(self) -> None:
        result = _parse_lcov(LCOV_DATA)
        app = next(fc for fc in result if "app.py" in fc.file_path)
        assert app.line_rate == pytest.approx(0.75)

    def test_branch_rate_negative_when_absent(self) -> None:
        """LCOV without BRDA lines should have branch_rate = -1.0."""
        result = _parse_lcov(LCOV_DATA)
        app = next(fc for fc in result if "app.py" in fc.file_path)
        assert app.branch_rate == -1.0

    def test_extracts_filename(self) -> None:
        result = _parse_lcov(LCOV_DATA)
        paths = {fc.file_path for fc in result}
        assert "src/app.py" in paths


# ──────────────────────────────────────────────
# ingest_coverage_report (format auto-detection)
# ──────────────────────────────────────────────


class TestIngestCoverageReport:
    """Tests for _ingest_coverage_report() with auto-detection."""

    def test_ingests_cobertura_xml_file(self, tmp_path: Path) -> None:
        f = tmp_path / "coverage.xml"
        f.write_text(COBERTURA_XML)
        result = _ingest_coverage_report(str(f))
        assert len(_file_coverages) == 2
        assert isinstance(result, str)

    def test_ingests_lcov_file(self, tmp_path: Path) -> None:
        f = tmp_path / "coverage.lcov"
        f.write_text(LCOV_DATA)
        result = _ingest_coverage_report(str(f))
        assert len(_file_coverages) == 2
        assert isinstance(result, str)

    def test_auto_detects_xml_format(self, tmp_path: Path) -> None:
        """Should detect XML format from content, not extension."""
        f = tmp_path / "report.dat"
        f.write_text(COBERTURA_XML)
        _ingest_coverage_report(str(f))
        assert len(_file_coverages) == 2

    def test_auto_detects_lcov_format(self, tmp_path: Path) -> None:
        """Should detect LCOV format from content, not extension."""
        f = tmp_path / "report.dat"
        f.write_text(LCOV_DATA)
        _ingest_coverage_report(str(f))
        assert len(_file_coverages) == 2

    def test_returns_error_for_unknown_format(self, tmp_path: Path) -> None:
        f = tmp_path / "garbage.txt"
        f.write_text("this is not a coverage report")
        result = _ingest_coverage_report(str(f))
        assert "error" in result.lower() or "unknown" in result.lower()

    def test_returns_error_for_missing_file(self) -> None:
        result = _ingest_coverage_report("/nonexistent/file.xml")
        assert "error" in result.lower() or "not found" in result.lower()


# ──────────────────────────────────────────────
# build_static_test_map
# ──────────────────────────────────────────────


class TestBuildStaticTestMap:
    """Tests for _build_static_test_map()."""

    def test_maps_python_test_to_source(self) -> None:
        """test_app.py should map to app.py."""
        from lacuna_mcp_server.tools.test_inventory import _add_source_entry, _add_test_entry, _clear_inventory

        _clear_inventory()
        _add_test_entry("tests/test_app.py", "test_app", "unit", "small")
        _add_source_entry("src/app.py", "Python")
        result = _build_static_test_map()
        assert len(_test_to_source_map) >= 1
        assert isinstance(result, str)
        _clear_inventory()

    def test_reports_unmapped_sources(self) -> None:
        """Source files with no matching test should be reported."""
        from lacuna_mcp_server.tools.test_inventory import _add_source_entry, _clear_inventory

        _clear_inventory()
        _add_source_entry("src/orphan.py", "Python")
        result = _build_static_test_map()
        assert "unmapped" in result.lower() or "orphan" in result.lower()
        _clear_inventory()

    def test_handles_empty_inventory(self) -> None:
        result = _build_static_test_map()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# Query tools
# ──────────────────────────────────────────────


class TestQueryTools:
    """Tests for get_coverage_summary, list_uncovered_files, list_weakly_covered_files."""

    def _ingest_sample(self, tmp_path: Path) -> None:
        f = tmp_path / "cov.xml"
        f.write_text(COBERTURA_XML)
        _ingest_coverage_report(str(f))

    def test_coverage_summary_returns_markdown(self, tmp_path: Path) -> None:
        self._ingest_sample(tmp_path)
        result = _get_coverage_summary()
        assert "#" in result
        assert "app.py" in result

    def test_list_uncovered_below_threshold(self, tmp_path: Path) -> None:
        self._ingest_sample(tmp_path)
        result = _list_uncovered_files(threshold=0.6)
        # utils.py has 0.50 line rate, should be listed
        assert "utils.py" in result

    def test_list_uncovered_above_threshold(self, tmp_path: Path) -> None:
        self._ingest_sample(tmp_path)
        result = _list_uncovered_files(threshold=0.1)
        # Both files are above 0.1, should show none or "all covered"
        assert "utils.py" not in result or "no files" in result.lower()

    def test_list_weakly_covered(self, tmp_path: Path) -> None:
        self._ingest_sample(tmp_path)
        # app.py: line_rate=0.90, branch_rate=0.80 - not weak
        # utils.py: line_rate=0.50, branch_rate=0.30 - line is low too
        # With line_threshold=0.4, branch_threshold=0.5: utils has line>=0.4 but branch<0.5
        result = _list_weakly_covered_files(line_threshold=0.4, branch_threshold=0.5)
        assert "utils.py" in result

    def test_clear_resets_all(self) -> None:
        _file_coverages["test"] = FileCoverage("test", 0.5, 0.5)
        _clear_coverage_data()
        assert len(_file_coverages) == 0
        assert len(_test_to_source_map) == 0
        assert len(_source_to_test_map) == 0

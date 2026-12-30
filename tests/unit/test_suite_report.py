"""Tests for the suite-level Quadrant and Pyramid lines (LCN-10 step 7, ADR-001).

v2 reports Quadrant and Pyramid once per repo, not as per-finding tags.
"""

from pathlib import Path

import pytest

from lacuna_mcp_server.models.inventory_models import InventorySummary
from lacuna_mcp_server.scan import run_scan
from lacuna_mcp_server.tools.suite_report import _suite_lines


def _lines(**summary: object) -> tuple[str, str]:
    quadrant, pyramid = _suite_lines(InventorySummary(**summary))
    return quadrant, pyramid


class TestQuadrantLine:
    def test_names_present_and_missing_kinds(self) -> None:
        quadrant, _ = _lines(tests_by_level={"unit": 4, "integration": 1})
        assert quadrant.startswith("quadrant: ")
        assert "unit or integration (Q1): 5" in quadrant
        assert "end-to-end (Q2): none" in quadrant
        assert "performance (Q4): none" in quadrant
        assert "fuzz or property (Q4): none" in quadrant
        assert "Q3" in quadrant  # says exploratory testing cannot be seen

    def test_benchmark_and_fuzz_files_count_for_q4(self) -> None:
        quadrant, _ = _lines(tests_by_level={"unit": 1}, benchmark_files=["bench/b.py"], fuzz_targets=["fuzz/f.py"])
        assert "performance (Q4): 1" in quadrant
        assert "fuzz or property (Q4): 1" in quadrant

    def test_smoke_counts_as_end_to_end(self) -> None:
        quadrant, _ = _lines(tests_by_level={"smoke": 2})
        assert "end-to-end (Q2): 2" in quadrant


class TestPyramidLine:
    def test_shares_in_pyramid_order(self) -> None:
        _, pyramid = _lines(tests_by_level={"e2e": 1, "unit": 3})
        assert pyramid.startswith("pyramid: 4 test files: unit 3 (75%), e2e 1 (25%)")
        assert "counts files" in pyramid

    def test_top_heavy_suite_is_flagged(self) -> None:
        _, pyramid = _lines(tests_by_level={"unit": 1, "e2e": 2})
        assert "top-heavy" in pyramid

    def test_no_tests(self) -> None:
        _, pyramid = _lines()
        assert pyramid == "pyramid: no test files found"


def test_scan_prints_both_lines(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main():\n    return 1\n")
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tests" / "unit" / "test_app.py").write_text("def test_main():\n    assert True\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")
    run_scan(str(tmp_path))
    err = capsys.readouterr().err
    assert "quadrant: unit or integration (Q1): 1" in err
    assert "pyramid: 1 test files: unit 1 (100%)" in err

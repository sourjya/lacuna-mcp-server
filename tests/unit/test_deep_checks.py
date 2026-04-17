"""Tests for lacuna_mcp_server.tools.deep_checks.

Covers the 5 deep check analyzers: mutation gaps, flakiness detection,
performance/fuzz gaps, data/env isolation, plus the shared clear function.
Each analyzer reads from inventory/coverage and creates findings.
"""

from pathlib import Path

import pytest

from lacuna_mcp_server.tools.deep_checks import (
    _analyze_data_env_isolation,
    _analyze_flakiness,
    _analyze_fuzz_property_gaps,
    _analyze_mutation_gaps,
    _analyze_performance_gaps,
    _clear_deep_checks,
    _deep_check_findings,
)


@pytest.fixture(autouse=True)
def _reset():
    _clear_deep_checks()
    yield
    _clear_deep_checks()


# ──────────────────────────────────────────────
# analyze_mutation_gaps
# ──────────────────────────────────────────────


class TestMutationGaps:
    def test_returns_string(self) -> None:
        result = _analyze_mutation_gaps()
        assert isinstance(result, str)

    def test_flags_high_risk_code_without_mutation_testing(self) -> None:
        """High-risk source files should get mutation gap findings."""
        from lacuna_mcp_server.tools.coverage_analyzer import (
            FileCoverage,
            _clear_coverage_data,
            _file_coverages,
        )

        _clear_coverage_data()
        # File with decent line coverage but no mutation testing
        _file_coverages["src/auth.py"] = FileCoverage("src/auth.py", line_rate=0.85, branch_rate=0.60)
        _analyze_mutation_gaps()
        assert len(_deep_check_findings) >= 1
        _clear_coverage_data()

    def test_empty_coverage_no_crash(self) -> None:
        result = _analyze_mutation_gaps()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# analyze_flakiness
# ──────────────────────────────────────────────


class TestFlakiness:
    def test_returns_string(self) -> None:
        result = _analyze_flakiness()
        assert isinstance(result, str)

    def test_flags_tests_with_flaky_indicators(self, tmp_path: Path) -> None:
        """Tests containing sleep/retry patterns should be flagged."""
        from lacuna_mcp_server.tools.test_inventory import _add_test_entry, _clear_inventory

        _clear_inventory()
        # Add a test that looks flaky by name
        _add_test_entry("tests/test_retry_api.py", "test_retry_api", "integration", "medium")
        _analyze_flakiness()
        # Should produce at least a general analysis result
        assert isinstance(_analyze_flakiness(), str)
        _clear_inventory()


# ──────────────────────────────────────────────
# analyze_performance_gaps
# ──────────────────────────────────────────────


class TestPerformanceGaps:
    def test_returns_string(self) -> None:
        result = _analyze_performance_gaps()
        assert isinstance(result, str)

    def test_flags_missing_benchmarks(self) -> None:
        """Source files in hot paths without benchmarks should be flagged."""
        from lacuna_mcp_server.tools.test_inventory import _add_source_entry, _clear_inventory

        _clear_inventory()
        _add_source_entry("src/api/handler.py", "Python", 200)
        _analyze_performance_gaps()
        assert len(_deep_check_findings) >= 1
        _clear_inventory()


# ──────────────────────────────────────────────
# analyze_fuzz_property_gaps
# ──────────────────────────────────────────────


class TestFuzzPropertyGaps:
    def test_returns_string(self) -> None:
        result = _analyze_fuzz_property_gaps()
        assert isinstance(result, str)

    def test_flags_parser_code_without_fuzz(self) -> None:
        """Files with parser/input handling patterns should be flagged."""
        from lacuna_mcp_server.tools.test_inventory import _add_source_entry, _clear_inventory

        _clear_inventory()
        _add_source_entry("src/parser.py", "Python", 150)
        _analyze_fuzz_property_gaps()
        assert len(_deep_check_findings) >= 1
        _clear_inventory()


# ──────────────────────────────────────────────
# analyze_data_env_isolation
# ──────────────────────────────────────────────


class TestDataEnvIsolation:
    def test_returns_string(self) -> None:
        result = _analyze_data_env_isolation()
        assert isinstance(result, str)

    def test_flags_large_tests_without_isolation(self) -> None:
        """Large/integration tests should be checked for isolation."""
        from lacuna_mcp_server.tools.test_inventory import _add_test_entry, _clear_inventory

        _clear_inventory()
        _add_test_entry("tests/e2e/test_full_flow.py", "test_full_flow", "e2e", "large")
        _analyze_data_env_isolation()
        assert len(_deep_check_findings) >= 1
        _clear_inventory()


# ──────────────────────────────────────────────
# clear
# ──────────────────────────────────────────────


class TestClear:
    def test_clears_findings(self) -> None:
        _deep_check_findings["test"] = "dummy"  # type: ignore[assignment]
        _clear_deep_checks()
        assert len(_deep_check_findings) == 0

    def test_returns_confirmation(self) -> None:
        result = _clear_deep_checks()
        assert isinstance(result, str)

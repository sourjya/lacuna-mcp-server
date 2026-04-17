"""Tests for lacuna_mcp_server.models.inventory_models.

Covers TestLevel, TestSize enums and TestEntry, SourceEntry,
InventorySummary Pydantic models used in Phase 2 of the audit workflow.
"""

import pytest
from pydantic import ValidationError

from lacuna_mcp_server.models.inventory_models import (
    InventorySummary,
    SourceEntry,
    TestEntry,
    TestLevel,
    TestSize,
)

# ──────────────────────────────────────────────
# Enum tests
# ──────────────────────────────────────────────


class TestTestLevel:
    """TestLevel enum - test classification by purpose."""

    def test_has_unit(self) -> None:
        assert TestLevel.UNIT == "unit"

    def test_has_integration(self) -> None:
        assert TestLevel.INTEGRATION == "integration"

    def test_has_e2e(self) -> None:
        assert TestLevel.E2E == "e2e"

    def test_has_performance(self) -> None:
        assert TestLevel.PERFORMANCE == "performance"

    def test_minimum_count(self) -> None:
        """Should have at least 9 levels per master spec."""
        assert len(TestLevel) >= 9


class TestTestSize:
    """TestSize enum - Google test size classification."""

    def test_has_small(self) -> None:
        assert TestSize.SMALL == "small"

    def test_has_medium(self) -> None:
        assert TestSize.MEDIUM == "medium"

    def test_has_large(self) -> None:
        assert TestSize.LARGE == "large"

    def test_exactly_three_sizes(self) -> None:
        assert len(TestSize) == 3


# ──────────────────────────────────────────────
# TestEntry model
# ──────────────────────────────────────────────


class TestTestEntry:
    """TestEntry model - represents a single test file/function."""

    def test_required_fields(self) -> None:
        """Should require id, file_path, test_name, level, size."""
        entry = TestEntry(
            id="T-001",
            file_path="tests/unit/test_foo.py",
            test_name="test_foo",
            level=TestLevel.UNIT,
            size=TestSize.SMALL,
        )
        assert entry.id == "T-001"
        assert entry.level == TestLevel.UNIT

    def test_optional_fields_default(self) -> None:
        """Optional fields should have sensible defaults."""
        entry = TestEntry(
            id="T-001",
            file_path="tests/test_foo.py",
            test_name="test_foo",
            level=TestLevel.UNIT,
            size=TestSize.SMALL,
        )
        assert entry.framework == ""
        assert entry.tags == []
        assert entry.estimated_runtime_ms is None

    def test_rejects_invalid_level(self) -> None:
        with pytest.raises(ValidationError):
            TestEntry(
                id="T-001",
                file_path="test.py",
                test_name="test",
                level="invalid",
                size=TestSize.SMALL,
            )


# ──────────────────────────────────────────────
# SourceEntry model
# ──────────────────────────────────────────────


class TestSourceEntry:
    """SourceEntry model - represents a source file."""

    def test_required_fields(self) -> None:
        from lacuna_mcp_server.models.project_models import Language

        entry = SourceEntry(
            id="S-001",
            file_path="src/app.py",
            language=Language.PYTHON,
        )
        assert entry.id == "S-001"
        assert entry.line_count == 0
        assert entry.is_generated is False

    def test_with_all_fields(self) -> None:
        from lacuna_mcp_server.models.project_models import Language

        entry = SourceEntry(
            id="S-002",
            file_path="src/complex.py",
            language=Language.PYTHON,
            line_count=500,
            complexity_score=12.5,
            is_generated=True,
        )
        assert entry.line_count == 500
        assert entry.complexity_score == 12.5


# ──────────────────────────────────────────────
# InventorySummary model
# ──────────────────────────────────────────────


class TestInventorySummary:
    """InventorySummary model - aggregate inventory stats."""

    def test_defaults_are_empty(self) -> None:
        summary = InventorySummary()
        assert summary.source_roots == []
        assert summary.total_source_files == 0
        assert summary.total_test_files == 0
        assert summary.tests_by_level == {}

    def test_with_data(self) -> None:
        summary = InventorySummary(
            source_roots=["src/"],
            test_roots=["tests/"],
            total_source_files=50,
            total_test_files=30,
            tests_by_level={"unit": 20, "integration": 10},
            tests_by_size={"small": 20, "medium": 10},
        )
        assert summary.total_source_files == 50
        assert summary.tests_by_level["unit"] == 20

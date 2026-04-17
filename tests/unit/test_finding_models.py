"""Tests for lacuna_mcp_server.models.finding_models.

Covers GapType, FindingCategory, Confidence enums and Evidence,
RQPSTags, Finding Pydantic models used in Phase 5 gap detection.
"""

import pytest
from pydantic import ValidationError

from lacuna_mcp_server.models.finding_models import (
    Confidence,
    Evidence,
    Finding,
    FindingCategory,
    GapType,
    RQPSTags,
)

# ──────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────


class TestGapType:
    def test_has_missing(self) -> None:
        assert GapType.MISSING == "missing"

    def test_has_weak(self) -> None:
        assert GapType.WEAK == "weak"

    def test_has_all_six(self) -> None:
        """Master spec defines 6 gap types."""
        assert len(GapType) == 6


class TestFindingCategory:
    def test_has_unit(self) -> None:
        assert FindingCategory.UNIT == "unit"

    def test_has_ci(self) -> None:
        assert FindingCategory.CI == "ci"

    def test_minimum_count(self) -> None:
        assert len(FindingCategory) >= 9


class TestConfidence:
    def test_has_three_levels(self) -> None:
        assert len(Confidence) == 3

    def test_values(self) -> None:
        assert Confidence.LOW == "low"
        assert Confidence.MEDIUM == "medium"
        assert Confidence.HIGH == "high"


# ──────────────────────────────────────────────
# Evidence model
# ──────────────────────────────────────────────


class TestEvidence:
    def test_defaults_empty(self) -> None:
        ev = Evidence()
        assert ev.files == []
        assert ev.tests == []
        assert ev.line_numbers == []

    def test_with_data(self) -> None:
        ev = Evidence(files=["src/app.py"], tests=["test_app.py"], line_numbers=[10, 20])
        assert len(ev.files) == 1
        assert ev.line_numbers == [10, 20]


# ──────────────────────────────────────────────
# RQPSTags model
# ──────────────────────────────────────────────


class TestRQPSTags:
    def test_defaults(self) -> None:
        tags = RQPSTags()
        assert tags.risk == 1
        assert tags.quadrant == ""
        assert tags.pyramid_level == ""
        assert tags.size == ""

    def test_with_values(self) -> None:
        tags = RQPSTags(risk=4, quadrant="Q1", pyramid_level="unit", size="small")
        assert tags.risk == 4
        assert tags.quadrant == "Q1"


# ──────────────────────────────────────────────
# Finding model
# ──────────────────────────────────────────────


class TestFinding:
    def test_required_fields(self) -> None:
        f = Finding(
            id="TG-001",
            category=FindingCategory.UNIT,
            title="Missing unit test",
            summary="No test for app.py",
            gap_type=GapType.MISSING,
        )
        assert f.id == "TG-001"
        assert f.confidence == Confidence.MEDIUM  # default

    def test_defaults(self) -> None:
        f = Finding(
            id="TG-001",
            category=FindingCategory.UNIT,
            title="t",
            summary="s",
            gap_type=GapType.MISSING,
        )
        assert f.risk == 1
        assert f.priority_score == 0.0
        assert f.evidence.files == []
        assert f.rqps.risk == 1

    def test_rejects_invalid_gap_type(self) -> None:
        with pytest.raises(ValidationError):
            Finding(
                id="TG-001",
                category=FindingCategory.UNIT,
                title="t",
                summary="s",
                gap_type="invalid",
            )

    def test_serialization_roundtrip(self) -> None:
        f = Finding(
            id="TG-001",
            category=FindingCategory.INTEGRATION,
            title="Weak integration test",
            summary="Shallow assertions",
            gap_type=GapType.WEAK,
            evidence=Evidence(files=["src/api.py"]),
            rqps=RQPSTags(risk=3, quadrant="Q2"),
            risk=3,
            confidence=Confidence.HIGH,
        )
        data = f.model_dump()
        restored = Finding(**data)
        assert restored == f

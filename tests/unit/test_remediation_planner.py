"""Tests for lacuna_mcp_server.tools.remediation_planner.

Covers remediation plan generation, test templates, PR checklist,
and assumptions management.
"""


from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings
from lacuna_mcp_server.tools.remediation_planner import (
    _add_assumption,
    _assumptions,
    _clear_remediation,
    _generate_pr_checklist,
    _generate_remediation_plan,
    _generate_test_templates,
    _list_assumptions,
)
from tests.conftest import rank_gap_findings


def _seed_scored_findings() -> None:
    """Create and score some findings for testing."""
    _add_finding("unit", "Critical gap", "Missing auth tests", "missing", risk=5)
    _add_finding("unit", "Minor gap", "Low-risk utility", "weak", risk=1)
    _add_finding("integration", "Medium gap", "API test shallow", "weak", risk=3)
    # Set varied dimensions for scoring
    findings = list(_findings.values())
    findings[0].usage = 5
    findings[0].complexity = 4
    findings[0].testability = 3
    findings[0].roi = 5
    rank_gap_findings()


# ──────────────────────────────────────────────
# generate_remediation_plan
# ──────────────────────────────────────────────


class TestRemediationPlan:
    def test_returns_markdown(self) -> None:
        _seed_scored_findings()
        result = _generate_remediation_plan()
        assert isinstance(result, str)
        assert "#" in result

    def test_has_tiers(self) -> None:
        """Should organize findings into NOW/NEXT/LATER tiers."""
        _seed_scored_findings()
        result = _generate_remediation_plan()
        assert "now" in result.lower() or "next" in result.lower() or "later" in result.lower()

    def test_empty_findings(self) -> None:
        result = _generate_remediation_plan()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# generate_test_templates
# ──────────────────────────────────────────────


class TestTestTemplates:
    def test_returns_markdown(self) -> None:
        _seed_scored_findings()
        result = _generate_test_templates()
        assert isinstance(result, str)

    def test_generates_templates_for_top_findings(self) -> None:
        _seed_scored_findings()
        result = _generate_test_templates()
        # Should reference the highest-priority finding
        assert "critical" in result.lower() or "auth" in result.lower() or "test" in result.lower()

    def test_empty_findings(self) -> None:
        result = _generate_test_templates()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# generate_pr_checklist
# ──────────────────────────────────────────────


class TestPrChecklist:
    def test_returns_markdown(self) -> None:
        _seed_scored_findings()
        result = _generate_pr_checklist()
        assert isinstance(result, str)
        assert "[ ]" in result or "checklist" in result.lower()

    def test_empty_findings(self) -> None:
        result = _generate_pr_checklist()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# Assumptions
# ──────────────────────────────────────────────


class TestAssumptions:
    def test_add_assumption(self) -> None:
        result = _add_assumption("Tests run in CI only")
        assert isinstance(result, str)
        assert len(_assumptions) == 1

    def test_list_assumptions(self) -> None:
        _add_assumption("No E2E tests needed")
        _add_assumption("Coverage reports are current")
        result = _list_assumptions()
        assert "No E2E" in result
        assert "Coverage" in result

    def test_list_empty(self) -> None:
        result = _list_assumptions()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# Clear
# ──────────────────────────────────────────────


class TestClear:
    def test_clears_assumptions(self) -> None:
        _add_assumption("test")
        _clear_remediation()
        assert len(_assumptions) == 0


# ──────────────────────────────────────────────
# R-QPS v2 tiers (LCN-15: v1 weighted score removed)
# ──────────────────────────────────────────────


def _seed_tiered() -> dict[str, str]:
    """Add one finding per v2 tier; return tier -> finding id."""
    ids: dict[str, str] = {}
    for tier, exposure in (("LATER", 4), ("CHECK", 16), ("NEXT", 9), ("NOW", 20)):
        _add_finding("unit", f"{tier} gap", "s", "missing")
        finding = list(_findings.values())[-1]
        finding.tier = tier
        finding.exposure = exposure
        ids[tier] = finding.id
    return ids


class TestV2Tiers:
    def test_plan_groups_by_v2_tier(self) -> None:
        ids = _seed_tiered()
        plan = _generate_remediation_plan()
        sections = plan.split("\n## ")
        for tier in ("NOW", "NEXT", "CHECK", "LATER"):
            section = next(s for s in sections if s.startswith(tier))
            assert ids[tier] in section, f"{tier} finding missing from its section"
        assert "exposure: 20" in plan

    def test_pr_checklist_takes_now_and_next_only(self) -> None:
        ids = _seed_tiered()
        checklist = _generate_pr_checklist()
        assert ids["NOW"] in checklist and ids["NEXT"] in checklist
        assert ids["LATER"] not in checklist and ids["CHECK"] not in checklist

    def test_templates_start_with_now(self) -> None:
        _seed_tiered()
        templates = _generate_test_templates()
        assert templates.index("NOW gap") < templates.index("NEXT gap")

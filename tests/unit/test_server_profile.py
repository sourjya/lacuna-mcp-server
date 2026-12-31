"""Tests for the LACUNA_PROFILE tool profile (task A5).

The core profile exposes exactly the five contract tools plus the two
impact setup tools (LCN-10 step 5, ADR-001 decision 3) and the two review
tools (LCN-21, spec 4.5). The full profile
keeps every tool. The instruction validator must pass in both.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).parents[2]
CORE_TOOLS = {
    "scan",
    "summary",
    "list_findings",
    "get_finding",
    "explain_rule",
    "impact_questions",
    "record_impact_answer",
    "impact_review",
    "impact_record_answer",
}


def _run_server_snippet(profile: str | None, snippet: str) -> object:
    """Run a Python snippet in a fresh process with a profile set."""
    env = os.environ.copy()
    if profile is None:
        env.pop("LACUNA_PROFILE", None)
    else:
        env["LACUNA_PROFILE"] = profile
    result = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _tool_names(profile: str | None) -> list[str]:
    """Return registered tool names for a profile."""
    return _run_server_snippet(
        profile,
        "import json; from lacuna_mcp_server.server import mcp; print(json.dumps(sorted(mcp._tool_manager._tools)))",
    )  # type: ignore[return-value]


def _missing_instructions(profile: str | None) -> list[str]:
    """Return tools missing from SERVER_INSTRUCTIONS for a profile."""
    return _run_server_snippet(
        profile,
        "import json; from lacuna_mcp_server.server import mcp, SERVER_INSTRUCTIONS; "
        "from lacuna_mcp_server.validation.instruction_validator import "
        "validate_instructions_against_tools as v; "
        "print(json.dumps(v(SERVER_INSTRUCTIONS, mcp)))",
    )  # type: ignore[return-value]


class TestProfiles:
    def test_core_profile_exposes_exactly_the_core_tools(self) -> None:
        assert set(_tool_names("core")) == CORE_TOOLS

    def test_default_profile_is_core(self) -> None:
        assert set(_tool_names(None)) == CORE_TOOLS

    def test_full_profile_exposes_all_tools(self) -> None:
        names = set(_tool_names("full"))
        assert len(names) >= 73  # 79 less the six v1 scorer tools (LCN-15)
        assert "get_test_gap_audit_plan" in names
        assert "audit_local_gates" in names

    def test_v1_scorer_tools_are_gone(self) -> None:
        """LCN-15: the v1 weighted scorer and its six tools are deleted."""
        names = set(_tool_names("full"))
        v1 = {
            "score_all_findings",
            "get_scoring_weights",
            "set_scoring_weights",
            "add_modifier_to_finding",
            "remove_modifier_from_finding",
            "list_priority_modifiers",
        }
        assert names & v1 == set()

    def test_instruction_validator_passes_in_core(self) -> None:
        assert _missing_instructions("core") == []

    def test_instruction_validator_passes_in_full(self) -> None:
        assert _missing_instructions("full") == []


class TestCoreTools:
    def test_summary_is_under_forty_lines(self) -> None:
        from lacuna_mcp_server.core_tools import _summary
        from lacuna_mcp_server.tools.gap_detector import _add_finding

        for index in range(30):
            _add_finding("unit", f"Finding {index}", "summary", "missing", risk=index % 5 + 1)
        lines = _summary().splitlines()
        assert len(lines) < 40
        assert any("gap type" in line.lower() for line in lines)
        assert any("tier" in line.lower() for line in lines)
        assert any("module" in line.lower() for line in lines)

    def test_summary_counts_unranked_findings_apart(self) -> None:
        """LCN-15: no v1 fallback; an unranked finding is not shown as LATER."""
        from lacuna_mcp_server.core_tools import _summary
        from lacuna_mcp_server.tools.gap_detector import _add_finding, _findings

        _add_finding("unit", "Ranked", "s", "missing")
        _add_finding("unit", "Unranked", "s", "missing")
        list(_findings.values())[0].tier = "NOW"
        summary = _summary()
        assert "- NOW: 1" in summary
        assert "- LATER: 0" in summary
        assert "- unranked: 1" in summary

    def test_explain_rule_returns_fix(self) -> None:
        from lacuna_mcp_server.core_tools import _explain_rule

        result = _explain_rule("LG-01")
        assert "LG-01" in result
        assert "fix" in result.lower()

    def test_scan_tool_takes_detectors_and_scope(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.core_tools import _scan

        (tmp_path / "Makefile").write_text("test:\n\tpytest -q | tail -5\n")
        result = _scan(detectors=["local_gates"], scope=str(tmp_path))
        assert "finding" in result.lower()
        assert (tmp_path / ".lacuna" / "findings.json").exists()


# ──────────────────────────────────────────────
# Behaviour tests for _module_for (LCN-12 item 9)
# ──────────────────────────────────────────────


class TestModuleForBehaviour:
    """_module_for groups findings by their top folder for the summary."""

    def _label(self, files: list[str] | None = None, affected: list[str] | None = None) -> str:
        from lacuna_mcp_server.core_tools import _module_for
        from lacuna_mcp_server.models.finding_models import Evidence, Finding, FindingCategory, GapType

        finding = Finding(
            id="TG-001",
            category=FindingCategory.UNIT,
            title="t",
            summary="s",
            gap_type=GapType.MISSING,
            evidence=Evidence(files=files or []),
            affected_paths=affected or [],
        )
        return _module_for(finding)

    def test_known_root_keeps_two_parts(self) -> None:
        assert self._label(["src/auth/login.py"]) == "src/auth"

    def test_other_root_keeps_first_part(self) -> None:
        assert self._label(["lacuna_mcp_server/scan.py"]) == "lacuna_mcp_server"

    def test_known_root_with_one_part(self) -> None:
        assert self._label(["src"]) == "src"

    def test_uses_affected_path_without_evidence(self) -> None:
        assert self._label(affected=["tests/unit/test_x.py"]) == "tests/unit"

    def test_unknown_without_any_path(self) -> None:
        assert self._label() == "unknown"

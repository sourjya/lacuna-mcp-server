"""Step orchestrator for the 8-phase audit workflow.

Provides phase definitions, guidance text, completion auto-detection,
and phase advancement. This is the "home screen" for the audit - the
LLM calls these tools to know where it is and what to do next.

Global state: _current_phase tracks position, _phase_completion tracks
percentages. Both reset via _reset_orchestrator().

See also: utils/state_collector.py for state aggregation.
See also: docs/architecture/master-spec.md section 4 for phase definitions.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.utils.state_collector import get_state_summary

# ──────────────────────────────────────────────
# Phase definitions - the 8 audit phases
# ──────────────────────────────────────────────

PHASES: dict[int, str] = {
    1: "Project Context & Scope Lock",
    2: "Test & Source Inventory",
    3: "Static Test-to-Code Mapping",
    4: "Dynamic Coverage Analysis",
    5: "Gap Detection & Classification",
    6: "Targeted Deep Checks",
    7: "CI Orchestration Audit",
    8: "Scoring, Remediation & Output",
}

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

_current_phase: int = 1
_phase_completion: dict[int, float] = {p: 0.0 for p in PHASES}

# ──────────────────────────────────────────────
# Phase guidance - actionable instructions per phase
# Each includes: objective, steps, tools, expected outputs.
# ──────────────────────────────────────────────

_PHASE_GUIDANCE: dict[int, str] = {
    1: """# Phase 1: Project Context & Scope Lock

## Objective
Identify the project's languages, test runners, CI system, and audit scope.

## Steps
1. Run `detect_project_stack` to auto-detect languages, runners, and CI
2. Review the detection results with the user
3. Call `set_project_context` to confirm/adjust the detected values
4. Set `paths_included` and `paths_excluded` to scope the audit
5. Call `validate_project_context_completeness` to confirm readiness

## Tools to Use
- `detect_project_stack` - auto-detect from repo files
- `set_project_context` - set/update context fields
- `get_project_context` - review current state
- `validate_project_context_completeness` - check before advancing

## Expected Outputs
- Description set
- At least one language identified
- At least one test runner identified
- Scope paths defined (or defaults accepted)
""",
    2: """# Phase 2: Test & Source Inventory

## Objective
Enumerate all source files, test files, fixtures, CI configs, and coverage artifacts.

## Steps
1. Run `run_inventory_scan` to discover files
2. Review and classify test entries by level (unit/integration/e2e) and size (small/medium/large)
3. Manually add any missed entries with `add_test_entry` or `add_source_entry`
4. Check `get_inventory_summary` for completeness

## Tools to Use
- `run_inventory_scan` - automated file discovery
- `add_test_entry` / `add_source_entry` - manual corrections
- `list_test_entries` / `list_source_entries` - review inventory
- `get_inventory_summary` - aggregate stats

## Expected Outputs
- Source roots and test roots identified
- All test files classified by level and size
- Coverage artifacts located
- CI configuration files identified
""",
    3: """# Phase 3: Static Test-to-Code Mapping

## Objective
Build a map of which tests cover which source files using naming conventions and imports.

## Steps
1. Run `build_static_test_map` to create initial mappings
2. Review unmapped source files - these are potential gaps
3. Check for source files with no corresponding test file

## Tools to Use
- `build_static_test_map` - automated mapping via naming/imports
- `list_uncovered_files` - find unmapped source code

## Expected Outputs
- Test-to-source mapping established
- Unmapped source files identified as candidates for gap detection
""",
    4: """# Phase 4: Dynamic Coverage Analysis

## Objective
Ingest coverage reports and identify weakly-covered code paths.

## Steps
1. Run `ingest_coverage_report` for each coverage artifact found in Phase 2
2. Review `get_coverage_summary` for per-file/module stats
3. Identify files with high line coverage but low branch coverage
4. Cross-reference with static mapping from Phase 3

## Tools to Use
- `ingest_coverage_report` - parse coverage XML/LCOV/JSON
- `get_coverage_summary` - per-file coverage stats
- `list_weakly_covered_files` - high line, low branch coverage

## Expected Outputs
- Coverage data ingested and parsed
- Per-file coverage statistics available
- Weakly-covered files flagged
""",
    5: """# Phase 5: Gap Detection & Classification

## Objective
Apply the R-QPS framework to classify all testing gaps found so far.

## Steps
1. Run `detect_gaps` to apply R-QPS classification
2. Review findings and adjust confidence levels
3. Add manual findings for gaps the automated detection missed
4. Tag each finding with Risk, Quadrant, Pyramid level, and Size

## Tools to Use
- `detect_gaps` - automated R-QPS classification
- `add_finding` / `update_finding` - manual adjustments
- `list_findings` - review all findings
- `get_finding` - drill into specific findings

## Expected Outputs
- All gaps classified with R-QPS tags
- Each finding has evidence, confidence, and recommended action
""",
    6: """# Phase 6: Targeted Deep Checks

## Objective
Run expensive analysis only where ROI justifies it: mutation, flakiness, performance, fuzz gaps.

## Steps
1. Run `analyze_mutation_gaps` on high-risk code identified in Phase 5
2. Run `analyze_flakiness` to detect flaky test indicators
3. Run `analyze_performance_gaps` on performance-sensitive code
4. Run `analyze_fuzz_property_gaps` on parser/input handling code
5. Run `analyze_data_env_isolation` to check test isolation

## Tools to Use
- `analyze_mutation_gaps` - mutation testing gap analysis
- `analyze_flakiness` - flaky test detection
- `analyze_performance_gaps` - benchmark gap detection
- `analyze_fuzz_property_gaps` - fuzz/property test gaps
- `analyze_data_env_isolation` - test data/env isolation

## Expected Outputs
- Deep check findings added to the findings list
- High-confidence gaps identified for remediation
""",
    7: """# Phase 7: CI Orchestration Audit

## Objective
Audit CI configuration for testing issues: matrix breadth, fail-fast, artifacts, sharding.

## Steps
1. Run `audit_ci_config` to analyze CI configuration files
2. Review CI-specific findings
3. Check for missing test stages, artifact retention, report merging

## Tools to Use
- `audit_ci_config` - CI configuration analysis
- `list_ci_findings` - CI-specific findings
- `get_ci_summary` - CI audit summary

## Expected Outputs
- CI configuration analyzed
- CI-specific findings documented
- Recommendations for CI improvements
""",
    8: """# Phase 8: Scoring, Remediation & Output

## Objective
Score all findings, generate prioritized remediation plan, and export reports.

## Steps
1. Run `score_all_findings` to apply priority scoring
2. Review scoring weights and adjust if needed
3. Run `generate_remediation_plan` for prioritized tiers (now/next/later)
4. Run `generate_test_templates` for top findings
5. Run `generate_pr_checklist` for actionable checklist
6. Export with `export_audit_report`

## Tools to Use
- `score_all_findings` - apply priority formula
- `get_scoring_weights` / `set_scoring_weights` - review/adjust weights
- `generate_remediation_plan` - prioritized remediation tiers
- `generate_test_templates` - suggested test skeletons
- `generate_pr_checklist` - PR checklist
- `export_audit_report` - JSON + Markdown export

## Expected Outputs
- All findings scored and prioritized
- Remediation plan with now/next/later tiers
- Test templates for top findings
- JSON and Markdown reports exported to .lacuna/
""",
}


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _reset_orchestrator() -> None:
    """Reset orchestrator state to initial values.

    Used by tests and clear operations. Resets current phase to 1
    and all completion percentages to 0.
    """
    global _current_phase, _phase_completion
    _current_phase = 1
    _phase_completion = {p: 0.0 for p in PHASES}


def _get_phase_guidance(phase: int) -> str:
    """Return guidance text for a specific phase.

    Args:
        phase: Phase number (1-8).

    Returns:
        Markdown guidance string, or fallback for unknown phases.
    """
    if phase in _PHASE_GUIDANCE:
        return _PHASE_GUIDANCE[phase]
    return f"Unknown phase: {phase}. Valid phases are 1-8."


def _detect_completion() -> dict[int, float]:
    """Auto-detect completion percentage for each phase from global state.

    Uses state_collector to check what data exists, then maps that to
    completion percentages. This avoids requiring explicit "mark complete"
    calls - the orchestrator infers progress from actual data.

    Returns:
        Dict mapping phase number to completion percentage (0.0-100.0).
    """
    state = get_state_summary()
    completion: dict[int, float] = {}

    # Phase 1: needs description + at least 1 language
    pc = state["project_context"]
    p1_score = 0.0
    if pc["has_description"]:
        p1_score += 50.0
    if pc["language_count"] > 0:
        p1_score += 50.0
    completion[1] = p1_score

    # Phase 2: needs source and test entries
    inv = state["inventory"]
    p2_score = 0.0
    if inv["source_count"] > 0:
        p2_score += 50.0
    if inv["test_count"] > 0:
        p2_score += 50.0
    completion[2] = p2_score

    # Phase 3: needs test-to-code mappings
    cov = state["coverage"]
    completion[3] = 100.0 if cov["mapping_count"] > 0 else 0.0

    # Phase 4: needs coverage data
    completion[4] = 100.0 if cov["coverage_files"] > 0 else 0.0

    # Phase 5: needs findings
    completion[5] = 100.0 if state["findings"]["count"] > 0 else 0.0

    # Phase 6: needs deep check findings
    completion[6] = 100.0 if state["deep_checks"]["count"] > 0 else 0.0

    # Phase 7: needs CI findings
    completion[7] = 100.0 if state["ci_findings"]["count"] > 0 else 0.0

    # Phase 8: needs remediation plan
    completion[8] = 100.0 if state["remediation"]["count"] > 0 else 0.0

    return completion


def _get_current_phase_status() -> dict[str, Any]:
    """Return current phase info and completion percentages.

    Returns:
        Dict with current_phase (int), phase_name (str), and
        completion (dict of phase -> percentage).
    """
    completion = _detect_completion()
    return {
        "current_phase": _current_phase,
        "phase_name": PHASES.get(_current_phase, "Unknown"),
        "completion": completion,
    }


def _advance_phase() -> str:
    """Move to the next phase. Caps at phase 8.

    Returns:
        Guidance text for the new current phase.
    """
    global _current_phase
    if _current_phase < 8:
        _current_phase += 1
    return f"Advanced to Phase {_current_phase}.\n\n{_get_phase_guidance(_current_phase)}"


def _follow_audit_plan(phase: int | None = None) -> str:
    """Get guidance for the current or specified phase.

    Args:
        phase: Optional phase number. If None, uses current phase.

    Returns:
        Guidance markdown for the requested phase.
    """
    target = phase if phase is not None else _current_phase
    return _get_phase_guidance(target)


def _get_audit_progress() -> str:
    """Generate a markdown progress report showing all phases.

    Returns:
        Markdown string with phase names, status icons, and completion %.
    """
    completion = _detect_completion()
    lines = ["# Audit Progress", ""]

    for phase_num, phase_name in PHASES.items():
        pct = completion.get(phase_num, 0.0)
        if phase_num == _current_phase:
            icon = "▶"  # Current phase
        elif pct >= 100.0:
            icon = "✓"  # Complete
        elif pct > 0:
            icon = "◐"  # Partial
        else:
            icon = "○"  # Not started
        lines.append(f"{icon} **Phase {phase_num}**: {phase_name} ({pct:.0f}%)")

    lines.append("")
    lines.append(f"Current phase: {_current_phase} - {PHASES.get(_current_phase, 'Unknown')}")
    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register step orchestrator tools with the MCP server.

    Provides phase guidance, status tracking, and advancement tools.
    These are the "navigation" tools the LLM uses to move through
    the audit workflow.

    Args:
        mcp: The FastMCP server instance to register tools on.
    """

    @mcp.tool()
    async def get_current_phase_status(ctx: Context) -> str:
        """Get current audit phase, name, and completion percentages for all phases.

        Shows where you are in the 8-phase audit workflow and how much
        of each phase is complete based on actual data.
        """
        status = _get_current_phase_status()
        lines = [
            f"**Current Phase**: {status['current_phase']} - {status['phase_name']}",
            "",
            "**Completion**:",
        ]
        for p, pct in status["completion"].items():
            lines.append(f"  Phase {p}: {pct:.0f}%")
        return "\n".join(lines)

    @mcp.tool()
    async def advance_phase(ctx: Context) -> str:
        """Advance to the next audit phase. Returns guidance for the new phase.

        Call this when the current phase is complete and you're ready to move on.
        Cannot advance past Phase 8.
        """
        return _advance_phase()

    @mcp.tool()
    async def follow_audit_plan(ctx: Context, phase: int | None = None) -> str:
        """Get detailed guidance for the current or specified audit phase.

        Returns step-by-step instructions including which tools to call,
        what to look for, and what outputs to produce.
        """
        return _follow_audit_plan(phase=phase)

    @mcp.tool()
    async def get_audit_progress(ctx: Context) -> str:
        """Get a visual progress report of all 8 audit phases.

        Shows status icons, phase names, and completion percentages.
        Use this as the audit "home screen" to see overall progress.
        """
        return _get_audit_progress()

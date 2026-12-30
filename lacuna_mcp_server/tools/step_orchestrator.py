"""Step orchestrator for the 8-phase audit workflow.

Provides phase definitions, guidance text, completion auto-detection,
and phase advancement. This is the "home screen" for the audit - the
LLM calls these tools to know where it is and what to do next.

Architecture role:
    Central navigation layer for the entire audit workflow. Every other tool
    module handles a specific phase's work; this module tracks which phase
    the audit is in, provides step-by-step guidance for each phase, and
    auto-detects completion by inspecting state across all other modules
    (via utils/state_collector.py). The LLM uses these tools as its primary
    orientation mechanism.

Key design decisions:
    - Completion is auto-detected from actual data rather than requiring
      explicit "mark complete" calls. This prevents the audit from getting
      stuck if the LLM forgets to mark a phase done, and ensures progress
      reflects reality.
    - Phase guidance is stored as static markdown strings rather than
      generated dynamically, because the instructions are stable and
      pre-authoring them ensures consistent quality.
    - _current_phase is a simple integer rather than a state machine because
      the workflow is strictly linear (1 through 8) with no branching.

Internal flow:
    1. LLM calls get_current_phase_status or get_audit_progress to orient
    2. LLM calls follow_audit_plan to get step-by-step instructions
    3. LLM executes the phase using other tool modules
    4. LLM calls advance_phase to move forward
    5. Completion percentages update automatically via _detect_completion

See also: utils/state_collector.py for the state aggregation that feeds auto-detection.
See also: docs/architecture/master-spec.md section 4 for phase definitions.
"""

from __future__ import annotations

from typing import Any

from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP
from lacuna_mcp_server.utils.state_collector import get_state_summary

# ──────────────────────────────────────────────
# Phase definitions - the 8 audit phases
# ──────────────────────────────────────────────

# Canonical mapping of phase numbers to human-readable names.
# Used throughout the module for display and validation.
# Phase numbers are 1-indexed to match the master spec.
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

# Current phase in the linear 1-8 workflow. Only advances forward via
# _advance_phase(). Starts at 1, caps at 8. Reset by _reset_orchestrator().
_current_phase: int = 1

# Completion percentages per phase (0.0-100.0). Populated by _detect_completion()
# from actual data in other modules, not set manually. Keys match PHASES keys.
_phase_completion: dict[int, float] = {p: 0.0 for p in PHASES}

# ──────────────────────────────────────────────
# Phase guidance - actionable instructions per phase
# Each includes: objective, steps, tools, expected outputs.
# These are static markdown strings because the instructions are stable
# and pre-authoring ensures consistent quality for the LLM.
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
Rank all findings, generate prioritized remediation plan, and export reports.

## Steps
1. Run `execute_full_audit` (or the core `scan` tool): it ranks every finding
   by impact x likelihood into NOW/NEXT/CHECK/LATER (R-QPS v2, ADR-001)
2. Run `generate_remediation_plan` for prioritized tiers
3. Run `generate_test_templates` for top findings
4. Run `generate_pr_checklist` for actionable checklist
5. Export with `export_audit_report`

## Tools to Use
- `generate_remediation_plan` - prioritized remediation tiers
- `generate_test_templates` - suggested test skeletons
- `generate_pr_checklist` - PR checklist
- `export_audit_report` - JSON + Markdown export

## Expected Outputs
- All findings ranked into v2 tiers
- Remediation plan with now/next/check/later tiers
- Test templates for top findings
- JSON and Markdown reports exported to .lacuna/
""",
}


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _reset_orchestrator() -> None:
    """Reset orchestrator state to initial values.

    Justification:
        Needed by tests to restore deterministic state between test cases,
        and by any future "clear all" operation.

    Side effects:
        Resets _current_phase to 1 and all _phase_completion values to 0.0.
    """
    global _current_phase, _phase_completion
    _current_phase = 1
    _phase_completion = {p: 0.0 for p in PHASES}


def _get_phase_guidance(phase: int) -> str:
    """Return guidance text for a specific phase.

    Justification:
        Centralizes all phase instructions so the LLM gets consistent,
        pre-authored guidance rather than generating its own.

    Args:
        phase: Phase number (1-8).

    Returns:
        Markdown guidance string with objective, steps, tools, and expected
        outputs. Returns a fallback message for unknown phase numbers.
    """
    if phase in _PHASE_GUIDANCE:
        return _PHASE_GUIDANCE[phase]
    return f"Unknown phase: {phase}. Valid phases are 1-8."


def _detect_completion() -> dict[int, float]:
    """Auto-detect completion percentage for each phase from global state.

    Uses state_collector.get_state_summary() to check what data exists
    across all tool modules, then maps that to completion percentages.
    This avoids requiring explicit "mark complete" calls - the orchestrator
    infers progress from actual data.

    Justification:
        Auto-detection prevents the audit from getting stuck if the LLM
        forgets to mark a phase done, and ensures progress reflects reality
        rather than self-reported status.

    Returns:
        Dict mapping phase number (1-8) to completion percentage (0.0-100.0).

    Side effects:
        None - reads state from other modules but does not mutate anything.
    """
    state = get_state_summary()
    completion: dict[int, float] = {}

    # Phase 1: needs description + at least 1 language detected
    pc = state["project_context"]
    p1_score = 0.0
    if pc["has_description"]:
        p1_score += 50.0
    if pc["language_count"] > 0:
        p1_score += 50.0
    completion[1] = p1_score

    # Phase 2: needs both source and test entries discovered
    inv = state["inventory"]
    p2_score = 0.0
    if inv["source_count"] > 0:
        p2_score += 50.0
    if inv["test_count"] > 0:
        p2_score += 50.0
    completion[2] = p2_score

    # Phase 3: needs at least one test-to-code mapping established
    cov = state["coverage"]
    completion[3] = 100.0 if cov["mapping_count"] > 0 else 0.0

    # Phase 4: needs at least one coverage report ingested
    completion[4] = 100.0 if cov["coverage_files"] > 0 else 0.0

    # Phase 5: needs at least one finding classified
    completion[5] = 100.0 if state["findings"]["count"] > 0 else 0.0

    # Phase 6: needs at least one deep check finding produced
    completion[6] = 100.0 if state["deep_checks"]["count"] > 0 else 0.0

    # Phase 7: needs at least one CI finding documented
    completion[7] = 100.0 if state["ci_findings"]["count"] > 0 else 0.0

    # Phase 8: needs at least one remediation output generated
    completion[8] = 100.0 if state["remediation"]["count"] > 0 else 0.0

    return completion


def _get_current_phase_status() -> dict[str, Any]:
    """Return current phase info and completion percentages.

    Justification:
        Provides the LLM with structured data about audit position,
        used as the primary orientation mechanism before deciding
        which tools to call next.

    Returns:
        Dict with keys:
        - current_phase (int): The active phase number (1-8).
        - phase_name (str): Human-readable name of the current phase.
        - completion (dict[int, float]): Phase-to-percentage mapping.
    """
    completion = _detect_completion()
    return {
        "current_phase": _current_phase,
        "phase_name": PHASES.get(_current_phase, "Unknown"),
        "completion": completion,
    }


def _advance_phase() -> str:
    """Move to the next phase. Caps at phase 8 (no-op if already there).

    Justification:
        Linear advancement matches the sequential audit workflow. There is
        no "go back" because earlier phase data remains accessible and
        the LLM can always call follow_audit_plan with an explicit phase.

    Returns:
        Confirmation message plus guidance text for the new current phase.

    Side effects:
        Increments module-level _current_phase (capped at 8).
    """
    global _current_phase
    if _current_phase < 8:
        _current_phase += 1
    return f"Advanced to Phase {_current_phase}.\n\n{_get_phase_guidance(_current_phase)}"


def _follow_audit_plan(phase: int | None = None) -> str:
    """Get guidance for the current or specified phase.

    Justification:
        Allows the LLM to either follow the natural sequence (no argument)
        or jump to a specific phase's guidance for reference without
        changing _current_phase.

    Args:
        phase: Optional phase number (1-8). If None, uses _current_phase.

    Returns:
        Markdown guidance string for the requested phase.
    """
    target = phase if phase is not None else _current_phase
    return _get_phase_guidance(target)


def _get_audit_progress() -> str:
    """Generate a markdown progress report showing all phases.

    Justification:
        Serves as the audit "home screen" - a single view of overall
        progress that the LLM can use to orient itself and report
        status to the user.

    Returns:
        Markdown string with phase names, status icons, and completion
        percentages. Icons: checkmark (complete), half-circle (partial),
        play (current), circle (not started).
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


def _execute_full_audit(directory: str = ".") -> str:
    """Run all audit phases end-to-end for CI integration.

    Executes a non-interactive audit: detects project stack, scans
    inventory, runs gap detection, ranks findings (R-QPS v2), and returns a
    summary. Designed for CI pipelines where interactive phase-by-phase
    guidance is not needed.

    Justification: The interactive workflow requires an LLM to call tools
    in sequence. For CI, we need a single entry point that runs everything
    and produces a report.

    Args:
        directory: Root directory of the project to audit.

    Returns:
        Markdown summary of the full audit.

    Side effects: Populates all module-level state (context, inventory,
    findings, scores). Does not export to .lacuna/ - call export_audit_report
    separately if needed.
    """
    from lacuna_mcp_server.tools.ci_auditor import _audit_ci_config
    from lacuna_mcp_server.tools.coverage_analyzer import _build_static_test_map
    from lacuna_mcp_server.tools.gap_detector import _detect_gaps, _findings
    from lacuna_mcp_server.tools.local_gate_auditor import _audit_local_gates
    from lacuna_mcp_server.tools.project_context import _detect_project_stack, _set_project_context
    from lacuna_mcp_server.tools.test_inventory import _run_inventory_scan

    lines = ["# Full Audit Report", ""]

    # Phase 1: Detect and set project context
    detection = _detect_project_stack(directory)
    lines.append("## Phase 1: Project Context")
    lines.append(detection)
    lines.append("")

    # Auto-set context from detection (best effort)
    _set_project_context(description=f"Auto-audit of {directory}", repo_root=directory)

    # Phase 2: Inventory scan
    scan_result = _run_inventory_scan(directory)
    lines.append("## Phase 2: Inventory")
    lines.append(scan_result)
    lines.append("")

    # Phase 3: Static mapping
    map_result = _build_static_test_map()
    lines.append("## Phase 3: Test-to-Code Mapping")
    lines.append(map_result)
    lines.append("")

    # Phase 4: Coverage. Load the repo's own report (coverage.xml, lcov.info
    # or coverage.json) keyed by inventory path, so gap detection can use
    # real coverage instead of names alone (LCN-9 items 8-9).
    from lacuna_mcp_server.tools.coverage_analyzer import _load_repo_coverage
    from lacuna_mcp_server.tools.test_inventory import _source_entries

    coverage_result = _load_repo_coverage(directory, [se.file_path for se in _source_entries.values()])
    lines.append("## Phase 4: Coverage")
    lines.append(coverage_result)
    lines.append("")

    # Phase 5: Gap detection
    gap_result = _detect_gaps()
    lines.append("## Phase 5: Gap Detection")
    lines.append(gap_result)
    lines.append("")

    # Phase 5b: Test-code checks (no assertion, fixed sleep, live HTTP) with
    # ast, so `lacuna scan --file <test>` gives the hints the Kiro Rails
    # save hook promises (LCN-9 item 12).
    from lacuna_mcp_server.tools.test_code_checks import _check_test_code
    from lacuna_mcp_server.tools.test_inventory import _test_entries

    _check_test_code(directory, [te.file_path for te in _test_entries.values()])

    # Phase 7: CI audit (hosted workflow files only). The local gate audit
    # is added later by the scan contract; this is the existing Phase 7.
    ci_result = _audit_ci_config(directory)
    lines.append("## Phase 7: CI Audit")
    lines.append(ci_result)
    lines.append("")

    # Phase 7b: Local gate audit (Makefile, shell scripts, hooks, fixtures,
    # tsconfig). Runs locally because these gates never reach hosted CI.
    local_gate_result = _audit_local_gates(directory)
    lines.append("## Phase 7b: Local Gate Audit")
    lines.append(local_gate_result)
    lines.append("")

    # Phase 8: Ranking. R-QPS v2 impact x likelihood over every store (gap,
    # CI, local gate), replacing the v1 weighted scorer (LCN-15, ADR-001).
    from pathlib import Path

    from lacuna_mcp_server.scan import collect_findings
    from lacuna_mcp_server.tools.ranking import rank_findings, rank_key

    ranked = collect_findings()
    lines.append("## Phase 8: Ranking")
    if ranked:
        rank_findings(ranked, Path(directory))
        for f in sorted(ranked, key=rank_key):
            lines.append(f"- **{f.id}** [{f.tier}] {f.title} (exposure: {f.exposure})")
    else:
        lines.append("No findings to rank.")

    lines.append("")
    lines.append("---")
    lines.append(f"Audit complete. {len(_findings)} finding(s).")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register step orchestrator tools with the MCP server.

    Exposes four navigation tools: phase status, advance, guidance, and
    progress. These are the "navigation" tools the LLM uses to move
    through the audit workflow.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 4 tool handlers on the provided MCP server.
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

    @mcp.tool()
    async def execute_full_audit(ctx: Context, directory: str = ".") -> str:
        """Run all audit phases end-to-end in a single call.

        Designed for CI pipelines. Detects project stack, scans inventory,
        maps tests to code, detects gaps, and ranks findings. Returns a
        complete audit summary. For interactive use, prefer the phase-by-phase
        workflow with get_test_gap_audit_plan instead.
        """
        return _execute_full_audit(directory=directory)

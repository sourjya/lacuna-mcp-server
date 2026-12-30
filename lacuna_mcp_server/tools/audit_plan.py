"""Master audit plan generation tool.

This module is the entry point for the entire Lacuna audit workflow. It sits at
the top of the tool hierarchy - the LLM calls this first to receive a phased
plan that references every other tool module in the correct execution order.

Architecture role: This is the "table of contents" for the audit. It does not
perform analysis itself; instead it returns a markdown plan that teaches the LLM
which tools to call and in what sequence across all 8 audit phases. Every other
tool module (project_context, test_inventory, coverage_analyzer, gap_detector,
deep_checks, ci_auditor, ranking, remediation_planner) is referenced here.

Key design decisions:
- The plan is generated dynamically (not a static string) so it can include
  runtime context like whether code was detected in the target directory.
  This avoids the LLM proceeding with a plan when there is nothing to audit.
- The plan is a single large markdown string rather than structured data because
  the consumer is an LLM that reasons better over natural language instructions.

Internal flow: detect_code_in_directory -> interpolate into markdown template -> return.

See also: docs/architecture/master-spec.md section 6.1
See also: step_orchestrator.py for phase-by-phase navigation (follow_audit_plan)
"""

from __future__ import annotations

from lacuna_mcp_server.utils.file_utils import detect_code_in_directory
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP


def _get_test_gap_audit_plan(directory: str = ".") -> str:
    """Generate the full phased audit plan.

    This exists as a standalone function (not just inline in the MCP handler)
    so it can be unit-tested without spinning up the MCP server.

    Detects code in the target directory and returns a comprehensive
    markdown plan covering all 8 phases with tool call sequences.

    Args:
        directory: Target directory to audit. Defaults to current working
            directory. Passed to detect_code_in_directory for the code check.

    Returns:
        Markdown-formatted audit plan string. Always returns a valid plan
        even when no code is detected - the plan includes a note about it
        so the LLM can decide whether to proceed.

    Side effects:
        Calls detect_code_in_directory which performs filesystem I/O to
        scan the target directory for recognized source file extensions.
    """
    # Check for code presence upfront so the plan can warn the LLM if the
    # directory appears empty - prevents wasted effort on subsequent phases.
    has_code = detect_code_in_directory(directory)
    code_note = f"Code detected in `{directory}`." if has_code else f"No code files found in `{directory}`."

    return f"""# Lacuna Test Gap Audit Plan

{code_note}

## Getting Started

1. Call `detect_project_stack` to auto-detect your project's languages, test runners, and CI
2. Review the results and call `set_project_context` to confirm
3. Call `validate_project_context_completeness` to verify readiness
4. Follow the phases below in order, or call `follow_audit_plan` for step-by-step guidance

---

## Phase 1: Project Context & Scope Lock
**Tools**: `detect_project_stack`, `set_project_context`, `get_project_context`, `validate_project_context_completeness`

Set up the project scope: languages, test runners, CI system, paths to include/exclude.

## Phase 2: Test & Source Inventory
**Tools**: `run_inventory_scan`, `add_test_entry`, `add_source_entry`,
`list_test_entries`, `list_source_entries`, `get_inventory_summary`

Discover and classify all source files, test files, CI configs, and coverage artifacts.

## Phase 3: Static Test-to-Code Mapping
**Tools**: `build_static_test_map`

Map test files to source files using naming conventions. Identify unmapped source code.

## Phase 4: Dynamic Coverage Analysis
**Tools**: `ingest_coverage_report`, `get_coverage_summary`, `list_uncovered_files`, `list_weakly_covered_files`

Parse coverage reports (Cobertura XML, LCOV) and identify coverage gaps.

## Phase 5: Gap Detection & Classification
**Tools**: `detect_gaps`, `add_finding`, `list_findings`, `get_finding`, `update_finding`

Apply R-QPS framework to classify all testing gaps with evidence and confidence levels.

## Phase 6: Targeted Deep Checks
**Tools**: `analyze_mutation_gaps`, `analyze_flakiness`, `analyze_performance_gaps`,
`analyze_fuzz_property_gaps`, `analyze_data_env_isolation`

Run expensive analysis where ROI justifies it: mutation, flakiness, performance, fuzz, isolation.

## Phase 7: CI Orchestration Audit
**Tools**: `audit_ci_config`, `list_ci_findings`, `get_ci_summary`

Audit CI configuration for testing issues: matrix, artifacts and coverage, in CI files that run tests.

## Phase 8: Scoring, Remediation & Output
**Tools**: `generate_remediation_plan`,
`generate_test_templates`, `generate_pr_checklist`, `export_audit_report`

Findings are already ranked NOW/NEXT/CHECK/LATER by the scan (R-QPS v2).
Generate the prioritized remediation plan and export reports.

---

## Navigation Tools

- `get_audit_progress` - See overall progress across all phases
- `get_current_phase_status` - Current phase and completion percentages
- `advance_phase` - Move to the next phase
- `follow_audit_plan` - Get detailed guidance for any phase
- `list_data_models` / `get_data_model_types` - Look up valid enum values
"""


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register audit plan tool with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules.
    This module registers a single tool since the audit plan is one
    cohesive artifact.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers the get_test_gap_audit_plan tool on the server.
    """

    @mcp.tool()
    async def get_test_gap_audit_plan(ctx: Context, directory: str = ".") -> str:
        """Get the full phased audit plan for testing gap analysis.

        This is the entry point for the audit. Returns a comprehensive plan
        covering all 8 phases with specific tool calls for each step.
        Detects code in the target directory automatically.
        """
        return _get_test_gap_audit_plan(directory=directory)

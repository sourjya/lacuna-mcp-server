"""Lacuna MCP Server - core server module.

Entry point for the MCP server that audits codebases for testing gaps.
Creates the FastMCP instance, registers all tool modules via the
register_tools(mcp) pattern, validates instructions against the tool
registry, and runs the stdio transport.

Architecture mirrors threat-modeling-mcp-server: each tool module in
tools/ exports a register_tools(mcp) function. This module imports them
all and wires them up at startup.

See also: docs/architecture/master-spec.md for full system design.
"""

import os
import sys
from types import ModuleType

from loguru import logger
from mcp.server.fastmcp import FastMCP

from lacuna_mcp_server import core_tools
from lacuna_mcp_server.tools import apply_mode as apply_mode_mod
from lacuna_mcp_server.tools import ast_analyzer as ast_analyzer_mod
from lacuna_mcp_server.tools import audit_plan as audit_plan_mod
from lacuna_mcp_server.tools import ci_auditor as ci_auditor_mod
from lacuna_mcp_server.tools import coverage_analyzer as coverage_analyzer_mod
from lacuna_mcp_server.tools import data_model_types as data_model_types_mod
from lacuna_mcp_server.tools import deep_checks as deep_checks_mod
from lacuna_mcp_server.tools import diff_between_runs as diff_runs_mod
from lacuna_mcp_server.tools import gap_detector as gap_detector_mod
from lacuna_mcp_server.tools import local_gate_auditor as local_gate_auditor_mod
from lacuna_mcp_server.tools import project_context as project_context_mod
from lacuna_mcp_server.tools import remediation_planner as remediation_planner_mod
from lacuna_mcp_server.tools import scoring_engine as scoring_engine_mod
from lacuna_mcp_server.tools import step_orchestrator as step_orchestrator_mod
from lacuna_mcp_server.tools import suggest_mode as suggest_mode_mod
from lacuna_mcp_server.tools import test_inventory as test_inventory_mod
from lacuna_mcp_server.utils import comprehensive_exporter as exporter_mod
from lacuna_mcp_server.validation.instruction_validator import (
    validate_instructions_against_tools,
)

# ──────────────────────────────────────────────
# Logging - stderr only, stdout is JSON-RPC
# ──────────────────────────────────────────────

logger.remove()
logger.add(sys.stderr, level=os.getenv("FASTMCP_LOG_LEVEL", "WARNING"))

# ──────────────────────────────────────────────
# Server instructions - shown to the LLM
# ──────────────────────────────────────────────

SERVER_INSTRUCTIONS = """
# Lacuna MCP Server

This server provides tools for auditing test quality and identifying testing gaps.
Lacuna: "a gap or missing piece" - finds what's missing in your test suite.

## Usage

Use `get_test_gap_audit_plan` to start a guided audit, or call individual phase tools.

## Core Profile (default)

Set LACUNA_PROFILE=core (the default) for these seven tools. Set
LACUNA_PROFILE=full for the complete guided-audit surface below.

- `scan` - Run detectors (gaps, ci, local_gates) over a scope
- `summary` - Counts by gap type, tier and module in under 40 lines
- `list_findings` - List findings from every detector
- `get_finding` - Show one finding's rule, fingerprint, location, why and fix
- `explain_rule` - Explain a rule ID with its why and concrete fix
- `impact_questions` - Guided questions to confirm impact levels in .lacuna/impact.json
- `record_impact_answer` - Save the person's answer for one area (agents never answer)

## Master Plan

- `get_test_gap_audit_plan` - Full phased audit plan with tool sequences

## Phase 1: Project Context

- `set_project_context` - Set project description, languages, test runners, CI, scope
- `get_project_context` - View current project context
- `detect_project_stack` - Auto-detect languages, test runners, CI from repo files
- `validate_project_context_completeness` - Check required fields before Phase 2
- `clear_project_context` - Reset project context to defaults

## Workflow Navigation

- `get_current_phase_status` - See current phase and completion percentages
- `advance_phase` - Move to the next audit phase
- `follow_audit_plan` - Get guidance for current or specific phase
- `get_audit_progress` - Visual progress report of all 8 phases
- `execute_full_audit` - Run all phases end-to-end (for CI pipelines)

## Data Model Lookups

- `list_data_models` - List all models with enum types
- `get_data_model_types` - Get valid enum values for a model

## Phase 2: Test & Source Inventory

- `run_inventory_scan` - Discover source files, test files, CI configs, coverage artifacts
- `add_test_entry` - Manually add a test entry
- `add_source_entry` - Manually add a source file entry
- `list_test_entries` - List test entries, filter by level or size
- `list_source_entries` - List source entries, filter by language
- `get_inventory_summary` - Aggregate inventory statistics
- `clear_inventory` - Reset inventory to empty

## Phase 3-4: Coverage Analysis

- `ingest_coverage_report` - Parse Cobertura XML or LCOV coverage report
- `build_static_test_map` - Map tests to source files via naming conventions
- `get_coverage_summary` - Per-file coverage statistics
- `list_uncovered_files` - Files below a coverage threshold
- `list_weakly_covered_files` - High line coverage but low branch coverage
- `ingest_per_test_coverage` - Parse coverage.py JSON with per-test contexts
- `get_tests_covering_file` - Which tests cover a specific file
- `list_incidentally_covered_files` - Files covered only as side effects
- `get_per_test_coverage_instructions` - How to generate per-test coverage data
- `clear_coverage_data` - Reset coverage data

## Phase 5: Gap Detection

- `detect_gaps` - Auto-detect testing gaps from inventory and coverage
- `add_finding` - Manually add a finding
- `get_finding` - Get finding details
- `update_finding` - Update finding fields
- `delete_finding` - Delete a finding
- `list_findings` - List findings with filters
- `clear_findings` - Reset all findings

## AST Analysis (optional - requires `ast` extras)

- `classify_test_by_ast` - Classify test size/level by import analysis
- `build_ast_test_map` - Map tests to source via import resolution
- `detect_test_anti_patterns` - Find sleeps, real HTTP, subprocess in tests
- `run_semgrep_rules` - Run bundled Semgrep rules against test files

## Phase 8: Scoring

- `score_all_findings` - Apply priority scoring formula to all findings
- `get_scoring_weights` - View current scoring weights
- `set_scoring_weights` - Set custom scoring weights (must sum to 1.0)
- `add_modifier_to_finding` - Add a context-aware priority modifier (+/-0.5) to a finding
- `remove_modifier_from_finding` - Remove a previously applied modifier from a finding
- `list_priority_modifiers` - List available modifiers and their values

## Phase 6: Deep Checks

- `analyze_mutation_gaps` - Find high-value code needing mutation testing
- `analyze_flakiness` - Detect flaky test indicators
- `analyze_performance_gaps` - Find code missing benchmarks
- `analyze_fuzz_property_gaps` - Find parser/input code missing fuzz tests
- `analyze_data_env_isolation` - Check test data/environment isolation
- `get_mutation_testing_commands` - Get language-specific mutation testing commands
- `get_benchmark_commands` - Get language-specific performance benchmark commands
- `get_fuzz_testing_commands` - Get language-specific fuzz/property testing guidance
- `get_flakiness_fix_guidance` - Get root-cause-specific flakiness remediation advice

## Phase 7: CI Audit

- `audit_ci_config` - Analyze CI configuration for testing issues
- `lint_ci_config` - Run external CI linters (actionlint, glab, circleci)
- `list_ci_findings` - List CI-specific findings
- `get_ci_summary` - CI audit summary

## Local Gate Audit

- `audit_local_gates` - Check Makefile, shell, git hook, .ci-config, fixture and tsconfig gates
- `list_local_gate_findings` - List local gate findings
- `get_local_gate_summary` - Local gate audit summary

## Phase 8: Remediation

- `generate_remediation_plan` - Prioritized NOW/NEXT/LATER remediation plan
- `generate_test_templates` - Test skeletons for top findings
- `generate_pr_checklist` - PR checklist from findings
- `add_assumption` - Document an audit assumption
- `list_assumptions` - List all assumptions

## Export

- `export_audit_report` - Export JSON + Markdown report to .lacuna/
- `export_findings_json` - Export findings-only JSON for CI diffing

## Suggest Mode (no file writes)

- `suggest_test_skeleton` - Draft a test skeleton for a finding
- `suggest_fixture_design` - Draft fixture/setup code for a finding
- `suggest_ci_improvements` - Draft CI config improvements with YAML snippets

## Apply Mode (writes files - requires audit_mode = apply)

- `get_apply_plan` - Preview what will be written before executing
- `apply_test_skeleton` - Write a test skeleton file for a finding

## Run Comparison

- `load_previous_findings` - Load findings from a previous run for diffing
- `compare_runs` - Delta report: new, resolved, and persisting findings
- `load_run_history` - Load multiple runs for trend analysis
- `get_trend_report` - Trend report: velocity, distribution, persistent findings
"""

SERVER_DEPENDENCIES = ["pydantic"]

# ──────────────────────────────────────────────
# Server instance
# ──────────────────────────────────────────────

mcp: FastMCP = FastMCP(
    "lacuna-mcp-server",
    instructions=SERVER_INSTRUCTIONS,
    dependencies=SERVER_DEPENDENCIES,
)

# ──────────────────────────────────────────────
# Tool module registration
# ──────────────────────────────────────────────

# Each tool module exports register_tools(mcp). Add modules here as they
# are built in subsequent specs. Order doesn't matter for registration.
TOOL_MODULES: list[ModuleType] = [
    project_context_mod,
    step_orchestrator_mod,
    data_model_types_mod,
    test_inventory_mod,
    coverage_analyzer_mod,
    gap_detector_mod,
    scoring_engine_mod,
    deep_checks_mod,
    ci_auditor_mod,
    local_gate_auditor_mod,
    remediation_planner_mod,
    exporter_mod,
    audit_plan_mod,
    suggest_mode_mod,
    apply_mode_mod,
    diff_runs_mod,
    ast_analyzer_mod,
]

# LACUNA_PROFILE selects the tool surface. Core is the default because 76
# tool descriptions overwhelm an agent before it starts; full keeps the
# complete guided-audit surface for interactive use.
PROFILE = os.getenv("LACUNA_PROFILE", "core").strip().lower()
if PROFILE not in {"core", "full"}:
    logger.warning("Unknown LACUNA_PROFILE={profile}; using core", profile=PROFILE)
    PROFILE = "core"

if PROFILE == "core":
    core_tools.register_tools(mcp)
else:
    for module in TOOL_MODULES:
        module.register_tools(mcp)  # type: ignore[attr-defined]

# ──────────────────────────────────────────────
# Startup validation
# ──────────────────────────────────────────────


def _validate_server() -> None:
    """Validate that all registered tools are documented in SERVER_INSTRUCTIONS.

    Runs at import time so drift is caught immediately during development.
    Logs warnings rather than raising - a missing doc shouldn't crash the server.
    """
    missing = validate_instructions_against_tools(SERVER_INSTRUCTIONS, mcp)
    if missing:
        logger.warning(
            "Tools missing from SERVER_INSTRUCTIONS: {tools}",
            tools=", ".join(missing),
        )


_validate_server()


# ──────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────


def main() -> None:
    """Run the Lacuna MCP server via stdio transport.

    Called by the `lacuna-mcp-server` console script defined in pyproject.toml.
    """
    logger.info("Starting Lacuna MCP Server")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

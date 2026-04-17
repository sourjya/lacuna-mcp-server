"""Aggregate state from all tool modules for progress detection.

Used by the step orchestrator to auto-detect phase completion without
requiring explicit "mark complete" calls. Each phase's data source is
checked via lazy imports to avoid circular dependencies and to handle
modules that don't exist yet (future specs).

Architecture role: This module sits between the tool modules (which own
their own global state dicts) and the step_orchestrator (which needs to
know how much work has been done in each phase). It acts as a read-only
aggregation layer - it never mutates state, only reads counts and flags
from each tool module's globals. The step_orchestrator calls
get_state_summary() to compute phase completion percentages.

Key design decisions:
- All imports are deferred (inside each _collect_* function) to break
  circular dependency chains. Tool modules may import from utils/ during
  their own initialization, so importing them at module level here would
  create import cycles.
- Each collector returns a dict of primitive values (ints, bools) rather
  than rich objects. This keeps the interface simple and avoids coupling
  the orchestrator to specific model types.
- Collectors for phases that aren't implemented yet still exist and
  return zero counts. This lets the orchestrator check all phases
  uniformly without try/except or feature flags.

Internal flow:
1. get_state_summary() calls each _collect_* function.
2. Each _collect_* does a deferred import of the relevant tool module.
3. It reads the module's global state (e.g., _findings dict) and returns
   counts/flags.
4. The step_orchestrator uses these counts to compute completion %.

See also: tools/step_orchestrator.py for phase completion logic.
See also: Each tool module's module-level state variables for the data
    being aggregated here.
"""

from __future__ import annotations

from typing import Any


def get_state_summary() -> dict[str, Any]:
    """Collect counts and flags from all tool modules.

    Returns a dict with keys for each phase's data source. Modules not
    yet implemented return zero counts so the orchestrator can check
    them without errors.

    Justification: The step_orchestrator needs a single call to get a
    snapshot of all phase progress. Without this aggregator, the
    orchestrator would need to import every tool module directly and
    know the internal structure of each module's state - violating
    separation of concerns.

    Returns:
        Dict with keys: project_context, inventory, coverage, findings,
        deep_checks, ci_findings, remediation. Each value is a dict of
        counts/flags relevant to that phase. Zero counts indicate the
        phase hasn't started or the module isn't implemented yet.
    """
    return {
        "project_context": _collect_project_context(),
        "inventory": _collect_inventory(),
        "coverage": _collect_coverage(),
        "findings": _collect_findings(),
        "deep_checks": _collect_deep_checks(),
        "ci_findings": _collect_ci_findings(),
        "remediation": _collect_remediation(),
    }


def _collect_project_context() -> dict[str, Any]:
    """Collect Phase 1 state from project_context module.

    Checks whether description and languages are set, which are the
    minimum fields for Phase 1 completion.

    Justification: Phase 1 (Project Context & Scope Lock) is considered
    complete when the project has a description and at least one detected
    language. CI system detection is optional but tracked for completeness.

    Returns:
        Dict with has_description (bool), language_count (int),
        runner_count (int), has_ci (bool).

    See also: tools/project_context.py for _project_context global state.
    """
    # Deferred import to avoid circular dependency - project_context
    # imports from utils/ during its own module initialization.
    from lacuna_mcp_server.tools.project_context import _project_context

    return {
        "has_description": bool(_project_context.description),
        "language_count": len(_project_context.languages),
        "runner_count": len(_project_context.test_runners),
        "has_ci": _project_context.ci_system is not None,
    }


# ──────────────────────────────────────────────
# Phase 2-8 collectors
# Each uses deferred imports for the same circular-dependency reason
# as _collect_project_context above.
# ──────────────────────────────────────────────


def _collect_inventory() -> dict[str, int]:
    """Collect Phase 2 state from test_inventory module.

    Justification: Phase 2 (Test & Source Inventory) tracks how many
    source files and test files have been catalogued. Both counts must
    be non-zero for the phase to be considered started.

    Returns:
        Dict with source_count and test_count (both int).

    See also: tools/test_inventory.py for _source_entries and _test_entries.
    """
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    return {"source_count": len(_source_entries), "test_count": len(_test_entries)}


def _collect_coverage() -> dict[str, int]:
    """Collect Phase 3-4 state from coverage_analyzer module.

    Justification: Phases 3 (Static Mapping) and 4 (Dynamic Coverage)
    share the coverage_analyzer module. mapping_count tracks static
    test-to-source mappings; coverage_files tracks parsed coverage
    report files. Both are needed for full phase completion.

    Returns:
        Dict with mapping_count and coverage_files (both int).

    See also: tools/coverage_analyzer.py for _test_to_source_map and
        _file_coverages.
    """
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages, _test_to_source_map

    return {"mapping_count": len(_test_to_source_map), "coverage_files": len(_file_coverages)}


def _collect_findings() -> dict[str, int]:
    """Collect Phase 5 state from gap_detector module.

    Justification: Phase 5 (Gap Detection) produces findings - the core
    output of the audit. A non-zero count means the gap detector has run.

    Returns:
        Dict with count (int) of total findings.

    See also: tools/gap_detector.py for _findings dict.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    return {"count": len(_findings)}


def _collect_deep_checks() -> dict[str, int]:
    """Collect Phase 6 state from deep_checks module.

    Justification: Phase 6 (Deep Checks) runs mutation, flakiness, and
    performance analysis. Findings from deep checks are stored separately
    from Phase 5 gap findings.

    Returns:
        Dict with count (int) of deep check findings.

    See also: tools/deep_checks.py for _deep_check_findings dict.
    """
    from lacuna_mcp_server.tools.deep_checks import _deep_check_findings

    return {"count": len(_deep_check_findings)}


def _collect_ci_findings() -> dict[str, int]:
    """Collect Phase 7 state from ci_auditor module.

    Justification: Phase 7 (CI Audit) analyzes CI pipeline configuration
    for testing gaps. CI findings are stored separately from code-level
    findings.

    Returns:
        Dict with count (int) of CI-related findings.

    See also: tools/ci_auditor.py for _ci_findings dict.
    """
    from lacuna_mcp_server.tools.ci_auditor import _ci_findings

    return {"count": len(_ci_findings)}


def _collect_remediation() -> dict[str, int]:
    """Collect Phase 8 state from remediation_planner module.

    Justification: Phase 8 (Scoring & Remediation) is considered started
    when findings have been scored (priority_score > 0). This reuses the
    gap_detector's _findings dict because scoring_engine updates findings
    in place rather than creating separate scored objects.

    Returns:
        Dict with count (int) of findings that have been scored.

    See also: tools/gap_detector.py for _findings dict.
    See also: tools/scoring_engine.py which sets priority_score on findings.
    """
    # Reads from gap_detector, not remediation_planner, because the
    # scoring_engine updates priority_score directly on Finding objects
    # in the _findings dict. A scored finding has priority_score > 0.
    from lacuna_mcp_server.tools.gap_detector import _findings

    scored = sum(1 for f in _findings.values() if f.priority_score > 0)
    return {"count": scored}

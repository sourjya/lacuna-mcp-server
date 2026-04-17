"""Aggregate state from all tool modules for progress detection.

Used by the step orchestrator to auto-detect phase completion without
requiring explicit "mark complete" calls. Each phase's data source is
checked via lazy imports to avoid circular dependencies and to handle
modules that don't exist yet (future specs).

See also: tools/step_orchestrator.py for phase completion logic.
"""

from __future__ import annotations

from typing import Any


def get_state_summary() -> dict[str, Any]:
    """Collect counts and flags from all tool modules.

    Returns a dict with keys for each phase's data source. Modules not
    yet implemented return zero counts so the orchestrator can check
    them without errors.

    Returns:
        Dict with keys: project_context, inventory, coverage, findings,
        deep_checks, ci_findings, remediation. Each value is a dict of
        counts/flags relevant to that phase.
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
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    return {
        "has_description": bool(_project_context.description),
        "language_count": len(_project_context.languages),
        "runner_count": len(_project_context.test_runners),
        "has_ci": _project_context.ci_system is not None,
    }


# ──────────────────────────────────────────────
# Placeholder collectors for future specs
# Return zero counts until the modules are built.
# ──────────────────────────────────────────────


def _collect_inventory() -> dict[str, int]:
    """Collect Phase 2 state from test_inventory module."""
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    return {"source_count": len(_source_entries), "test_count": len(_test_entries)}


def _collect_coverage() -> dict[str, int]:
    """Collect Phase 3-4 state from coverage_analyzer module."""
    from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages, _test_to_source_map

    return {"mapping_count": len(_test_to_source_map), "coverage_files": len(_file_coverages)}


def _collect_findings() -> dict[str, int]:
    """Collect Phase 5 state from gap_detector module."""
    from lacuna_mcp_server.tools.gap_detector import _findings

    return {"count": len(_findings)}


def _collect_deep_checks() -> dict[str, int]:
    """Collect Phase 6 state from deep_checks module."""
    from lacuna_mcp_server.tools.deep_checks import _deep_check_findings

    return {"count": len(_deep_check_findings)}


def _collect_ci_findings() -> dict[str, int]:
    """Collect Phase 7 state from ci_auditor module."""
    from lacuna_mcp_server.tools.ci_auditor import _ci_findings

    return {"count": len(_ci_findings)}


def _collect_remediation() -> dict[str, int]:
    """Collect Phase 8 state from remediation_planner module."""
    from lacuna_mcp_server.tools.gap_detector import _findings

    scored = sum(1 for f in _findings.values() if f.priority_score > 0)
    return {"count": scored}

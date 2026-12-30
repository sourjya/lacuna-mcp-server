"""Root test configuration and shared fixtures.

Provides a global autouse fixture that resets all module-level state
before and after each test, ensuring test isolation without requiring
each test file to import and call individual clear functions.
"""

import os

import pytest

# The default production profile is core (five tools). The existing suite
# exercises the full guided-audit surface, so pin it here before any test
# module imports lacuna_mcp_server.server. Profile-specific tests use a
# subprocess with their own LACUNA_PROFILE.
os.environ.setdefault("LACUNA_PROFILE", "full")


def _clear_all_state() -> None:
    """Reset all module-level state across the entire server.

    Calls every module's clear/reset function via deferred imports.
    Used by the autouse fixture and available for explicit calls in
    tests that need mid-test resets.
    """
    from lacuna_mcp_server.tools.ci_auditor import _clear_ci_findings
    from lacuna_mcp_server.tools.coverage_analyzer import _clear_coverage_data
    from lacuna_mcp_server.tools.deep_checks import _clear_deep_checks
    from lacuna_mcp_server.tools.diff_between_runs import _clear_previous_findings
    from lacuna_mcp_server.tools.gap_detector import _clear_findings
    from lacuna_mcp_server.tools.local_gate_auditor import _clear_local_gate_findings
    from lacuna_mcp_server.tools.project_context import _clear_project_context
    from lacuna_mcp_server.tools.remediation_planner import _clear_remediation
    from lacuna_mcp_server.tools.step_orchestrator import _reset_orchestrator
    from lacuna_mcp_server.tools.suggest_mode import _clear_suggestions
    from lacuna_mcp_server.tools.test_inventory import _clear_inventory

    _clear_project_context()
    _clear_inventory()
    _clear_coverage_data()
    _clear_findings()
    _clear_deep_checks()
    _clear_ci_findings()
    _clear_local_gate_findings()
    _clear_remediation()
    _clear_previous_findings()
    _clear_suggestions()
    _reset_orchestrator()


@pytest.fixture(autouse=True)
def _reset_all_state():
    """Reset all module-level state before and after each test.

    This global fixture ensures no state leaks between tests regardless
    of which modules a test touches. Individual test files no longer need
    their own _reset fixtures.
    """
    _clear_all_state()
    yield
    _clear_all_state()


def rank_gap_findings() -> None:
    """Rank every gap finding with R-QPS v2, as a scan would (LCN-15).

    Test setup helper that replaces the deleted v1 scorer call.
    Ranks against an empty temp directory: no impact file and no git
    history, so every finding gets the assumed levels and a real v2 tier.
    """
    import tempfile
    from pathlib import Path

    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.ranking import rank_findings

    with tempfile.TemporaryDirectory() as root:
        rank_findings(list(_findings.values()), Path(root))

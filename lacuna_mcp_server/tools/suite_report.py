"""Suite-level Quadrant and Pyramid lines for `lacuna scan` (R-QPS v2).

Architecture role: v1 put Quadrant and Pyramid tags on every finding, and
they were always empty. They describe a whole test suite, not one gap, so
ADR-001 (LCN-10 step 7) reports each once per repo. The scan prints both
lines to stderr next to the coverage status, so stdout's hints and JSON
formats stay unchanged.

Input is the InventorySummary the test inventory phase already builds
(test files per level, benchmark and fuzz files). No new scanning.

Limits, said in the lines themselves:
- Quadrant 3 (exploratory, usability) leaves no trace in a repo.
- Pyramid counts test files, not run time; there is no timing data in a
  static scan.

See also: docs/decisions/ADR-001-r-qps-v2.md, rules/registry.json pillars Q and P
"""

from __future__ import annotations

from lacuna_mcp_server.models.inventory_models import InventorySummary, TestLevel

# Pyramid order, narrow to broad. Levels not listed (other, regression) are
# still counted in the total but have no place on the pyramid.
_PYRAMID_ORDER: tuple[str, ...] = (
    TestLevel.UNIT.value,
    TestLevel.INTEGRATION.value,
    TestLevel.E2E.value,
    TestLevel.SMOKE.value,
    TestLevel.PERFORMANCE.value,
    TestLevel.FUZZ.value,
    TestLevel.PROPERTY.value,
)


def _suite_lines(summary: InventorySummary) -> tuple[str, str]:
    """Build the Quadrant line and the Pyramid line for one repo.

    Args:
        summary: The inventory summary for the scanned repo.

    Returns:
        (quadrant_line, pyramid_line), each a single line starting with
        "quadrant: " or "pyramid: ".
    """
    levels = summary.tests_by_level

    def count(*names: str) -> int:
        return sum(levels.get(name, 0) for name in names)

    # Benchmark and fuzz files are found by path even when they sit outside a
    # test folder, so they count toward Q4 alongside the level counts.
    kinds = [
        ("unit or integration (Q1)", count("unit", "integration")),
        ("end-to-end (Q2)", count("e2e", "smoke")),
        ("performance (Q4)", count("performance") + len(summary.benchmark_files)),
        ("fuzz or property (Q4)", count("fuzz", "property") + len(summary.fuzz_targets)),
    ]
    quadrant = "quadrant: " + "; ".join(f"{name}: {n or 'none'}" for name, n in kinds)
    quadrant += "; Q3 (exploratory, usability) cannot be seen in a repo"

    total = sum(levels.values())
    if not total:
        return quadrant, "pyramid: no test files found"
    parts = [f"{name} {levels[name]} ({levels[name] * 100 // total}%)" for name in _PYRAMID_ORDER if levels.get(name)]
    pyramid = f"pyramid: {total} test files: " + ", ".join(parts)
    # The one shape worth a warning: more broad tests than narrow ones.
    if count("e2e", "smoke") > count("unit"):
        pyramid += "; top-heavy: more end-to-end than unit test files"
    pyramid += "; counts files, not run time"
    return quadrant, pyramid

"""Coverage data models for Phases 3-4 of the audit workflow.

Defines the FileCoverage dataclass that holds per-file coverage data
extracted from Cobertura XML and LCOV reports. Populated by
tools/coverage_analyzer.py.

See also: docs/architecture/master-spec.md section 5
"""

from dataclasses import dataclass


@dataclass
class FileCoverage:
    """Per-file coverage data extracted from coverage reports.

    line_rate and branch_rate are 0.0-1.0. branch_rate is -1.0
    when branch data is not available (e.g. LCOV without BRDA lines).
    This sentinel value (-1.0) is used instead of None to keep the
    dataclass simple and avoid Optional checks everywhere.
    """

    file_path: str
    line_rate: float
    branch_rate: float = -1.0
    lines_covered: int = 0
    lines_total: int = 0
    branches_covered: int = 0
    branches_total: int = 0
    # Line numbers the report lists as executable but never run, sorted.
    # Read by the changed-untested check (ADR-001 step 8) to join git diff to
    # coverage. Empty when the report gives no per-line data.
    missed_lines: tuple[int, ...] = ()

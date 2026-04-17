"""Coverage analyzer tools for Phases 3-4 of the audit workflow.

Parses Cobertura XML and LCOV coverage reports, builds static
test-to-code mappings via naming conventions, and provides query
tools for coverage summary, uncovered files, and weakly-covered files.

Uses stdlib xml.etree for XML parsing - no external dependencies.

Global state: _file_coverages, _test_to_source_map, _source_to_test_map.
Reset via _clear_coverage_data().

See also: docs/architecture/master-spec.md section 6.4
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

# ──────────────────────────────────────────────
# Data structures
# ──────────────────────────────────────────────


@dataclass
class FileCoverage:
    """Per-file coverage data extracted from coverage reports.

    line_rate and branch_rate are 0.0-1.0. branch_rate is -1.0
    when branch data is not available (e.g. LCOV without BRDA).
    """

    file_path: str
    line_rate: float
    branch_rate: float = -1.0
    lines_covered: int = 0
    lines_total: int = 0
    branches_covered: int = 0
    branches_total: int = 0


# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

_file_coverages: dict[str, FileCoverage] = {}
_test_to_source_map: dict[str, list[str]] = {}
_source_to_test_map: dict[str, list[str]] = {}

# ──────────────────────────────────────────────
# Parsers
# ──────────────────────────────────────────────


def _parse_cobertura_xml(content: str) -> list[FileCoverage]:
    """Parse Cobertura XML coverage report content.

    Extracts per-file line/branch rates and line hit counts from
    the standard Cobertura XML format produced by pytest-cov, Istanbul, etc.

    Args:
        content: Raw XML string.

    Returns:
        List of FileCoverage objects, one per <class> element.
    """
    root = ET.fromstring(content)
    results: list[FileCoverage] = []

    for cls in root.iter("class"):
        filename = cls.get("filename", "")
        line_rate = float(cls.get("line-rate", "0"))
        branch_rate = float(cls.get("branch-rate", "0"))

        lines = cls.findall(".//line")
        lines_total = len(lines)
        lines_covered = sum(1 for ln in lines if int(ln.get("hits", "0")) > 0)

        results.append(FileCoverage(
            file_path=filename,
            line_rate=line_rate,
            branch_rate=branch_rate,
            lines_covered=lines_covered,
            lines_total=lines_total,
        ))

    return results


def _parse_lcov(content: str) -> list[FileCoverage]:
    """Parse LCOV coverage report content.

    Extracts per-file line counts from the LCOV format produced by
    geninfo, Jest, Vitest, llvm-cov, etc.

    Args:
        content: Raw LCOV string.

    Returns:
        List of FileCoverage objects, one per SF: record.
    """
    results: list[FileCoverage] = []
    current_file: str | None = None
    lines_total = 0
    lines_covered = 0

    for line in content.splitlines():
        line = line.strip()
        if line.startswith("SF:"):
            current_file = line[3:]
            lines_total = 0
            lines_covered = 0
        elif line.startswith("LF:"):
            lines_total = int(line[3:])
        elif line.startswith("LH:"):
            lines_covered = int(line[3:])
        elif line == "end_of_record" and current_file:
            rate = lines_covered / lines_total if lines_total > 0 else 0.0
            results.append(FileCoverage(
                file_path=current_file,
                line_rate=rate,
                branch_rate=-1.0,
                lines_covered=lines_covered,
                lines_total=lines_total,
            ))
            current_file = None

    return results


# ──────────────────────────────────────────────
# Format detection
# ──────────────────────────────────────────────


def _detect_format(content: str) -> str | None:
    """Auto-detect coverage report format from content.

    Returns "cobertura" for XML, "lcov" for LCOV, None for unknown.
    """
    stripped = content.lstrip()
    if stripped.startswith("<?xml") or stripped.startswith("<coverage") or stripped.startswith("<"):
        return "cobertura"
    if stripped.startswith("TN:") or stripped.startswith("SF:"):
        return "lcov"
    # Check for LCOV patterns anywhere in first few lines
    for line in stripped.splitlines()[:5]:
        if re.match(r"^(TN:|SF:|DA:|LF:|LH:)", line.strip()):
            return "lcov"
    return None


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _ingest_coverage_report(file_path: str) -> str:
    """Parse a coverage report file and store the results.

    Auto-detects format from content. Supports Cobertura XML and LCOV.

    Args:
        file_path: Path to the coverage report file.

    Returns:
        Summary string or error message.
    """
    path = Path(file_path)
    if not path.exists():
        return f"Error: file not found: {file_path}"

    try:
        content = path.read_text(errors="ignore")
    except OSError as e:
        return f"Error reading file: {e}"

    fmt = _detect_format(content)
    if fmt == "cobertura":
        coverages = _parse_cobertura_xml(content)
    elif fmt == "lcov":
        coverages = _parse_lcov(content)
    else:
        return f"Error: unknown coverage format in {file_path}"

    for fc in coverages:
        _file_coverages[fc.file_path] = fc

    return f"Ingested {len(coverages)} file(s) from {path.name} ({fmt} format)."


def _build_static_test_map() -> str:
    """Build test-to-source mapping using naming conventions.

    Maps test files to source files by stripping test prefixes/suffixes
    and searching the inventory for matches.

    Returns:
        Markdown summary with mapping count and unmapped files.
    """
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    _test_to_source_map.clear()
    _source_to_test_map.clear()

    # Build a lookup of source file basenames to full paths
    source_by_stem: dict[str, list[str]] = {}
    for se in _source_entries.values():
        stem = Path(se.file_path).stem
        source_by_stem.setdefault(stem, []).append(se.file_path)

    mapped_count = 0
    for te in _test_entries.values():
        test_stem = Path(te.file_path).stem
        # Strip test_ prefix or _test suffix
        candidate = test_stem
        if candidate.startswith("test_"):
            candidate = candidate[5:]
        elif candidate.endswith("_test"):
            candidate = candidate[:-5]
        # JS/TS: strip .test or .spec from compound names
        candidate = re.sub(r"\.(test|spec)$", "", candidate)

        if candidate in source_by_stem:
            sources = source_by_stem[candidate]
            _test_to_source_map[te.file_path] = sources
            for src in sources:
                _source_to_test_map.setdefault(src, []).append(te.file_path)
            mapped_count += 1

    # Find unmapped source files
    all_source_paths = {se.file_path for se in _source_entries.values()}
    mapped_sources = set(_source_to_test_map.keys())
    unmapped = sorted(all_source_paths - mapped_sources)

    lines = [
        "# Static Test-to-Code Mapping",
        "",
        f"- **Mapped tests**: {mapped_count} / {len(_test_entries)}",
        f"- **Mapped sources**: {len(mapped_sources)} / {len(all_source_paths)}",
        f"- **Unmapped sources**: {len(unmapped)}",
    ]
    if unmapped:
        lines.append("")
        lines.append("## Unmapped Source Files")
        for path in unmapped:
            lines.append(f"- `{path}`")

    return "\n".join(lines)


def _get_coverage_summary() -> str:
    """Return per-file coverage stats as markdown.

    Returns:
        Markdown table of file coverages.
    """
    if not _file_coverages:
        return "No coverage data ingested."

    lines = [
        "# Coverage Summary", "",
        "| File | Line Rate | Branch Rate | Lines |",
        "|------|-----------|-------------|-------|",
    ]
    for fc in sorted(_file_coverages.values(), key=lambda x: x.file_path):
        br = f"{fc.branch_rate:.0%}" if fc.branch_rate >= 0 else "N/A"
        lines.append(f"| `{fc.file_path}` | {fc.line_rate:.0%} | {br} | {fc.lines_covered}/{fc.lines_total} |")

    return "\n".join(lines)


def _list_uncovered_files(threshold: float = 0.5) -> str:
    """List files with line coverage below threshold.

    Args:
        threshold: Line rate threshold (0.0-1.0). Files below this are listed.

    Returns:
        Markdown list of uncovered files.
    """
    below = [fc for fc in _file_coverages.values() if fc.line_rate < threshold]
    if not below:
        return f"No files below {threshold:.0%} line coverage."

    lines = [f"# Files Below {threshold:.0%} Line Coverage", ""]
    for fc in sorted(below, key=lambda x: x.line_rate):
        lines.append(f"- `{fc.file_path}` ({fc.line_rate:.0%})")
    return "\n".join(lines)


def _list_weakly_covered_files(
    line_threshold: float = 0.8,
    branch_threshold: float = 0.5,
) -> str:
    """List files with high line coverage but low branch coverage.

    These are files that look well-tested by line count but have
    poor branch/path coverage - a common false confidence indicator.

    Args:
        line_threshold: Minimum line rate to consider "high line coverage".
        branch_threshold: Maximum branch rate to consider "low branch coverage".

    Returns:
        Markdown list of weakly-covered files.
    """
    weak = [
        fc for fc in _file_coverages.values()
        if fc.line_rate >= line_threshold and 0 <= fc.branch_rate < branch_threshold
    ]
    if not weak:
        return "No weakly-covered files found."

    lines = [f"# Weakly Covered Files (line >= {line_threshold:.0%}, branch < {branch_threshold:.0%})", ""]
    for fc in sorted(weak, key=lambda x: x.branch_rate):
        lines.append(f"- `{fc.file_path}` (line: {fc.line_rate:.0%}, branch: {fc.branch_rate:.0%})")
    return "\n".join(lines)


def _clear_coverage_data() -> str:
    """Reset all coverage state.

    Returns:
        Confirmation string.
    """
    _file_coverages.clear()
    _test_to_source_map.clear()
    _source_to_test_map.clear()
    return "Coverage data cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register coverage analyzer tools with the MCP server.

    Args:
        mcp: The FastMCP server instance.
    """

    @mcp.tool()
    async def ingest_coverage_report(ctx: Context, file_path: str) -> str:
        """Parse a coverage report file (Cobertura XML or LCOV).

        Auto-detects format from file content. Stores per-file line and
        branch coverage data for use in gap detection.
        """
        return _ingest_coverage_report(file_path)

    @mcp.tool()
    async def build_static_test_map(ctx: Context) -> str:
        """Build a test-to-source file mapping using naming conventions.

        Maps test_foo.py to foo.py, foo.test.ts to foo.ts, etc.
        Reports unmapped source files that may lack test coverage.
        Requires inventory data from Phase 2.
        """
        return _build_static_test_map()

    @mcp.tool()
    async def get_coverage_summary(ctx: Context) -> str:
        """Get per-file coverage statistics as a markdown table.

        Shows line rate, branch rate, and line counts for each file
        with ingested coverage data.
        """
        return _get_coverage_summary()

    @mcp.tool()
    async def list_uncovered_files(ctx: Context, threshold: float = 0.5) -> str:
        """List source files with line coverage below a threshold.

        Default threshold is 50%. Files below this are likely undertested.
        """
        return _list_uncovered_files(threshold=threshold)

    @mcp.tool()
    async def list_weakly_covered_files(
        ctx: Context,
        line_threshold: float = 0.8,
        branch_threshold: float = 0.5,
    ) -> str:
        """List files with high line coverage but low branch coverage.

        These files look well-tested by line count but have poor path coverage.
        This is a common false confidence indicator.
        """
        return _list_weakly_covered_files(line_threshold=line_threshold, branch_threshold=branch_threshold)

    @mcp.tool()
    async def clear_coverage_data(ctx: Context) -> str:
        """Clear all coverage data and test-to-source mappings.

        Use this to re-ingest coverage reports from scratch.
        """
        return _clear_coverage_data()

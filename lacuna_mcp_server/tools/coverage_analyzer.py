"""Coverage analyzer tools for Phases 3-4 of the audit workflow.

This module handles two related concerns: static test-to-code mapping (Phase 3)
and dynamic coverage report parsing (Phase 4). It parses Cobertura XML and LCOV
coverage reports, builds test-to-source file mappings via naming conventions,
and provides query tools for coverage summary, uncovered files, and
weakly-covered files.

Architecture role: Sits between the inventory phase (test_inventory.py, Phase 2)
and gap detection (gap_detector.py, Phase 5). The inventory tells us what files
exist; this module tells us how well they are tested. Gap detection then combines
both signals to classify testing gaps. The static test map (Phase 3) also feeds
into gap detection as evidence of which source files have no corresponding tests.

Key design decisions:
- Uses stdlib xml.etree.ElementTree for XML parsing rather than lxml or
  defusedxml. This avoids an external dependency for a non-security-critical
  parse (coverage reports are trusted local files, not untrusted input).
- Cobertura and LCOV are the only supported formats because they cover the
  vast majority of coverage tools (pytest-cov, Istanbul/nyc, Jest, Vitest,
  llvm-cov, gcov/geninfo all emit one of these two).
- Format auto-detection from content rather than file extension because
  extensions are unreliable (e.g. coverage.xml vs report.xml vs lcov.info).
- Static test mapping uses simple naming conventions (test_foo -> foo,
  foo.test -> foo, foo.spec -> foo) rather than AST-based import analysis.
  This is fast and works across all languages without language-specific parsers.

Internal flow:
  Phase 3: _build_static_test_map reads from test_inventory's global state,
    strips test prefixes/suffixes, matches against source file stems, and
    populates _test_to_source_map / _source_to_test_map.
  Phase 4: _ingest_coverage_report reads a file, auto-detects format,
    delegates to _parse_cobertura_xml or _parse_lcov, and stores results
    in _file_coverages. Query tools then filter/format this data.

See also: docs/architecture/master-spec.md section 6.4
See also: tools/test_inventory.py for the inventory data consumed by Phase 3
See also: tools/gap_detector.py for the gap detection that consumes Phase 3-4 output
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from lacuna_mcp_server.models.coverage_models import FileCoverage
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# Per-file coverage data keyed by file_path. Populated by _ingest_coverage_report.
# Later ingestions for the same file_path overwrite earlier data (last-write-wins).
_file_coverages: dict[str, FileCoverage] = {}

# Bidirectional test-to-source mappings built by _build_static_test_map.
# _test_to_source_map: test file path -> list of source file paths it covers.
# _source_to_test_map: source file path -> list of test file paths that cover it.
# These are populated from test_inventory's global state and cleared together.
_test_to_source_map: dict[str, list[str]] = {}
_source_to_test_map: dict[str, list[str]] = {}

# Per-test coverage data from coverage.py JSON with show_contexts=true.
# _per_test_data: test function name -> dict of file -> set of line numbers.
# _file_to_tests: source file path -> list of test function names covering it.
# These are populated by _ingest_per_test_coverage and cleared with coverage data.
_per_test_data: dict[str, dict[str, set[int]]] = {}
_file_to_tests: dict[str, list[str]] = {}

# ──────────────────────────────────────────────
# Parsers
# ──────────────────────────────────────────────


def _parse_cobertura_xml(content: str) -> list[FileCoverage]:
    """Parse Cobertura XML coverage report content.

    Extracts per-file line/branch rates and line hit counts from the standard
    Cobertura XML format. This format is produced by pytest-cov, Istanbul/nyc,
    JaCoCo (with conversion), and many other tools.

    The parser iterates over <class> elements (not <package>) because each
    <class> represents one source file in the Cobertura schema.

    Args:
        content: Raw XML string. Must be valid Cobertura XML.

    Returns:
        List of FileCoverage objects, one per <class> element found.
        Returns an empty list if no <class> elements exist.

    Raises:
        xml.etree.ElementTree.ParseError: If the XML is malformed.
    """
    root = ET.fromstring(content)
    results: list[FileCoverage] = []
    no_branch_data = root.get("branches-valid") == "0"

    for cls in root.iter("class"):
        filename = cls.get("filename", "")
        line_rate = float(cls.get("line-rate", "0"))
        branch_rate = float(cls.get("branch-rate", "0"))

        # Count actual line hits rather than trusting the summary attributes,
        # because some coverage tools report inaccurate summary rates.
        lines = cls.findall(".//line")
        lines_total = len(lines)
        # A report made without branch measurement (pytest-cov without
        # --cov-branch) still writes branch-rate="0", with branches-valid="0"
        # on the root. The rate is then unknown, not zero; -1.0 keeps
        # weak-branch checks from flagging every file (found dogfooding LCN-9).
        if no_branch_data:
            branch_rate = -1.0
        lines_covered = sum(1 for ln in lines if int(ln.get("hits", "0")) > 0)
        missed = sorted({int(ln.get("number", "0")) for ln in lines if int(ln.get("hits", "0")) == 0})

        results.append(FileCoverage(
            file_path=filename,
            line_rate=line_rate,
            branch_rate=branch_rate,
            lines_covered=lines_covered,
            lines_total=lines_total,
            missed_lines=tuple(missed),
        ))

    return results


def _parse_lcov(content: str) -> list[FileCoverage]:
    """Parse LCOV coverage report content.

    Extracts per-file line counts from the LCOV tracefile format. This format
    is produced by geninfo/lcov, Jest, Vitest, llvm-cov export, and others.

    LCOV records are delimited by "end_of_record" lines. Each record starts
    with SF: (source file) and contains LF: (lines found) and LH: (lines hit).
    Branch data (BRDA/BRF/BRH) is not parsed - branch_rate is set to -1.0.

    Args:
        content: Raw LCOV tracefile string.

    Returns:
        List of FileCoverage objects, one per SF: record.
        Returns an empty list if no complete records exist.
    """
    results: list[FileCoverage] = []
    current_file: str | None = None
    lines_total = 0
    lines_covered = 0
    missed: set[int] = set()

    for line in content.splitlines():
        line = line.strip()
        if line.startswith("SF:"):
            current_file = line[3:]
            lines_total = 0
            lines_covered = 0
            missed = set()
        elif line.startswith("DA:"):
            # DA:<line>,<hits>[,<checksum>] - a zero hit count is a missed line.
            parts = line[3:].split(",")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1] == "0":
                missed.add(int(parts[0]))
        elif line.startswith("LF:"):
            lines_total = int(line[3:])
        elif line.startswith("LH:"):
            lines_covered = int(line[3:])
        elif line == "end_of_record" and current_file:
            # Compute rate from absolute counts rather than trusting any
            # summary field, since not all LCOV producers include one.
            rate = lines_covered / lines_total if lines_total > 0 else 0.0
            results.append(FileCoverage(
                file_path=current_file,
                line_rate=rate,
                branch_rate=-1.0,
                lines_covered=lines_covered,
                lines_total=lines_total,
                missed_lines=tuple(sorted(missed)),
            ))
            current_file = None

    return results


# ──────────────────────────────────────────────
# Format detection
# ──────────────────────────────────────────────


def _detect_format(content: str) -> str | None:
    """Auto-detect coverage report format from file content.

    Checks content structure rather than file extension because extensions
    are unreliable (e.g. "report.xml" could be anything). XML-like content
    is assumed to be Cobertura; LCOV is identified by its distinctive
    line-prefix format (TN:, SF:, DA:, etc.).

    Args:
        content: Raw file content string.

    Returns:
        "cobertura" for XML-based reports, "lcov" for LCOV tracefiles,
        None if the format cannot be determined.
    """
    stripped = content.lstrip()
    if stripped.startswith("<?xml") or stripped.startswith("<coverage") or stripped.startswith("<"):
        return "cobertura"
    if stripped.startswith("TN:") or stripped.startswith("SF:"):
        return "lcov"
    # Fallback: check first few lines for LCOV-style prefixes in case
    # the file has leading whitespace or comments before the data.
    for line in stripped.splitlines()[:5]:
        if re.match(r"^(TN:|SF:|DA:|LF:|LH:)", line.strip()):
            return "lcov"
    return None


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _ingest_coverage_report(file_path: str) -> str:
    """Parse a coverage report file and store the results in module state.

    Auto-detects format from content, delegates to the appropriate parser,
    and stores results in _file_coverages. Can be called multiple times to
    ingest reports from different test suites - later ingestions for the same
    source file overwrite earlier data.

    Args:
        file_path: Path to the coverage report file (Cobertura XML or LCOV).

    Returns:
        Summary string with count of files ingested and format detected,
        or an error message if the file is missing, unreadable, or in an
        unknown format.

    Side effects:
        Populates _file_coverages dict. Performs filesystem I/O.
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


# ──────────────────────────────────────────────
# Repo coverage loading for `lacuna scan` (LCN-9 items 8-9)
# ──────────────────────────────────────────────

# Report locations the scan looks for, in order; the first one found wins.
# coverage.py writes coverage.xml / coverage.json, Istanbul and most JS
# runners write coverage/lcov.info.
COVERAGE_REPORT_CANDIDATES: tuple[str, ...] = (
    "coverage.xml",
    "coverage/cobertura-coverage.xml",
    "lcov.info",
    "coverage/lcov.info",
    "coverage.json",
)

# Cap on unmatched paths named in the status line so it stays one line.
_UNMATCHED_SHOWN = 5
# Status line from the last _load_repo_coverage call, printed by `lacuna scan`.
# Holds a one-element list so callers that imported it see updates.
_coverage_status: list[str] = []


def _parse_coverage_py_json(content: str) -> list[FileCoverage]:
    """Parse coverage.py's `coverage json` report into FileCoverage rows.

    Args:
        content: Raw JSON text with a top-level "files" mapping.

    Returns:
        One FileCoverage per file. Branch rate is -1.0 when the report has
        no branch data, matching the LCOV convention.

    Raises:
        ValueError: if the text is not JSON or has no "files" mapping.
    """
    data = json.loads(content)
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError("not a coverage.py JSON report")
    rows = []
    for name, entry in data["files"].items():
        summary = entry.get("summary", {})
        statements = summary.get("num_statements", 0)
        covered = summary.get("covered_lines", 0)
        branches = summary.get("num_branches", 0)
        rows.append(FileCoverage(
            file_path=name,
            line_rate=covered / statements if statements else 0.0,
            branch_rate=summary.get("covered_branches", 0) / branches if branches else -1.0,
            lines_covered=covered,
            lines_total=statements,
            missed_lines=tuple(sorted(entry.get("missing_lines", []))),
        ))
    return rows


def _cobertura_sources(content: str) -> list[str]:
    """Return the <source> roots of a Cobertura report (empty for others)."""
    try:
        return [el.text.strip() for el in ET.fromstring(content).iter("source") if el.text]
    except ET.ParseError:
        return []


def _match_inventory_path(
    report_path: str, roots: list[str], repo_root: Path, inventory: set[str]
) -> str | None:
    """Map one report path to an inventory path, or None.

    Tries, in order: the path joined to each Cobertura source root (or used
    as is) and made relative to the repo root; then the inventory path that
    shares the longest trailing run of path parts with it. A tie on the
    longest suffix is ambiguous and returns None rather than a guess.

    Args:
        report_path: File path as written in the coverage report.
        roots: Cobertura <source> roots; empty for LCOV and JSON.
        repo_root: Absolute repo root of the scan.
        inventory: Repo-relative source paths from the inventory.
    """
    resolved_root = repo_root.resolve()
    for base in [*roots, ""]:
        candidate = Path(base) / report_path if base else Path(report_path)
        if candidate.is_absolute():
            try:
                candidate = candidate.resolve().relative_to(resolved_root)
            except ValueError:
                continue
        rel = candidate.as_posix()
        if rel in inventory:
            return rel
    parts = Path(report_path).parts
    best_len, best = 0, []
    for path in inventory:
        own = Path(path).parts
        common = 0
        while common < min(len(parts), len(own)) and parts[-1 - common] == own[-1 - common]:
            common += 1
        if common > best_len:
            best_len, best = common, [path]
        elif common == best_len and common:
            best.append(path)
    return best[0] if len(best) == 1 else None


def _load_repo_coverage(repo_root: str, inventory: list[str]) -> str:
    """Load the repo's coverage report and record the status line.

    Thin wrapper over _read_repo_coverage that keeps the status for the
    scan output (see _coverage_status).
    """
    status = _read_repo_coverage(repo_root, inventory)
    _coverage_status[:] = [status]
    return status


def _read_repo_coverage(repo_root: str, inventory: list[str]) -> str:
    """Find the repo's coverage report and load it keyed by inventory path.

    Justification: the "no test" hint says "by name or coverage", but the
    scan never read coverage (LCN-9 item 8), and report paths rarely equal
    inventory paths (`cli.py` vs `lacuna_mcp_server/cli.py`, item 9).

    Args:
        repo_root: Scan root.
        inventory: Repo-relative source paths found by the inventory scan.

    Returns:
        One status line for the scan output: the report used and how many
        files matched, with unmatched paths named; or that none was found.

    Side effects:
        Replaces _file_coverages entries with inventory-keyed rows.
    """
    root = Path(repo_root)
    report = next((root / name for name in COVERAGE_REPORT_CANDIDATES if (root / name).is_file()), None)
    if report is None:
        return "coverage: no coverage report found (looked for " + ", ".join(COVERAGE_REPORT_CANDIDATES) + ")"
    rel_report = report.relative_to(root).as_posix()
    content = report.read_text(errors="ignore")
    try:
        if report.suffix == ".json":
            rows, roots = _parse_coverage_py_json(content), []
        elif _detect_format(content) == "lcov":
            rows, roots = _parse_lcov(content), []
        else:
            rows, roots = _parse_cobertura_xml(content), _cobertura_sources(content)
    except (ValueError, ET.ParseError) as exc:
        return f"coverage: could not read {rel_report}: {exc}"
    known = set(inventory)
    unmatched = []
    for fc in rows:
        match = _match_inventory_path(fc.file_path, roots, root, known)
        if match is None:
            unmatched.append(fc.file_path)
            continue
        fc.file_path = match
        _file_coverages[match] = fc
    line = f"coverage: loaded {rel_report} ({len(rows) - len(unmatched)} file(s) matched"
    if unmatched:
        shown = ", ".join(sorted(unmatched)[:_UNMATCHED_SHOWN])
        more = " ..." if len(unmatched) > _UNMATCHED_SHOWN else ""
        line += f", {len(unmatched)} unmatched: {shown}{more}"
    return line + ")"


def _build_static_test_map() -> str:
    """Build test-to-source mapping using naming conventions.

    Maps test files to source files by stripping common test prefixes and
    suffixes (test_, _test, .test, .spec) and matching against source file
    stems from the inventory. This is a heuristic - it won't catch tests
    that don't follow naming conventions, but it's fast and language-agnostic.

    Depends on test_inventory module's global state (_test_entries and
    _source_entries). Must be called after Phase 2 inventory scan.

    Returns:
        Markdown summary with mapping counts and a list of unmapped source
        files (files with no corresponding test by naming convention).

    Side effects:
        Clears and repopulates _test_to_source_map and _source_to_test_map.
        Imports from test_inventory at call time (not module load) to avoid
        circular import issues.
    """
    # Deferred import to avoid circular dependency - test_inventory and
    # coverage_analyzer both live in tools/ and could be imported in any order.
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    _test_to_source_map.clear()
    _source_to_test_map.clear()

    # Build a lookup of source file basenames (without extension) to full paths.
    # Multiple source files can share a stem (e.g. utils.py in different dirs).
    source_by_stem: dict[str, list[str]] = {}
    for se in _source_entries.values():
        stem = Path(se.file_path).stem
        source_by_stem.setdefault(stem, []).append(se.file_path)

    mapped_count = 0
    for te in _test_entries.values():
        test_stem = Path(te.file_path).stem
        # Strip Python-style test_ prefix or _test suffix
        candidate = test_stem
        if candidate.startswith("test_"):
            candidate = candidate[5:]
        elif candidate.endswith("_test"):
            candidate = candidate[:-5]
        # Strip JS/TS-style .test or .spec suffix from compound names
        # (e.g. "auth.service.test" -> "auth.service")
        candidate = re.sub(r"\.(test|spec)$", "", candidate)

        if candidate in source_by_stem:
            sources = source_by_stem[candidate]
            _test_to_source_map[te.file_path] = sources
            for src in sources:
                _source_to_test_map.setdefault(src, []).append(te.file_path)
            mapped_count += 1

    # Unmapped sources are the primary output of Phase 3 - these are files
    # that have no test file following naming conventions and are candidates
    # for gap detection in Phase 5.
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
    """Return per-file coverage stats as a markdown table.

    Returns:
        Markdown table with file path, line rate, branch rate, and line
        counts. Returns "No coverage data ingested." if _file_coverages
        is empty.
    """
    if not _file_coverages:
        return "No coverage data ingested."

    lines = [
        "# Coverage Summary", "",
        "| File | Line Rate | Branch Rate | Lines |",
        "|------|-----------|-------------|-------|",
    ]
    for fc in sorted(_file_coverages.values(), key=lambda x: x.file_path):
        # Display "N/A" for branch rate when branch data is unavailable (-1.0)
        br = f"{fc.branch_rate:.0%}" if fc.branch_rate >= 0 else "N/A"
        lines.append(f"| `{fc.file_path}` | {fc.line_rate:.0%} | {br} | {fc.lines_covered}/{fc.lines_total} |")

    return "\n".join(lines)


def _list_uncovered_files(threshold: float = 0.5) -> str:
    """List files with line coverage below a given threshold.

    Used to quickly identify the most undertested files. The default
    threshold of 0.5 (50%) catches severely undertested code without
    flooding the output with files that are merely below 80%.

    Args:
        threshold: Line rate threshold, 0.0-1.0. Files strictly below
            this value are included in the output.

    Returns:
        Markdown list of files below the threshold, sorted by line rate
        ascending (worst first). Returns a "no files" message if all
        files meet the threshold.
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

    These are files that look well-tested by line count but have poor
    branch/path coverage - a common false confidence indicator. A file
    with 90% line coverage but 30% branch coverage likely has many
    untested conditional paths (error handling, edge cases, etc.).

    Only considers files where branch data is available (branch_rate >= 0).

    Args:
        line_threshold: Minimum line rate to consider "high line coverage".
            Files below this are excluded (they have obvious coverage gaps
            already and don't need the weak-coverage signal).
        branch_threshold: Maximum branch rate to consider "low branch coverage".
            Files at or above this are excluded (their branch coverage is adequate).

    Returns:
        Markdown list of weakly-covered files sorted by branch rate ascending.
        Returns a "no files" message if none match the criteria.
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


# ──────────────────────────────────────────────
# Per-test coverage (spec-23)
# ──────────────────────────────────────────────


def _ingest_per_test_coverage(report_path: str) -> str:
    """Parse a coverage.py JSON report with show_contexts=true.

    The coverage.py JSON format with contexts has per-file entries where each
    file contains a 'contexts' dict mapping line numbers (as strings) to lists
    of context names (test functions that executed that line).

    Args:
        report_path: Path to the coverage.py JSON file.

    Returns:
        Summary of ingested data or error message.

    Side effects:
        Populates _per_test_data and _file_to_tests.
    """
    import json

    path = Path(report_path)
    if not path.exists():
        return f"Error: file not found: {report_path}"

    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError) as e:
        return f"Error parsing coverage JSON: {e}"

    files = data.get("files", {})
    _per_test_data.clear()
    _file_to_tests.clear()

    for file_path, file_data in files.items():
        contexts = file_data.get("contexts", {})
        if not contexts:
            continue

        # Build forward index: test -> {file -> {lines}}
        # Build reverse index: file -> [tests]
        file_tests: set[str] = set()
        for line_str, ctx_list in contexts.items():
            line_num = int(line_str)
            for ctx in ctx_list:
                # Strip the "|run" suffix that coverage.py appends
                test_name = ctx.split("|")[0] if "|" in ctx else ctx
                if not test_name:
                    continue
                file_tests.add(test_name)
                # Build forward index
                if test_name not in _per_test_data:
                    _per_test_data[test_name] = {}
                if file_path not in _per_test_data[test_name]:
                    _per_test_data[test_name][file_path] = set()
                _per_test_data[test_name][file_path].add(line_num)

        if file_tests:
            _file_to_tests[file_path] = sorted(file_tests)

    return f"Ingested per-test coverage: {len(_per_test_data)} tests, {len(_file_to_tests)} files."


def _get_tests_covering_file(file_path: str) -> str:
    """Return which test functions cover a given source file.

    Args:
        file_path: Relative path to the source file.

    Returns:
        Markdown list of test functions, or message if no data.
    """
    if not _file_to_tests:
        return "No per-test coverage data loaded. Ingest a coverage.py JSON with show_contexts first."

    tests = _file_to_tests.get(file_path, [])
    if not tests:
        return f"No tests cover '{file_path}' in per-test data."

    lines = [f"# Tests covering {file_path}", f"\n{len(tests)} test(s):", ""]
    for t in tests:
        lines.append(f"- {t}")
    return "\n".join(lines)


def _list_incidentally_covered_files() -> str:
    """Find files covered only by tests that don't target them.

    A file is incidentally covered if the tests covering it don't match
    its name (no naming convention link). Uses a simple heuristic: if the
    test file name doesn't contain any part of the source file name, the
    coverage is incidental.

    Returns:
        Markdown list of incidentally covered files, or message if no data.
    """
    if not _file_to_tests:
        return "No per-test coverage data loaded."

    incidental: list[str] = []
    for file_path, tests in _file_to_tests.items():
        # Extract the base name without extension for matching
        stem = Path(file_path).stem  # e.g., "db" from "src/db.py"
        # Check if any covering test targets this file by name
        has_targeted_test = any(stem in t for t in tests)
        if not has_targeted_test:
            incidental.append(file_path)

    if not incidental:
        return "No incidentally covered files detected."

    lines = [f"# Incidentally Covered Files ({len(incidental)})", ""]
    for f in incidental:
        covering = _file_to_tests.get(f, [])
        lines.append(f"- **{f}** — covered by: {', '.join(covering[:3])}")
    return "\n".join(lines)


def _get_per_test_coverage_instructions() -> str:
    """Return language-specific commands for generating per-test coverage.

    Returns:
        Markdown with commands for Python, JS/TS, and Java.
    """
    return """# Per-Test Coverage Instructions

## Python (coverage.py + pytest)

Add to your `.coveragerc` or `pyproject.toml`:

```toml
[tool.coverage.run]
dynamic_context = "test_function"

[tool.coverage.json]
show_contexts = true
```

Then run:
```bash
pytest --cov --cov-report=json
```

The resulting `coverage.json` will contain per-test line attribution.

## JavaScript/TypeScript (Jest)

Jest does not natively support per-test coverage contexts.
Use `--collectCoverageFrom` with test-specific runs for approximation.

## Java (JaCoCo)

JaCoCo does not support per-test contexts natively.
Use the Maven Surefire `forkCount=1/reuseForks=false` with per-test reports.
"""


def _clear_coverage_data() -> str:
    """Reset all coverage state: file coverages and test-to-source mappings.

    Used when re-running the analysis from scratch (e.g. after re-generating
    coverage reports or re-scanning the inventory).

    Returns:
        Confirmation string.

    Side effects:
        Clears _file_coverages, _test_to_source_map, and _source_to_test_map.
    """
    _file_coverages.clear()
    _test_to_source_map.clear()
    _source_to_test_map.clear()
    _per_test_data.clear()
    _file_to_tests.clear()
    _coverage_status.clear()
    return "Coverage data cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register coverage analyzer tools with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules.
    Registers tools for both Phase 3 (static mapping) and Phase 4
    (dynamic coverage analysis), plus a clear/reset tool.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers ingest_coverage_report, build_static_test_map,
        get_coverage_summary, list_uncovered_files, list_weakly_covered_files,
        and clear_coverage_data tools on the server.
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

    @mcp.tool()
    async def ingest_per_test_coverage(ctx: Context, report_path: str) -> str:
        """Parse a coverage.py JSON report with per-test context attribution.

        Requires coverage.py JSON generated with show_contexts=true and
        dynamic_context=test_function. Builds a reverse index of which
        tests cover which files.
        """
        return _ingest_per_test_coverage(report_path)

    @mcp.tool()
    async def get_tests_covering_file(ctx: Context, file_path: str) -> str:
        """Return which test functions cover a given source file.

        Uses per-test coverage data to show exactly which tests executed
        lines in the specified file.
        """
        return _get_tests_covering_file(file_path)

    @mcp.tool()
    async def list_incidentally_covered_files(ctx: Context) -> str:
        """Find files covered only by tests that don't target them.

        Incidental coverage means lines are executed as side effects of
        unrelated tests. These files may appear covered but lack meaningful
        assertions about their behavior.
        """
        return _list_incidentally_covered_files()

    @mcp.tool()
    async def get_per_test_coverage_instructions(ctx: Context) -> str:
        """Get language-specific commands for generating per-test coverage data.

        Returns instructions for Python (coverage.py), JavaScript (Jest),
        and Java (JaCoCo).
        """
        return _get_per_test_coverage_instructions()

"""Test and source inventory tools for Phase 2 of the audit workflow.

Provides file discovery, classification, and CRUD for test/source entries.
The scan walks the directory tree, classifies files as source or test based
on path patterns, and detects CI configs, coverage artifacts, and benchmarks.

Architecture role:
    This module is the data foundation for the entire audit. Phase 2 populates
    the inventory that all subsequent phases depend on: Phase 3 uses source/test
    entries for static mapping, Phase 4 cross-references coverage against them,
    and Phase 5 uses them as evidence for gap findings. The step_orchestrator
    checks inventory counts to auto-detect Phase 2 completion.

Key design decisions:
    - Test classification uses regex patterns on file paths rather than parsing
      file contents, because it must be fast (thousands of files) and language-
      agnostic. The tradeoff is that unconventionally-named tests are missed,
      which is why manual add_test_entry exists.
    - Test level is inferred from directory names (e.g., "unit/", "e2e/") with
      a fallback to UNIT. This heuristic works for most projects but the LLM
      should review and correct misclassifications.
    - Sequential IDs (T-001, S-001) are used instead of UUIDs for human
      readability in audit reports and LLM context windows.

Internal flow:
    1. _run_inventory_scan walks the directory tree respecting _SKIP_DIRS
    2. Each file is classified as test or source: a _TEST_PATTERNS name
       plus a test folder or a test definition (LCN-9 item 11)
    3. Test files get level/size inferred from directory names
    4. Source files get language detected from file extension
    5. CI configs and coverage artifacts are found via glob patterns
    6. Results populate _test_entries, _source_entries, _inventory_summary

See also: models/inventory_models.py for TestEntry, SourceEntry, InventorySummary.
See also: models/project_models.py for the Language enum used in source detection.
See also: step_orchestrator.py which checks inventory counts for Phase 2 completion.
"""

from __future__ import annotations

import re
from pathlib import Path

from lacuna_mcp_server.models.inventory_models import (
    InventorySummary,
    SourceEntry,
    TestEntry,
    TestLevel,
    TestSize,
)
from lacuna_mcp_server.models.project_models import Language
from lacuna_mcp_server.utils.id_generator import SequentialIdGenerator
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# Discovered test entries keyed by sequential ID (T-001, T-002, ...).
# Populated by _run_inventory_scan or _add_test_entry. Cleared by _clear_inventory.
_test_entries: dict[str, TestEntry] = {}

# Discovered source entries keyed by sequential ID (S-001, S-002, ...).
# Populated by _run_inventory_scan or _add_source_entry. Cleared by _clear_inventory.
_source_entries: dict[str, SourceEntry] = {}

# Aggregate summary computed after scan. Re-derived from entries on each
# _format_scan_summary call so it stays accurate after manual add/clear.
_inventory_summary = InventorySummary()

# Sequential ID generators for test and source entries.
# Reset by _clear_inventory to keep IDs predictable in tests.
_test_id_gen = SequentialIdGenerator("T")
_source_id_gen = SequentialIdGenerator("S")

# ──────────────────────────────────────────────
# Classification patterns
# ──────────────────────────────────────────────

# Regex patterns that identify a file as a test file based on its path.
# Covers the most common naming conventions across Python, JS/TS, Go, and Rust.
# Files not matching any pattern are classified as source files.
_TEST_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"test_[^/]*\.py$"),          # Python: test_*.py
    re.compile(r"[^/]*_test\.py$"),           # Python: *_test.py
    re.compile(r"[^/]*\.test\.[jt]sx?$"),     # JS/TS: *.test.js, *.test.ts, *.test.jsx, *.test.tsx
    re.compile(r"[^/]*\.spec\.[jt]sx?$"),     # JS/TS: *.spec.js, *.spec.ts, *.spec.jsx, *.spec.tsx
    re.compile(r"[^/]*_test\.go$"),           # Go: *_test.go
    re.compile(r"[^/]*_test\.rs$"),           # Rust: *_test.rs
]

# A file whose name matches _TEST_PATTERNS is only a test when it also sits in
# a test folder or defines at least one test (LCN-9 item 11). Without this,
# source modules named test_*.py (Lacuna's own tools/test_inventory.py) were
# counted as tests and never checked for gaps.
_TEST_DIRS: frozenset[str] = frozenset({"test", "tests", "__tests__", "spec", "specs", "testing"})
# One test definition per language, matched only against files of that
# language and only at the start of a line, so a comment such as
# "Rust `#[test]`" or a generated JS template string in a Python file does
# not count (found dogfooding LCN-9 on Lacuna itself).
_JS_TEST = re.compile(r"^\s*(it|test|describe)\s*\(", re.MULTILINE)
_TEST_DEFINITION: dict[str, re.Pattern[str]] = {
    ".py": re.compile(r"^\s*(async\s+)?def\s+test", re.MULTILINE),
    ".go": re.compile(r"^func\s+Test", re.MULTILINE),
    ".rs": re.compile(r"^\s*#\[test\]", re.MULTILINE),
    ".js": _JS_TEST,
    ".jsx": _JS_TEST,
    ".ts": _JS_TEST,
    ".tsx": _JS_TEST,
}

# Map directory name fragments to test levels. When a test file's path
# contains one of these directory names, it is classified at that level.
# Order does not matter - first match in path parts wins (see _detect_level).
_LEVEL_DIRS: dict[str, TestLevel] = {
    "unit": TestLevel.UNIT,
    "integration": TestLevel.INTEGRATION,
    "e2e": TestLevel.E2E,
    "end-to-end": TestLevel.E2E,
    "acceptance": TestLevel.E2E,
    "perf": TestLevel.PERFORMANCE,
    "benchmark": TestLevel.PERFORMANCE,
    "fuzz": TestLevel.FUZZ,
    "property": TestLevel.PROPERTY,
    "smoke": TestLevel.SMOKE,
    "regression": TestLevel.REGRESSION,
}

# Default test size per level - a heuristic based on typical execution time.
# Users can override via add_test_entry. Unit tests are small (fast, no I/O),
# integration tests are medium (some I/O), E2E/perf tests are large (slow).
_DEFAULT_SIZE: dict[TestLevel, TestSize] = {
    TestLevel.UNIT: TestSize.SMALL,
    TestLevel.INTEGRATION: TestSize.MEDIUM,
    TestLevel.E2E: TestSize.LARGE,
    TestLevel.PERFORMANCE: TestSize.LARGE,
    TestLevel.FUZZ: TestSize.MEDIUM,
    TestLevel.PROPERTY: TestSize.SMALL,
    TestLevel.SMOKE: TestSize.MEDIUM,
    TestLevel.REGRESSION: TestSize.MEDIUM,
    TestLevel.OTHER: TestSize.SMALL,
}

# File extension to Language enum mapping for source file detection.
# Only extensions in this map are considered source files during scan;
# all others (e.g., .md, .yml, .json) are silently skipped.
_EXT_TO_LANG: dict[str, Language] = {
    ".py": Language.PYTHON,
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
    ".java": Language.JAVA,
    ".go": Language.GO,
    ".rs": Language.RUST,
    ".cs": Language.CSHARP,
    ".rb": Language.RUBY,
    ".php": Language.PHP,
    ".cpp": Language.CPP,
    ".c": Language.CPP,
    ".h": Language.CPP,
}

# Glob patterns for CI configuration files. Used during scan to populate
# _inventory_summary.ci_files so Phase 7 (CI Orchestration Audit) knows
# which files to analyze.
_CI_PATTERNS: list[str] = [
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
    ".gitlab-ci.yml",
    ".circleci/config.yml",
    "Jenkinsfile",
    "buildspec.yml",
    "azure-pipelines.yml",
    ".travis.yml",
]

# Glob patterns for coverage report artifacts. Used during scan to populate
# _inventory_summary.coverage_artifacts so Phase 4 (Dynamic Coverage Analysis)
# knows which reports to ingest.
_COVERAGE_PATTERNS: list[str] = [
    "coverage.xml",
    "coverage.json",
    "*.lcov",
    "lcov.info",
    "jacoco.xml",
    "cobertura.xml",
    "htmlcov/",
    "coverage/",
]

# Directories to always skip during scan. These contain generated code,
# dependency caches, or VCS metadata that would pollute the inventory
# with non-project files.
_SKIP_DIRS: set[str] = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    ".tox", ".mypy_cache", ".pytest_cache", "dist", "build",
    ".eggs", "*.egg-info", ".lacuna",
}


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────


def _is_test_file(rel_path: str, content: str | None = None) -> bool:
    """Check if a file is a test: test name plus a test folder or a test.

    Justification:
        The name alone misclassifies source modules named test_*.py. A real
        test either lives in a test folder or defines a test, so a name
        match must be confirmed by one of the two (LCN-9 item 11).

    Args:
        rel_path: File path relative to the scan root.
        content: File text. When None, only the name is checked (callers
            that classify paths without reading files keep the old rule).

    Returns:
        True if the name matches _TEST_PATTERNS and, when content is given,
        the file is under a test folder or defines a test.
    """
    if not any(p.search(rel_path) for p in _TEST_PATTERNS):
        return False
    if content is None:
        return True
    in_test_dir = any(part.lower() in _TEST_DIRS for part in Path(rel_path).parts[:-1])
    pattern = _TEST_DEFINITION.get(Path(rel_path).suffix.lower())
    return in_test_dir or bool(pattern and pattern.search(content))


def _detect_level(rel_path: str) -> TestLevel:
    """Detect test level from directory names in the file path.

    Walks the path components looking for known directory names
    (e.g., "unit", "integration", "e2e"). Returns UNIT as the default
    because most test files without explicit directory classification
    are unit tests.

    Args:
        rel_path: File path relative to the scan root.

    Returns:
        The detected TestLevel, or TestLevel.UNIT as fallback.
    """
    parts = Path(rel_path).parts
    for part in parts:
        lower = part.lower()
        if lower in _LEVEL_DIRS:
            return _LEVEL_DIRS[lower]
    return TestLevel.UNIT  # Default - most tests without explicit dir are unit tests


def _should_skip(path: Path) -> bool:
    """Check if a directory should be skipped during scan.

    Skips directories in _SKIP_DIRS and any hidden directories (starting
    with ".") to avoid scanning VCS metadata, caches, and generated output.

    Args:
        path: A Path object representing a directory component.

    Returns:
        True if the directory should be excluded from the scan.
    """
    return path.name in _SKIP_DIRS or path.name.startswith(".")


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _run_inventory_scan(directory: str = ".") -> str:
    """Scan a directory tree and populate inventory entries.

    Walks the directory, classifies files as source or test, detects
    CI configs and coverage artifacts. Populates _test_entries,
    _source_entries, and _inventory_summary.

    Justification:
        Automated discovery is the foundation of Phase 2. Manual entry
        alone would be impractical for large codebases, so we scan first
        and let the user correct via add_test_entry/add_source_entry.

    Args:
        directory: Root directory to scan. Defaults to current directory.

    Returns:
        Markdown summary of scan results including file counts,
        roots, CI files, and coverage artifacts.

    Side effects:
        Populates _test_entries, _source_entries, and _inventory_summary.
        Increments _next_test_id and _next_source_id counters.
        Does NOT clear existing entries - call _clear_inventory first
        if a fresh scan is needed.
    """
    global _inventory_summary
    root = Path(directory).resolve()
    ci_files: list[str] = []
    coverage_artifacts: list[str] = []
    source_roots: set[str] = set()
    test_roots: set[str] = set()

    # Find CI files using glob patterns - feeds Phase 7 CI audit
    for pattern in _CI_PATTERNS:
        for match in root.glob(pattern):
            ci_files.append(str(match.relative_to(root)))

    # Find coverage artifacts using glob patterns - feeds Phase 4 coverage analysis
    for pattern in _COVERAGE_PATTERNS:
        for match in root.glob(pattern):
            coverage_artifacts.append(str(match.relative_to(root)))

    # Walk directory tree, classifying each file as test or source
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        # Skip excluded directories by checking all parent components
        if any(_should_skip(p) for p in path.relative_to(root).parents if p != Path(".")):
            continue

        rel = str(path.relative_to(root))
        ext = path.suffix.lower()

        # Only process files with recognized source code extensions
        if ext not in _EXT_TO_LANG:
            continue

        lang = _EXT_TO_LANG[ext]

        try:
            text = path.read_text(errors="ignore")
        except OSError:
            text = ""

        if _is_test_file(rel, text):
            level = _detect_level(rel)
            size = _DEFAULT_SIZE.get(level, TestSize.SMALL)
            tid = _test_id_gen.next()
            _test_entries[tid] = TestEntry(
                id=tid,
                file_path=rel,
                test_name=path.stem,
                level=level,
                size=size,
            )
            # Track test root directory for summary (first path component)
            parts = Path(rel).parts
            if len(parts) > 1:
                test_roots.add(parts[0])
        else:
            sid = _source_id_gen.next()
            line_count = len(text.splitlines())
            _source_entries[sid] = SourceEntry(
                id=sid,
                file_path=rel,
                language=lang,
                line_count=line_count,
            )
            # Track source root directory for summary (first path component)
            parts = Path(rel).parts
            if len(parts) > 1:
                source_roots.add(parts[0])

    # Build aggregate summary from discovered entries
    tests_by_level: dict[str, int] = {}
    tests_by_size: dict[str, int] = {}
    for entry in _test_entries.values():
        tests_by_level[entry.level.value] = tests_by_level.get(entry.level.value, 0) + 1
        tests_by_size[entry.size.value] = tests_by_size.get(entry.size.value, 0) + 1

    _inventory_summary = InventorySummary(
        source_roots=sorted(source_roots),
        test_roots=sorted(test_roots),
        coverage_artifacts=coverage_artifacts,
        ci_files=ci_files,
        total_source_files=len(_source_entries),
        total_test_files=len(_test_entries),
        tests_by_level=tests_by_level,
        tests_by_size=tests_by_size,
    )

    return _format_scan_summary()


def _format_scan_summary() -> str:
    """Format the inventory summary as markdown.

    Recomputes counts from current entries rather than using cached values
    so the summary is always accurate even after manual add/clear operations.

    Justification:
        Deriving counts from live state avoids stale data bugs where the
        summary disagrees with the actual entries after manual edits.

    Returns:
        Markdown-formatted summary with file counts, roots, CI files,
        coverage artifacts, and breakdowns by test level and size.
    """
    s = _inventory_summary
    total_source = len(_source_entries)
    total_test = len(_test_entries)

    # Recompute from live entries rather than using cached summary values
    tests_by_level: dict[str, int] = {}
    tests_by_size: dict[str, int] = {}
    for entry in _test_entries.values():
        tests_by_level[entry.level.value] = tests_by_level.get(entry.level.value, 0) + 1
        tests_by_size[entry.size.value] = tests_by_size.get(entry.size.value, 0) + 1

    lines = [
        "# Inventory Scan Results",
        "",
        f"- **Source files**: {total_source}",
        f"- **Test files**: {total_test}",
        f"- **Source roots**: {', '.join(s.source_roots) or 'None'}",
        f"- **Test roots**: {', '.join(s.test_roots) or 'None'}",
        f"- **CI files**: {', '.join(s.ci_files) or 'None'}",
        f"- **Coverage artifacts**: {', '.join(s.coverage_artifacts) or 'None'}",
        "",
        "## Tests by Level",
    ]
    for level, count in sorted(tests_by_level.items()):
        lines.append(f"- {level}: {count}")
    lines.append("")
    lines.append("## Tests by Size")
    for size, count in sorted(tests_by_size.items()):
        lines.append(f"- {size}: {count}")
    return "\n".join(lines)


def _add_test_entry(
    file_path: str,
    test_name: str,
    level: str,
    size: str,
    framework: str = "",
) -> str:
    """Manually add a test entry to the inventory.

    Justification:
        Automated scan may miss unconventionally-named test files or
        misclassify test levels. This allows the LLM or user to correct
        the inventory before subsequent phases depend on it.

    Args:
        file_path: Path relative to repo root (e.g., "tests/unit/test_auth.py").
        test_name: Test function or file name for display.
        level: Test level string - must match a TestLevel enum value
               (unit, integration, e2e, performance, fuzz, property, smoke,
               regression, other).
        size: Test size string - must match a TestSize enum value
              (small, medium, large).
        framework: Optional test framework name (e.g., "pytest", "jest").

    Returns:
        Confirmation string with the generated ID.

    Raises:
        ValueError: If level or size does not match a valid enum value
                    (raised by Pydantic/enum constructor).

    Side effects:
        Adds entry to _test_entries dict and increments _next_test_id.
    """
    tid = _test_id_gen.next()
    _test_entries[tid] = TestEntry(
        id=tid,
        file_path=file_path,
        test_name=test_name,
        level=TestLevel(level),
        size=TestSize(size),
        framework=framework,
    )
    return f"Added test entry {tid}: {test_name}"


def _add_source_entry(
    file_path: str,
    language: str,
    line_count: int = 0,
) -> str:
    """Manually add a source entry to the inventory.

    Justification:
        Complements _add_test_entry for source files. Useful when the scan
        skips files due to unrecognized extensions or excluded directories.

    Args:
        file_path: Path relative to repo root (e.g., "src/core/auth.py").
        language: Language name string - must match a Language enum value
                  (e.g., "Python", "JavaScript", "TypeScript").
        line_count: Number of lines in the file. Defaults to 0 if unknown.

    Returns:
        Confirmation string with the generated ID.

    Raises:
        ValueError: If language does not match a valid Language enum value
                    (raised by Pydantic/enum constructor).

    Side effects:
        Adds entry to _source_entries dict and increments _next_source_id.
    """
    sid = _source_id_gen.next()
    _source_entries[sid] = SourceEntry(
        id=sid,
        file_path=file_path,
        language=Language(language),
        line_count=line_count,
    )
    return f"Added source entry {sid}: {file_path}"


def _list_test_entries(level: str | None = None, size: str | None = None) -> str:
    """List test entries, optionally filtered by level and/or size.

    Justification:
        Allows the LLM to review specific subsets of the inventory
        (e.g., all integration tests, all large tests) for targeted analysis.

    Args:
        level: Optional filter - only show entries matching this TestLevel value.
        size: Optional filter - only show entries matching this TestSize value.

    Returns:
        Markdown-formatted list of matching test entries with ID, path,
        level, and size. Returns a "not found" message if no entries match.
    """
    entries = list(_test_entries.values())
    if level:
        entries = [e for e in entries if e.level.value == level]
    if size:
        entries = [e for e in entries if e.size.value == size]

    if not entries:
        return "No test entries found."

    lines = [f"# Test Entries ({len(entries)})", ""]
    for e in entries:
        lines.append(f"- **{e.id}** `{e.file_path}` [{e.level.value}/{e.size.value}]")
    return "\n".join(lines)


def _list_source_entries(language: str | None = None) -> str:
    """List source entries, optionally filtered by language.

    Justification:
        Allows the LLM to review source files by language for targeted
        analysis (e.g., "show me all Python source files").

    Args:
        language: Optional filter - only show entries matching this Language value.

    Returns:
        Markdown-formatted list of matching source entries with ID, path,
        language, and line count. Returns a "not found" message if empty.
    """
    entries = list(_source_entries.values())
    if language:
        entries = [e for e in entries if e.language.value == language]

    if not entries:
        return "No source entries found."

    lines = [f"# Source Entries ({len(entries)})", ""]
    for e in entries:
        lines.append(f"- **{e.id}** `{e.file_path}` [{e.language.value}, {e.line_count} lines]")
    return "\n".join(lines)


def _get_inventory_summary() -> str:
    """Return the current inventory summary as markdown.

    Justification:
        Provides a quick aggregate view without listing every entry,
        useful for the LLM to assess Phase 2 completeness.

    Returns:
        Markdown-formatted summary (delegates to _format_scan_summary).
    """
    return _format_scan_summary()


def _clear_inventory() -> str:
    """Reset all inventory state to empty.

    Justification:
        Allows starting the inventory scan over from scratch without
        restarting the entire server. Resets ID counters to 1 so
        subsequent scans produce predictable IDs.

    Returns:
        Confirmation string.

    Side effects:
        Clears _test_entries, _source_entries, resets _inventory_summary,
        and resets both ID counters to 1.
    """
    global _inventory_summary
    _test_entries.clear()
    _source_entries.clear()
    _inventory_summary = InventorySummary()
    _test_id_gen.reset()
    _source_id_gen.reset()
    return "Inventory cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register test inventory tools with the MCP server.

    Exposes seven tools for Phase 2: scan, manual add (test/source),
    list (test/source), summary, and clear. These populate the inventory
    that all subsequent phases depend on.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 7 tool handlers on the provided MCP server.
    """

    @mcp.tool()
    async def run_inventory_scan(ctx: Context, directory: str = ".") -> str:
        """Scan a directory to discover source files, test files, CI configs, and coverage artifacts.

        Classifies tests by level (unit/integration/e2e) and size (small/medium/large)
        using directory naming conventions. Results populate the inventory for Phase 2.
        """
        return _run_inventory_scan(directory=directory)

    @mcp.tool()
    async def add_test_entry(
        ctx: Context,
        file_path: str,
        test_name: str,
        level: str,
        size: str,
        framework: str = "",
    ) -> str:
        """Manually add a test entry to the inventory.

        Use this to correct or supplement auto-detected entries.
        Level must be one of: unit, integration, e2e, performance, fuzz, property, smoke, regression, other.
        Size must be one of: small, medium, large.
        """
        return _add_test_entry(file_path, test_name, level, size, framework)

    @mcp.tool()
    async def add_source_entry(
        ctx: Context,
        file_path: str,
        language: str,
        line_count: int = 0,
    ) -> str:
        """Manually add a source file entry to the inventory.

        Use this to correct or supplement auto-detected entries.
        Language must match a valid Language enum value (e.g. "Python", "JavaScript").
        """
        return _add_source_entry(file_path, language, line_count)

    @mcp.tool()
    async def list_test_entries(
        ctx: Context,
        level: str | None = None,
        size: str | None = None,
    ) -> str:
        """List test entries in the inventory, optionally filtered by level or size.

        Shows test ID, file path, level, and size for each entry.
        """
        return _list_test_entries(level=level, size=size)

    @mcp.tool()
    async def list_source_entries(ctx: Context, language: str | None = None) -> str:
        """List source file entries in the inventory, optionally filtered by language.

        Shows source ID, file path, language, and line count for each entry.
        """
        return _list_source_entries(language=language)

    @mcp.tool()
    async def get_inventory_summary(ctx: Context) -> str:
        """Get aggregate inventory statistics.

        Shows source/test file counts, roots, CI files, coverage artifacts,
        and breakdowns by test level and size.
        """
        return _get_inventory_summary()

    @mcp.tool()
    async def clear_inventory(ctx: Context) -> str:
        """Clear all inventory entries and reset to empty state.

        Use this to start the inventory scan over from scratch.
        """
        return _clear_inventory()

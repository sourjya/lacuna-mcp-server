"""Test and source inventory tools for Phase 2 of the audit workflow.

Provides file discovery, classification, and CRUD for test/source entries.
The scan walks the directory tree, classifies files as source or test based
on path patterns, and detects CI configs, coverage artifacts, and benchmarks.

Global state: _test_entries, _source_entries, _inventory_summary.
Reset via _clear_inventory().

See also: models/inventory_models.py for the data models.
"""

from __future__ import annotations

import re
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.models.inventory_models import (
    InventorySummary,
    SourceEntry,
    TestEntry,
    TestLevel,
    TestSize,
)
from lacuna_mcp_server.models.project_models import Language

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

_test_entries: dict[str, TestEntry] = {}
_source_entries: dict[str, SourceEntry] = {}
_inventory_summary = InventorySummary()
_next_test_id: int = 1
_next_source_id: int = 1

# ──────────────────────────────────────────────
# Classification patterns
# ──────────────────────────────────────────────

# Regex patterns that identify a file as a test file
_TEST_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"test_[^/]*\.py$"),          # Python: test_*.py
    re.compile(r"[^/]*_test\.py$"),           # Python: *_test.py
    re.compile(r"[^/]*\.test\.[jt]sx?$"),     # JS/TS: *.test.js, *.test.ts
    re.compile(r"[^/]*\.spec\.[jt]sx?$"),     # JS/TS: *.spec.js, *.spec.ts
    re.compile(r"[^/]*_test\.go$"),           # Go: *_test.go
    re.compile(r"[^/]*_test\.rs$"),           # Rust: *_test.rs
]

# Map directory name fragments to test levels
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

# Default size per level - heuristic, user can override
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

# File extensions to Language mapping for source detection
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

# CI config file patterns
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

# Coverage artifact patterns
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

# Directories to always skip during scan
_SKIP_DIRS: set[str] = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    ".tox", ".mypy_cache", ".pytest_cache", "dist", "build",
    ".eggs", "*.egg-info", ".lacuna",
}


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────


def _gen_test_id() -> str:
    """Generate next sequential test entry ID (T-001, T-002, ...)."""
    global _next_test_id
    tid = f"T-{_next_test_id:03d}"
    _next_test_id += 1
    return tid


def _gen_source_id() -> str:
    """Generate next sequential source entry ID (S-001, S-002, ...)."""
    global _next_source_id
    sid = f"S-{_next_source_id:03d}"
    _next_source_id += 1
    return sid


def _is_test_file(rel_path: str) -> bool:
    """Check if a file path matches test file patterns."""
    return any(p.search(rel_path) for p in _TEST_PATTERNS)


def _detect_level(rel_path: str) -> TestLevel:
    """Detect test level from directory names in the path."""
    parts = Path(rel_path).parts
    for part in parts:
        lower = part.lower()
        if lower in _LEVEL_DIRS:
            return _LEVEL_DIRS[lower]
    return TestLevel.UNIT  # Default


def _should_skip(path: Path) -> bool:
    """Check if a directory should be skipped during scan."""
    return path.name in _SKIP_DIRS or path.name.startswith(".")


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _run_inventory_scan(directory: str = ".") -> str:
    """Scan a directory tree and populate inventory entries.

    Walks the directory, classifies files as source or test, detects
    CI configs and coverage artifacts. Populates _test_entries,
    _source_entries, and _inventory_summary.

    Args:
        directory: Root directory to scan.

    Returns:
        Markdown summary of scan results.
    """
    global _inventory_summary
    root = Path(directory).resolve()
    ci_files: list[str] = []
    coverage_artifacts: list[str] = []
    source_roots: set[str] = set()
    test_roots: set[str] = set()

    # Find CI files
    for pattern in _CI_PATTERNS:
        for match in root.glob(pattern):
            ci_files.append(str(match.relative_to(root)))

    # Find coverage artifacts
    for pattern in _COVERAGE_PATTERNS:
        for match in root.glob(pattern):
            coverage_artifacts.append(str(match.relative_to(root)))

    # Walk directory tree
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        # Skip excluded directories
        if any(_should_skip(p) for p in path.relative_to(root).parents if p != Path(".")):
            continue

        rel = str(path.relative_to(root))
        ext = path.suffix.lower()

        if ext not in _EXT_TO_LANG:
            continue

        lang = _EXT_TO_LANG[ext]

        if _is_test_file(rel):
            level = _detect_level(rel)
            size = _DEFAULT_SIZE.get(level, TestSize.SMALL)
            tid = _gen_test_id()
            _test_entries[tid] = TestEntry(
                id=tid,
                file_path=rel,
                test_name=path.stem,
                level=level,
                size=size,
            )
            # Track test root (first directory component)
            parts = Path(rel).parts
            if len(parts) > 1:
                test_roots.add(parts[0])
        else:
            sid = _gen_source_id()
            try:
                line_count = len(path.read_text(errors="ignore").splitlines())
            except OSError:
                line_count = 0
            _source_entries[sid] = SourceEntry(
                id=sid,
                file_path=rel,
                language=lang,
                line_count=line_count,
            )
            parts = Path(rel).parts
            if len(parts) > 1:
                source_roots.add(parts[0])

    # Build summary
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

    Computes counts from current entries so the summary is always
    accurate even after manual add/clear operations.
    """
    s = _inventory_summary
    total_source = len(_source_entries)
    total_test = len(_test_entries)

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
    """Manually add a test entry.

    Args:
        file_path: Path relative to repo root.
        test_name: Test function or file name.
        level: Test level (must match TestLevel enum).
        size: Test size (must match TestSize enum).
        framework: Optional test framework name.

    Returns:
        Confirmation with the generated ID.
    """
    tid = _gen_test_id()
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
    """Manually add a source entry.

    Args:
        file_path: Path relative to repo root.
        language: Language name (must match Language enum).
        line_count: Number of lines in the file.

    Returns:
        Confirmation with the generated ID.
    """
    sid = _gen_source_id()
    _source_entries[sid] = SourceEntry(
        id=sid,
        file_path=file_path,
        language=Language(language),
        line_count=line_count,
    )
    return f"Added source entry {sid}: {file_path}"


def _list_test_entries(level: str | None = None, size: str | None = None) -> str:
    """List test entries, optionally filtered.

    Args:
        level: Filter by TestLevel value.
        size: Filter by TestSize value.

    Returns:
        Markdown-formatted list of test entries.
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

    Args:
        language: Filter by Language value.

    Returns:
        Markdown-formatted list of source entries.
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

    Returns:
        Markdown-formatted summary.
    """
    return _format_scan_summary()


def _clear_inventory() -> str:
    """Reset all inventory state.

    Returns:
        Confirmation string.
    """
    global _next_test_id, _next_source_id, _inventory_summary
    _test_entries.clear()
    _source_entries.clear()
    _inventory_summary = InventorySummary()
    _next_test_id = 1
    _next_source_id = 1
    return "Inventory cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register test inventory tools with the MCP server.

    Args:
        mcp: The FastMCP server instance.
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

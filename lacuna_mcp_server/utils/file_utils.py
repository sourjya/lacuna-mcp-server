"""File-system helpers for the Lacuna MCP server.

Provides output directory management (.lacuna/) and code file detection.
Used by the server skeleton and later by project_context stack detection.

Architecture role: This is a cross-cutting utility module consumed by
multiple layers of the system. ensure_lacuna_dir is called by
comprehensive_exporter.py whenever it writes output files, and by any
future module that needs to persist data to disk. detect_code_in_directory
is used by audit_plan.py and project_context.py to determine whether a
target directory contains scannable source code before starting an audit.

Key design decisions:
- Mirrors threat-modeling-mcp-server's file_utils pattern: simple
  glob-based detection with no content parsing. This keeps the module
  fast and dependency-free - no AST parsing or language-specific logic.
- DEFAULT_CODE_PATTERNS is intentionally conservative, covering only the
  most common languages. Users can supply custom patterns for niche
  languages not listed here, rather than bloating the default list.
- .lacuna/ is the project-level output directory (analogous to
  .threatmodel/ in the threat-modeling server). It is gitignored by
  default in target projects to avoid polluting their repos.

See also: utils/comprehensive_exporter.py (primary consumer of ensure_lacuna_dir)
See also: tools/project_context.py (primary consumer of detect_code_in_directory)
"""

from pathlib import Path

# Default glob patterns for code file detection.
# Intentionally conservative - covers the most common languages.
# Users can supply custom patterns for languages not listed here.
# These patterns are used by detect_code_in_directory and are also
# referenced by project_context.py for stack detection heuristics.
DEFAULT_CODE_PATTERNS: list[str] = [
    "*.py",
    "*.js",
    "*.ts",
    "*.jsx",
    "*.tsx",
    "*.java",
    "*.go",
    "*.cs",
    "*.rb",
    "*.php",
    "*.cpp",
    "*.c",
    "*.h",
]


def ensure_lacuna_dir(base_path: str) -> str:
    """Create the .lacuna/ output directory if it doesn't exist.

    All audit outputs (JSON reports, markdown summaries) are written to
    .lacuna/ in the target project root - similar to .threatmodel/ in
    the threat-modeling server.

    Justification: Centralizes output directory creation so every module
    that writes files doesn't need to duplicate mkdir logic or risk
    inconsistent directory paths. Using parents=True and exist_ok=True
    makes this idempotent and safe to call from multiple code paths.

    Args:
        base_path: Project root directory where .lacuna/ should live.
            Resolved to an absolute path to avoid ambiguity with
            relative paths from different working directories.

    Returns:
        Absolute path to the .lacuna/ directory as a string.

    Side effects:
        Creates the .lacuna/ directory (and any missing parents) on disk.
    """
    lacuna_dir = Path(base_path).resolve() / ".lacuna"
    lacuna_dir.mkdir(parents=True, exist_ok=True)
    return str(lacuna_dir)


def detect_code_in_directory(
    directory: str,
    patterns: list[str] | None = None,
) -> bool:
    """Check whether a directory contains code files (recursive).

    Uses glob patterns to detect source files without reading content.
    Used by the audit plan to determine if a directory is worth scanning.

    Justification: Before starting a multi-phase audit, we need a fast
    check to confirm the target directory actually contains code. This
    avoids wasting LLM context on empty or non-code directories. The
    function short-circuits on the first match for performance - we only
    need to know "at least one file exists", not count them all.

    Args:
        directory: Root directory to search. Searched recursively via
            Path.rglob to catch code in nested subdirectories.
        patterns: Glob patterns to match. Defaults to DEFAULT_CODE_PATTERNS.
            Pass custom patterns to detect languages not in the default list.

    Returns:
        True if at least one matching file is found, False otherwise.
    """
    root = Path(directory)
    for pattern in patterns or DEFAULT_CODE_PATTERNS:
        # Short-circuit: stop as soon as any pattern matches any file.
        # rglob is lazy (returns a generator), so next() only scans until
        # the first hit rather than enumerating the entire directory tree.
        if next(root.rglob(pattern), None) is not None:
            return True
    return False

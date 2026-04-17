"""File-system helpers for the Lacuna MCP server.

Provides output directory management (.lacuna/) and code file detection.
Used by the server skeleton and later by project_context stack detection.

Design: mirrors threat-modeling-mcp-server's file_utils pattern - simple
glob-based detection, no content parsing.
"""

from pathlib import Path

# Default glob patterns for code file detection.
# Intentionally conservative - covers the most common languages.
# Users can supply custom patterns for languages not listed here.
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

    Args:
        base_path: Project root directory where .lacuna/ should live.

    Returns:
        Absolute path to the .lacuna/ directory.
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

    Args:
        directory: Root directory to search.
        patterns: Glob patterns to match. Defaults to DEFAULT_CODE_PATTERNS.

    Returns:
        True if at least one matching file is found.
    """
    root = Path(directory)
    for pattern in patterns or DEFAULT_CODE_PATTERNS:
        if next(root.rglob(pattern), None) is not None:
            return True
    return False

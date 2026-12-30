"""Shared test skeleton generator for suggest, apply, and remediation modules.

Centralizes the test code generation logic that was previously duplicated
across suggest_mode, apply_mode, and remediation_planner. Each module
called this with slightly different parameters but the core template
was the same.

See also: code-review-2026-04-17.md finding F-04
"""

from __future__ import annotations

import json
import re
from pathlib import Path


def one_line(text: str) -> str:
    """Collapse text onto a single line.

    Justification: finding titles, actions and paths come from scanned
    repos and from model output, so they are untrusted. Interpolated into
    a `#` comment, any line break would end the comment and turn the rest
    into live code in the generated file. str.splitlines() splits on every
    line terminator Python honours (\\n, \\r, \\f, \\v, \\x1c-\\x1e,
    \\x85, U+2028, U+2029), so joining its parts with spaces is safe.
    """
    return " ".join(text.splitlines())


def _identifier(stem: str) -> str:
    """Turn a file stem into a safe Python/JS identifier fragment.

    Justification: the stem becomes part of `def test_<stem>`; any
    character outside [A-Za-z0-9_] could change the syntax of the line.
    """
    return re.sub(r"\W", "_", stem, flags=re.ASCII) or "module"


def generate_test_skeleton(
    source_path: str,
    language: str = "Python",
    gap_type: str = "missing",
    recommended_action: str = "",
    include_edge_cases: bool = False,
) -> str:
    """Generate a test skeleton code block for a source file.

    Produces language-appropriate test code with imports, test functions,
    and TODO markers. Used by suggest_mode (markdown output), apply_mode
    (file writing), and remediation_planner (template generation).

    Args:
        source_path: Path to the source file being tested.
        language: Programming language (Python, JavaScript, TypeScript, etc.).
        gap_type: Type of gap (missing, weak, etc.) - affects template content.
        recommended_action: Suggested fix to include as TODO comment.
        include_edge_cases: Whether to add an edge case test function.

    Returns:
        Code string (without markdown fences - caller adds those).
    """
    # Security: every interpolated value is untrusted (see one_line). Text
    # goes into comments only after one_line(), into Python docstrings via
    # repr() so it is always a closed string literal, and into names only
    # after _identifier().
    source_path = one_line(source_path)
    gap_type = one_line(gap_type)
    stem = _identifier(Path(source_path).stem)
    action = one_line(recommended_action) or "Implement test"

    if language in ("Python",):
        module_path = source_path.replace("/", ".").replace(".py", "")
        lines = [
            repr(f"Tests for {source_path} - addresses {gap_type} gap."),
            "",
            f"# import from {module_path}",
            "",
            "",
            f"def test_{stem}_basic():",
            f"    {repr(f'Verify basic behavior of {stem}.')}",
            f"    # TODO: {action}",
            "    pass",
        ]
        if include_edge_cases or gap_type == "weak":
            lines.extend([
                "",
                "",
                f"def test_{stem}_edge_cases():",
                f"    {repr(f'Verify edge cases and error paths for {stem}.')}",
                "    # TODO: Add negative path tests, boundary conditions",
                "    pass",
            ])
        return "\n".join(lines)

    if language in ("JavaScript", "TypeScript"):
        return (
            f"describe({json.dumps(stem)}, () => {{\n"
            f"  it('should handle basic case', () => {{\n"
            f"    // TODO: {action}\n"
            f"  }});\n"
            f"}});"
        )

    # Generic fallback
    return (
        f"test_{stem}_basic:\n"
        f"  # TODO: {action}"
    )

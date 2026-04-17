"""Shared test skeleton generator for suggest, apply, and remediation modules.

Centralizes the test code generation logic that was previously duplicated
across suggest_mode, apply_mode, and remediation_planner. Each module
called this with slightly different parameters but the core template
was the same.

See also: code-review-2026-04-17.md finding F-04
"""

from __future__ import annotations

from pathlib import Path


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
    stem = Path(source_path).stem
    action = recommended_action or "Implement test"

    if language in ("Python",):
        module_path = source_path.replace("/", ".").replace(".py", "")
        lines = [
            f'"""Tests for {source_path} - addresses {gap_type} gap."""',
            "",
            f"# import from {module_path}",
            "",
            "",
            f"def test_{stem}_basic():",
            f'    """Verify basic behavior of {stem}."""',
            f"    # TODO: {action}",
            "    pass",
        ]
        if include_edge_cases or gap_type == "weak":
            lines.extend([
                "",
                "",
                f"def test_{stem}_edge_cases():",
                f'    """Verify edge cases and error paths for {stem}."""',
                "    # TODO: Add negative path tests, boundary conditions",
                "    pass",
            ])
        return "\n".join(lines)

    if language in ("JavaScript", "TypeScript"):
        return (
            f"describe('{stem}', () => {{\n"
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

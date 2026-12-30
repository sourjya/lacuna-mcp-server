"""Apply mode tools for writing test files within authorized scope.

Architecture role: Apply mode is the highest permission tier. It can
write files to the target repository, but only within the authorized
scope (paths_included from ProjectContext). It follows a plan-then-execute
pattern: _get_apply_plan shows what will be written, _apply_test_skeleton
actually writes the file.

Key design decisions:
- Requires audit_mode == APPLY - refuses to write in review or suggest mode.
  This is the primary safety gate preventing accidental file writes.
- Plan-then-execute: the LLM must call get_apply_plan first to show the
  user what will happen, then call apply_test_skeleton to execute.
- Files are written relative to repo_root from ProjectContext, never to
  absolute paths outside the project.
- Only writes test files - never modifies existing source code.

See also: docs/architecture/master-spec.md section 10 (mode-specific behaviour)
"""

from __future__ import annotations

from pathlib import Path

from lacuna_mcp_server.models.project_models import AuditMode
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP


def _check_apply_mode() -> str | None:
    """Verify audit_mode is APPLY. Returns error message if not.

    Justification: This is the safety gate that prevents file writes in
    review or suggest mode. Every apply function must call this first.

    Returns:
        None if apply mode is active, error string otherwise.
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    if _project_context.audit_mode != AuditMode.APPLY:
        return (
            f"Error: apply mode not allowed. Current mode is '{_project_context.audit_mode.value}'. "
            f"Set audit_mode to 'apply' via set_project_context first."
        )
    return None


def _get_target_path(finding_id: str) -> tuple[str | None, str, str]:
    """Compute the target test file path for a finding.

    Returns (error_or_none, relative_path, absolute_path).

    Justification: Centralizes path computation so get_apply_plan and
    apply_test_skeleton produce consistent paths.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.project_context import _project_context

    f = _findings.get(finding_id)
    if not f:
        return f"Error: finding {finding_id} not found.", "", ""

    source = f.evidence.files[0] if f.evidence.files else "unknown"
    stem = Path(source).stem
    # Security: the stem names a file we create and a function in it. Only
    # a plain identifier is accepted, so it cannot carry path parts, quotes
    # or line breaks into the target path or the generated code.
    if not stem.isidentifier():
        return (
            f"Error: source file stem {stem!r} is not a valid Python identifier; "
            f"refusing to generate tests/test_<stem>.py for it.",
            "",
            "",
        )
    rel_path = f"tests/test_{stem}.py"
    repo_root = _project_context.repo_root or "."
    abs_path = str(Path(repo_root) / rel_path)

    return None, rel_path, abs_path


def _get_apply_plan(finding_id: str) -> str:
    """Show what will be written before executing.

    Justification: Plan-then-execute pattern gives the user a chance to
    review and abort before any files are created. The LLM should present
    this plan and ask for confirmation.

    Args:
        finding_id: ID of the finding to generate a plan for.

    Returns:
        Markdown plan showing target path and content summary.

    Side effects: None - read-only.
    """
    # Check mode first
    mode_err = _check_apply_mode()
    if mode_err:
        return mode_err

    err, rel_path, abs_path = _get_target_path(finding_id)
    if err:
        return err

    from lacuna_mcp_server.tools.gap_detector import _findings

    f = _findings[finding_id]

    return (
        f"# Apply Plan for {f.id}\n\n"
        f"**Action**: Write test skeleton\n"
        f"**Target**: `{rel_path}`\n"
        f"**Absolute path**: `{abs_path}`\n"
        f"**Finding**: {f.title}\n\n"
        f"Call `apply_test_skeleton(\"{finding_id}\")` to execute this plan."
    )


def _apply_test_skeleton(finding_id: str) -> str:
    """Write a test skeleton file for a specific finding.

    Justification: This is the only function in the server that creates
    files in the target repository. It requires apply mode and writes
    only test files, never modifying existing source code.

    Args:
        finding_id: ID of the finding to write a test for.

    Returns:
        Confirmation with the path of the created file, or error.

    Side effects: Creates a new file at the computed test path.
    Raises: OSError if the directory cannot be created or file cannot be written.
    """
    mode_err = _check_apply_mode()
    if mode_err:
        return mode_err

    err, rel_path, abs_path = _get_target_path(finding_id)
    if err:
        return err

    from lacuna_mcp_server.tools.gap_detector import _findings

    f = _findings[finding_id]
    source = f.evidence.files[0] if f.evidence.files else "unknown"

    from lacuna_mcp_server.utils.test_skeleton import generate_test_skeleton, one_line

    # Generate test file content with auto-gen header
    code = generate_test_skeleton(
        source_path=source,
        language="Python",
        gap_type=f.gap_type.value,
        recommended_action=f.recommended_action,
    )
    header = (
        f"# Auto-generated by Lacuna MCP Server (apply mode).\n"
        f"# Finding: {one_line(f.id)} - {one_line(f.title)}\n\n"
    )
    content = header + code + "\n"

    # Write the file. Mode "x" fails if it exists, so a user's own test
    # file, or the skeleton of another source with the same stem, is never
    # overwritten. The check and the create are one atomic open() call.
    target = Path(abs_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("x") as handle:
            handle.write(content)
    except FileExistsError:
        return f"Error: `{rel_path}` already exists; not overwriting it."

    return f"Created test file: `{rel_path}` ({len(content)} bytes)"


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register apply mode tools.

    These tools write files to the target repository. They require
    audit_mode to be 'apply' and follow a plan-then-execute pattern.
    """

    @mcp.tool()
    async def get_apply_plan(ctx: Context, finding_id: str) -> str:
        """Show what will be written before executing.

        Displays the target file path and content summary for a finding.
        Call this first, then apply_test_skeleton to execute.
        Requires audit_mode = 'apply'.
        """
        return _get_apply_plan(finding_id)

    @mcp.tool()
    async def apply_test_skeleton(ctx: Context, finding_id: str) -> str:
        """Write a test skeleton file for a specific finding.

        Creates a new test file in the target repository with imports,
        test function, and TODO markers. Requires audit_mode = 'apply'.
        Will NOT overwrite existing files.
        """
        return _apply_test_skeleton(finding_id)

"""Suggest mode tools for drafting test code without writing files.

Architecture role: Suggest mode is the middle permission tier between
review (read-only analysis) and apply (writes files). It generates
code suggestions as markdown output that the user can copy-paste or
hand to the apply mode. This separation ensures the server never
writes files unless explicitly in apply mode.

Key design decisions:
- All output is markdown with fenced code blocks - never raw code.
  This prevents accidental execution and makes it clear these are
  suggestions, not committed changes.
- Skeletons adapt to the project's detected language from ProjectContext.
  If no language is set, defaults to Python-style pseudocode.
- Fixture suggestions are framework-aware (pytest fixtures vs jest
  beforeEach) based on detected test runners.

See also: docs/architecture/master-spec.md section 10 (mode-specific behaviour)
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _suggest_test_skeleton(finding_id: str) -> str:
    """Draft a test skeleton for a specific finding.

    Generates a code block with a test function template based on the
    finding's evidence (source file, gap type) and the project's
    detected language/test runner.

    Justification: Developers often know a test is missing but don't
    want to write boilerplate from scratch. This gives them a starting
    point with the right imports and structure.

    Args:
        finding_id: ID of the finding to generate a skeleton for.

    Returns:
        Markdown with fenced code block containing the test skeleton.

    Side effects: None - read-only, never writes files.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.project_context import _project_context

    f = _findings.get(finding_id)
    if not f:
        return f"Error: finding {finding_id} not found."

    # Determine source file and derive test name
    source = f.evidence.files[0] if f.evidence.files else "unknown_module"
    stem = Path(source).stem
    lang = _project_context.languages[0].value if _project_context.languages else "Python"

    lines = [f"# Suggested Test Skeleton for {f.id}: {f.title}", ""]

    if lang in ("Python",):
        lines.append(f"**File**: `tests/test_{stem}.py`")
        lines.append("")
        lines.append("```python")
        # Add import hint based on source path
        module_path = source.replace("/", ".").replace(".py", "")
        lines.append(f'"""Tests for {source} - addresses {f.gap_type.value} gap."""')
        lines.append("")
        lines.append(f"# import from {module_path}")
        lines.append("")
        lines.append("")
        lines.append(f"def test_{stem}_basic():")
        lines.append(f'    """Verify basic behavior of {stem}."""')
        lines.append(f"    # TODO: {f.recommended_action or 'Implement test'}")
        lines.append("    pass")
        if f.gap_type.value == "weak":
            lines.append("")
            lines.append("")
            lines.append(f"def test_{stem}_edge_cases():")
            lines.append(f'    """Verify edge cases and error paths for {stem}."""')
            lines.append("    # TODO: Add negative path tests, boundary conditions")
            lines.append("    pass")
        lines.append("```")
    elif lang in ("JavaScript", "TypeScript"):
        ext = "ts" if lang == "TypeScript" else "js"
        lines.append(f"**File**: `tests/{stem}.test.{ext}`")
        lines.append("")
        lines.append(f"```{ext.replace('ts', 'typescript').replace('js', 'javascript')}")
        lines.append(f"describe('{stem}', () => {{")
        lines.append("  it('should handle basic case', () => {")
        lines.append(f"    // TODO: {f.recommended_action or 'Implement test'}")
        lines.append("  });")
        lines.append("});")
        lines.append("```")
    else:
        # Generic pseudocode fallback
        lines.append(f"**Language**: {lang}")
        lines.append("")
        lines.append("```")
        lines.append(f"test_{stem}_basic:")
        lines.append(f"  # TODO: {f.recommended_action or 'Implement test'}")
        lines.append("```")

    return "\n".join(lines)


def _suggest_fixture_design(finding_id: str) -> str:
    """Draft fixture/setup code for a specific finding.

    Generates framework-appropriate fixture patterns (pytest fixtures,
    jest beforeEach, etc.) based on the project's detected test runner.

    Justification: Test setup is often the hardest part of writing a new
    test. Suggesting the fixture pattern reduces the barrier to action.

    Args:
        finding_id: ID of the finding to generate fixtures for.

    Returns:
        Markdown with fixture suggestions.

    Side effects: None - read-only.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.project_context import _project_context

    f = _findings.get(finding_id)
    if not f:
        return f"Error: finding {finding_id} not found."

    source = f.evidence.files[0] if f.evidence.files else "module"
    stem = Path(source).stem
    runner = _project_context.test_runners[0].value if _project_context.test_runners else "pytest"

    lines = [f"# Suggested Fixture Design for {f.id}", ""]

    if runner == "pytest":
        lines.append("```python")
        lines.append("import pytest")
        lines.append("")
        lines.append("")
        lines.append("@pytest.fixture")
        lines.append(f"def {stem}_fixture():")
        lines.append(f'    """Setup for {stem} tests."""')
        lines.append("    # TODO: Create test data, mock dependencies")
        lines.append("    yield {}")
        lines.append("    # TODO: Teardown if needed")
        lines.append("```")
    elif runner in ("Jest", "Vitest"):
        lines.append("```typescript")
        lines.append(f"describe('{stem}', () => {{")
        lines.append("  let fixture: any;")
        lines.append("")
        lines.append("  beforeEach(() => {")
        lines.append("    // TODO: Setup test data, mock dependencies")
        lines.append("    fixture = {};")
        lines.append("  });")
        lines.append("")
        lines.append("  afterEach(() => {")
        lines.append("    // TODO: Cleanup if needed")
        lines.append("  });")
        lines.append("});")
        lines.append("```")
    else:
        lines.append(f"**Runner**: {runner}")
        lines.append("")
        lines.append("```")
        lines.append(f"# Setup fixture for {stem}")
        lines.append("# TODO: Create test data, mock dependencies")
        lines.append("```")

    return "\n".join(lines)


def _suggest_ci_improvements() -> str:
    """Draft CI configuration improvements based on CI audit findings.

    Generates YAML snippets for GitHub Actions (or other CI systems)
    that address the issues found by the CI auditor.

    Justification: CI config is often copy-pasted and rarely reviewed.
    Concrete YAML snippets are more actionable than prose recommendations.

    Returns:
        Markdown with CI improvement suggestions and YAML snippets.

    Side effects: None - read-only.
    """
    from lacuna_mcp_server.tools.ci_auditor import _ci_findings

    if not _ci_findings:
        return "# CI Improvement Suggestions\n\nNo CI findings to address."

    lines = ["# CI Improvement Suggestions", ""]

    for f in _ci_findings.values():
        lines.append(f"## {f.id}: {f.title}")
        lines.append("")

        title_lower = f.title.lower()
        if "coverage" in title_lower:
            lines.append("Add a coverage upload step:")
            lines.append("")
            lines.append("```yaml")
            lines.append("- name: Upload coverage")
            lines.append("  uses: actions/upload-artifact@v4")
            lines.append("  with:")
            lines.append("    name: coverage-report")
            lines.append("    path: coverage/")
            lines.append("```")
        elif "matrix" in title_lower:
            lines.append("Add a matrix strategy for multi-version testing:")
            lines.append("")
            lines.append("```yaml")
            lines.append("strategy:")
            lines.append("  matrix:")
            lines.append("    python-version: ['3.11', '3.12', '3.13']")
            lines.append("  fail-fast: false")
            lines.append("```")
        elif "artifact" in title_lower:
            lines.append("Upload test artifacts for debugging failures:")
            lines.append("")
            lines.append("```yaml")
            lines.append("- name: Upload test results")
            lines.append("  if: always()")
            lines.append("  uses: actions/upload-artifact@v4")
            lines.append("  with:")
            lines.append("    name: test-results")
            lines.append("    path: test-results/")
            lines.append("```")
        elif "fail-fast" in title_lower:
            lines.append("Set explicit fail-fast to avoid hiding failures:")
            lines.append("")
            lines.append("```yaml")
            lines.append("strategy:")
            lines.append("  fail-fast: false")
            lines.append("```")
        else:
            lines.append(f"Review and address: {f.summary}")

        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register suggest mode tools.

    These tools generate code suggestions as markdown output without
    writing any files. They require audit_mode to be 'suggest' or 'apply'
    but this is enforced by convention, not by the tools themselves.
    """

    @mcp.tool()
    async def suggest_test_skeleton(ctx: Context, finding_id: str) -> str:
        """Draft a test skeleton for a specific finding.

        Generates a code block with imports, test function, and TODO markers
        based on the finding's evidence and the project's language/runner.
        Does NOT write any files - output is markdown only.
        """
        return _suggest_test_skeleton(finding_id)

    @mcp.tool()
    async def suggest_fixture_design(ctx: Context, finding_id: str) -> str:
        """Draft fixture/setup code for a specific finding.

        Generates framework-appropriate fixture patterns (pytest fixtures,
        jest beforeEach, etc.). Does NOT write any files.
        """
        return _suggest_fixture_design(finding_id)

    @mcp.tool()
    async def suggest_ci_improvements(ctx: Context) -> str:
        """Draft CI configuration improvements based on CI audit findings.

        Generates YAML snippets for GitHub Actions addressing issues found
        by audit_ci_config. Does NOT write any files.
        """
        return _suggest_ci_improvements()

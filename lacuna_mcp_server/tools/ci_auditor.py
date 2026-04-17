"""CI auditor tools for Phase 7 of the audit workflow.

This module analyzes CI configuration files (GitHub Actions, GitLab CI,
Jenkinsfile) for testing anti-patterns: missing matrix strategy, no artifact
upload, no fail-fast, and missing coverage steps. It reads CI YAML files and
performs keyword-based checks against a predefined checklist.

Architecture role: Phase 7 in the audit pipeline. Runs after gap detection
(Phase 5) and deep checks (Phase 6) because CI issues are orthogonal to
code-level gaps - they affect how tests are executed rather than what is tested.
Findings from this module feed into the scoring engine (scoring_engine.py) and
remediation planner (remediation_planner.py) in Phase 8.

Key design decisions:
- Keyword-based detection (substring search) rather than full YAML parsing.
  This is intentionally simple - CI configs vary wildly across providers and
  versions, so structural parsing would be brittle. Keyword search catches the
  common cases with high recall at the cost of some false positives.
- CI findings are stored in a separate dict (_ci_findings) rather than the
  main findings store in gap_detector.py. This keeps Phase 7 self-contained
  and avoids ID collisions (CI-001 vs GAP-001).
- Finding objects reuse the same Finding model from finding_models.py for
  consistency with the scoring engine, which expects Finding instances.

Internal flow: scan directory for CI config files -> read each file ->
check for keyword presence -> create Finding for each missing keyword ->
return summary.

See also: docs/architecture/master-spec.md section 6.7
See also: models/finding_models.py for Finding, GapType, Confidence enums
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.models.finding_models import (
    Confidence,
    Evidence,
    Finding,
    FindingCategory,
    GapType,
    RQPSTags,
)

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# CI findings are stored separately from the main findings in gap_detector.py
# to avoid ID namespace collisions and keep Phase 7 independently resettable.
# Keys are CI-prefixed IDs (e.g. "CI-001"). Values are Finding instances.
_ci_findings: dict[str, Finding] = {}

# Auto-incrementing counter for CI finding IDs. Reset to 1 when findings are
# cleared. Must stay in sync with _ci_findings - never decrement on delete.
_next_ci_id: int = 1


def _gen_ci_id() -> str:
    """Generate the next sequential CI finding ID (e.g. "CI-001").

    This exists as a separate function rather than inline because the ID
    format (zero-padded 3-digit) is used consistently and the global counter
    mutation is easier to reason about in one place.

    Returns:
        A string like "CI-001", "CI-002", etc.

    Side effects:
        Increments the module-level _next_ci_id counter.
    """
    global _next_ci_id
    fid = f"CI-{_next_ci_id:03d}"
    _next_ci_id += 1
    return fid


def _add_ci_finding(title: str, summary: str, risk: int = 2, evidence_files: list[str] | None = None) -> None:
    """Create and store a CI-specific finding.

    This is a convenience wrapper that constructs a Finding with CI-appropriate
    defaults (category=CI, gap_type=MISCONFIGURED, confidence=MEDIUM) so callers
    don't repeat boilerplate. All CI findings are misconfiguration issues by
    definition - the CI config exists but is missing a best-practice element.

    Args:
        title: Human-readable title for the finding (e.g. "No matrix strategy: .github/workflows/ci.yml").
        summary: Explanation of why this is a problem.
        risk: Risk score 1-5. Defaults to 2 (low-medium) because CI issues
            are typically process gaps, not security vulnerabilities.
        evidence_files: List of relative file paths that triggered this finding.

    Side effects:
        Adds a new Finding to the _ci_findings dict.
    """
    fid = _gen_ci_id()
    _ci_findings[fid] = Finding(
        id=fid,
        category=FindingCategory.CI,
        title=title,
        summary=summary,
        gap_type=GapType.MISCONFIGURED,
        risk=risk,
        confidence=Confidence.MEDIUM,
        evidence=Evidence(files=evidence_files or []),
        rqps=RQPSTags(risk=risk),
    )


# ──────────────────────────────────────────────
# CI config checks
# ──────────────────────────────────────────────

# Checklist of keywords to look for in CI config content.
# Each tuple: (keyword_to_find, title_if_missing, summary_if_missing, risk_score).
# These are checked via substring match on lowercased file content.
# Risk scores: 1=low (fail-fast is nice-to-have), 3=high (no coverage is a real gap).
_CHECKS: list[tuple[str, str, str, int]] = [
    ("matrix", "No matrix strategy", "CI lacks matrix strategy for multi-version testing", 2),
    ("upload-artifact", "No artifact upload", "CI does not upload test artifacts for debugging", 2),
    ("fail-fast", "No fail-fast config", "CI matrix lacks explicit fail-fast configuration", 1),
    ("coverage", "No coverage step", "CI does not generate or upload coverage reports", 3),
]


def _audit_ci_config(directory: str = ".") -> str:
    """Analyze CI configuration files for testing anti-patterns.

    Scans for GitHub Actions (.github/workflows/*.yml), GitLab CI
    (.gitlab-ci.yml), and Jenkinsfile. For each file found, checks
    whether each keyword in _CHECKS is present. Missing keywords
    generate findings.

    This is the main entry point for Phase 7. It should be called after
    Phases 5-6 (gap detection and deep checks) are complete.

    Args:
        directory: Root directory to scan for CI config files.

    Returns:
        Markdown summary stating how many files were analyzed and how
        many issues were found. Returns a "no files found" message if
        no CI configs exist.

    Side effects:
        Populates _ci_findings with any detected issues. Does NOT clear
        previous findings - call _clear_ci_findings() first if re-running.
        Performs filesystem I/O to read CI config files.
    """
    root = Path(directory)
    ci_files: list[Path] = []

    # Search for CI configs from the most common providers.
    # Jenkinsfile has no extension so it's matched by exact name.
    for pattern in [".github/workflows/*.yml", ".github/workflows/*.yaml", ".gitlab-ci.yml", "Jenkinsfile"]:
        ci_files.extend(root.glob(pattern))

    if not ci_files:
        return "# CI Audit\n\nNo CI configuration files found."

    for ci_file in ci_files:
        try:
            content = ci_file.read_text(errors="ignore").lower()
        except OSError:
            continue

        rel_path = str(ci_file.relative_to(root))

        # Check each keyword against the lowercased file content.
        # A missing keyword means the CI config lacks that best practice.
        for keyword, title, summary, risk in _CHECKS:
            if keyword not in content:
                _add_ci_finding(
                    title=f"{title}: {rel_path}",
                    summary=summary,
                    risk=risk,
                    evidence_files=[rel_path],
                )

    return f"# CI Audit Complete\n\nAnalyzed {len(ci_files)} CI file(s). Found {len(_ci_findings)} issue(s)."


def _list_ci_findings() -> str:
    """List all CI-specific findings as a markdown bullet list.

    Separate from the main list_findings in gap_detector.py because CI
    findings live in their own namespace and are queried independently
    during Phase 7.

    Returns:
        Markdown-formatted list with finding ID, title, and risk score.
        Returns "No CI findings." if the store is empty.
    """
    if not _ci_findings:
        return "No CI findings."
    lines = [f"# CI Findings ({len(_ci_findings)})", ""]
    for f in _ci_findings.values():
        lines.append(f"- **{f.id}** {f.title} (risk:{f.risk})")
    return "\n".join(lines)


def _get_ci_summary() -> str:
    """Return a brief CI audit summary with total finding count.

    Returns:
        Markdown string with the total number of CI findings.
    """
    return f"# CI Audit Summary\n\n- **Total findings**: {len(_ci_findings)}"


def _clear_ci_findings() -> str:
    """Reset all CI findings and the ID counter.

    Used when re-running the CI audit from scratch. Resets _next_ci_id
    to 1 so IDs start fresh.

    Returns:
        Confirmation string.

    Side effects:
        Clears _ci_findings dict and resets _next_ci_id to 1.
    """
    global _next_ci_id
    _ci_findings.clear()
    _next_ci_id = 1
    return "CI findings cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register CI auditor tools with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules.
    Registers three query tools (audit, list, summary) for Phase 7.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers audit_ci_config, list_ci_findings, and get_ci_summary
        tools on the server.
    """

    @mcp.tool()
    async def audit_ci_config(ctx: Context, directory: str = ".") -> str:
        """Analyze CI configuration for testing issues.

        Checks for missing matrix strategy, artifact upload, fail-fast,
        and coverage steps in GitHub Actions, GitLab CI, etc.
        """
        return _audit_ci_config(directory=directory)

    @mcp.tool()
    async def list_ci_findings(ctx: Context) -> str:
        """List CI-specific findings from the audit."""
        return _list_ci_findings()

    @mcp.tool()
    async def get_ci_summary(ctx: Context) -> str:
        """Get a summary of the CI audit results."""
        return _get_ci_summary()

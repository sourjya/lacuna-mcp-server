"""CI auditor tools for Phase 7 of the audit workflow.

Analyzes CI configuration files for testing issues: missing matrix
strategy, no artifact upload, no fail-fast, missing coverage steps.
Reads CI YAML files and checks for common anti-patterns.

Global state: _ci_findings dict. Reset via _clear_ci_findings().

See also: docs/architecture/master-spec.md section 6.7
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

_ci_findings: dict[str, Finding] = {}
_next_ci_id: int = 1


def _gen_ci_id() -> str:
    global _next_ci_id
    fid = f"CI-{_next_ci_id:03d}"
    _next_ci_id += 1
    return fid


def _add_ci_finding(title: str, summary: str, risk: int = 2, evidence_files: list[str] | None = None) -> None:
    """Add a CI-specific finding."""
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

# Keywords to check for in CI config content
_CHECKS: list[tuple[str, str, str, int]] = [
    # (keyword_to_find, title_if_missing, summary_if_missing, risk)
    ("matrix", "No matrix strategy", "CI lacks matrix strategy for multi-version testing", 2),
    ("upload-artifact", "No artifact upload", "CI does not upload test artifacts for debugging", 2),
    ("fail-fast", "No fail-fast config", "CI matrix lacks explicit fail-fast configuration", 1),
    ("coverage", "No coverage step", "CI does not generate or upload coverage reports", 3),
]


def _audit_ci_config(directory: str = ".") -> str:
    """Analyze CI configuration files for testing issues.

    Scans for GitHub Actions, GitLab CI, and other CI config files,
    then checks for common anti-patterns.

    Args:
        directory: Root directory to scan.

    Returns:
        Markdown summary of CI audit findings.
    """
    root = Path(directory)
    ci_files: list[Path] = []

    # Find CI config files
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
    """List CI-specific findings."""
    if not _ci_findings:
        return "No CI findings."
    lines = [f"# CI Findings ({len(_ci_findings)})", ""]
    for f in _ci_findings.values():
        lines.append(f"- **{f.id}** {f.title} (risk:{f.risk})")
    return "\n".join(lines)


def _get_ci_summary() -> str:
    """Return CI audit summary."""
    return f"# CI Audit Summary\n\n- **Total findings**: {len(_ci_findings)}"


def _clear_ci_findings() -> str:
    """Reset CI findings."""
    global _next_ci_id
    _ci_findings.clear()
    _next_ci_id = 1
    return "CI findings cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register CI auditor tools."""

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

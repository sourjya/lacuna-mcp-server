"""CI auditor tools for Phase 7 of the audit workflow.

This module analyzes CI configuration files (GitHub Actions, GitLab CI,
Jenkinsfile) for testing anti-patterns: missing matrix strategy, no artifact
upload and missing coverage steps, only in CI files that run tests. It reads
CI YAML files and performs keyword-based checks against a predefined checklist.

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

import json as _json
import re
import shutil
import subprocess
import time
from pathlib import Path

from loguru import logger

from lacuna_mcp_server.utils.finding_store import FindingStore
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# CI findings are stored separately from the main findings in gap_detector.py
# to avoid ID namespace collisions and keep Phase 7 independently resettable.
# Uses FindingStore to encapsulate dict storage and ID generation.
_store = FindingStore("CI")

# Alias so existing code that reads _ci_findings (list_ci_findings, get_ci_summary,
# audit_ci_config) continues to work without changes.
_ci_findings = _store.findings


def _add_ci_finding(
    title: str,
    summary: str,
    risk: int = 2,
    evidence_files: list[str] | None = None,
    rule_id: str = "lacuna-ci-config",
    why: str = "",
    fix: str = "",
    symbol: str = "",
) -> None:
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
        rule_id: Stable rule identifier used for the fingerprint and hints.
        why: One-line reason this finding matters.
        fix: Concrete CI change that resolves the finding.
        symbol: Symbol or job name for CI rules that target one.

    Side effects:
        Adds a new Finding to the _ci_findings dict.
    """
    _store.add(
        category="ci",
        title=title,
        summary=summary,
        gap_type="misconfigured",
        risk=risk,
        confidence="medium",
        evidence_files=evidence_files,
        rule_id=rule_id,
        why=why,
        fix=fix,
        symbol=symbol,
    )


# ──────────────────────────────────────────────
# CI config checks
# ──────────────────────────────────────────────

# Checklist of keywords to look for in CI config content.
# Each tuple: (keyword, title_if_missing, summary_if_missing, risk_score,
#              rule_id, why, fix).
# These are checked via substring match on lowercased file content.
# Risk scores: 2=medium (matrix, artifacts), 3=high (no coverage is a real gap).
# There is no fail-fast check: GitHub already defaults strategy.fail-fast to
# true, so its absence is not a gap (LCN-9 item 14).
_CHECKS: list[tuple[str, str, str, int, str, str, str]] = [
    (
        "matrix",
        "No matrix strategy",
        "CI lacks matrix strategy for multi-version testing",
        2,
        "lacuna-ci-matrix",
        "Only one runtime version is tested, so version-specific failures ship.",
        "Add strategy.matrix with every supported runtime version to the job.",
    ),
    (
        "upload-artifact",
        "No artifact upload",
        "CI does not upload test artifacts for debugging",
        2,
        "lacuna-ci-artifacts",
        "Failed test output is lost when the runner is recycled.",
        "Add an actions/upload-artifact step for test reports and logs.",
    ),
    (
        "coverage",
        "No coverage step",
        "CI does not generate or upload coverage reports",
        3,
        "lacuna-ci-coverage",
        "Coverage is never measured, so untested code can merge unnoticed.",
        "Add a coverage run (for example pytest --cov) and upload the report.",
    ),
]


# Commands that run a test suite. A CI file with none of them (release,
# lint, docs, deploy) gets no test checks, so it is not told to add a test
# matrix or coverage (LCN-9 item 14). Matched on words, outside comments.
_TEST_COMMAND = re.compile(
    r"\b(pytest|tox|nox|jest|vitest|mocha|phpunit|rspec|ctest|"
    r"(go|cargo|dotnet|mvn|gradle|gradlew|swift|mix|deno|bun)\s+test|"
    r"(npm|yarn|pnpm)\s+(run\s+)?test|make\s+test|python\s+-m\s+(pytest|unittest))\b"
)


def _runs_tests(content: str) -> bool:
    """Return True when a CI file runs a test command outside comments.

    Args:
        content: Lowercased CI file text.

    Returns:
        True if any non-comment part of a line matches _TEST_COMMAND.
    """
    for line in content.splitlines():
        code = line.split(" #", 1)[0]
        if code.lstrip().startswith("#"):
            continue
        if _TEST_COMMAND.search(code):
            return True
    return False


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
        if not _runs_tests(content):
            continue

        # Check each keyword against the lowercased file content.
        # A missing keyword means the CI config lacks that best practice.
        for keyword, title, summary, risk, rule_id, why, fix in _CHECKS:
            if keyword not in content:
                _add_ci_finding(
                    title=f"{title}: {rel_path}",
                    summary=summary,
                    risk=risk,
                    evidence_files=[rel_path],
                    rule_id=rule_id,
                    why=why,
                    fix=fix,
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

    Used when re-running the CI audit from scratch. Resets the ID generator
    so IDs start fresh.

    Returns:
        Confirmation string.

    Side effects:
        Clears _ci_findings dict and resets _id_gen.
    """
    _store.clear()
    return "CI findings cleared."


# ──────────────────────────────────────────────
# External CI linter integration
# ──────────────────────────────────────────────

# Dispatch config for external CI linters. Each entry maps a CI system
# to its linter binary, arguments, and target file pattern.
CI_LINTERS: dict[str, dict[str, str | list[str]]] = {
    "github_actions": {
        "binary": "actionlint",
        "args": ["-format", "{{json .}}"],
        "target_pattern": ".github/workflows/*.yml",
    },
    "gitlab": {
        "binary": "glab",
        "args": ["ci", "lint"],
        "target_pattern": ".gitlab-ci.yml",
    },
    "circleci": {
        "binary": "circleci",
        "args": ["config", "validate"],
        "target_pattern": ".circleci/config.yml",
    },
}

# Subprocess timeout for linter invocations (seconds).
_LINTER_TIMEOUT: int = 30


def _check_linter_available(binary: str) -> bool:
    """Check if a linter binary is available on PATH.

    Args:
        binary: Name of the binary to check (e.g., 'actionlint').

    Returns:
        True if the binary is found, False otherwise.
    """
    return shutil.which(binary) is not None


def _parse_actionlint_output(stdout: str) -> list[dict]:
    """Parse actionlint JSON output into a list of issue dicts.

    actionlint with `-format '{{json .}}'` outputs a JSON array of objects
    with message, filepath, line, column, and kind fields.

    Args:
        stdout: Raw stdout from actionlint subprocess.

    Returns:
        List of issue dicts, or empty list on parse failure.
    """
    if not stdout.strip():
        return []
    try:
        return _json.loads(stdout)
    except (ValueError, _json.JSONDecodeError):
        return []


def _parse_glab_output(stdout: str, stderr: str) -> list[dict]:
    """Parse glab ci lint output into a list of issue dicts.

    glab outputs 'Syntax is correct' on success, or error text on failure.

    Args:
        stdout: Raw stdout from glab subprocess.
        stderr: Raw stderr from glab subprocess.

    Returns:
        List of issue dicts (empty if valid, one entry per error line).
    """
    combined = (stdout + stderr).strip()
    if "syntax is correct" in combined.lower():
        return []
    # Each non-empty line that isn't "syntax is correct" is an issue
    issues = []
    for line in combined.splitlines():
        line = line.strip()
        if line and "syntax is correct" not in line.lower():
            issues.append({"message": line, "filepath": ".gitlab-ci.yml", "line": 0})
    return issues if issues else []


def _parse_circleci_output(stdout: str, stderr: str) -> list[dict]:
    """Parse circleci config validate output into a list of issue dicts.

    circleci outputs 'is valid' on success, or error text on failure.

    Args:
        stdout: Raw stdout from circleci subprocess.
        stderr: Raw stderr from circleci subprocess.

    Returns:
        List of issue dicts (empty if valid, one entry per error).
    """
    combined = (stdout + stderr).strip()
    if "is valid" in combined.lower():
        return []
    issues = []
    for line in combined.splitlines():
        line = line.strip()
        if line:
            issues.append({"message": line, "filepath": ".circleci/config.yml", "line": 0})
    return issues if issues else []


def _lint_ci_config(ci_system: str, directory: str = ".") -> str:
    """Run an external CI linter and store findings.

    Invokes the appropriate linter binary as a subprocess, parses its output,
    and creates CI findings for each issue found. Skips gracefully if the
    binary is not installed.

    Args:
        ci_system: CI system key (must be in CI_LINTERS).
        directory: Root directory of the project.

    Returns:
        Summary string with linter results or unavailability message.

    Side effects:
        May add findings to _ci_findings via _add_ci_finding.
        Logs subprocess details at DEBUG level.
    """
    if ci_system not in CI_LINTERS:
        supported = ", ".join(CI_LINTERS.keys())
        return f"Error: unsupported CI system '{ci_system}'. Supported: {supported}"

    config = CI_LINTERS[ci_system]
    binary = config["binary"]

    if not _check_linter_available(binary):
        return f"Linter '{binary}' not found on PATH. Install it to enable CI linting."

    # Build command
    cmd = [binary] + list(config["args"])
    root = Path(directory)

    # For actionlint, append target files
    if ci_system == "github_actions":
        targets = list(root.glob(config["target_pattern"]))
        if not targets:
            return "No GitHub Actions workflow files found."
        cmd.extend(str(t) for t in targets)

    # Run subprocess with timeout and observability logging
    start = time.time()
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=_LINTER_TIMEOUT,
            cwd=directory,
        )
        duration_ms = int((time.time() - start) * 1000)
        logger.debug(
            "CI linter subprocess: cmd={cmd} exit={exit} duration={dur}ms stderr={err}",
            cmd=" ".join(cmd),
            exit=result.returncode,
            dur=duration_ms,
            err=result.stderr[:500] if result.stderr else "",
        )
    except subprocess.TimeoutExpired:
        return f"Linter '{binary}' timed out after {_LINTER_TIMEOUT}s."
    except OSError as e:
        return f"Error running '{binary}': {e}"

    # Parse output based on CI system
    if ci_system == "github_actions":
        issues = _parse_actionlint_output(result.stdout)
    elif ci_system == "gitlab":
        issues = _parse_glab_output(result.stdout, result.stderr)
    elif ci_system == "circleci":
        issues = _parse_circleci_output(result.stdout, result.stderr)
    else:
        issues = []

    # Create findings for each issue
    for issue in issues:
        _add_ci_finding(
            title=f"Lint: {issue.get('message', 'unknown issue')[:80]}",
            summary=issue.get("message", ""),
            risk=2,
            evidence_files=[issue.get("filepath", "")],
            rule_id="lacuna-ci-lint",
            why=f"CI linter reported: {issue.get('message', 'unknown issue')[:160]}",
            fix="Apply the linter's suggested change to the CI configuration file.",
        )

    if issues:
        return f"Linter '{binary}' found {len(issues)} issue(s)."
    return f"Linter '{binary}' passed - no issues found."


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

        Checks test-running CI files for missing matrix strategy, artifact upload,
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

    @mcp.tool()
    async def lint_ci_config(ctx: Context, ci_system: str, directory: str = ".") -> str:
        """Run external CI linters (actionlint, glab ci lint, circleci config validate).

        Requires the linter binary to be installed. Skips gracefully if unavailable.
        Findings are stored as CI- prefixed entries in the CI findings store.
        Supported ci_system values: github_actions, gitlab, circleci.
        """
        return _lint_ci_config(ci_system=ci_system, directory=directory)

"""Small default tool profile for Lacuna (task A5, contract v1.0).

The default `core` profile exposes five tools so the agent starts with a
small, clear surface instead of 76 tools:

- scan: run selected detectors over a scope and write findings.json.
- summary: counts by gap type, tier and module in under 40 lines.
- list_findings: compact list across every detector store.
- get_finding: one finding with its hints and fingerprint.
- explain_rule: the why and fix for a rule ID.

The full profile registers the original tool modules unchanged. This file
is the only place that defines the core surface, so server.py can choose
between profiles with one environment variable.

See also: lacuna_mcp_server/scan.py for the shared deterministic scan
See also: lacuna_mcp_server/tools/local_gate_auditor.py for LG rules
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from lacuna_mcp_server.models.finding_models import Finding
from lacuna_mcp_server.tools.local_gate_auditor import LOCAL_GATE_RULES
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Rule explanations
# ──────────────────────────────────────────────

# Detector rules that are not in the local-gate metadata. Keeping the
# explanation next to the profile means `explain_rule` works without a
# findings store being populated.
_DETECTOR_RULES: dict[str, tuple[str, str]] = {
    "lacuna-unmapped-source": (
        "No test maps to this source file by name or coverage.",
        "Create a test file that imports and exercises the source file.",
    ),
    "lacuna-low-coverage": (
        "Line coverage is below the 50% floor.",
        "Add tests that execute the file's main branches.",
    ),
    "lacuna-weak-branches": (
        "Line coverage is high but branch coverage is below 50%.",
        "Add tests for the untaken branches.",
    ),
    "lacuna-incidental-coverage": (
        "Only unrelated tests execute this file; no test targets it.",
        "Add a test file that imports and asserts on it.",
    ),
    "lacuna-mutation-candidate": (
        "Business-critical code has coverage but possibly shallow assertions.",
        "Run mutmut or Stryker and strengthen assertions that let mutants survive.",
    ),
    "lacuna-flaky-test": (
        "The test name or path suggests timing or shared-state dependence.",
        "Replace sleeps with polling and isolate shared state in function-scoped fixtures.",
    ),
    "lacuna-no-benchmark": (
        "A performance-sensitive path has no benchmark test.",
        "Add a benchmark or timing-budget test.",
    ),
    "lacuna-no-fuzz-test": (
        "A parser or input handler has no fuzz or property-based test.",
        "Add a Hypothesis test that feeds malformed input.",
    ),
    "lacuna-isolation-check": (
        "A large or end-to-end test may share data or environment state.",
        "Use function-scoped fixtures and roll back state after each test.",
    ),
    "lacuna-ci-matrix": (
        "Only one runtime version is tested.",
        "Add strategy.matrix with every supported runtime version.",
    ),
    "lacuna-ci-artifacts": (
        "Failed test output is lost when the runner is recycled.",
        "Upload test reports and logs with actions/upload-artifact.",
    ),
    "lacuna-ci-fail-fast": (
        "A failing matrix leg keeps the other legs running.",
        "Set strategy.fail-fast: true on the test job.",
    ),
    "lacuna-ci-coverage": (
        "Coverage is never measured, so untested code can merge unnoticed.",
        "Run coverage in CI and upload the report.",
    ),
    "lacuna-ci-lint": (
        "The CI linter reported a configuration problem.",
        "Apply the linter's suggested change to the CI file.",
    ),
}


def _semgrep_rule_text(rule_id: str) -> str:
    """Return the bundled Semgrep rule text for a rule ID, or "" .

    The rules directory is small and static, so a simple block scan avoids
    adding a YAML dependency to the runtime.
    """
    rules_dir = Path(__file__).parent / "rules"
    for rule_file in sorted(rules_dir.glob("*.yml")):
        for block in rule_file.read_text().split("\n  - id:")[1:]:
            if block.strip().startswith(rule_id):
                return f"# {rule_id}\n\n{block.strip()}"
    return ""


def _explain_rule(rule_id: str) -> str:
    """Return the why and fix for a rule ID.

    Args:
        rule_id: A rule such as LG-01 or lacuna-no-assertion.

    Returns:
        Three lines (rule, why, fix), the Semgrep rule text, or an error.
    """
    if rule_id in LOCAL_GATE_RULES:
        rule = LOCAL_GATE_RULES[rule_id]
        return f"{rule_id}\nwhy: {rule['why']}\nfix: {rule['fix']}"
    if rule_id in _DETECTOR_RULES:
        why, fix = _DETECTOR_RULES[rule_id]
        return f"{rule_id}\nwhy: {why}\nfix: {fix}"
    semgrep_text = _semgrep_rule_text(rule_id)
    if semgrep_text:
        return semgrep_text
    return f"Error: unknown rule '{rule_id}'."


# ──────────────────────────────────────────────
# Finding collection shared by the core tools
# ──────────────────────────────────────────────


def _all_findings() -> list[Finding]:
    """Return every finding from the gap, CI and local gate stores."""
    from lacuna_mcp_server.tools.ci_auditor import _ci_findings
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.local_gate_auditor import _local_gate_findings

    return list(_findings.values()) + list(_ci_findings.values()) + list(_local_gate_findings.values())


def _module_for(finding: Finding) -> str:
    """Return a short module label for the finding's first evidence path."""
    path = ""
    if finding.evidence.files:
        path = finding.evidence.files[0]
    elif finding.affected_paths:
        path = finding.affected_paths[0]
    parts = Path(path).parts
    if not parts:
        return "unknown"
    if parts[0] in {"src", "tests", "backend", "frontend"} and len(parts) > 1:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def _summary() -> str:
    """Summarise findings by gap type, tier and module in under 40 lines.

    Returns:
        Markdown with a total, three fixed-size sections and at most eight
        module rows. The cap keeps the output inside the core profile's
        40-line budget even for large repositories.
    """
    findings = _all_findings()
    if not findings:
        return "# Lacuna Summary\n\nNo findings."

    from lacuna_mcp_server.tools.scoring_engine import classify_tier

    by_gap = Counter(f.gap_type.value for f in findings)
    by_tier = Counter(classify_tier(f.priority_score) for f in findings)
    by_module = Counter(_module_for(f) for f in findings)

    lines = ["# Lacuna Summary", "", f"Total: {len(findings)} finding(s)", "", "## By gap type"]
    for gap_type, count in sorted(by_gap.items()):
        lines.append(f"- {gap_type}: {count}")
    lines.extend(["", "## By tier"])
    for tier in ("NOW", "NEXT", "LATER"):
        lines.append(f"- {tier}: {by_tier.get(tier, 0)}")
    lines.extend(["", "## By module"])
    for module, count in by_module.most_common(8):
        lines.append(f"- {module}: {count}")
    return "\n".join(lines)


def _list_findings(gap_type: str | None = None) -> str:
    """List findings across all detector stores, optionally by gap type."""
    findings = _all_findings()
    if gap_type:
        findings = [f for f in findings if f.gap_type.value == gap_type]
    if not findings:
        return "No findings found."
    lines = [f"# Findings ({len(findings)})", ""]
    for finding in findings:
        lines.append(
            f"- **{finding.id}** [{finding.rule_id}/{finding.gap_type.value}] "
            f"{finding.title} (risk:{finding.risk}, {finding.confidence.value})"
        )
    return "\n".join(lines)


def _get_finding(finding_id: str) -> str:
    """Return one finding with its contract fields, or an error."""
    for finding in _all_findings():
        if finding.id == finding_id:
            return "\n".join(
                [
                    f"# {finding.id}: {finding.title}",
                    "",
                    f"- **Rule**: {finding.rule_id}",
                    f"- **Fingerprint**: {finding.fingerprint}",
                    f"- **Location**: {finding.location}",
                    f"- **Gap type**: {finding.gap_type.value}",
                    f"- **Blocking**: {finding.blocking}",
                    f"- **Why**: {finding.why}",
                    f"- **Fix**: {finding.fix}",
                ]
            )
    return f"Error: finding {finding_id} not found."


def _scan(detectors: list[str] | None = None, scope: str = ".") -> str:
    """Run selected detectors over a scope and write findings.json.

    Args:
        detectors: Any of "gaps", "ci", "local_gates". None runs all three.
        scope: Repository root to audit.

    Returns:
        A one-line summary and the report path, or an error.

    Side effects:
        Clears detector state, runs the audit pipeline and writes
        `.lacuna/findings.json` under the scope.
    """
    from lacuna_mcp_server.scan import collect_findings, reset_scan_state, write_findings
    from lacuna_mcp_server.tools.ci_auditor import _audit_ci_config
    from lacuna_mcp_server.tools.coverage_analyzer import _build_static_test_map
    from lacuna_mcp_server.tools.gap_detector import _detect_gaps
    from lacuna_mcp_server.tools.local_gate_auditor import _audit_local_gates
    from lacuna_mcp_server.tools.project_context import _detect_project_stack, _set_project_context
    from lacuna_mcp_server.tools.scoring_engine import _score_all_findings
    from lacuna_mcp_server.tools.test_inventory import _run_inventory_scan

    root = Path(scope)
    if not root.is_dir():
        return f"Error: scope is not a directory: {scope}"

    aliases = {"gap": "gaps", "local": "local_gates", "local-gate": "local_gates", "local_gates": "local_gates"}
    requested = [aliases.get(name, name) for name in (detectors or [])]
    unknown = sorted(set(requested) - {"gaps", "ci", "local_gates"})
    if unknown:
        return f"Error: unknown detector(s): {', '.join(unknown)}"

    reset_scan_state()
    _detect_project_stack(str(root))
    _set_project_context(description=f"Core scan of {root}", repo_root=str(root))
    _run_inventory_scan(str(root))
    _build_static_test_map()

    if not requested or "gaps" in requested:
        _detect_gaps()
    if not requested or "ci" in requested:
        _audit_ci_config(str(root))
    if not requested or "local_gates" in requested:
        _audit_local_gates(str(root))
    _score_all_findings()

    findings = collect_findings()
    report = write_findings(root, findings).resolve()
    return f"Scan complete: {len(findings)} finding(s). Report: {report}"


# ──────────────────────────────────────────────
# MCP registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register the five core-profile tools on the provided server.

    The full profile does not call this function; it registers the
    original tool modules instead.

    Side effects: registers scan, summary, list_findings, get_finding and
    explain_rule on the provided FastMCP server.
    """

    @mcp.tool()
    async def scan(ctx: Context, detectors: list[str] | None = None, scope: str = ".") -> str:
        """Run Lacuna detectors over a scope and write the findings file.

        detectors may contain "gaps", "ci" and "local_gates". An empty
        list runs all three. scope is the repository root.
        """
        return _scan(detectors=detectors, scope=scope)

    @mcp.tool()
    async def summary(ctx: Context) -> str:
        """Return counts by gap type, tier and module in under 40 lines."""
        return _summary()

    @mcp.tool()
    async def list_findings(ctx: Context, gap_type: str | None = None) -> str:
        """List findings from every detector, optionally filtered by gap type."""
        return _list_findings(gap_type=gap_type)

    @mcp.tool()
    async def get_finding(ctx: Context, finding_id: str) -> str:
        """Show one finding's rule, fingerprint, location, why and fix."""
        return _get_finding(finding_id)

    @mcp.tool()
    async def explain_rule(ctx: Context, rule_id: str) -> str:
        """Explain a rule ID with its why and concrete fix."""
        return _explain_rule(rule_id)

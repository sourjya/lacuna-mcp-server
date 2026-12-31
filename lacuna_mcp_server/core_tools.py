"""Small default tool profile for Lacuna (task A5, contract v1.0).

The default `core` profile exposes nine tools so the agent starts with a
small, clear surface instead of 76 tools:

- scan: run selected detectors over a scope and write findings.json.
- summary: counts by gap type, tier and module in under 40 lines.
- list_findings: compact list across every detector store.
- get_finding: one finding with its hints and fingerprint.
- explain_rule: the why and fix for a rule ID.
- impact_questions / record_impact_answer: the guided impact setup
  (LCN-10 step 5); the agent asks, the person answers. Removed in phase 4
  (LCN-25) in favour of the review tools below.
- impact_review / impact_record_answer: the review screen (LCN-21, spec
  4.5); the agent asks, the person answers, the person's words are quoted.

The full profile registers the original tool modules unchanged. This file
is the only place that defines the core surface, so server.py can choose
between profiles with one environment variable.

See also: lacuna_mcp_server/scan.py for the shared deterministic scan
See also: lacuna_mcp_server/tools/local_gate_auditor.py for LG rules
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from lacuna_mcp_server.models.finding_models import Finding
from lacuna_mcp_server.tools.local_gate_auditor import LOCAL_GATE_RULES
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Rule explanations
# ──────────────────────────────────────────────

# Rule text for detector rules lives once, in rules/registry.json (LCN-11).
# The registry also feeds docs/guide/pillars.md and the Kiro Rails rule map,
# so a rule's why/fix cannot drift between the tool and the docs. Reading it
# at import time keeps `explain_rule` working without a findings store.
_REGISTRY: dict[str, dict] = {
    rule["id"]: rule
    for rule in json.loads((Path(__file__).parent / "rules" / "registry.json").read_text(encoding="utf-8"))["rules"]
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
        Three lines (rule, why, fix), the Semgrep rule text, a "planned"
        note for a registered check not built yet, or an error.
    """
    if rule_id in LOCAL_GATE_RULES:
        rule = LOCAL_GATE_RULES[rule_id]
        return f"{rule_id}\nwhy: {rule['why']}\nfix: {rule['fix']}"
    rule = _REGISTRY.get(rule_id, {})
    if rule.get("why") and rule.get("fix"):
        return f"{rule_id}\nwhy: {rule['why']}\nfix: {rule['fix']}"
    semgrep_text = _semgrep_rule_text(rule_id)
    if semgrep_text:
        return semgrep_text
    if rule.get("status") == "planned":
        # A registered but unbuilt check: say so rather than "unknown rule".
        return f"{rule_id}\nplanned, not built yet: {rule['asks']}"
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

    by_gap = Counter(f.gap_type.value for f in findings)
    # R-QPS v2 tier set by the scan (ADR-001). A finding no scan has ranked
    # is counted apart, never guessed into a tier (LCN-15 removed v1).
    by_tier = Counter(f.tier or "unranked" for f in findings)
    by_module = Counter(_module_for(f) for f in findings)

    lines = ["# Lacuna Summary", "", f"Total: {len(findings)} finding(s)", "", "## By gap type"]
    for gap_type, count in sorted(by_gap.items()):
        lines.append(f"- {gap_type}: {count}")
    lines.extend(["", "## By tier"])
    for tier in ("NOW", "NEXT", "LATER", "CHECK"):
        lines.append(f"- {tier}: {by_tier.get(tier, 0)}")
    if by_tier.get("unranked"):
        lines.append(f"- unranked: {by_tier['unranked']}")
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

    findings = collect_findings()
    from lacuna_mcp_server.tools.ranking import rank_findings

    rank_findings(findings, root)
    report = write_findings(root, findings).resolve()
    return f"Scan complete: {len(findings)} finding(s). Report: {report}"


# ──────────────────────────────────────────────
# Impact setup (LCN-10 step 5, ADR-001 decision 3)
# ──────────────────────────────────────────────


def _impact_questions(scope: str = ".") -> str:
    """Return the guided impact questions for a repo as JSON text.

    The agent shows these to the person word for word and relays the
    person's choice to `record_impact_answer`.
    """
    from lacuna_mcp_server.impact.guided import impact_questions

    root = Path(scope)
    if not root.is_dir():
        return f"Error: scope is not a directory: {scope}"
    return json.dumps(impact_questions(root), indent=2)


def _record_impact_answer(scope: str, path: str, answer: str, answered_by: str, reason: str | None = None) -> str:
    """Record a person's impact answer, or say which guard refused it."""
    from lacuna_mcp_server.impact.guided import ImpactAnswerError, record_impact_answer

    root = Path(scope)
    if not root.is_dir():
        return f"Error: scope is not a directory: {scope}"
    try:
        area = record_impact_answer(root, path, answer, answered_by=answered_by, reason=reason)
    except ImpactAnswerError as exc:
        return f"Refused: {exc}"
    if area is None:
        return f"{path}: not sure, nothing recorded"
    return f"{path}: impact {area['impact']}, {area['source']}"


def _impact_review(scope: str = ".") -> str:
    """Return the review rows, question and answers for a repo as JSON text."""
    from lacuna_mcp_server.impact.review import review_document

    root = Path(scope)
    if not root.is_dir():
        return f"Error: scope is not a directory: {scope}"
    try:
        return json.dumps(review_document(root), indent=2)
    except ValueError as exc:  # a broken rules or impact file
        return f"Error: {exc}"


def _impact_record_answer(scope: str, path: str, answer: int | str, quote: str = "", reason: str = "") -> str:
    """Record the user's review answer, or say which guard refused it."""
    from lacuna_mcp_server.impact.review import ReviewError, impact_record_answer

    root = Path(scope)
    if not root.is_dir():
        return f"Error: scope is not a directory: {scope}"
    try:
        written = impact_record_answer(root, path, answer, reason=reason, quote=quote)
    except ReviewError as exc:
        return f"Refused: {exc}"
    except ValueError as exc:  # a broken rules or impact file
        return f"Error: {exc}"
    if not written:
        return f"{path}: not sure, nothing written"
    return "; ".join(f"{e['path']}: level {e['level']}, confirmed" for e in written)


# ──────────────────────────────────────────────
# MCP registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register the nine core-profile tools on the provided server.

    The full profile does not call this function; it registers the
    original tool modules instead.

    Side effects: registers scan, summary, list_findings, get_finding,
    explain_rule, impact_questions, record_impact_answer, impact_review
    and impact_record_answer on the provided FastMCP server.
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

    @mcp.tool()
    async def impact_questions(ctx: Context, scope: str = ".") -> str:
        """List the guided impact questions (up to six areas, then two open ones).

        Show each question and its answers to the person exactly as given.
        You may ask; you must never answer for the person.
        """
        return _impact_questions(scope)

    @mcp.tool()
    async def record_impact_answer(
        ctx: Context, path: str, answer: str, answered_by: str, scope: str = ".", reason: str | None = None
    ) -> str:
        """Save the person's answer for one area of .lacuna/impact.json.

        answer is one of the labels impact_questions returned, or "Not sure".
        answered_by must be "person" and only when the person chose it; any
        other value is refused. Lowering an area drafted at 5 needs reason.
        """
        return _record_impact_answer(scope, path, answer, answered_by=answered_by, reason=reason)

    @mcp.tool()
    async def impact_review(ctx: Context, scope: str = ".") -> str:
        """List the areas to review in .lacuna/impact.json, as JSON rows.

        For each row you want to change, ask the user the question and show
        the answers exactly as given. Never answer for the user and never
        ask them for a number. Pass their choice to impact_record_answer.
        """
        return _impact_review(scope)

    @mcp.tool()
    async def impact_record_answer(
        ctx: Context, path: str, answer: int | str, quote: str, scope: str = ".", reason: str = ""
    ) -> str:
        """Save the user's answer for one area, folder or file of .lacuna/impact.json.

        Ask the user; never answer for them. answer is the id of the answer
        they picked from impact_review, or "not_sure" (writes nothing).
        quote must be the user's own words from their reply; an empty quote
        is refused. Lowering anything the rules rate 5 needs reason, in the
        user's words, at least 10 characters.
        """
        return _impact_record_answer(scope, path, answer, quote=quote, reason=reason)

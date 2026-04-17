"""Comprehensive exporter for audit reports.

Exports the full audit report as JSON + Markdown to .lacuna/ directory,
and a findings-only JSON for CI diffing. Files are timestamped.

Architecture role: This module is the final output stage of the audit
pipeline. It consumes findings from gap_detector (Phase 5) and assumptions
from remediation_planner (Phase 8), serializes them into human-readable
and machine-readable formats, and writes them to the .lacuna/ output
directory. It is registered as an MCP tool module via the standard
register_tools(mcp) pattern so the LLM can trigger exports on demand.

Key design decisions:
- Two export formats serve different audiences: the full JSON+Markdown
  report is for human review, while the findings-only JSON is for CI
  pipelines that diff between runs to detect regressions.
- Imports from gap_detector and remediation_planner are deferred (inside
  functions) to avoid circular imports - those modules may import from
  utils/ during initialization.
- Findings are sorted by priority_score descending so the most critical
  issues appear first in both JSON and Markdown outputs.
- Timestamps use UTC to ensure consistent ordering across timezones.

Internal flow:
1. _export_audit_report: collects findings + assumptions, writes JSON
   and Markdown side-by-side with matching timestamps.
2. _export_findings_json: writes a stripped-down JSON with just the
   findings array for lightweight CI consumption.
3. register_tools: wraps both as async MCP tools.

See also: docs/architecture/master-spec.md section 9
See also: utils/file_utils.py for ensure_lacuna_dir
See also: tools/gap_detector.py for _findings state
See also: tools/remediation_planner.py for _assumptions state
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.utils.file_utils import ensure_lacuna_dir


def _timestamp() -> str:
    """Generate a UTC timestamp string formatted for filenames.

    Justification: Centralizes the timestamp format so all .lacuna/ output
    files use a consistent naming scheme (YYYYMMDD_HHMMSS), making it easy
    to sort and correlate files from the same export run.

    Returns:
        String like "20260417_153000" suitable for embedding in filenames.
    """
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _export_audit_report(base_path: str) -> str:
    """Export full audit report as JSON + Markdown to .lacuna/.

    Justification: The primary deliverable of a Lacuna audit is a
    comprehensive report. JSON provides machine-parseable data for
    downstream tooling; Markdown provides a human-readable summary
    that can be pasted into PRs or documentation.

    Args:
        base_path: Project root directory. The .lacuna/ subdirectory
            will be created here if it doesn't exist.

    Returns:
        Confirmation string listing the two generated filenames.

    Side effects:
        - Creates .lacuna/ directory if absent (via ensure_lacuna_dir).
        - Writes two files: audit_report_{ts}.json and audit_report_{ts}.md.
        - Reads global state from gap_detector._findings and
          remediation_planner._assumptions.
    """
    # Deferred imports to avoid circular dependencies - gap_detector and
    # remediation_planner may import from utils/ during their initialization.
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.remediation_planner import _assumptions

    lacuna_dir = ensure_lacuna_dir(base_path)
    ts = _timestamp()

    # Build JSON report - findings sorted by priority so highest-risk items
    # appear first, matching the Markdown output order for consistency.
    findings_data = []
    for f in sorted(_findings.values(), key=lambda x: x.priority_score, reverse=True):
        findings_data.append(f.model_dump(mode="json"))

    report = {
        "run_metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_findings": len(_findings),
        },
        "findings": findings_data,
        "assumptions": _assumptions,
    }

    json_path = Path(lacuna_dir) / f"audit_report_{ts}.json"
    json_path.write_text(json.dumps(report, indent=2))

    # Build Markdown report - tier thresholds (4.0/2.5) match the scoring
    # engine's NOW/NEXT/LATER classification from the master spec section 8.
    md_lines = [
        "# Lacuna Audit Report",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        f"Total findings: {len(_findings)}",
        "",
        "## Findings",
        "",
    ]
    for f in sorted(_findings.values(), key=lambda x: x.priority_score, reverse=True):
        # Tier thresholds: >= 4.0 is NOW (fix immediately), >= 2.5 is NEXT
        # (fix soon), below is LATER. See also: tools/scoring_engine.py.
        tier = "NOW" if f.priority_score >= 4.0 else "NEXT" if f.priority_score >= 2.5 else "LATER"
        md_lines.append(f"### {f.id}: {f.title} [{tier}]")
        md_lines.append(f"- **Category**: {f.category.value}")
        md_lines.append(f"- **Gap Type**: {f.gap_type.value}")
        md_lines.append(f"- **Risk**: {f.risk} | **Score**: {f.priority_score:.1f}")
        if f.recommended_action:
            md_lines.append(f"- **Action**: {f.recommended_action}")
        md_lines.append("")

    if _assumptions:
        md_lines.append("## Assumptions")
        md_lines.append("")
        for a in _assumptions:
            md_lines.append(f"- {a}")

    md_path = Path(lacuna_dir) / f"audit_report_{ts}.md"
    md_path.write_text("\n".join(md_lines))

    return f"Exported to .lacuna/:\n- {json_path.name}\n- {md_path.name}"


def _export_findings_json(base_path: str) -> str:
    """Export findings-only JSON for CI diffing.

    Justification: CI pipelines need a lightweight, stable-schema file
    to diff between runs and detect new or resolved findings. The full
    audit report includes metadata and assumptions that change between
    runs even when findings are identical, making it unsuitable for
    reliable diffing.

    Args:
        base_path: Project root directory. The .lacuna/ subdirectory
            will be created here if it doesn't exist.

    Returns:
        Confirmation string with the count of exported findings and filename.

    Side effects:
        - Creates .lacuna/ directory if absent (via ensure_lacuna_dir).
        - Writes one file: findings_{ts}.json.
        - Reads global state from gap_detector._findings.
    """
    # Deferred import - same circular dependency avoidance as _export_audit_report.
    from lacuna_mcp_server.tools.gap_detector import _findings

    lacuna_dir = ensure_lacuna_dir(base_path)
    ts = _timestamp()

    findings_data = [f.model_dump(mode="json") for f in _findings.values()]
    json_path = Path(lacuna_dir) / f"findings_{ts}.json"
    json_path.write_text(json.dumps(findings_data, indent=2))

    return f"Exported {len(findings_data)} findings to {json_path.name}"


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register export tools with the FastMCP server instance.

    Justification: Follows the project-wide register_tools(mcp) pattern
    where each tool module exposes this function, and server.py calls it
    at startup. This keeps tool registration decoupled from tool logic.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers two MCP tools: export_audit_report, export_findings_json.

    See also: server.py for the startup wiring that calls this function.
    """

    @mcp.tool()
    async def export_audit_report(ctx: Context, directory: str = ".") -> str:
        """Export comprehensive audit report as JSON + Markdown to .lacuna/.

        Creates timestamped files with all findings, scores, and assumptions.
        """
        return _export_audit_report(directory)

    @mcp.tool()
    async def export_findings_json(ctx: Context, directory: str = ".") -> str:
        """Export findings-only JSON to .lacuna/ for CI diffing.

        Creates a timestamped JSON file with just the findings array,
        suitable for comparing between runs.
        """
        return _export_findings_json(directory)

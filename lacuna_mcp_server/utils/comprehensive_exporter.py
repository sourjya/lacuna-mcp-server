"""Comprehensive exporter for audit reports.

Exports the full audit report as JSON + Markdown to .lacuna/ directory,
and a findings-only JSON for CI diffing. Files are timestamped.

See also: docs/architecture/master-spec.md section 9
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.utils.file_utils import ensure_lacuna_dir


def _timestamp() -> str:
    """Generate a timestamp string for filenames."""
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _export_audit_report(base_path: str) -> str:
    """Export full audit report as JSON + Markdown to .lacuna/.

    Args:
        base_path: Project root directory.

    Returns:
        Confirmation with file paths.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.remediation_planner import _assumptions

    lacuna_dir = ensure_lacuna_dir(base_path)
    ts = _timestamp()

    # Build JSON report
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

    # Build Markdown report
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

    Args:
        base_path: Project root directory.

    Returns:
        Confirmation with file path.
    """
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
    """Register export tools."""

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

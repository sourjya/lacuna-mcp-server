"""Diff between runs tools for comparing audit results over time.

Architecture role: This module enables incremental auditing by comparing
the current run's findings against a previous run. It identifies new gaps
introduced, gaps resolved, and score changes - turning the audit from a
one-shot report into a continuous improvement tool.

Key design decisions:
- Comparison is title-based, not ID-based, because finding IDs are
  sequential per session (TG-001, TG-002) and reset between runs.
  Title matching is fuzzy enough to catch the same gap across runs
  even if the exact wording changes slightly.
- Previous run data is loaded from the findings-only JSON exported by
  comprehensive_exporter (_export_findings_json). This keeps the diff
  format simple and avoids coupling to the full report schema.
- _previous_findings is module-level state, loaded once per session.

See also: docs/architecture/master-spec.md section 9.3 (diffing between runs)
"""

from __future__ import annotations

import json
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# Previous run findings loaded from JSON. Each entry is a dict with at
# minimum: title, category, gap_type, priority_score. Empty list means
# no previous run loaded (first run).
_previous_findings: list[dict] = []


# ──────────────────────────────────────────────
# Core logic
# ──────────────────────────────────────────────


def _load_previous_findings(file_path: str) -> str:
    """Load findings from a previous run's JSON export.

    Justification: To compare runs, we need the previous run's findings.
    This loads the findings-only JSON produced by export_findings_json.

    Args:
        file_path: Path to a findings_*.json file from a previous run.

    Returns:
        Confirmation with count, or error message.

    Side effects: Replaces _previous_findings module state.
    """
    global _previous_findings

    path = Path(file_path)
    if not path.exists():
        return f"Error: file not found: {file_path}"

    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError) as e:
        return f"Error loading previous findings: {e}"

    if not isinstance(data, list):
        return "Error: expected a JSON array of findings."

    _previous_findings = data
    return f"Loaded {len(data)} finding(s) from previous run."


def _compare_runs() -> str:
    """Compare current findings against the previous run.

    Matches findings by title (case-insensitive) to identify:
    - New: in current run but not in previous
    - Resolved: in previous run but not in current
    - Persisting: in both runs (with score change if applicable)

    Justification: Delta reporting is more actionable than full reports.
    Teams want to know "what changed since last time" not "here's
    everything again."

    Returns:
        Markdown delta report.

    Side effects: None - read-only comparison.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _previous_findings:
        return "# Run Comparison\n\nNo previous run loaded - this is the first run."

    # Build title sets for comparison (case-insensitive)
    prev_titles = {f.get("title", "").lower() for f in _previous_findings}
    curr_titles = {f.title.lower() for f in _findings.values()}

    new_titles = curr_titles - prev_titles
    resolved_titles = prev_titles - curr_titles
    persisting_titles = curr_titles & prev_titles

    # Build report
    lines = ["# Run Comparison (Delta Report)", ""]
    lines.append(f"- **Previous run**: {len(_previous_findings)} finding(s)")
    lines.append(f"- **Current run**: {len(_findings)} finding(s)")
    lines.append("")

    # New findings
    lines.append(f"## New Findings ({len(new_titles)})")
    if new_titles:
        for f in _findings.values():
            if f.title.lower() in new_titles:
                lines.append(f"- **{f.id}** {f.title} (score: {f.priority_score:.1f})")
    else:
        lines.append("None - no new gaps introduced.")
    lines.append("")

    # Resolved findings
    lines.append(f"## Resolved Findings ({len(resolved_titles)})")
    if resolved_titles:
        for pf in _previous_findings:
            if pf.get("title", "").lower() in resolved_titles:
                lines.append(f"- ~~{pf.get('title', 'Unknown')}~~")
    else:
        lines.append("None - no gaps resolved since last run.")
    lines.append("")

    # Persisting
    lines.append(f"## Persisting Findings ({len(persisting_titles)})")
    if persisting_titles:
        for f in _findings.values():
            if f.title.lower() in persisting_titles:
                # Find previous score for comparison
                prev_score = 0.0
                for pf in _previous_findings:
                    if pf.get("title", "").lower() == f.title.lower():
                        prev_score = pf.get("priority_score", 0.0)
                        break
                delta = f.priority_score - prev_score
                delta_str = f" ({delta:+.1f})" if abs(delta) > 0.01 else ""
                lines.append(f"- **{f.id}** {f.title} (score: {f.priority_score:.1f}{delta_str})")
    else:
        lines.append("None.")

    return "\n".join(lines)


def _clear_previous_findings() -> str:
    """Reset previous run data."""
    global _previous_findings
    _previous_findings = []
    return "Previous findings cleared."


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register diff-between-runs tools."""

    @mcp.tool()
    async def load_previous_findings(ctx: Context, file_path: str) -> str:
        """Load findings from a previous run for comparison.

        Pass the path to a findings_*.json file from .lacuna/ directory
        of a previous audit run. This enables delta reporting.
        """
        return _load_previous_findings(file_path)

    @mcp.tool()
    async def compare_runs(ctx: Context) -> str:
        """Compare current findings against a previously loaded run.

        Shows new findings (introduced since last run), resolved findings
        (fixed since last run), and persisting findings with score changes.
        Requires load_previous_findings to be called first.
        """
        return _compare_runs()

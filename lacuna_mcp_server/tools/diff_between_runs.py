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

from lacuna_mcp_server.models.finding_models import Finding
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# Previous run findings loaded from JSON. Each entry is a dict with at
# minimum: title, category, gap_type, tier. Empty list means
# no previous run loaded (first run).
_previous_findings: list[dict] = []

# Run history for trend tracking. Each entry is a list of finding dicts
# from a single run, ordered chronologically (oldest first).
_run_history: list[list[dict]] = []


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
        # Contract v1.0 findings files are objects with a findings array;
        # older exports are bare arrays. Accept both.
        if isinstance(data, dict) and isinstance(data.get("findings"), list):
            data = data["findings"]
        else:
            return "Error: expected a JSON array of findings."

    _previous_findings = data
    return f"Loaded {len(data)} finding(s) from previous run."


def _compare_runs() -> str:
    """Compare current findings against the previous run.

    Matches findings by stable fingerprint. Falls back to case-insensitive
    title matching only for findings exported before contract v1.0, which
    have no fingerprint. Identifies:
    - New: in current run but not in previous
    - Resolved: in previous run but not in current
    - Persisting: in both runs (with score change if applicable)

    Justification: Delta reporting is more actionable than full reports.
    Teams want to know "what changed since last time" not "here's
    everything again." Fingerprint matching keeps that answer stable when
    unrelated findings are added, which shifts sequential IDs and titles.

    Returns:
        Markdown delta report.

    Side effects: None - read-only comparison.
    """
    from lacuna_mcp_server.tools.gap_detector import _findings

    if not _previous_findings:
        return "# Run Comparison\n\nNo previous run loaded - this is the first run."

    # Split the previous run by whether it carries contract v1.0
    # fingerprints. Entries without one are matched by title so old
    # exports still compare; entries with one never fall back to title,
    # because a changed path or rule is a different finding.
    prev_by_fingerprint: dict[str, dict] = {}
    prev_by_title: dict[str, dict] = {}
    for pf in _previous_findings:
        fp = (pf.get("fingerprint") or "").strip()
        if fp:
            prev_by_fingerprint[fp] = pf
        else:
            prev_by_title[pf.get("title", "").lower()] = pf

    current = list(_findings.values())
    prev_title_any = {pf.get("title", "").lower(): pf for pf in _previous_findings}

    matched_fingerprints: set[str] = set()
    matched_titles: set[str] = set()
    new_findings: list[Finding] = []
    persisting: list[tuple[Finding, dict]] = []

    for finding in current:
        fp = finding.fingerprint
        title = finding.title.lower()
        if fp and fp in prev_by_fingerprint:
            matched_fingerprints.add(fp)
            persisting.append((finding, prev_by_fingerprint[fp]))
        elif not fp and title in prev_title_any:
            # A current finding with no fingerprint can still match an
            # old export that has one, by title.
            previous = prev_title_any[title]
            previous_fp = (previous.get("fingerprint") or "").strip()
            if previous_fp:
                matched_fingerprints.add(previous_fp)
            else:
                matched_titles.add(title)
            persisting.append((finding, previous))
        elif title in prev_by_title:
            matched_titles.add(title)
            persisting.append((finding, prev_by_title[title]))
        else:
            new_findings.append(finding)

    resolved = [pf for fp, pf in prev_by_fingerprint.items() if fp not in matched_fingerprints]
    resolved += [pf for title, pf in prev_by_title.items() if title not in matched_titles]

    # Build report
    lines = ["# Run Comparison (Delta Report)", ""]
    lines.append(f"- **Previous run**: {len(_previous_findings)} finding(s)")
    lines.append(f"- **Current run**: {len(_findings)} finding(s)")
    lines.append("")

    # New findings
    lines.append(f"## New Findings ({len(new_findings)})")
    if new_findings:
        for f in sorted(new_findings, key=lambda item: item.id):
            lines.append(f"- **{f.id}** {f.title} (tier: {f.tier or 'unranked'})")
    else:
        lines.append("None - no new gaps introduced.")
    lines.append("")

    # Resolved findings
    lines.append(f"## Resolved Findings ({len(resolved)})")
    if resolved:
        for pf in sorted(resolved, key=lambda item: item.get("title", "").lower()):
            lines.append(f"- ~~{pf.get('title', 'Unknown')}~~")
    else:
        lines.append("None - no gaps resolved since last run.")
    lines.append("")

    # Persisting
    lines.append(f"## Persisting Findings ({len(persisting)})")
    if persisting:
        for f, pf in sorted(persisting, key=lambda pair: pair[0].id):
            # v2 tier change since the last run; files from before LCN-15
            # carry no tier, so nothing is claimed for them.
            tier = f.tier or "unranked"
            prev_tier = pf.get("tier")
            moved = f" (was {prev_tier})" if prev_tier and prev_tier != f.tier else ""
            lines.append(f"- **{f.id}** {f.title} (tier: {tier}{moved})")
    else:
        lines.append("None.")

    return "\n".join(lines)


def _load_run_history(file_paths: list[str]) -> str:
    """Load multiple previous run findings files for trend analysis.

    Files should be provided in chronological order (oldest first).
    Each file is a findings-only JSON array exported by export_findings_json.

    Args:
        file_paths: List of paths to findings_*.json files, oldest first.

    Returns:
        Summary of how many runs were loaded.

    Side effects:
        Replaces _run_history module state.
    """
    global _run_history
    _run_history = []

    for fp in file_paths:
        path = Path(fp)
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text())
            if isinstance(data, list):
                _run_history.append(data)
        except (json.JSONDecodeError, OSError):
            continue

    return f"Loaded {len(_run_history)} run(s) into history."


def _history_from_index(directory: str) -> list[list[dict]]:
    """Load every run listed in `<directory>/.lacuna/index.json`, oldest first.

    Justification: `lacuna scan` records each full scan in the index, so
    the trend report can find its own history instead of needing file
    paths. Run files are findings documents (`{"findings": [...]}`); a
    run file that is missing or unreadable is skipped, matching
    _load_run_history.

    Returns:
        One list of finding dicts per readable run, in index order.
    """
    from lacuna_mcp_server.scan import INDEX_FILENAME, load_index

    lacuna_dir = Path(directory) / ".lacuna"
    index = load_index(lacuna_dir / INDEX_FILENAME)
    entries = index["runs"]
    if not isinstance(entries, list):  # load_index guarantees a list; narrows the type
        return []
    history: list[list[dict]] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            continue
        try:
            data = json.loads((lacuna_dir / entry["file"]).read_text())
        except (OSError, ValueError):
            continue
        findings = data.get("findings") if isinstance(data, dict) else data
        if isinstance(findings, list):
            history.append(findings)
    return history


def _get_trend_report(directory: str | None = None) -> str:
    """Generate a trend report across multiple runs.

    Shows finding count trajectory, gap type distribution changes,
    and velocity (improving/degrading/stable).

    Source of runs: history loaded explicitly with load_run_history wins;
    otherwise the runs recorded in `.lacuna/index.json` under directory
    (default: the project context repo_root) are used.

    Args:
        directory: Repo root whose `.lacuna/index.json` to read, or None.

    Returns:
        Markdown trend report, or message if no history.
    """
    from lacuna_mcp_server.tools.project_context import _project_context

    runs = _run_history
    if not runs:
        root = directory or _project_context.repo_root
        runs = _history_from_index(root) if root else []
    if not runs:
        return (
            "No run history yet. Run `lacuna scan` (each full scan is recorded in "
            ".lacuna/index.json), or use load_run_history with findings files."
        )

    lines = ["# Trend Report", f"\n**Runs analyzed**: {len(runs)}", ""]

    # Finding count over time
    counts = [len(run) for run in runs]
    lines.append("## Finding Count Over Time")
    lines.append("")
    for i, count in enumerate(counts, 1):
        delta = ""
        if i > 1:
            diff = count - counts[i - 2]
            if diff > 0:
                delta = f" (+{diff} ↑)"
            elif diff < 0:
                delta = f" ({diff} ↓)"
            else:
                delta = " (=)"
        lines.append(f"- Run {i}: **{count}** finding(s){delta}")

    # Velocity assessment
    lines.append("")
    if len(counts) >= 2:
        first = counts[0]
        last = counts[-1]
        if last < first:
            pct = ((first - last) / first) * 100
            lines.append("## Velocity: Improving ↓")
            lines.append(f"Findings decreased by {pct:.0f}% ({first} → {last})")
        elif last > first:
            pct = ((last - first) / first) * 100
            lines.append("## Velocity: Degrading ↑")
            lines.append(f"Findings increased by {pct:.0f}% ({first} → {last})")
        else:
            lines.append("## Velocity: Stable →")
            lines.append("Finding count unchanged across runs.")

    # Gap type distribution in latest run
    if runs:
        latest = runs[-1]
        gap_types: dict[str, int] = {}
        for f in latest:
            gt = f.get("gap_type", "unknown")
            gap_types[gt] = gap_types.get(gt, 0) + 1
        if gap_types:
            lines.append("")
            lines.append("## Gap Type Distribution (Latest Run)")
            lines.append("")
            for gt, count in sorted(gap_types.items(), key=lambda x: -x[1]):
                lines.append(f"- **{gt}**: {count}")

    # Persistent findings (appear in all runs)
    if len(runs) >= 2:
        first_titles = {f.get("title", "").lower() for f in runs[0]}
        persistent = first_titles
        for run in runs[1:]:
            run_titles = {f.get("title", "").lower() for f in run}
            persistent = persistent & run_titles
        if persistent:
            lines.append("")
            lines.append(f"## Persistent Findings ({len(persistent)})")
            lines.append("*Present in every run — may need escalation:*")
            lines.append("")
            for title in sorted(persistent):
                lines.append(f"- {title}")

    return "\n".join(lines)


def _clear_previous_findings() -> str:
    """Reset previous run data and run history."""
    global _previous_findings, _run_history
    _previous_findings = []
    _run_history = []
    return "Previous findings and run history cleared."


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

    @mcp.tool()
    async def load_run_history(ctx: Context, file_paths: list[str]) -> str:
        """Load multiple previous findings files for trend analysis.

        Pass paths to findings_*.json files from .lacuna/ in chronological
        order (oldest first). Enables trend reporting across sprints.
        """
        return _load_run_history(file_paths)

    @mcp.tool()
    async def get_trend_report(ctx: Context, directory: str = "") -> str:
        """Generate a trend report across multiple audit runs.

        Shows finding count trajectory, velocity (improving/degrading/stable),
        gap type distribution, and persistent findings that appear in every run.
        Reads the runs `lacuna scan` recorded in <directory>/.lacuna/index.json
        (directory defaults to the project repo root, then the current
        directory). History loaded with load_run_history takes precedence.
        """
        from lacuna_mcp_server.tools.project_context import _project_context

        return _get_trend_report(directory or _project_context.repo_root or ".")

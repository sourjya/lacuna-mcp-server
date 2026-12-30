"""`lacuna report`: a standalone HTML trend report built from scan history.

Architecture role:
    Called by cli.py beside `lacuna scan` and `lacuna init`. It reads the
    run history `lacuna scan` records (`.lacuna/index.json` plus the run
    files under `.lacuna/runs/`, see scan.record_run) and writes one HTML
    file, by default `.lacuna/reports/trend.html`.

Key design decisions:
    - Standalone: all CSS is inline and the chart is inline SVG. There is
      no script and no external asset, so the file opens offline in any
      browser and can be attached to a ticket or CI artifact as-is.
    - No template engine: plain f-strings keep the package dependency-free.
      Every value that comes from a scan (titles, locations, rule IDs,
      timestamps) passes through html.escape, because finding text comes
      from the scanned repo and is untrusted.
    - Strict input: unlike `lacuna scan`, which replaces a corrupt index to
      keep the gate running, the report refuses (ReportError, exit 2) when
      the index is missing or malformed. A report drawn from guessed data
      would mislead; an empty but valid index gives a "no data" page.
    - Dark/light comes from the `prefers-color-scheme` media query; the
      layout is a single column with a horizontally scrollable table, so
      it reads on a phone.

See also: scan.py (record_run, INDEX_FILENAME, RUNS_DIRNAME) for the inputs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path

from lacuna_mcp_server.scan import INDEX_FILENAME, _atomic_write_text

# Default output location, relative to the scanned repo's `.lacuna/`.
REPORTS_DIRNAME = "reports"
REPORT_FILENAME = "trend.html"

# shortcut: the new/fixed lists are capped so a repo with thousands of
# findings still gets a readable page; raise or paginate if teams need more.
_MAX_LISTED = 200

# SVG chart geometry, in viewBox units. The SVG scales to its container
# width, so these only set the aspect ratio and the room for axis labels.
_W, _H = 720, 300
_PAD_LEFT, _PAD_RIGHT, _PAD_TOP, _PAD_BOTTOM = 60, 36, 20, 56


class ReportError(Exception):
    """The run history is missing or malformed, so no report can be built.

    cli.py turns this (like any error) into exit code 2.
    """


@dataclass(frozen=True)
class _Run:
    """One validated row of `.lacuna/index.json`.

    Attributes:
        when: Scan start time, timezone-aware as recorded by `lacuna scan`.
        file: Run file path relative to `.lacuna/`, e.g. runs/<stamp>.json.
        total: Number of findings in the run.
        blocking: Findings that can fail the gate.
        advisory: The remaining findings (total - blocking).
        duration_ms: How long the scan took, in milliseconds.
    """

    when: datetime
    file: str
    total: int
    blocking: int
    advisory: int
    duration_ms: int


# ──────────────────────────────────────────────
# Loading
# ──────────────────────────────────────────────


def _load_runs(lacuna_dir: Path) -> list[_Run]:
    """Read and validate the run index.

    Raises:
        ReportError: if index.json is missing, not JSON, or any row lacks
            the fields `lacuna scan` writes.
    """
    path = lacuna_dir / INDEX_FILENAME
    if not path.is_file():
        raise ReportError(f"no {path} found; run `lacuna scan` first")
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ReportError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
        raise ReportError(f"{path} must be an object with a 'runs' list")

    runs: list[_Run] = []
    for position, row in enumerate(data["runs"], 1):
        try:
            run = _Run(
                when=datetime.fromisoformat(row["timestamp"]),
                file=str(row["file"]),
                total=int(row["total"]),
                blocking=int(row["blocking"]),
                advisory=int(row["advisory"]),
                duration_ms=int(row["duration_ms"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ReportError(f"{path} run {position} is malformed: {exc!r}") from exc
        runs.append(run)
    return runs


def _load_findings(lacuna_dir: Path, run: _Run) -> dict[str, dict] | None:
    """Return a run's findings keyed by fingerprint, or None if unreadable.

    A pruned or damaged run file only removes the new/fixed section; the
    counts in the index are still enough for the chart and the table.
    Findings without a fingerprint (pre-v1.0) are keyed by title.
    """
    try:
        data = json.loads((lacuna_dir / run.file).read_text())
    except (OSError, ValueError):
        return None
    findings = data.get("findings") if isinstance(data, dict) else None
    if not isinstance(findings, list):
        return None
    keyed: dict[str, dict] = {}
    for item in findings:
        if isinstance(item, dict):
            key = str(item.get("fingerprint") or item.get("title") or "")
            if key:
                keyed[key] = item
    return keyed


# ──────────────────────────────────────────────
# HTML pieces
# ──────────────────────────────────────────────


def _trend(runs: list[_Run]) -> str:
    """Return Improving, Worsening or Stable by comparing first and latest totals."""
    if len(runs) < 2 or runs[-1].total == runs[0].total:
        return "Stable"
    return "Improving" if runs[-1].total < runs[0].total else "Worsening"


def _nice_max(value: int) -> int:
    """Round the y-axis top up to an even number so the mid tick is a whole number."""
    top = max(value, 1)
    return top + (top % 2)


def _chart(runs: list[_Run]) -> str:
    """Render findings over time as an inline SVG line chart.

    Two series: blocking (red) and advisory (blue). Each point carries a
    <title> so hovering shows its value. X labels are thinned to at most
    about eight so they never overlap.
    """
    top = _nice_max(max(max(r.blocking, r.advisory) for r in runs))
    plot_w = _W - _PAD_LEFT - _PAD_RIGHT
    plot_h = _H - _PAD_TOP - _PAD_BOTTOM
    x0, y0 = _PAD_LEFT, _H - _PAD_BOTTOM

    def x(i: int) -> float:
        return x0 + (plot_w / 2 if len(runs) == 1 else plot_w * i / (len(runs) - 1))

    def y(v: int) -> float:
        return y0 - plot_h * v / top

    parts = [
        f'<svg class="chart" viewBox="0 0 {_W} {_H}" role="img" '
        f'aria-label="Blocking and advisory findings per scan run">',
        f'<line class="axis" x1="{x0}" y1="{y0}" x2="{_W - _PAD_RIGHT}" y2="{y0}"/>',
        f'<line class="axis" x1="{x0}" y1="{_PAD_TOP}" x2="{x0}" y2="{y0}"/>',
    ]
    for tick in (0, top // 2, top):
        ty = y(tick)
        parts.append(f'<line class="grid" x1="{x0}" y1="{ty:.1f}" x2="{_W - _PAD_RIGHT}" y2="{ty:.1f}"/>')
        parts.append(f'<text class="tick" x="{x0 - 8}" y="{ty + 4:.1f}" text-anchor="end">{tick}</text>')

    step = max(1, -(-len(runs) // 8))  # ceil(len / 8)
    for i, run in enumerate(runs):
        if i % step == 0 or i == len(runs) - 1:
            parts.append(
                f'<text class="tick" x="{x(i):.1f}" y="{y0 + 18}" text-anchor="middle">'
                f"{escape(run.when.strftime('%m-%d'))}</text>"
            )
    parts.append(
        f'<text class="label" x="{x0 + plot_w / 2:.1f}" y="{_H - 12}" text-anchor="middle">Scan run (date)</text>'
    )
    parts.append(
        f'<text class="label" x="22" y="{_PAD_TOP + plot_h / 2:.1f}" text-anchor="middle" '
        f'transform="rotate(-90 22 {_PAD_TOP + plot_h / 2:.1f})">Findings</text>'
    )

    for series in ("blocking", "advisory"):
        points = " ".join(f"{x(i):.1f},{y(getattr(r, series)):.1f}" for i, r in enumerate(runs))
        parts.append(f'<polyline class="line {series}" points="{points}"/>')
        for i, r in enumerate(runs):
            value = getattr(r, series)
            parts.append(
                f'<circle class="dot {series}" cx="{x(i):.1f}" cy="{y(value):.1f}" r="4">'
                f"<title>{escape(r.when.strftime('%Y-%m-%d %H:%M'))}: {value} {series}</title></circle>"
            )
    parts.append("</svg>")
    return "\n".join(parts)


def _delta(current: int, previous: int | None) -> str:
    """Format the change in total findings from the previous run."""
    if previous is None:
        return '<span class="muted">—</span>'
    diff = current - previous
    if diff > 0:
        return f'<span class="up">▲ {diff}</span>'
    if diff < 0:
        return f'<span class="down">▼ {-diff}</span>'
    return '<span class="muted">0</span>'


def _table(runs: list[_Run]) -> str:
    """Render one table row per run, oldest first."""
    rows = []
    previous: int | None = None
    for run in runs:
        rows.append(
            "<tr>"
            f"<td>{escape(run.when.strftime('%Y-%m-%d %H:%M'))}</td>"
            f"<td>{run.total}</td><td>{run.blocking}</td><td>{run.advisory}</td>"
            f"<td>{_delta(run.total, previous)}</td>"
            f"<td>{run.duration_ms / 1000:.1f} s</td>"
            "</tr>"
        )
        previous = run.total
    return (
        '<div class="scroll"><table class="runs">'
        "<thead><tr><th>Date</th><th>Total</th><th>Blocking</th><th>Advisory</th>"
        "<th>Δ total</th><th>Duration</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _finding_list(section_id: str, heading: str, items: list[dict]) -> str:
    """Render one new/fixed list; text is escaped because it comes from the repo."""
    if not items:
        body = '<p class="muted">None.</p>'
    else:
        shown = sorted(items, key=lambda f: (str(f.get("location", "")), str(f.get("title", ""))))
        lis = "".join(
            f"<li>{escape(str(f.get('title', 'Untitled')))} "
            f"<code>{escape(str(f.get('location', '')))}</code></li>"
            for f in shown[:_MAX_LISTED]
        )
        more = len(items) - _MAX_LISTED
        tail = f'<p class="muted">…and {more} more.</p>' if more > 0 else ""
        body = f"<ul>{lis}</ul>{tail}"
    return f'<section id="{section_id}"><h3>{heading} ({len(items)})</h3>{body}</section>'


def _changes(lacuna_dir: Path, runs: list[_Run]) -> str:
    """Render findings new and fixed between the first and the latest run."""
    if len(runs) < 2:
        return ""
    first = _load_findings(lacuna_dir, runs[0])
    latest = _load_findings(lacuna_dir, runs[-1])
    heading = "<h2>New and fixed since the first run</h2>"
    if first is None or latest is None:
        return (
            f'<section class="changes">{heading}<p class="muted">A run file is missing or '
            "unreadable, so findings cannot be compared.</p></section>"
        )
    new = [latest[k] for k in latest.keys() - first.keys()]
    fixed = [first[k] for k in first.keys() - latest.keys()]
    return (
        f'<section class="changes">{heading}'
        f'{_finding_list("new", "New", new)}{_finding_list("fixed", "Fixed", fixed)}</section>'
    )


_CSS = """
:root { --bg:#ffffff; --fg:#1f2328; --muted:#656d76; --line:#d0d7de; --card:#f6f8fa;
        --blocking:#cf222e; --advisory:#0969da; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#0d1117; --fg:#e6edf3; --muted:#8d96a0; --line:#30363d; --card:#161b22;
          --blocking:#ff7b72; --advisory:#58a6ff; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
       font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }
main { max-width:960px; margin:0 auto; padding:16px; }
h1 { font-size:1.6rem; margin:0 0 12px; } h2 { font-size:1.2rem; margin:28px 0 8px; }
h3 { font-size:1rem; margin:16px 0 6px; }
.summary { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:10px 12px; }
.card b { display:block; font-size:1.3rem; }
.muted { color:var(--muted); }
.chart { width:100%; height:auto; display:block; }
.axis { stroke:var(--muted); stroke-width:1; } .grid { stroke:var(--line); stroke-dasharray:3 3; }
.tick { fill:var(--muted); font-size:12px; } .label { fill:var(--fg); font-size:13px; }
.line { fill:none; stroke-width:2.5; }
.line.blocking, .legend .blocking { stroke:var(--blocking); color:var(--blocking); }
.line.advisory, .legend .advisory { stroke:var(--advisory); color:var(--advisory); }
.dot.blocking { fill:var(--blocking); } .dot.advisory { fill:var(--advisory); }
@media (max-width: 600px) {
  /* SVG text is in viewBox units and shrinks with the chart; on a phone the
     720-unit chart is ~380 px wide, so scale labels up to stay readable. */
  .tick { font-size:20px; } .label { font-size:22px; } .line { stroke-width:4; }
}
.legend { display:flex; gap:16px; font-size:.9rem; margin:4px 0 0; }
.scroll { overflow-x:auto; }
table { border-collapse:collapse; width:100%; min-width:520px; }
th, td { text-align:right; padding:6px 10px; border-bottom:1px solid var(--line); white-space:nowrap; }
th:first-child, td:first-child { text-align:left; }
.up { color:var(--blocking); } .down { color:#1a7f37; }
@media (prefers-color-scheme: dark) { .down { color:#3fb950; } }
ul { padding-left:20px; } li { margin:2px 0; overflow-wrap:anywhere; }
code { font-size:.85em; color:var(--muted); }
"""


def _page(body: str) -> str:
    """Wrap body in the standalone HTML shell with inline CSS."""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        "<title>Lacuna trend report</title>"
        f"<style>{_CSS}</style></head>"
        f"<body><main>{body}</main></body></html>\n"
    )


# ──────────────────────────────────────────────
# Entry points
# ──────────────────────────────────────────────


def build_report(lacuna_dir: Path) -> str:
    """Build the trend report HTML from a `.lacuna/` directory.

    Args:
        lacuna_dir: The repo's `.lacuna/` folder.

    Returns:
        The complete HTML document. With no runs, a page that says so and
        has no chart.

    Raises:
        ReportError: if index.json is missing or malformed.
    """
    runs = _load_runs(lacuna_dir)
    if not runs:
        return _page(
            "<h1>Lacuna trend report</h1>"
            '<p class="muted">No scan runs yet. Run <code>lacuna scan</code> on the whole '
            "repo; each full scan adds a run to this report.</p>"
        )
    latest = runs[-1]
    first_day = runs[0].when.strftime("%Y-%m-%d")
    last_day = latest.when.strftime("%Y-%m-%d")
    summary = (
        '<div class="summary">'
        f'<div class="card"><span class="muted">Runs</span><b>{len(runs)} run{"s" if len(runs) != 1 else ""}</b></div>'
        f'<div class="card"><span class="muted">Date range</span><b>{escape(first_day)} – {escape(last_day)}</b></div>'
        f'<div class="card"><span class="muted">Latest findings</span><b>{latest.total}</b>'
        f'<span class="muted">{latest.blocking} blocking, {latest.advisory} advisory</span></div>'
        f'<div class="card"><span class="muted">Trend</span><b>{_trend(runs)}</b></div>'
        "</div>"
    )
    return _page(
        "<h1>Lacuna trend report</h1>"
        f"{summary}"
        "<h2>Findings over time</h2>"
        f"{_chart(runs)}"
        '<p class="legend"><span class="blocking">● Blocking</span><span class="advisory">● Advisory</span></p>'
        "<h2>Runs</h2>"
        f"{_table(runs)}"
        f"{_changes(lacuna_dir, runs)}"
    )


def run_report(directory: str = ".", output: str | None = None) -> int:
    """Write the trend report and print its path.

    Args:
        directory: Repo root holding `.lacuna/`.
        output: Output file; default `.lacuna/reports/trend.html` under
            directory. A relative path is taken from the current directory.

    Returns:
        0 on success. Errors raise; cli.py maps them to exit 2.

    Raises:
        FileNotFoundError: if directory does not exist.
        ReportError: if the run index is missing or malformed.

    Side effects: creates the output's parent folder and writes the file
    atomically (temp file + rename).
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"report directory not found: {directory}")
    lacuna_dir = root / ".lacuna"
    html = build_report(lacuna_dir)
    target = Path(output) if output else lacuna_dir / REPORTS_DIRNAME / REPORT_FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(target, html)
    print(target)
    return 0

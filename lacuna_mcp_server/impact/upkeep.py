"""Impact upkeep: report new high-impact areas and stale paths (LCN-10 step 6).

Architecture role: `lacuna scan` calls upkeep_lines() after the suite lines
and prints them to stderr, so stdout's hints and JSON stay unchanged. Code
moves after setup; this tells a person which few areas to look at again
instead of re-asking everything (r-qps-v2.md, "Guards": the code changes
later).

- new: an area drafted at 4 or 5 whose path the impact file does not list.
- stale: an impact file path that matches no file in the repo.
With no impact file nothing is reported: the scan already marks every
finding "impact assumed".
"""

from __future__ import annotations

import os
from pathlib import Path

from lacuna_mcp_server.impact.draft import _pattern_matches, draft_areas
from lacuna_mcp_server.impact.store import load_impact

# Areas at or above this drafted level are worth a person's attention when
# they appear after setup (money, access, secrets, schema, deletes).
NEW_AREA_MIN_LEVEL = 4


def _repo_files(root: Path) -> list[str]:
    """Return every repo-relative file path, skipping dot folders such as .git."""
    out: list[str] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            out.append((Path(base) / name).relative_to(root).as_posix())
    return out


def upkeep_report(root: Path) -> dict[str, list]:
    """Return {"new": [drafted areas], "stale": [paths]} for a repo.

    Side effects: none beyond reading the tree and the impact file.
    """
    stored = load_impact(root)
    if stored is None:
        return {"new": [], "stale": []}
    listed = {str(a.get("path", "")) for a in stored["areas"]}
    new = [a for a in draft_areas(root) if a["impact"] >= NEW_AREA_MIN_LEVEL and a["path"] not in listed]
    files = _repo_files(root)
    stale = sorted(p for p in listed if p and not any(_pattern_matches(p, f) for f in files))
    return {"new": new, "stale": stale}


def upkeep_lines(root: Path) -> list[str]:
    """Return one plain line per new area and per stale path."""
    report = upkeep_report(root)
    lines = [
        f"impact: new area {a['path']} drafted at {a['impact']} ({'; '.join(a['because'])}); "
        "run `lacuna impact init` to confirm it"
        for a in report["new"]
    ]
    lines += [f"impact: {p} matches no file; remove or rename it in .lacuna/impact.json" for p in report["stale"]]
    return lines

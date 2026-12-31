"""The history scorer behind `lacuna impact score` (LCN-18, spec 4.6).

Architecture role: the measuring tool for the impact rating. It reads five
years of commits, counts per source file how often it was touched and how
often by a fix commit (a security-flavoured subject), and computes rate,
lift, catch and share for a set of files. Later phases judge rules by
these numbers; this module never changes a level.

Guards from spec section 7: every measure divides by touches, never by a
raw fix count (P1); under 15 fixes the history is "not enough" (P14).

The scan must not import this module (spec 4.10): it runs `git log`,
which is slow on large repos.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from lacuna_mcp_server.impact.files import source_files
from lacuna_mcp_server.impact.rate import rate_repo
from lacuna_mcp_server.impact.rules import repo_rules

# ──────────────────────────────────────────────
# Constants (spec 4.6)
# ──────────────────────────────────────────────

# Subjects of fix commits. Copied verbatim from spec 4.6; matched ignoring case.
FIX_PATTERN = re.compile(
    r"(\bsecurity\b|CVE-\d|GHSA-|vulnerab|\bXSS\b|\bCSRF\b|\bSSRF\b|injection|privilege|escalat|bypass"
    r"|sanitiz|unauthori[sz]ed|\bIDOR\b|permission check|access control)",
    re.IGNORECASE,
)

# The window: commits dated within 5 years before the HEAD commit. 1826 days
# is 5 * 365 plus one leap day, the most a 5-year span can hold but one.
WINDOW_SECONDS = 1826 * 24 * 3600

# Below this many fixes over all source files the numbers are noise (P14).
MIN_FIXES = 15

NOT_ENOUGH_HISTORY = "not enough history"

# Field separators in the `git log` format: control characters that never
# appear in a subject or a path.
_RECORD = "\x1e"
_FIELD = "\x1f"


# ──────────────────────────────────────────────
# Reading history
# ──────────────────────────────────────────────


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run one read-only git command in `root`; never raises on a git error."""
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def file_history(root: Path | str) -> dict[str, tuple[int, int]]:
    """Return `{path: (touches, fixes)}` for every path changed in the window.

    `touches` counts window commits that change the path; `fixes` counts
    those whose subject matches FIX_PATTERN. Paths are as git names them
    in each commit (`--no-renames`), so a renamed file's old commits count
    under the old path and only commits since the rename count for the
    current one, as spec 4.6 says. Outside a git repo, or with no commits,
    the result is empty.
    """
    root = Path(root)
    head = _git(root, "log", "-1", "--format=%ct", "HEAD")
    if head.returncode != 0 or not head.stdout.strip():
        return {}
    since = int(head.stdout.strip()) - WINDOW_SECONDS

    log = _git(
        root,
        "log",
        "--no-merges",
        "--no-renames",
        "--name-only",
        # Paths relative to `root`, as source_files lists them, also when
        # `root` is a sub-folder of the repo.
        "--relative",
        f"--format={_RECORD}%ct{_FIELD}%s",
        "HEAD",
    )
    if log.returncode != 0:
        raise RuntimeError(f"git log failed in {root}: {log.stderr.strip()}")

    stats: dict[str, tuple[int, int]] = {}
    for record in log.stdout.split(_RECORD)[1:]:
        header, _, names = record.partition("\n")
        stamp, _, subject = header.partition(_FIELD)
        # The window is applied here on the committer timestamp of each commit.
        if int(stamp) < since:
            continue
        is_fix = 1 if FIX_PATTERN.search(subject) else 0
        for name in names.splitlines():
            if not name:
                continue
            touches, fixes = stats.get(name, (0, 0))
            stats[name] = (touches + 1, fixes + is_fix)
    return stats


# ──────────────────────────────────────────────
# Measures
# ──────────────────────────────────────────────


def _sums(stats: dict[str, tuple[int, int]], files: list[str]) -> tuple[int, int]:
    """Sum (touches, fixes) over `files`; a file with no history adds (0, 0)."""
    touches = fixes = 0
    for rel in files:
        t, f = stats.get(rel, (0, 0))
        touches += t
        fixes += f
    return touches, fixes


def measure(stats: dict[str, tuple[int, int]], subset: list[str], universe: list[str]) -> dict[str, float]:
    """Compute rate, lift, catch and share of `subset` within `universe` (spec 4.6).

    `universe` is all source files. A zero denominator gives 0.0 rather
    than an error, so a set with no touches reads as "no signal".
    """
    sub_touches, sub_fixes = _sums(stats, subset)
    all_touches, all_fixes = _sums(stats, universe)
    rate = sub_fixes / sub_touches if sub_touches else 0.0
    all_rate = all_fixes / all_touches if all_touches else 0.0
    return {
        "rate": rate,
        "lift": rate / all_rate if all_rate else 0.0,
        "catch": sub_fixes / all_fixes if all_fixes else 0.0,
        "share": len(subset) / len(universe) if universe else 0.0,
    }


def score(root: Path | str) -> dict[str, object]:
    """Score the history of `root`'s source files against their levels.

    Returns `{"usable": False}` under MIN_FIXES fixes. Otherwise the counts
    of source files, touches and fixes, the overall rate, and `measure` of
    the reported sets (spec 4.6): `level5` (files at 5), `level45` (files
    at 4 or 5) and `rules` (rule id -> the files it matches). Levels come
    from `rate.rate_repo`, the same rating the scan uses (LCN-19).
    """
    files = source_files(root).files
    stats = file_history(root)
    touches, fixes = _sums(stats, files)
    if fixes < MIN_FIXES:
        return {"usable": False}
    ratings = rate_repo(root).ratings
    level5 = [rel for rel in files if ratings[rel].level == 5]
    level45 = [rel for rel in files if ratings[rel].level >= 4]
    rules = {
        rule.id: measure(stats, [rel for rel in files if rule.id in ratings[rel].matched], files)
        for rule in repo_rules(root)
    }
    return {
        "usable": True,
        "files": len(files),
        "touches": touches,
        "fixes": fixes,
        "rate": measure(stats, files, files)["rate"],
        "level5": measure(stats, level5, files),
        "level45": measure(stats, level45, files),
        "rules": rules,
    }


def run_impact_score(directory: str, as_json: bool = False) -> int:
    """CLI entry for `lacuna impact score [DIR] [--json]`; writes nothing.

    Prints `not enough history` (or `{"usable": false}`) and returns 0 when
    the history is too short: a short history is a fact, not an error.
    """
    result = score(Path(directory))
    if as_json:
        print(json.dumps(result, sort_keys=True))
    elif not result["usable"]:
        print(NOT_ENOUGH_HISTORY)
    else:
        print(
            f"Source files: {result['files']}. Touches: {result['touches']}. "
            f"Fixes: {result['fixes']}. Rate: {result['rate']:.3f}."
        )
    return 0

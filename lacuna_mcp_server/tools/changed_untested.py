"""changed-untested: changed lines that no test executed (R-QPS v2).

Architecture role: ADR-001 step 8, the first of the v2 checks. When the scan
runs with `--changed REF`, it joins `git diff REF` to the coverage report the
scan already loaded (coverage_analyzer._file_coverages, keyed by inventory
path) and adds one finding per changed file whose changed lines the report
lists as never run. Research basis: changed, untested code is far more
error-prone than unchanged code (docs/research/r-qps-v2.md, "New checks").

Design decisions:
- Runs only with a ref. A full scan has no "changed" to ask about.
- Needs per-line data from the report (FileCoverage.missed_lines). A file
  the report does not list gives no finding: no data is not proof of a gap,
  and the "no test" and low-coverage rules already cover unlisted files.
- Line numbers come from the working tree (`git diff -U0 REF`, new side),
  so they match a coverage report made from the same working tree.

See also: docs/decisions/ADR-001-r-qps-v2.md, rules/registry.json lacuna-changed-untested
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from lacuna_mcp_server.tools.coverage_analyzer import _file_coverages
from lacuna_mcp_server.tools.gap_detector import _add_finding
from lacuna_mcp_server.utils.finding_store import _RULES

# Rule IDs in code carry the lacuna- prefix, like every other scan rule.
RULE_ID = "lacuna-changed-untested"
# New-side hunk header of a zero-context diff: "@@ -a[,b] +c[,d] @@".
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def _changed_lines(repo_root: Path, ref: str, path: str) -> set[int]:
    """Return the working-tree line numbers of path added or changed since ref.

    Args:
        repo_root: Root of the git repo.
        ref: Git ref to compare against.
        path: Repo-relative file path.

    Returns:
        Line numbers on the new side. An untracked file counts as wholly
        changed. Deleted-only hunks add nothing.

    Raises:
        RuntimeError: if git fails, so a broken ref is never a silent pass.
    """
    try:
        diff = subprocess.run(
            ["git", "-C", str(repo_root), "diff", "-U0", ref, "--", path],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout
        tracked = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "--", path],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, OSError) as exc:
        raise RuntimeError(f"could not diff {path} against {ref}: {exc}") from exc
    if not tracked:
        text = (repo_root / path).read_text(errors="ignore")
        return set(range(1, len(text.splitlines()) + 1))
    lines: set[int] = set()
    for start, count in _HUNK.findall(diff):
        first, n = int(start), int(count) if count else 1
        lines.update(range(first, first + n))
    return lines


def _ranges(numbers: list[int]) -> str:
    """Render sorted line numbers as "5-6, 9" for the finding summary."""
    parts: list[str] = []
    start = prev = numbers[0]
    for n in numbers[1:] + [0]:
        if n == prev + 1:
            prev = n
            continue
        parts.append(f"{start}-{prev}" if prev > start else str(start))
        start = prev = n
    return ", ".join(parts)


def _check_changed_untested(repo_root: Path, ref: str, changed_paths: set[str]) -> int:
    """Add a changed-untested finding for each changed file with missed changed lines.

    Args:
        repo_root: Scan root (a git repo).
        ref: The `--changed` ref.
        changed_paths: Repo-relative paths changed since ref.

    Returns:
        The number of findings added.

    Side effects:
        Adds findings to the gap detector store.
    """
    rule = _RULES[RULE_ID]
    added = 0
    for path in sorted(changed_paths & _file_coverages.keys()):
        missed = sorted(set(_file_coverages[path].missed_lines) & _changed_lines(repo_root, ref, path))
        if not missed:
            continue
        _add_finding(
            category="unit",
            title=f"Changed lines in {path} ran in no test",
            summary=(
                f"Lines {_ranges(missed)} of {path} changed since {ref} and the coverage report shows no test ran them."
            ),
            gap_type=rule["gap_type"],
            risk=3,
            confidence="high",
            evidence_files=[path],
            rule_id=RULE_ID,
            why=rule["why"],
            fix=rule["fix"],
            line=missed[0],
        )
        added += 1
    return added

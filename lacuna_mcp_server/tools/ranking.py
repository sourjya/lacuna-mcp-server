"""R-QPS v2 ranking: impact x likelihood, tiers NOW/NEXT/LATER/CHECK (LCN-10 step 4).

Architecture role: called by `lacuna scan` and the core `scan` tool after
every detector store is filled. It sets impact, likelihood, exposure, tier,
impact_assumed and rank_notes on each finding, from any store (gap, CI,
local gate), which closes LCN-9 item 13.

- Impact is the file's level from `impact/rate.py` (AST facts and rules,
  LCN-19), with `impact_source` rules, model or confirmed. A confirmed area
  in a legacy schema 1.0 `.lacuna/impact.json` still wins (longest path).
  Anything not confirmed by a person is marked "impact assumed".
- Likelihood is the average of the file's percentile rank for commits in
  the 12 months before the HEAD commit date and for branch count, cut into
  five equal bands; +1 (max 5) when changed lines have no covering test
  (a lacuna-changed-untested finding on the same path). Measuring from the
  HEAD date, not today, keeps one commit's output identical. A shallow
  clone uses branch count alone and says so.
- Tiers follow ADR-001: NOW at exposure 15+ or a blocking Trust finding,
  NEXT at 8-14 or impact 5, LATER otherwise, CHECK for a would-be NOW or
  NEXT finding with low confidence.

The cut-offs 15 and 8 are starting values, to be tuned with
docs/research/evidence/backtest.py.
See also: docs/decisions/ADR-001-r-qps-v2.md
"""

from __future__ import annotations

import subprocess
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Sequence

from lacuna_mcp_server.models.finding_models import Confidence, Finding

TIERS = ("NOW", "NEXT", "LATER", "CHECK")
# Display order for hints: CHECK is a would-be NOW or NEXT awaiting a
# person, so it sits above LATER.
TIER_ORDER = {"NOW": 0, "NEXT": 1, "CHECK": 2, "LATER": 3}
# Exposure cut-offs from ADR-001; starting values to tune by backtest.
NOW_EXPOSURE = 15
NEXT_EXPOSURE = 8
MAX_LEVEL = 5
# Used when there is no git history at all: the middle band, named in the
# finding, so ranking still spreads by impact instead of collapsing to 1.
ASSUMED_LIKELIHOOD = 3
# Impact of a finding whose location is not a source file (a test, a CI or
# build file). Spec 4.5 says 3; kept at the pre-LCN-19 value 2 because 3
# moves such findings from LATER to NEXT and breaks the tier contract that
# tests/unit/test_cli_ergonomics.py pins. Open decision, raised on LCN-19.
NO_SOURCE_FILE_IMPACT = 2
# Look-back window for commit frequency, counted from the HEAD commit date.
_HISTORY_DAYS = 365
# Branch walks cost one git diff each; cap them so a repo with hundreds of
# remote branches cannot stall a CI scan. shortcut: first 50 refs by name,
# upgrade to a single rev-list walk if backtests show the cap matters.
_MAX_BRANCHES = 50
_GIT_TIMEOUT = 30
_CHANGED_UNTESTED_RULE = "lacuna-changed-untested"


def classify_tier(impact: int, likelihood: int, blocking_trust: bool = False, low_confidence: bool = False) -> str:
    """Return the tier for one finding.

    Args:
        impact: 1-5.
        likelihood: 1-5.
        blocking_trust: a blocking tool finding on the Trust pillar, which
            is NOW whatever its exposure (a hidden failure hides all others).
        low_confidence: the finding's evidence is weak; a would-be NOW or
            NEXT goes to CHECK so a person confirms it first.
    """
    if blocking_trust:
        return "NOW"
    exposure = impact * likelihood
    if exposure >= NOW_EXPOSURE:
        tier = "NOW"
    elif exposure >= NEXT_EXPOSURE or impact == MAX_LEVEL:
        tier = "NEXT"
    else:
        return "LATER"
    return "CHECK" if low_confidence else tier


def rank_key(finding: Finding) -> tuple[int, int]:
    """Sort key for plans and exports: tier order, then exposure high to low.

    Replaces the deleted v1 score sort (LCN-15). Findings no scan has
    ranked (tier None) sort after every tier, so they never hide a ranked one.
    """
    return TIER_ORDER.get(finding.tier or "", len(TIER_ORDER)), -(finding.exposure or 0)


def _git(root: Path, *args: str) -> str | None:
    """Run a read-only git command and return stdout, or None on failure."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, timeout=_GIT_TIMEOUT, check=True
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    return result.stdout


def _percentiles(counts: dict[str, int], files: Sequence[str]) -> dict[str, float]:
    """Return each file's share of files with a strictly lower count (0..1)."""
    values = sorted(counts.get(f, 0) for f in files)
    total = len(values) or 1
    out: dict[str, float] = {}
    for f in files:
        count = counts.get(f, 0)
        lower = sum(1 for v in values if v < count)
        out[f] = lower / total
    return out


def likelihood_bands(root: Path) -> tuple[dict[str, int], str | None]:
    """Return the likelihood band (1-5) per tracked file, and a note.

    Returns:
        (bands, note). bands is empty and note says "no git history" when
        root is not a git repo with at least one commit. On a shallow clone
        note says branch count alone was used.

    Side effects: runs read-only git commands.
    """
    head_date = _git(root, "log", "-1", "--format=%cI")
    tracked = _git(root, "ls-files")
    if not head_date or tracked is None:
        return {}, "likelihood assumed: no git history"
    files = sorted(line for line in tracked.splitlines() if line)
    shallow = (_git(root, "rev-parse", "--is-shallow-repository") or "").strip() == "true"

    branch_counts: Counter = Counter()
    refs = (_git(root, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes") or "").split()
    for ref in sorted(refs)[:_MAX_BRANCHES]:
        changed = _git(root, "diff", "--name-only", f"HEAD...{ref}") or ""
        branch_counts.update({line for line in changed.splitlines() if line})
    branch_rank = _percentiles(branch_counts, files)

    if shallow:
        ranks = branch_rank
        note: str | None = "likelihood from branch count alone (shallow clone)"
    else:
        log = _commits_in_window(root, head_date.strip())
        commit_counts = Counter(line for line in log.splitlines() if line)
        commit_rank = _percentiles(commit_counts, files)
        ranks = {f: (commit_rank[f] + branch_rank[f]) / 2 for f in files}
        note = None
    bands = {f: min(MAX_LEVEL, 1 + int(rank * MAX_LEVEL)) for f, rank in ranks.items()}
    return bands, note


def _commits_in_window(root: Path, head_iso: str) -> str:
    """Return `--name-only` log output for commits in the window before HEAD.

    git's date parser does no arithmetic on an ISO string, so the window
    start is computed here from the HEAD commit time.
    """
    start = datetime.fromisoformat(head_iso) - timedelta(days=_HISTORY_DAYS)
    return _git(root, "log", f"--since={start.isoformat()}", "--format=", "--name-only", "HEAD") or ""


def _finding_path(finding: Finding, root: Path) -> str:
    """Return the finding's repo-relative path, or "" ."""
    from lacuna_mcp_server.scan import _finding_path as raw_path
    from lacuna_mcp_server.scan import _repo_relative

    return _repo_relative(raw_path(finding), root)


def rank_findings(findings: Sequence[Finding], root: Path) -> None:
    """Set impact, likelihood, exposure, tier and notes on every finding.

    Args:
        findings: Findings from any store; mutated in place.
        root: Repo root, for the impact file, the draft and git history.

    Side effects: reads `.lacuna/impact.json` and runs read-only git.
    """
    from lacuna_mcp_server.impact.draft import impact_for_path
    from lacuna_mcp_server.impact.rate import SOURCE_CONFIRMED, SOURCE_RULES, rate_repo
    from lacuna_mcp_server.impact.store import load_impact

    # LCN-19: impact is the AST rule level of the file at the finding
    # (spec 4.3/4.5). A confirmed area in a legacy schema 1.0 impact file
    # (written by `impact init`) still wins until phase 3 replaces it.
    stored = load_impact(root)
    legacy_confirmed = [a for a in (stored or {}).get("areas", []) if a.get("source") == SOURCE_CONFIRMED]
    ratings = rate_repo(root).ratings
    bands, history_note = likelihood_bands(root)
    untested_changed = {_finding_path(f, root) for f in findings if f.rule_id == _CHANGED_UNTESTED_RULE}
    for finding in findings:
        path = _finding_path(finding, root)
        notes: list[str] = []
        area = impact_for_path(path, legacy_confirmed) if path else None
        rating = ratings.get(path) if path else None
        if area is not None:
            impact, impact_source = int(area["impact"]), SOURCE_CONFIRMED
        elif rating is not None:
            impact, impact_source = rating.level, rating.source
        else:
            # No source file at the location (a test, a CI file).
            impact, impact_source = NO_SOURCE_FILE_IMPACT, SOURCE_RULES
        assumed = impact_source != SOURCE_CONFIRMED
        if assumed:
            notes.append("impact assumed: not confirmed by a person (run `lacuna impact init`)")
        if bands:
            likelihood = bands.get(path, 1)
        else:
            likelihood = ASSUMED_LIKELIHOOD
        if history_note:
            notes.append(history_note)
        if path in untested_changed:
            likelihood = min(MAX_LEVEL, likelihood + 1)
            notes.append("likelihood +1: changed lines have no covering test")
        blocking_trust = bool(finding.blocking and finding.source == "tool" and "T" in finding.pillars)
        finding.impact = impact
        finding.likelihood = likelihood
        finding.exposure = impact * likelihood
        finding.tier = classify_tier(
            impact, likelihood, blocking_trust=blocking_trust, low_confidence=finding.confidence == Confidence.LOW
        )
        finding.impact_assumed = assumed
        finding.impact_source = impact_source
        finding.rank_notes = notes

"""File-level impact rating and `lacuna impact draft` (LCN-19, spec 4.3-4.5).

Every source file (see `files.py`) gets a level from 1 to 5:

1. Own level: the highest level of any matching `raise` rule, or 2.
2. Reach level (spec 4.4, LCN-20): an entry file takes the highest own
   level among the files it imports, minus 1. One hop only. 0 for any
   other file, and for every file while `REACH_ENABLED` is False.
3. The higher of the two.
4. Any matching `cap` rule lowers the result to the lowest matching cap.
5. An entry in `.lacuna/impact.json` (schema 2.0) for the file wins.

The rule ids and lines that set the level are kept as reasons.

Isolation (spec R-06, R-07): rating reads only files in the repo. It opens
no socket, calls no model and never opens the local database, so a laptop
and a CI runner on the same commit give identical bytes. This module may be
imported by the scan; it must not import `db`, `learn`, `history` or
`review` (spec 4.10).

Reading the impact file and choosing the winning entry live in `store.py`
(LCN-21). A legacy schema 1.0 area file (written by `impact init`) is not
read here; `tools/ranking.py` still honours its confirmed areas until
phase 4 (LCN-25) removes that flow.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from lacuna_mcp_server.impact.facts import Fact, file_facts
from lacuna_mcp_server.impact.files import SourceSet, not_read_line, source_files, split_areas
from lacuna_mcp_server.impact.rules import Rule, first_hit, repo_rules

# SOURCE_CONFIRMED and SOURCE_MODEL are re-exported: tools/ranking.py and
# draft output read a rating's source names from this module.
from lacuna_mcp_server.impact.store import SOURCE_CONFIRMED as SOURCE_CONFIRMED
from lacuna_mcp_server.impact.store import SOURCE_MODEL as SOURCE_MODEL
from lacuna_mcp_server.impact.store import load_entries, winning_entry

# ──────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────

# Spec 4.4: entry files inherit a level from what they import. Gate A5
# (phase 2) decides its value. A constant, not a user setting.
# A5 run 2026-12-31 (LCN-20), level 4-5 medians over 7 usable repos:
# catch 0.3241 -> 0.4545 (+13.0 points), lift 1.1302, share 0.168. Passes.
REACH_ENABLED = True

# The built-in rules whose match makes a file an entry file (spec 4.4).
ENTRY_RULE_IDS = frozenset({"entry-class", "entry-function"})

# Reach is the imported file's own level minus this (spec 4.4, guard P13).
REACH_DROP = 1

# The reason `rule` shown when reach sets a file's level.
REACH_REASON_RULE = "reach"

# A file no rule matches (spec 4.1: "A file with no evidence is 2").
NO_EVIDENCE_LEVEL = 2

# The reason shown for a file `ast` cannot parse (spec 4.2 step 6).
COULD_NOT_PARSE = "could not parse"

# Where a level came from (spec 4.5). `rules` is shown as "impact assumed".
# `model` and `confirmed` come from `store.py`, which owns the impact file.
SOURCE_RULES = "rules"

# The draft's JSON output schema; bump only on a breaking change.
DRAFT_SCHEMA_VERSION = "1.0"

# `lacuna impact draft` lists this many files, highest level first (spec 4.9).
DRAFT_TOP_FILES = 20


# ──────────────────────────────────────────────
# Results
# ──────────────────────────────────────────────


@dataclass(frozen=True)
class Reason:
    """Why a file has its level: a rule id and the line of its first hit.

    `rule` is empty and `line` 0 for "could not parse"; for an impact file
    entry, `rule` is `impact.json` and `says` names the entry.
    """

    rule: str
    line: int
    says: str


@dataclass
class FileRating:
    """One source file's level, where it came from, and why."""

    path: str  # POSIX path relative to the repo root
    level: int  # 1..5
    source: str  # SOURCE_RULES, SOURCE_MODEL or SOURCE_CONFIRMED
    reasons: list[Reason] = field(default_factory=list)
    # Ids of every rule that matched the file, set or not; the history
    # scorer reports lift per rule from these (spec 4.6). Not in draft output.
    matched: tuple[str, ...] = ()


@dataclass
class RepoRating:
    """The rating of a whole repo: the source set, its areas and each file.

    Why a class: the draft command, the scan and the benchmark all need the
    same three results from one pass, so they travel together.
    """

    source: SourceSet
    areas: dict[str, list[str]]  # area name -> member paths (files.split_areas)
    ratings: dict[str, FileRating]  # path -> rating, for every source file


# ──────────────────────────────────────────────
# Rules → level (steps 1-4)
# ──────────────────────────────────────────────


# A rule with the line of its first hit in one file.
_Hits = list[tuple[Rule, int]]


@dataclass
class _Matched:
    """The rule hits of one parsed file, before reach and caps are applied.

    Why separate from the level: reach (spec 4.4) needs every file's own
    level before any entry file's level can be set, so matching and
    combining run as two passes over the repo.
    """

    facts: list[Fact]  # the file's facts; reach reads its `imports`
    raises: _Hits  # matching `raise` rules
    caps: _Hits  # matching `cap` rules

    @property
    def own(self) -> int:
        """Spec 4.3 step 1: the highest matching `raise` level, or 2."""
        return max((rule.level for rule, _ in self.raises), default=NO_EVIDENCE_LEVEL)

    @property
    def is_entry(self) -> bool:
        """Whether an entry rule matched, so the file may take reach."""
        return any(rule.id in ENTRY_RULE_IDS for rule, _ in self.raises)


def _match(root: Path, rel_path: str, rules: list[Rule]) -> _Matched | None:
    """Read one file's facts and find its matching rules; None if it does not parse."""
    facts = file_facts(root, rel_path)
    if facts is None:
        return None
    raises: _Hits = []
    caps: _Hits = []
    for rule in rules:
        hit = first_hit(rule, facts, rel_path)
        if hit is not None:
            (caps if rule.action == "cap" else raises).append((rule, hit.line))
    return _Matched(facts, raises, caps)


def _combine(rel_path: str, matched: _Matched | None, reach: Reason | None = None, reach_level: int = 0) -> FileRating:
    """Spec 4.3 steps 1-4: own level, reach, the higher of the two, then caps.

    `reach` is the reason shown when `reach_level` is above the own level.
    A file that did not parse (`matched` None) stays at 2, "could not parse".
    """
    if matched is None:
        return FileRating(rel_path, NO_EVIDENCE_LEVEL, SOURCE_RULES, [Reason("", 0, COULD_NOT_PARSE)])
    raises, caps = matched.raises, matched.caps
    own = matched.own
    level = max(own, reach_level)
    reasons = [Reason(rule.id, line, rule.says) for rule, line in raises if rule.level == level]
    if reach is not None and reach_level > own:
        reasons = [reach]
    if caps:
        lowest = min(rule.level for rule, _ in caps)
        if lowest < level:
            level = lowest
            reasons = [Reason(rule.id, line, rule.says) for rule, line in caps if rule.level == lowest]
    matched_ids = tuple(rule.id for rule, _ in raises + caps)
    return FileRating(rel_path, level, SOURCE_RULES, reasons, matched_ids)


def rate_file(root: Path, rel_path: str, rules: list[Rule]) -> FileRating:
    """Rate one source file from its facts and `rules`, without reach.

    Reach needs the whole repo, so only `rate_repo` applies it. A file that
    does not parse stays at level 2 with "could not parse".
    """
    return _combine(rel_path, _match(root, rel_path, rules))


# ──────────────────────────────────────────────
# Reach (spec 4.4)
# ──────────────────────────────────────────────


def module_names(rel_path: str) -> list[str]:
    """The module names of a file, longest first (spec 4.4).

    The path with `/` as `.`, `.py` and a trailing `.__init__` removed, then
    that name with leading parts stripped one at a time. One-part names are
    not used: `src/app/core/security.py` gives `src.app.core.security`,
    `app.core.security` and `core.security`.
    """
    parts = list(PurePosixPath(rel_path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


def module_index(paths: list[str]) -> dict[str, str]:
    """Module name -> file path, for every source file.

    When two files share a name, the path that sorts first keeps it (spec 4.4).
    """
    index: dict[str, str] = {}
    for rel in sorted(paths):
        for name in module_names(rel):
            index.setdefault(name, rel)
    return index


def imported_file(name: str, index: dict[str, str]) -> str | None:
    """The file an `imports` fact names, or None (spec 4.4).

    It names B when it equals a module name of B, or one followed by `.`
    and one more name (`from a.b import c` records `a.b.c`). The longest
    matching name wins, which is the fact itself before its parent.
    """
    if name in index:
        return index[name]
    parent = name.rpartition(".")[0]
    return index.get(parent) if parent else None


def reach_of(rel_path: str, matched: _Matched, own: dict[str, int], index: dict[str, str]) -> tuple[int, Reason | None]:
    """An entry file's reach level and the reason for it (spec 4.4).

    The highest own level among the files it imports, minus 1. One hop:
    `own` holds own levels, never levels already raised by reach. The
    reason names the first import (by line) of the highest file.
    """
    best: tuple[int, int, str] | None = None  # (level, line, target)
    for fact in matched.facts:
        if fact.kind != "imports":
            continue
        target = imported_file(fact.name, index)
        if target is None or target == rel_path:
            continue
        if best is None or own[target] > best[0]:
            best = (own[target], fact.line, target)
    if best is None:
        return 0, None
    level = best[0] - REACH_DROP
    return level, Reason(REACH_REASON_RULE, best[1], f"imports {best[2]} (level {best[0]})")


# ──────────────────────────────────────────────
# Impact file entries (step 5)
# ──────────────────────────────────────────────


def apply_entries(root: Path, rating: FileRating, entries: list[dict]) -> FileRating:
    """Apply the winning impact file entry to one rating (spec 4.5).

    `store.winning_entry` decides which entry wins and when a `model`
    entry is ignored; this only turns the winner into a rating.
    """
    best = winning_entry(root, rating.path, rating.level, entries)
    if best is None:
        return rating
    reason = Reason("impact.json", 0, f"{best['source']} entry {best['path']}")
    return FileRating(rating.path, best["level"], best["source"], [reason], rating.matched)


# ──────────────────────────────────────────────
# Whole repo
# ──────────────────────────────────────────────


def rate_repo(root: Path | str) -> RepoRating:
    """Rate every source file of the repo at `root`.

    Raises:
        RuleError: a built-in or learned rule breaks the rule form.
        ValueError: a schema 2.0 impact file is broken.
    """
    root = Path(root)
    rules = repo_rules(root)
    entries = load_entries(root)
    source = source_files(root)
    areas = split_areas(root, source.files)
    matched = {rel: _match(root, rel, rules) for rel in source.files}
    reach: dict[str, tuple[int, Reason | None]] = {}
    if REACH_ENABLED:
        own = {rel: m.own if m is not None else NO_EVIDENCE_LEVEL for rel, m in matched.items()}
        index = module_index(source.files)
        reach = {rel: reach_of(rel, m, own, index) for rel, m in matched.items() if m is not None and m.is_entry}
    ratings = {}
    for rel, m in matched.items():
        level, why = reach.get(rel, (0, None))
        ratings[rel] = apply_entries(root, _combine(rel, m, why, level), entries)
    return RepoRating(source=source, areas=areas, ratings=ratings)


def _area_of(areas: dict[str, list[str]]) -> dict[str, str]:
    """Invert area -> members into path -> area."""
    return {rel: name for name, members in areas.items() for rel in members}


def draft_document(result: RepoRating) -> dict:
    """The `lacuna impact draft --json` document.

    Holds no absolute path, time or machine detail, so the same commit and
    `.lacuna` files give identical bytes anywhere (spec R-06, T-20).
    """
    area_of = _area_of(result.areas)
    spread = Counter(r.level for r in result.ratings.values())
    files = [
        {
            "path": rel,
            "level": rating.level,
            "source": rating.source,
            "area": area_of[rel],
            "reasons": [{"rule": r.rule, "line": r.line, "says": r.says} for r in rating.reasons],
        }
        for rel, rating in sorted(result.ratings.items())
    ]
    return {
        "schema_version": DRAFT_SCHEMA_VERSION,
        "reach_enabled": REACH_ENABLED,
        "not_read": not_read_line(result.source),
        "levels": {str(level): spread.get(level, 0) for level in range(5, 0, -1)},
        "areas": [{"name": name, "files": len(members)} for name, members in result.areas.items()],
        "files": files,
    }


def run_impact_draft(directory: str = ".", as_json: bool = False) -> int:
    """`lacuna impact draft [--json]`: rate every source file, write nothing.

    Text output: the "not read" line, the count of files per level, and the
    20 highest files with reasons (spec 4.9).

    Returns:
        0 on success. Errors raise; the CLI maps them to exit 2.

    Raises:
        FileNotFoundError: the directory does not exist.
        RuleError, ValueError: a rules or impact file is broken.
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"directory not found: {directory}")
    result = rate_repo(root)
    document = draft_document(result)
    if as_json:
        sys.stdout.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
        return 0
    print(document["not_read"])
    levels = ", ".join(f"{k}: {v}" for k, v in document["levels"].items())
    print(f"{len(result.areas)} areas drafted. Files per level: {levels}")
    top = sorted(result.ratings.values(), key=lambda r: (-r.level, r.path))[:DRAFT_TOP_FILES]
    for rating in top:
        why = "; ".join(f"{r.rule}:{r.line} {r.says}" if r.rule else r.says for r in rating.reasons) or "no evidence"
        print(f"  {rating.level}  {rating.path}  ({why})")
    return 0

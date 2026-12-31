"""`lacuna impact review` and the MCP tools `impact_review` / `impact_record_answer` (LCN-21, spec 4.5).

Architecture role: the one implementation behind the terminal review
screen and its two MCP tools (registered in core_tools.py), so a person at
a terminal and a person talking to an agent get the same rows, the same
question and the same guards. It reads levels from `rate.py` and writes
entries through `store.py`; the scan never imports this module (spec 4.10).

The flow (spec 4.5):
1. One row per area holding a file at level 4 or 5, or a `model` entry.
2. Per row: Enter accepts (writes nothing, guard P17), `s` rates the whole
   area, `o` opens it file by file.
3. Rating always asks "If this broke on a Friday night, what is the worst
   that happens?" with five consequence answers and "Not sure". It never
   asks for a number: in the terminal an answer is picked by a word.
4. Lowering anything the rules rate 5 needs a typed reason of 10+ chars.
5. Two open questions, matched to areas and files by the answer's words.
6. One-third check (guard P2): when more than a third of the rows shown
   end at the highest level, the person keeps at most a third.

The legacy `impact init` flow (`guided.py`) stays until phase 4 (LCN-25).
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from lacuna_mcp_server.impact.files import ROOT_AREA, source_files, split_areas
from lacuna_mcp_server.impact.rate import FileRating, apply_entries, rate_file
from lacuna_mcp_server.impact.rules import repo_rules
from lacuna_mcp_server.impact.store import (
    DIR_SUFFIX,
    SOURCE_CONFIRMED,
    SOURCE_MODEL,
    covers,
    git_blob_id,
    load_entries,
    upsert_entries,
)

# ──────────────────────────────────────────────
# Constants (spec 4.5)
# ──────────────────────────────────────────────

QUESTION = "If this broke on a Friday night, what is the worst that happens?"
# (answer id, word typed in the terminal, text shown, level). The text is
# the contract with the person: it names consequences, never numbers. The
# id is what `impact_record_answer` takes and what the file stores.
ANSWERS: tuple[tuple[int, str, str, int], ...] = (
    (1, "money", "Money, private data or access is at risk, or data is lost for good", 5),
    (2, "blocked", "Customers are blocked and someone must fix it now", 4),
    (3, "workaround", "Customers notice, but there is a workaround", 3),
    (4, "team", "Only our team notices", 2),
    (5, "week", "Nobody would mind for a week", 1),
)
NOT_SURE = "not_sure"
NOT_SURE_TEXT = "Not sure"
OPEN_QUESTIONS = (
    "Which part would you check first after a bad release?",
    "Is anything here covered by a contract, a law or an audit?",
)
# Lowering a rules-level-5 file needs a reason at least this long, so a
# stray keypress cannot pass the guard (spec 4.5 step 5).
MIN_REASON_CHARS = 10
TOP_LEVEL = 5
# A row is shown when an area holds a file at this level or above.
ROW_MIN_LEVEL = 4
# Each row shows the 3 most common rule phrases and the 3 top files.
ROW_SAYS = 3
ROW_FILES = 3
# One-third check (spec 4.5 step 7): asked only with at least this many
# rows; areas not kept drop to this level.
ONE_THIRD_MIN_ROWS = 3
ONE_THIRD_LEVEL = 4
ONE_THIRD_REASON = "one-third check: not picked to fix first"
# Open questions match answer words of 4+ letters; at most this many
# matches are listed so the screen stays readable.
OPEN_WORD = re.compile(r"[A-Za-z]{4,}")
OPEN_MATCHES_SHOWN = 10
# An area named `<dir>/*` (or the root area `.`) holds loose files; rating
# it writes one entry per file instead of a `/**` entry.
FILES_AREA_SUFFIX = "/*"
# Terminal only: re-ask a bad reply this many times, then move on, so a
# closed stdin can never loop forever.
_MAX_TRIES = 3

_ANSWER_LEVEL = {answer_id: level for answer_id, _, _, level in ANSWERS}


class ReviewError(ValueError):
    """An answer a guard refused. Nothing was written; the message says why."""


class ReasonNeeded(ReviewError):
    """Lowering a file the rules rate 5 without a long enough reason."""


# ──────────────────────────────────────────────
# Rows
# ──────────────────────────────────────────────


@dataclass
class _Repo:
    """One rating pass: areas, the rules-only rating and the final rating.

    Why both ratings: rows and the reason rule need what the rules say
    (`base`); counts and top files need the level after entries (`final`).
    """

    areas: dict[str, list[str]]  # area name -> member paths
    base: dict[str, FileRating]  # rules only (spec 4.3 steps 1-4)
    final: dict[str, FileRating]  # after impact file entries (step 5)
    entries: list[dict]  # the impact file's entries


def _rate(root: Path) -> _Repo:
    """Rate every source file once, keeping the rules-only levels too."""
    rules = repo_rules(root)
    entries = load_entries(root)
    files = source_files(root).files
    base = {rel: rate_file(root, rel, rules) for rel in files}
    final = {rel: apply_entries(root, rating, entries) for rel, rating in base.items()}
    return _Repo(split_areas(root, files), base, final, entries)


def _changed_since_confirmed(root: Path, repo: _Repo, members: list[str]) -> list[str]:
    """Files whose own confirmed entry was made on an older blob (spec 4.5)."""
    exact = {e["path"]: e for e in repo.entries if e["source"] == SOURCE_CONFIRMED and e.get("blob")}
    return [m for m in members if m in exact and exact[m]["blob"] != git_blob_id(root / m)]


def _row(root: Path, repo: _Repo, area: str, members: list[str]) -> dict | None:
    """One review row, or None when the area has nothing to review."""
    levels = Counter(repo.final[m].level for m in members)
    has_model = any(e["source"] == SOURCE_MODEL and any(covers(e["path"], m) for m in members) for e in repo.entries)
    if not (levels[5] or levels[4] or has_model):
        return None
    says = Counter(r.says for m in members for r in repo.base[m].reasons if r.rule)
    top = sorted(members, key=lambda m: (-repo.final[m].level, m))[:ROW_FILES]
    return {
        "area": area,
        "highest": max(levels),
        "at_5": levels[5],
        "at_4": levels[4],
        "says": [phrase for phrase, _ in sorted(says.items(), key=lambda kv: (-kv[1], kv[0]))[:ROW_SAYS]],
        "top_files": [{"path": m, "level": repo.final[m].level, "source": repo.final[m].source} for m in top],
        "changed_since_confirmed": _changed_since_confirmed(root, repo, members),
    }


def _rows(root: Path, repo: _Repo) -> list[dict]:
    """Rows sorted by highest level, then count at 4 and 5, then name."""
    rows = [row for area, members in repo.areas.items() if (row := _row(root, repo, area, members))]
    return sorted(rows, key=lambda r: (-r["highest"], -(r["at_5"] + r["at_4"]), r["area"]))


def review_rows(root: Path) -> list[dict]:
    """The review rows for a repo (spec 4.5 steps 1-2).

    Raises:
        RuleError, ValueError: a rules or impact file is broken.
    """
    return _rows(root, _rate(root))


def review_document(root: Path) -> dict:
    """What `impact_review` returns: the rows plus the question and its answers."""
    return {
        "question": QUESTION,
        "answers": [{"answer": answer_id, "text": text} for answer_id, _, text, _ in ANSWERS]
        + [{"answer": NOT_SURE, "text": NOT_SURE_TEXT}],
        "rows": review_rows(root),
        "open_questions": list(OPEN_QUESTIONS),
        "reason_rule": (
            f"Lowering anything the rules rate {TOP_LEVEL} needs the user's reason, "
            f"at least {MIN_REASON_CHARS} characters."
        ),
    }


# ──────────────────────────────────────────────
# Recording an answer
# ──────────────────────────────────────────────


def _answer_level(answer: int | str | None) -> tuple[int, int] | None:
    """(answer id, level) for an answer, or None for "Not sure".

    Raises:
        ReviewError: the answer is not 1 to 5 or `not_sure`.
    """
    if isinstance(answer, str):
        answer = answer.strip()
        if answer == NOT_SURE:
            return None
        if answer.isdigit():
            answer = int(answer)
    if isinstance(answer, int) and not isinstance(answer, bool) and answer in _ANSWER_LEVEL:
        return answer, _ANSWER_LEVEL[answer]
    raise ReviewError(f"answer must be an answer id from 1 to 5, or {NOT_SURE}")


def _targets(repo: _Repo, path: str) -> list[tuple[str, list[str]]]:
    """Entry paths to write for `path`, each with the source files it covers.

    `path` may be an area name, a `/**` path, a source file or a folder.

    Raises:
        ReviewError: `path` names no source file.
    """
    path = path.strip()
    if path in repo.areas:
        members = repo.areas[path]
        if path == ROOT_AREA or path.endswith(FILES_AREA_SUFFIX):
            return [(m, [m]) for m in members]
        return [(path + DIR_SUFFIX, members)]
    if path in repo.final:
        return [(path, [path])]
    pattern = path if path.endswith(DIR_SUFFIX) else path.rstrip("/") + DIR_SUFFIX
    covered = [f for f in repo.final if covers(pattern, f)]
    if path and covered:
        return [(pattern, covered)]
    raise ReviewError(f"not an area, a source file or a folder of source files: {path!r}")


def record_answer(root: Path, path: str, answer: int | str | None, reason: str = "") -> list[dict]:
    """Record a person's answer to the Friday night question for `path`.

    Args:
        root: Repo root.
        path: An area name, a source file, or a folder (`dir` or `dir/**`).
        answer: An answer id 1-5 (see ANSWERS), or NOT_SURE.
        reason: Why; required (10+ chars) when lowering a file the rules
            rate 5.

    Returns:
        The entries written; [] for "Not sure", which writes nothing.

    Raises:
        ReviewError: a guard refused the answer. Nothing was written.

    Side effects: upserts `confirmed` entries in `.lacuna/impact.json`.
    """
    chosen = _answer_level(answer)
    if chosen is None:
        return []
    answer_id, level = chosen
    repo = _rate(root)
    targets = _targets(repo, path)
    reason = (reason or "").strip()
    lowers_five = any(repo.base[f].level == TOP_LEVEL for _, files in targets for f in files) and level < TOP_LEVEL
    if lowers_five and len(reason) < MIN_REASON_CHARS:
        raise ReasonNeeded(
            f"the rules rate {path} at the highest level; lowering it needs a reason "
            f"of at least {MIN_REASON_CHARS} characters"
        )
    written = [
        {
            "path": entry_path,
            "level": level,
            "source": SOURCE_CONFIRMED,
            "answer": answer_id,
            "reason": reason,
            "cites": [],
            "blob": None if entry_path.endswith(DIR_SUFFIX) else git_blob_id(root / entry_path),
        }
        for entry_path, _ in targets
    ]
    upsert_entries(root, written)
    return written


def impact_record_answer(
    root: Path, path: str, answer: int | str | None, reason: str = "", quote: str | None = None
) -> list[dict]:
    """The `impact_record_answer` MCP tool: `record_answer` behind the quote guard.

    `quote` must hold the user's own words. An empty quote is refused, so
    no tool sets `confirmed` without one (spec R-15, T-35). This is a
    guard, not proof: an agent could still invent a quote.

    Raises:
        ReviewError: an empty quote, or any `record_answer` refusal.
    """
    if not (quote or "").strip():
        raise ReviewError("quote is empty; ask the user and pass their own words as quote")
    return record_answer(root, path, answer, reason=reason)


# ──────────────────────────────────────────────
# Terminal screen
# ──────────────────────────────────────────────


def _ask_friday(ask: Callable[[str], str]) -> int | None:
    """Ask the Friday night question; return an answer id, or None for not sure.

    The person types the word in brackets (or its start). No numbers are
    shown or asked for (spec T-24).
    """
    print(f"   {QUESTION}")
    for _, word, text, _ in ANSWERS:
        print(f"     [{word}] {text}")
    print(f"     [Enter] {NOT_SURE_TEXT}")
    words = ", ".join(word for _, word, _, _ in ANSWERS)
    for _ in range(_MAX_TRIES):
        reply = ask("   Type the word in brackets, or press Enter if not sure: ").strip().lower()
        if not reply:
            return None
        found = [answer_id for answer_id, word, _, _ in ANSWERS if word.startswith(reply)]
        if len(found) == 1:
            return found[0]
        print(f"   Please type one of: {words}.")
    return None


def _ask_and_record(root: Path, path: str, ask: Callable[[str], str]) -> list[dict]:
    """Ask the question for `path`, ask for a reason when needed, and record it."""
    answer = _ask_friday(ask)
    if answer is None:
        print("   Not sure: nothing written.")
        return []
    try:
        return record_answer(root, path, answer)
    except ReasonNeeded as exc:
        print(f"   {exc}.")
        reason = ask("   Why is it lower than the rules say? ")
        try:
            return record_answer(root, path, answer, reason=reason)
        except ReviewError as again:
            print(f"   {again}. Nothing written.")
            return []
    except ReviewError as exc:
        print(f"   {exc}. Nothing written.")
        return []


def _print_row(row: dict) -> None:
    """Show one row: area, counts at 5 and 4, phrases, top files."""
    print(f"\n{row['area']}: {row['at_5']} at 5, {row['at_4']} at 4. {'; '.join(row['says']) or '-'}")
    for top in row["top_files"]:
        print(f"   {top['level']}  {top['path']}")
    for path in row["changed_since_confirmed"]:
        print(f"   changed since confirmed: {path}")


def _open_file_by_file(root: Path, repo: _Repo, area: str, ask: Callable[[str], str]) -> list[dict]:
    """The `o` action: offer each file of the area, highest level first."""
    written: list[dict] = []
    for member in sorted(repo.areas[area], key=lambda m: (-repo.final[m].level, m)):
        says = "; ".join(r.says for r in repo.base[member].reasons) or "no evidence"
        print(f"   {repo.final[member].level}  {member}  ({says})")
        if ask("   Enter to keep, s to rate this file: ").strip().lower() == "s":
            written += _ask_and_record(root, member, ask)
    return written


def _open_questions(root: Path, repo: _Repo, ask: Callable[[str], str]) -> None:
    """Ask the two open questions; each may name an area or file to rate."""
    for question in OPEN_QUESTIONS:
        print(f"\n{question}")
        reply = ask("   Your answer (Enter to skip): ").strip()
        if not reply:
            continue
        words = {w.lower() for w in OPEN_WORD.findall(reply)}
        names = list(repo.areas) + sorted(repo.final)
        matches = [n for n in names if any(w in n.lower() for w in words)][:OPEN_MATCHES_SHOWN]
        if matches:
            print("   These match your answer:")
            for name in matches:
                print(f"     {name}")
        else:
            print("   No area or file matches those words.")
        pick = ask("   Type an area or path to rate (Enter to skip): ").strip()
        if pick:
            _ask_and_record(root, pick, ask)


def _one_third_check(root: Path, shown: int, top: dict[str, list[dict]], ask: Callable[[str], str]) -> None:
    """Guard P2: keep at most a third of the rows at the highest level.

    Args:
        shown: Rows shown this session.
        top: Row area -> the level 5 entries written for it this session.

    The person names the areas to keep (at most a third, rounded up); the
    rest drop to level 4. Typing a reason instead keeps them all and saves
    the reason. Blank replies re-ask, then keep them all unchanged.
    """
    if shown < ONE_THIRD_MIN_ROWS or len(top) * 3 <= shown:
        return
    keep_max = math.ceil(shown / 3)
    print("\nAreas you marked at the highest level:")
    for area in sorted(top):
        print(f"   {area}")
    prompt = (
        f"You marked {len(top)} of {shown} areas at the highest level. Pick the ones to fix first "
        f"(names, commas between, keep at most {keep_max}), or type a reason to keep them all: "
    )
    for _ in range(_MAX_TRIES):
        reply = ask(prompt).strip()
        names = [n.strip() for n in reply.split(",") if n.strip()]
        if names and all(n in top for n in names):
            if len(names) > keep_max:
                print(f"   Keep at most {keep_max}.")
                continue
            lowered = [
                {**e, "level": ONE_THIRD_LEVEL, "answer": 2, "reason": e["reason"] or ONE_THIRD_REASON}
                for area, entries in top.items()
                if area not in names
                for e in entries
            ]
            upsert_entries(root, lowered)
            return
        if len(reply) >= MIN_REASON_CHARS:
            upsert_entries(root, [{**e, "reason": reply} for entries in top.values() for e in entries])
            return
        print("   Type area names from the list, or a reason of at least ten characters.")
    print("   Kept them all.")


def run_impact_review(directory: str = ".", ask: Callable[[str], str] | None = None) -> int:
    """`lacuna impact review`: the review screen (spec 4.5).

    Args:
        directory: Repo root.
        ask: Reads one reply. None means the terminal (`input`), which
            needs a real terminal; tests pass a scripted function.

    Returns:
        0 on success, 2 when no terminal is attached (spec 4.9).

    Raises:
        FileNotFoundError: the directory does not exist.
        RuleError, ValueError: a rules or impact file is broken.

    Side effects: writes `.lacuna/impact.json` for each answer given.
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"directory not found: {directory}")
    if ask is None:
        if not sys.stdin.isatty():
            print(
                "lacuna impact review needs a terminal; agents use the impact_review and impact_record_answer tools",
                file=sys.stderr,
            )
            return 2
        ask = input
    repo = _rate(root)
    rows = _rows(root, repo)
    if not rows:
        print("No area holds a file at the top two levels.")
    top: dict[str, list[dict]] = {}
    for row in rows:
        _print_row(row)
        choice = ask("Enter to accept, s to rate the whole area, o to open it file by file: ").strip().lower()
        if choice == "s":
            written = _ask_and_record(root, row["area"], ask)
        elif choice == "o":
            written = _open_file_by_file(root, repo, row["area"], ask)
        else:
            written = []
        at_top = [e for e in written if e["level"] == TOP_LEVEL]
        if at_top:
            top[row["area"]] = at_top
    _open_questions(root, repo, ask)
    _one_third_check(root, len(rows), top, ask)
    print("\nReview done.")
    return 0

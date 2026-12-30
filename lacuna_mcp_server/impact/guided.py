"""`lacuna impact init`: confirm drafted impact levels by guided questions (LCN-10 step 5).

Architecture role: the one implementation behind both the terminal command
and the MCP tools `impact_questions` and `record_impact_answer` (registered
in core_tools.py), so both ask the same questions with the same guards.

A person never types a number. For each area they pick what would happen
if it broke on a Friday night; the answer sets the level. Guards (ADR-001
decision 3, r-qps-v2.md "Guards"):
- an agent may ask, never answer: only `answered_by="person"` is recorded;
- "Not sure" keeps the drafted level and the `drafted` source;
- lowering an area drafted at 5 needs a one-line reason, which is saved;
- areas not asked about keep their draft.

Known limit: the "everything is critical" tie-break question from the
research pack is not built yet (filed on LCN-10).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from lacuna_mcp_server.impact.draft import merged_areas
from lacuna_mcp_server.impact.store import SOURCE_CONFIRMED, SOURCE_DRAFTED, save_impact

QUESTION = "If this broke on a Friday night, what is the worst that happens?"
# (answer label, impact level). The wording is the contract with the
# person: it describes consequences, never numbers.
ANSWERS: tuple[tuple[str, int], ...] = (
    ("Money, private data or access is at risk, or data is lost for good", 5),
    ("Customers are blocked and someone must fix it now", 4),
    ("Customers notice, but there is a workaround", 3),
    ("Only our team notices", 2),
    ("Nobody would mind for a week", 1),
)
NOT_SURE = "Not sure"
# Two open questions catch what code cannot show; the answer names a folder.
OPEN_QUESTIONS = (
    "Which part would you check first after a bad release?",
    "Is anything here covered by a contract, a law or an audit?",
)
# At most six area questions keeps setup under three minutes (ticket goal).
MAX_QUESTIONS = 6
PERSON = "person"
_LEVELS = dict(ANSWERS)
# Terminal only: re-ask a bad reply this many times, then treat it as
# "Not sure" so a closed stdin can never loop forever.
_MAX_TRIES = 3


class ImpactAnswerError(ValueError):
    """An answer a guard refused; the message says which guard and why."""


def impact_questions(root: Path) -> dict:
    """Return the questions to ask: up to six unconfirmed areas, highest first.

    Returns:
        {"question", "areas": [{path, impact, because, evidence}],
         "answers": the five labels plus "Not sure", "open_questions"}.
    """
    areas = [a for a in merged_areas(root) if a.get("source") != SOURCE_CONFIRMED]
    # merged_areas keeps the draft's order: highest impact, money first.
    asked = [{k: area.get(k) for k in ("path", "impact", "because", "evidence")} for area in areas[:MAX_QUESTIONS]]
    return {
        "question": QUESTION,
        "areas": asked,
        "answers": [label for label, _ in ANSWERS] + [NOT_SURE],
        "open_questions": list(OPEN_QUESTIONS),
    }


def record_impact_answer(
    root: Path, path: str, answer: str, answered_by: str, reason: str | None = None
) -> dict | None:
    """Record a person's answer for one area and save the impact file.

    Args:
        root: Repo root.
        path: Area pattern, e.g. `src/billing/**`. A path not in the draft
            (named in an open question) becomes a new area.
        answer: One of the ANSWERS labels, or NOT_SURE.
        answered_by: Must be "person". An agent relays the question and
            the person's choice; it never chooses.
        reason: Required when lowering an area drafted at 5.

    Returns:
        The saved area, or None for "Not sure" on an area not in the draft.

    Raises:
        ImpactAnswerError: when a guard refuses the answer. Nothing is saved.

    Side effects: writes `.lacuna/impact.json` (all areas, drafts included).
    """
    if answered_by != PERSON:
        raise ImpactAnswerError("an agent may ask the questions but never answer them; ask the person")
    answer = (answer or "").strip()
    if not answer:
        raise ImpactAnswerError("no answer given; the area stays drafted")
    if answer != NOT_SURE and answer not in _LEVELS:
        raise ImpactAnswerError(f"answer must be one of: {', '.join([*_LEVELS, NOT_SURE])}")
    areas = merged_areas(root)
    area = next((a for a in areas if a["path"] == path), None)
    if answer == NOT_SURE:
        # Keep the draft as it is; saving still records the drafted areas.
        save_impact(root, areas)
        return area
    level = _LEVELS[answer]
    drafted_five = area is not None and area.get("source") == SOURCE_DRAFTED and area["impact"] == 5
    if drafted_five and level < 5 and not (reason and reason.strip()):
        raise ImpactAnswerError("this area was drafted at 5 (money, access or secrets); give a one-line reason")
    if area is None:
        area = {"path": path, "because": ["named by a person"], "evidence": [], "files": 0}
        areas.append(area)
    area.update(impact=level, source=SOURCE_CONFIRMED, answer=answer)
    if reason and reason.strip():
        area["reason"] = reason.strip()
    save_impact(root, areas)
    return area


def _ask_choice(ask: Callable[[str], str]) -> str:
    """Ask for 1-6 until valid; return the answer label (6 is Not sure)."""
    choices = [label for label, _ in ANSWERS] + [NOT_SURE]
    for _ in range(_MAX_TRIES):
        reply = ask("Pick 1-6: ").strip()
        if reply.isdigit() and 1 <= int(reply) <= len(choices):
            return choices[int(reply) - 1]
        print(f"Please type a number from 1 to {len(choices)}.")
    return NOT_SURE


def _ask_area(root: Path, path: str, ask: Callable[[str], str]) -> None:
    """Ask one area's question and record it, asking for a reason if needed."""
    answer = _ask_choice(ask)
    try:
        record_impact_answer(root, path, answer, answered_by=PERSON)
    except ImpactAnswerError as exc:
        print(f"  {exc}")
        reason = ask("Reason: ").strip()
        try:
            record_impact_answer(root, path, answer, answered_by=PERSON, reason=reason)
        except ImpactAnswerError as again:
            print(f"  {again}. Kept the draft.")


def run_impact_init(directory: str = ".", ask: Callable[[str], str] | None = None) -> int:
    """Run the guided setup in the terminal and save `.lacuna/impact.json`.

    Args:
        directory: Repo root.
        ask: Reads one reply; None means `input`, looked up at call time
            so a replaced `input` is honoured.

    Returns:
        0 on success.

    Raises:
        FileNotFoundError: when the directory does not exist.
    """
    ask = ask or (lambda prompt: input(prompt))
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"directory not found: {directory}")
    data = impact_questions(root)
    menu = "\n".join(f"  {n}. {label}" for n, label in enumerate(data["answers"], 1))
    for number, area in enumerate(data["areas"], 1):
        print(f"\n{number}. {area['path']}: {'; '.join(area['because'])}")
        print(f"   seen in: {', '.join(area['evidence']) or '-'}   drafted level: {area['impact']}")
        print(f"   {QUESTION}\n{menu}")
        _ask_area(root, area["path"], ask)
    for question in OPEN_QUESTIONS:
        print(f"\n{question}")
        folder = ask("Folder (blank to skip): ").strip().strip("/")
        if not folder:
            continue
        print(f"   {QUESTION}\n{menu}")
        _ask_area(root, f"{folder}/**", ask)
    # Save once more so a run where every reply was skipped still writes
    # the drafted file the scan can read.
    save_impact(root, merged_areas(root))
    print("Saved .lacuna/impact.json")
    return 0

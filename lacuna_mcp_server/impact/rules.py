"""Impact rule validation and matching (LCN-19, spec 4.3).

A rule is a small JSON record that maps facts (see `facts.py`) to a level.
Rules are data, never code: no regular expressions, nothing that runs
(spec R-05). Built-in rules ship in `lacuna_mcp_server/rules/impact_rules.json`;
a repo may add learned rules in `.lacuna/learned-rules.json` (spec 4.7,
written by phase 4; read and validated here so a broken file stops the run).

Validation is strict on purpose (spec R-04): an unknown key, a missing key or
a value out of range raises `RuleError` naming the rule id and the key, and
the CLI turns that into exit code 2. A rule that silently half-works would
change levels without anyone noticing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from lacuna_mcp_server.impact.facts import FACT_KINDS, Fact

# ──────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────

# The built-in rules file, shipped inside the package.
BUILTIN_RULES_PATH = Path(__file__).resolve().parent.parent / "rules" / "impact_rules.json"

# A repo's learned rules, relative to its root (spec 4.7, 10.2).
LEARNED_RULES_RELPATH = Path(".lacuna") / "learned-rules.json"

# The rules-file schema this code reads.
RULES_SCHEMA_VERSION = "1.0"

_REQUIRED_KEYS = frozenset({"id", "fact", "names", "level", "says", "origin"})
_OPTIONAL_KEYS = frozenset({"match", "action", "not_in"})
_ALLOWED_KEYS = _REQUIRED_KEYS | _OPTIONAL_KEYS

# Match modes (spec 4.3). Anything else, including "regex", is refused.
MATCH_MODES = ("exact", "prefix", "suffix", "word")
ACTIONS = ("raise", "cap")
ORIGINS = ("builtin", "learned")

# Allowed levels per action: a raise lifts a file to 3-5, a cap holds it at 1-3.
LEVELS_BY_ACTION = {"raise": (3, 4, 5), "cap": (1, 2, 3)}

# A rule may list 1 to 20 names (spec 4.3).
MAX_NAMES = 20

# Rule ids: lower-case words joined by hyphens. This pattern checks rule ids
# in a rules file; it is never applied to scanned code.
_ID_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


class RuleError(ValueError):
    """A rule or rules file breaks the spec 4.3 form. The CLI exits 2 on it."""


@dataclass(frozen=True)
class Rule:
    """One validated impact rule.

    Why a frozen dataclass: rules are shared by every file rated in a run
    and must not change mid-run; frozen also makes them hashable.
    """

    id: str  # unique, lower-case words joined by hyphens
    fact: str  # one of facts.FACT_KINDS
    names: tuple[str, ...]  # 1 to 20 names to match against
    match: str  # one of MATCH_MODES
    action: str  # "raise" lifts the level, "cap" holds it down
    level: int  # 3-5 for raise, 1-3 for cap
    not_in: tuple[str, ...]  # folder names that make the rule skip a file
    says: str  # short phrase shown to people, e.g. "moves money"
    origin: str  # "builtin" or "learned"


# ──────────────────────────────────────────────
# Validation
# ──────────────────────────────────────────────


def _fail(rule_id: object, key: str, problem: str) -> RuleError:
    """Build the one error form every check uses: rule id, key, problem."""
    return RuleError(f"rule {rule_id!r}: key {key!r} {problem}")


def _string_list(rule_id: object, key: str, value: object, low: int, high: int) -> tuple[str, ...]:
    """Check `value` is a list of `low`..`high` non-empty strings."""
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise _fail(rule_id, key, f"must be a list of {low} to {high} strings")
    if not all(isinstance(item, str) and item for item in value):
        raise _fail(rule_id, key, "must hold only non-empty strings")
    return tuple(value)


def validate_rule(data: object) -> Rule:
    """Validate one rule object and return it as a `Rule`.

    Raises:
        RuleError: naming the rule id and the first bad key, on an unknown
            key, a missing key or a value outside the spec 4.3 table.
    """
    if not isinstance(data, dict):
        raise RuleError(f"rule {data!r}: must be a JSON object")
    rule_id = data.get("id", "<no id>")
    for key in sorted(set(data) - _ALLOWED_KEYS):
        raise _fail(rule_id, key, "is not allowed")
    for key in sorted(_REQUIRED_KEYS - set(data)):
        raise _fail(rule_id, key, "is required")
    if not isinstance(rule_id, str) or not _ID_PATTERN.fullmatch(rule_id):
        raise _fail(rule_id, "id", "must be lower-case words joined by hyphens")
    if data["fact"] not in FACT_KINDS:
        raise _fail(rule_id, "fact", f"must be one of {', '.join(FACT_KINDS)}")
    names = _string_list(rule_id, "names", data["names"], 1, MAX_NAMES)
    match = data.get("match", "exact")
    if match not in MATCH_MODES:
        raise _fail(rule_id, "match", f"must be one of {', '.join(MATCH_MODES)}")
    action = data.get("action", "raise")
    if action not in ACTIONS:
        raise _fail(rule_id, "action", f"must be one of {', '.join(ACTIONS)}")
    level = data["level"]
    allowed = LEVELS_BY_ACTION[action]
    # bool is an int subclass; `true` is not a level.
    if isinstance(level, bool) or not isinstance(level, int) or level not in allowed:
        raise _fail(rule_id, "level", f"must be one of {', '.join(map(str, allowed))} for action {action}")
    not_in = _string_list(rule_id, "not_in", data["not_in"], 1, MAX_NAMES) if "not_in" in data else ()
    says = data["says"]
    if not isinstance(says, str) or not says.strip():
        raise _fail(rule_id, "says", "must be a non-empty string")
    if data["origin"] not in ORIGINS:
        raise _fail(rule_id, "origin", f"must be one of {', '.join(ORIGINS)}")
    return Rule(
        id=rule_id,
        fact=data["fact"],
        names=names,
        match=match,
        action=action,
        level=level,
        not_in=not_in,
        says=says,
        origin=data["origin"],
    )


def load_rules(document: object, seen: set[str] | None = None) -> list[Rule]:
    """Validate a rules document `{"schema_version": "1.0", "rules": [...]}`.

    Args:
        document: the parsed JSON.
        seen: ids already loaded from another file; ids must be unique
            across all files in one run. Updated in place.

    Raises:
        RuleError: on a bad document, a bad rule or a duplicate id.
    """
    if not isinstance(document, dict) or set(document) != {"schema_version", "rules"}:
        raise RuleError("rules file: must be an object with exactly 'schema_version' and 'rules'")
    if document["schema_version"] != RULES_SCHEMA_VERSION:
        raise RuleError(f"rules file: schema_version must be {RULES_SCHEMA_VERSION!r}")
    if not isinstance(document["rules"], list):
        raise RuleError("rules file: 'rules' must be a list")
    seen = set() if seen is None else seen
    rules: list[Rule] = []
    for data in document["rules"]:
        rule = validate_rule(data)
        if rule.id in seen:
            raise _fail(rule.id, "id", "is not unique")
        seen.add(rule.id)
        rules.append(rule)
    return rules


def _read_json(path: Path) -> object:
    """Parse a rules file, turning a JSON error into a RuleError."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuleError(f"{path.name}: not valid JSON ({exc.msg} at line {exc.lineno})") from exc


def builtin_rules() -> list[Rule]:
    """The 12 built-in rules from `lacuna_mcp_server/rules/impact_rules.json`."""
    return load_rules(_read_json(BUILTIN_RULES_PATH))


def repo_rules(root: Path | str) -> list[Rule]:
    """The built-in rules plus the repo's learned rules, if it has any.

    Reads only committed files under the repo; never the local database
    (spec R-07). Raises RuleError when either file is broken.
    """
    seen: set[str] = set()
    rules = load_rules(_read_json(BUILTIN_RULES_PATH), seen)
    learned = Path(root) / LEARNED_RULES_RELPATH
    if learned.is_file():
        rules.extend(load_rules(_read_json(learned), seen))
    return rules


# ──────────────────────────────────────────────
# Matching
# ──────────────────────────────────────────────


def _name_matches(rule: Rule, value: str, name: str) -> bool:
    """Whether one fact value matches one rule name under the rule's mode."""
    if rule.match == "exact":
        return value == name
    if rule.match == "prefix":
        if rule.fact == "imports":
            # `stripe` matches `stripe.error`, never `stripes` (spec 4.3, T-17).
            return value == name or value.startswith(name + ".")
        return value.startswith(name)
    if rule.match == "suffix":
        return value.endswith(name)
    # word: split on "_" and lower-case; any part equal to a name matches.
    return name in value.lower().split("_")


def matches(rule: Rule, fact: Fact) -> bool:
    """Whether `fact` matches `rule` (same kind, and any name matches)."""
    if fact.kind != rule.fact:
        return False
    return any(_name_matches(rule, fact.name, name) for name in rule.names)


def applies_to(rule: Rule, rel_path: str) -> bool:
    """Whether `rule` may fire for a file: none of its folders is in `not_in`."""
    folders = PurePosixPath(rel_path).parent.parts
    return not any(part in rule.not_in for part in folders)


def first_hit(rule: Rule, facts: list[Fact], rel_path: str) -> Fact | None:
    """The first fact of the file that matches `rule`, or None.

    `facts` are in source order per kind, so the first hit is the earliest
    line; that line is what the rating shows as the reason.
    """
    if not applies_to(rule, rel_path):
        return None
    return next((fact for fact in facts if matches(rule, fact)), None)

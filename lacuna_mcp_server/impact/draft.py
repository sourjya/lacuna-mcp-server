"""`lacuna impact draft`: propose an impact level per area (LCN-10 step 3).

Architecture role: reads what the code does (imports, calls and class
names, never file names), groups source files into areas by folder and
proposes an impact level 1-5 with the evidence for it. It calls no model.
The ranking engine uses this draft when `.lacuna/impact.json` is absent;
the guided setup (impact/guided.py) asks a person to confirm it.

Ported from docs/research/evidence/impact_draft.py, the prototype tested on
three web apps (see docs/research/r-qps-v2.md, "Setting impact").

Known limit: JavaScript and TypeScript are read by imports only. A person
confirms the draft, and the scan says "impact assumed" until then.
"""

from __future__ import annotations

import ast
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from lacuna_mcp_server.impact.store import SOURCE_CONFIRMED, SOURCE_DRAFTED, load_impact, save_impact

# ──────────────────────────────────────────────
# Signals
# ──────────────────────────────────────────────

# kind: (impact level, plain-language reason, import roots, call names).
# Levels follow the table in r-qps-v2.md: money, access and secrets are 5;
# payment records, schema changes and deletes are 4; writes, entry points
# and outbound calls are 3; no signal is 2. A login-only page imports no
# access library, so it is never drafted at 5 (the healthchecks lesson).
SIGNALS: dict[str, tuple[int, str, set[str], set[str]]] = {
    "money": (
        5,
        "takes or moves money",
        {"stripe", "braintree", "paypalrestsdk", "adyen", "razorpay", "omise", "square"},
        set(),
    ),
    "access": (
        5,
        "decides who gets in",
        {
            "jwt",
            "jose",
            "passlib",
            "bcrypt",
            "argon2",
            "pwdlib",
            "authlib",
            "oauthlib",
            "fido2",
            "webauthn",
            "pyotp",
            "ldap3",
        },
        {"check_password", "set_password", "make_password", "verify_password"},
    ),
    "crypto": (5, "handles secrets", {"cryptography", "nacl", "Crypto"}, set()),
    "money_model": (4, "defines payment or order records", set(), set()),
    "schema": (4, "changes the database structure", {"alembic"}, {"RunPython", "RunSQL"}),
    "deletes": (4, "deletes stored data", set(), {"delete", "drop_all", "rmtree", "truncate"}),
    "writes": (
        3,
        "saves data",
        set(),
        {"commit", "bulk_create", "bulk_update", "get_or_create", "update_or_create", "save"},
    ),
    "entry": (
        3,
        "answers outside requests",
        {"fastapi", "flask", "rest_framework"},
        {"path", "re_path", "APIRouter", "Blueprint"},
    ),
    "outbound": (
        3,
        "contacts people or other systems",
        {"smtplib", "twilio", "sendgrid", "boto3", "requests", "httpx", "pycurl", "emails"},
        {"send_mail", "EmailMultiAlternatives"},
    ),
}
# Level for an area with no signal: low enough to rank below real risk,
# never the flat middle score the guards forbid.
NO_SIGNAL_LEVEL = 2
_JS_IMPORT = re.compile(r"""(?:from|require\()\s*['"]([^'"./][^'"]*)""")
_JS_ROOTS = {
    "stripe": "money",
    "@stripe/stripe-js": "money",
    "jsonwebtoken": "access",
    "passport": "access",
    "next-auth": "access",
    "bcrypt": "access",
    "express": "entry",
    "axios": "outbound",
    "nodemailer": "outbound",
}
# Folders that hold no product code worth ranking. Dot folders (.git,
# .lacuna, .venv) are skipped separately.
_SKIP_DIRS = {
    "node_modules",
    "venv",
    "dist",
    "build",
    "__pycache__",
    "tests",
    "test",
    "docs",
    "examples",
    "locale",
    "static",
}
_SOURCE_SUFFIXES = {".py", ".ts", ".tsx", ".js"}
_TEST_FILE = re.compile(r"(^test_|_test\.|\.test\.|\.spec\.|conftest)")
# Class names, not file names: a class called Refund is a record the product keeps.
_MONEY_CLASS = re.compile(r"(Payment|Invoice|Refund|Transaction|Subscription|Bankcard|Payout|OrderLine|Billing)")


def _signals_in(path: Path) -> Counter:
    """Count the signal kinds found in one source file.

    A file that does not parse yields no signals rather than an error: the
    draft is advisory and one broken file must not stop it.
    """
    text = path.read_text(errors="ignore")
    found: Counter = Counter()
    if path.suffix != ".py":
        for name in _JS_IMPORT.findall(text):
            if name in _JS_ROOTS:
                found[_JS_ROOTS[name]] += 1
        return found
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        roots: list[str] = []
        call = ""
        if isinstance(node, ast.Import):
            roots = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            roots = [node.module.split(".")[0]]
        elif isinstance(node, ast.Call):
            call = getattr(node.func, "attr", "") or getattr(node.func, "id", "")
        elif isinstance(node, ast.ClassDef) and _MONEY_CLASS.search(node.name):
            found["money_model"] += 1
        for kind, (_, _, imports, calls) in SIGNALS.items():
            found[kind] += sum(root in imports for root in roots) + (call in calls)
    return +found


def _level_of(area: dict) -> int:
    """Return the highest level any signal in the area supports."""
    return max((SIGNALS[k][0] for k in area["kinds"]), default=NO_SIGNAL_LEVEL)


def _merge_children(areas: dict) -> None:
    """Fold a folder into its parent when both have the same level.

    Without this one Django app shows up as five areas and a person gets
    five questions about the same thing.
    """
    for name in sorted(areas, key=lambda n: (-n.count("/"), n)):
        parent = name.rsplit("/", 1)[0] if "/" in name else None
        if parent in areas and _level_of(areas[parent]) == _level_of(areas[name]):
            child = areas.pop(name)
            areas[parent]["files"] += child["files"]
            areas[parent]["kinds"] += child["kinds"]
            for kind, files in child["evidence"].items():
                areas[parent]["evidence"][kind] += files


def draft_areas(root: Path) -> list[dict]:
    """Return proposed areas, highest impact first.

    Args:
        root: Repo root to read.

    Returns:
        One dict per area: path (a `folder/**` pattern, or `*` for the
        root), impact, source "drafted", because, evidence (up to three
        files) and files (source file count).
    """
    areas: dict = defaultdict(lambda: {"files": 0, "kinds": Counter(), "evidence": defaultdict(list)})
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            path = Path(base) / name
            if path.suffix not in _SOURCE_SUFFIXES or _TEST_FILE.search(name):
                continue
            rel = path.relative_to(root)
            area = areas["/".join(rel.parts[:-1]) or "."]
            area["files"] += 1
            for kind, count in _signals_in(path).items():
                area["kinds"][kind] += count
                area["evidence"][kind].append(rel.as_posix())
    _merge_children(areas)
    out = []
    for name, area in areas.items():
        level = _level_of(area)
        kinds = sorted(area["kinds"], key=lambda k: (-SIGNALS[k][0], -area["kinds"][k], k))
        top = [k for k in kinds if SIGNALS[k][0] == level]
        out.append(
            {
                "path": f"{name}/**" if name != "." else "*",
                "impact": level,
                "source": SOURCE_DRAFTED,
                "because": [SIGNALS[k][1] for k in top] or ["no strong signal found"],
                "evidence": sorted({f for k in top for f in area["evidence"][k]})[:3],
                "files": area["files"],
            }
        )
    # Money first within a level, so a payments area is never pushed out of
    # the short list of questions.
    return sorted(
        out,
        key=lambda a: (-a["impact"], not re.search("money|payment", " ".join(a["because"])), -a["files"], a["path"]),
    )


def _pattern_matches(pattern: str, rel_path: str) -> bool:
    """Return True when an area pattern covers a repo-relative path."""
    if pattern in {"*", "**"}:
        return True
    if pattern.endswith("/**"):
        return rel_path.startswith(pattern[:-2])
    return rel_path == pattern


def impact_for_path(rel_path: str, areas: list[dict]) -> dict | None:
    """Return the area covering a path, the longest pattern winning.

    Justification: `src/**` at level 2 and `src/billing/**` at level 5 both
    match `src/billing/charge.py`; the more specific area must win, as the
    ADR states.
    """
    matches = [a for a in areas if _pattern_matches(str(a.get("path", "")), rel_path)]
    if not matches:
        return None
    return max(matches, key=lambda a: (len(str(a["path"])), str(a["path"])))


def merged_areas(root: Path) -> list[dict]:
    """Return a fresh draft with the confirmed areas of the impact file kept.

    A confirmed area carries a person's answer and is never replaced by a
    heuristic. Drafted areas are refreshed from the code.
    """
    existing = load_impact(root)
    confirmed = {a["path"]: a for a in (existing or {}).get("areas", []) if a.get("source") == SOURCE_CONFIRMED}
    areas = [confirmed.pop(a["path"], a) for a in draft_areas(root)]
    return areas + list(confirmed.values())


def run_impact_draft(directory: str = ".") -> int:
    """Write `.lacuna/impact.json` from the draft and print a summary.

    Returns:
        0 on success.

    Raises:
        FileNotFoundError: when the directory does not exist (the CLI maps
            it to exit code 2).

    Side effects: writes the impact file; prints one summary line and the
    areas a person should be asked about.
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"directory not found: {directory}")
    areas = merged_areas(root)
    path = save_impact(root, areas)
    spread = Counter(a["impact"] for a in areas)
    levels = ", ".join(f"{k}: {spread[k]}" for k in sorted(spread, reverse=True))
    print(f"{len(areas)} areas drafted. Levels: {levels}")
    for area in areas:
        if area.get("source") == SOURCE_DRAFTED and area["impact"] >= 4:
            print(f"  {area['path']} level {area['impact']}: {'; '.join(area['because'])}")
    print(path, file=sys.stderr)
    return 0

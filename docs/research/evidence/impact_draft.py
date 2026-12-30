#!/usr/bin/env python3
"""Draft `.lacuna/impact.json` from what the code does, then list the questions to ask.

Prototype for `lacuna impact init`. It reads imports and calls, never file names, groups
files into areas, and proposes an impact level with the evidence for it. It calls no model.
A person confirms by answering what would happen if an area broke; they never pick a number.

Usage: python impact_draft.py REPO [--json]
"""
import ast
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

# kind: (impact level, plain-language reason, import roots, call names)
SIGNALS = {
    "money": (5, "takes or moves money", {"stripe", "braintree", "paypalrestsdk", "adyen", "razorpay", "omise", "square"}, set()),
    "access": (5, "decides who gets in", {"jwt", "jose", "passlib", "bcrypt", "argon2", "pwdlib", "authlib", "oauthlib", "fido2", "webauthn", "pyotp", "ldap3"},
               {"check_password", "set_password", "make_password", "verify_password"}),
    "crypto": (5, "handles secrets", {"cryptography", "nacl", "Crypto"}, set()),
    "money_model": (4, "defines payment or order records", set(), set()),
    "schema": (4, "changes the database structure", {"alembic"}, {"RunPython", "RunSQL"}),
    "deletes": (4, "deletes stored data", set(), {"delete", "drop_all", "rmtree", "truncate"}),
    "writes": (3, "saves data", set(), {"commit", "bulk_create", "bulk_update", "get_or_create", "update_or_create", "save"}),
    "entry": (3, "answers outside requests", {"fastapi", "flask", "rest_framework"}, {"path", "re_path", "APIRouter", "Blueprint"}),
    "outbound": (3, "contacts people or other systems", {"smtplib", "twilio", "sendgrid", "boto3", "requests", "httpx", "pycurl", "emails"}, {"send_mail", "EmailMultiAlternatives"}),
}
JS_IMPORT = re.compile(r"""(?:from|require\()\s*['"]([^'"./][^'"]*)""")
JS_ROOTS = {"stripe": "money", "@stripe/stripe-js": "money", "jsonwebtoken": "access", "passport": "access", "next-auth": "access", "bcrypt": "access", "express": "entry", "axios": "outbound", "nodemailer": "outbound"}
SKIP = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", "tests", "test", "docs", "examples", "locale", "static"}
# Class names, not file names: a class called Refund is a record the product keeps.
MONEY_CLASS = re.compile(r"(Payment|Invoice|Refund|Transaction|Subscription|Bankcard|Payout|OrderLine|Billing)")
MAX_QUESTIONS = 6
# One question for every area. The answer sets the level; nobody types a number.
ANSWERS = [
    ("Money, private data or access is at risk, or data is lost for good", 5),
    ("Customers are blocked and someone must fix it now", 4),
    ("Customers notice, but there is a workaround", 3),
    ("Only our team notices", 2),
    ("Nobody would mind for a week", 1),
]


def signals_in(path: Path) -> Counter:
    """Count the signal kinds found in one source file."""
    text = path.read_text(errors="ignore")
    found: Counter = Counter()
    if path.suffix != ".py":
        for name in JS_IMPORT.findall(text):
            if name in JS_ROOTS:
                found[JS_ROOTS[name]] += 1
        return found
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        roots, call = [], ""
        if isinstance(node, ast.Import):
            roots = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            roots = [node.module.split(".")[0]]
        elif isinstance(node, ast.Call):
            call = getattr(node.func, "attr", "") or getattr(node.func, "id", "")
        elif isinstance(node, ast.ClassDef) and MONEY_CLASS.search(node.name):
            found["money_model"] += 1
        for kind, (_, _, imports, calls) in SIGNALS.items():
            found[kind] += sum(r in imports for r in roots) + (call in calls)
    return +found


def level_of(area: dict) -> int:
    """Return the highest level any signal in the area supports, or 2 with no signal."""
    return max((SIGNALS[k][0] for k in area["kinds"]), default=2)


def merge_children(areas: dict) -> None:
    """Fold a folder into its parent when both have the same level.

    Without this, one Django app shows up as five areas and people get five questions
    about the same thing.
    """
    for name in sorted(areas, key=lambda n: -n.count("/")):
        parent = name.rsplit("/", 1)[0] if "/" in name else None
        if parent in areas and level_of(areas[parent]) == level_of(areas[name]):
            child = areas.pop(name)
            areas[parent]["files"] += child["files"]
            areas[parent]["kinds"] += child["kinds"]
            for kind, files in child["evidence"].items():
                areas[parent]["evidence"][kind] += files


def draft(root: Path) -> list[dict]:
    """Return proposed areas, highest impact first."""
    areas: dict = defaultdict(lambda: {"files": 0, "kinds": Counter(), "evidence": defaultdict(list)})
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith("."))
        for name in sorted(files):
            path = Path(base) / name
            if path.suffix not in {".py", ".ts", ".tsx", ".js"} or re.search(r"(^test_|_test\.|\.test\.|\.spec\.|conftest)", name):
                continue
            rel = path.relative_to(root)
            area = areas["/".join(rel.parts[:-1]) or "."]
            area["files"] += 1
            for kind, count in signals_in(path).items():
                area["kinds"][kind] += count
                area["evidence"][kind].append(rel.as_posix())
    merge_children(areas)
    out = []
    for name, area in areas.items():
        kinds = sorted(area["kinds"], key=lambda k: (-SIGNALS[k][0], -area["kinds"][k]))
        level = level_of(area)
        out.append({
            "path": f"{name}/**" if name != "." else "*",
            "impact": level,
            "source": "drafted",
            "because": [SIGNALS[k][1] for k in kinds if SIGNALS[k][0] == level] or ["no strong signal found"],
            "evidence": sorted({f for k in kinds if SIGNALS[k][0] == level for f in area["evidence"][k]})[:3],
            "files": area["files"],
        })
    # Money first within a level, so a payments area is never pushed out of the short list.
    return sorted(out, key=lambda a: (-a["impact"], not re.search("money|payment", " ".join(a["because"])), -a["files"], a["path"]))


def main() -> int:
    """Print the draft as questions, or as JSON with --json."""
    root = Path(sys.argv[1])
    areas = draft(root)
    if "--json" in sys.argv:
        print(json.dumps({"areas": areas, "answers": ANSWERS}, indent=2))
        return 0
    spread = Counter(a["impact"] for a in areas)
    print(f"{len(areas)} areas drafted. Levels: " + ", ".join(f"{k}: {spread[k]}" for k in sorted(spread, reverse=True)))
    for number, area in enumerate(areas[:MAX_QUESTIONS], 1):
        print(f"\n{number}. {area['path']} ({area['files']} files): {'; '.join(area['because'])}")
        print(f"   seen in: {', '.join(area['evidence']) or '-'}   drafted level: {area['impact']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

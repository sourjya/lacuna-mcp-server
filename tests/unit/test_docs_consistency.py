"""Docs consistency checks: links resolve, versions are current, rules match code.

Why this exists: the user guide (README.md and docs/guide/) drifted from the
code more than once - a stale NOW threshold, LG-01/02 described as blocking
after v1.0.1 made them advisory, and a rule list that missed detector rules.
These tests make that drift fail the suite instead of reaching readers
(LCN-11, LCN-12).

Scope: the living docs only (README.md and docs/guide/). Dated documents
under docs/testing, docs/architecture and docs/research are historical
snapshots and keep the version they were written against.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from lacuna_mcp_server.core_tools import _REGISTRY
from lacuna_mcp_server.tools.local_gate_auditor import LOCAL_GATE_RULES
from lacuna_mcp_server.tools.ranking import NEXT_EXPOSURE, NOW_EXPOSURE

ROOT = Path(__file__).resolve().parents[2]
RULES_PAGE = ROOT / "docs" / "guide" / "rules.md"
LIVING_DOCS = [ROOT / "README.md", *sorted((ROOT / "docs" / "guide").glob("*.md"))]

# Markdown inline link: [text](target). Images use the same syntax.
_LINK = re.compile(r"\]\(([^)\s]+)\)")
# Versions the living docs must no longer name as current.
_STALE_VERSIONS = ("0.3.1", "1.0.0")


def _relative_links(doc: Path) -> list[str]:
    """Return the link targets in `doc` that point at local files.

    URLs (http, https, mailto) and pure in-page anchors are skipped because
    they cannot be checked against the filesystem.
    """
    targets = []
    for target in _LINK.findall(doc.read_text(encoding="utf-8")):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        targets.append(target.split("#", 1)[0])
    return targets


@pytest.mark.parametrize("doc", LIVING_DOCS, ids=lambda p: p.name)
def test_living_doc_links_resolve(doc: Path) -> None:
    """Every relative link in README.md and docs/guide points at a real file."""
    broken = [t for t in _relative_links(doc) if not (doc.parent / t).exists()]
    assert broken == [], f"{doc.relative_to(ROOT)} has broken links: {broken}"


def test_broken_link_is_detected(tmp_path: Path) -> None:
    """Negative case: the link check reports a target that does not exist."""
    doc = tmp_path / "page.md"
    doc.write_text("[ok](page.md) [gone](missing.md) [web](https://x.y) [a](#top)")
    broken = [t for t in _relative_links(doc) if not (doc.parent / t).exists()]
    assert broken == ["missing.md"]


@pytest.mark.parametrize("doc", LIVING_DOCS, ids=lambda p: p.name)
def test_living_docs_name_no_stale_version(doc: Path) -> None:
    """The living docs do not present 0.3.1 or 1.0.0 as the current version.

    "v1.0 contract" stays allowed: the findings.json contract is versioned
    separately from the package.
    """
    text = doc.read_text(encoding="utf-8")
    stale = [v for v in _STALE_VERSIONS if re.search(rf"\bv?{re.escape(v)}\b", text)]
    assert stale == [], f"{doc.relative_to(ROOT)} names stale version(s): {stale}"


def test_rules_page_lists_every_rule_in_code() -> None:
    """rules.md names every LG rule, detector rule and bundled Semgrep rule."""
    text = RULES_PAGE.read_text(encoding="utf-8")
    semgrep_ids = []
    for rule_file in (ROOT / "lacuna_mcp_server" / "rules").glob("*.yml"):
        semgrep_ids += re.findall(r"^\s*- id:\s*(\S+)", rule_file.read_text(), re.M)
    # Every live (non-planned) registry rule; planned checks are on pillars.md.
    live = [rule_id for rule_id, rule in _REGISTRY.items() if rule["status"] != "planned"]
    expected = [*LOCAL_GATE_RULES, *live, *semgrep_ids]
    missing = [rule_id for rule_id in expected if f"`{rule_id}`" not in text and rule_id not in text]
    assert missing == [], f"rules.md is missing rules: {missing}"


def test_rules_page_blocking_column_matches_code() -> None:
    """Each LG row's Blocking cell agrees with LOCAL_GATE_RULES[...]['blocking']."""
    text = RULES_PAGE.read_text(encoding="utf-8")
    for rule_id, rule in LOCAL_GATE_RULES.items():
        row = next(line for line in text.splitlines() if line.startswith(f"| {rule_id} "))
        cell = row.rstrip(" |").rsplit("|", 1)[-1].strip()
        expected = "Yes" if rule["blocking"] else "No"
        assert cell.startswith(expected), f"{rule_id}: page says {cell!r}, code says {expected}"


def test_rules_page_tier_cutoffs_match_ranking() -> None:
    """The NOW/NEXT exposure cut-offs on rules.md and methodology.md match ranking.py (LCN-15)."""
    for page in (RULES_PAGE, ROOT / "docs" / "guide" / "methodology.md"):
        text = page.read_text(encoding="utf-8")
        now = f"exposure {NOW_EXPOSURE} or more"
        nxt = f"exposure {NEXT_EXPOSURE} to {NOW_EXPOSURE - 1}"
        assert now in text, f"{page.name} lacks {now!r}"
        assert nxt in text, f"{page.name} lacks {nxt!r}"


def test_readme_detection_rules_line_links_rules_page() -> None:
    """The README's detection-rules bullet links the rule registry page."""
    line = next(
        line for line in (ROOT / "README.md").read_text().splitlines() if line.startswith("- **Detection rules:**")
    )
    assert "docs/guide/rules.md" in line


def test_gap_types_with_no_check_are_marked_planned() -> None:
    """LCN-9 item 16: no rule produces `redundant` or `slow` yet, so the docs say planned.

    Uses the registry: a gap type is live when any non-planned rule has it.
    """
    live = {rule["gap_type"] for rule in _REGISTRY.values() if rule["status"] != "planned"}
    text = RULES_PAGE.read_text(encoding="utf-8")
    for gap in ("redundant", "slow"):
        row = next(line for line in text.splitlines() if line.lower().startswith(f"| **{gap}"))
        if gap not in live:
            assert "planned" in row.lower(), f"rules.md row for {gap} must say planned: {row}"

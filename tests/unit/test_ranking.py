"""Tests for the R-QPS v2 ranking engine (LCN-10 step 4, ADR-001 decision 2).

Every finding gets impact, likelihood, exposure (impact x likelihood) and a
tier (NOW, NEXT, LATER, CHECK). Likelihood comes from commit frequency and
branch count, plus one when changed lines have no covering test. Findings
from every store are scored (closes LCN-9 item 13).
"""

import json
import subprocess
from pathlib import Path

from lacuna_mcp_server.impact.store import save_impact
from lacuna_mcp_server.models.finding_models import Confidence, Finding, FindingCategory, GapType
from lacuna_mcp_server.scan import run_scan
from lacuna_mcp_server.tools.ranking import TIERS, classify_tier, likelihood_bands, rank_findings


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
    )


def _finding(path: str, **overrides: object) -> Finding:
    data: dict[str, object] = {
        "id": "TG-001",
        "category": FindingCategory.UNIT,
        "title": f"No test for {path}",
        "summary": f"No test for {path}",
        "gap_type": GapType.MISSING,
        "rule_id": "lacuna-unmapped-source",
        "why": "no test",
        "fix": "add a test",
        "affected_paths": [path],
    }
    data.update(overrides)
    return Finding(**data)  # type: ignore[arg-type]


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class TestClassifyTier:
    def test_exposure_fifteen_is_now(self) -> None:
        assert classify_tier(5, 3) == "NOW"

    def test_exposure_eight_is_next(self) -> None:
        assert classify_tier(4, 2) == "NEXT"

    def test_impact_five_is_at_least_next(self) -> None:
        assert classify_tier(5, 1) == "NEXT"

    def test_low_exposure_is_later(self) -> None:
        assert classify_tier(2, 2) == "LATER"

    def test_blocking_trust_finding_is_now(self) -> None:
        assert classify_tier(1, 1, blocking_trust=True) == "NOW"

    def test_low_confidence_now_becomes_check(self) -> None:
        assert classify_tier(5, 3, low_confidence=True) == "CHECK"

    def test_low_confidence_later_stays_later(self) -> None:
        assert classify_tier(1, 1, low_confidence=True) == "LATER"

    def test_tiers_are_the_four_names(self) -> None:
        assert TIERS == ("NOW", "NEXT", "LATER", "CHECK")


class TestLikelihood:
    def test_often_changed_file_ranks_higher(self, tmp_path: Path) -> None:
        _write(tmp_path, "hot.py", "x = 0\n")
        _write(tmp_path, "cold.py", "y = 0\n")
        _git(tmp_path, "init", "-q")
        _git(tmp_path, "add", ".")
        _git(tmp_path, "commit", "-qm", "init")
        for n in range(4):
            _write(tmp_path, "hot.py", f"x = {n + 1}\n")
            _git(tmp_path, "commit", "-qam", f"hot {n}")
        bands, note = likelihood_bands(tmp_path)
        assert note is None
        assert bands["hot.py"] > bands["cold.py"]
        assert all(1 <= b <= 5 for b in bands.values())

    def test_branch_count_raises_likelihood(self, tmp_path: Path) -> None:
        _write(tmp_path, "a.py", "a = 0\n")
        _write(tmp_path, "b.py", "b = 0\n")
        _git(tmp_path, "init", "-q", "-b", "main")
        _git(tmp_path, "add", ".")
        _git(tmp_path, "commit", "-qm", "init")
        for n in range(3):
            _git(tmp_path, "checkout", "-qb", f"feat{n}", "main")
            _write(tmp_path, "b.py", f"b = {n + 1}\n")
            _git(tmp_path, "commit", "-qam", f"b {n}")
        _git(tmp_path, "checkout", "-q", "main")
        bands, _ = likelihood_bands(tmp_path)
        assert bands["b.py"] > bands["a.py"]

    def test_same_commit_gives_same_bands(self, tmp_path: Path) -> None:
        _write(tmp_path, "a.py", "a = 0\n")
        _git(tmp_path, "init", "-q")
        _git(tmp_path, "add", ".")
        _git(tmp_path, "commit", "-qm", "init")
        assert likelihood_bands(tmp_path) == likelihood_bands(tmp_path)

    def test_no_git_history_is_said(self, tmp_path: Path) -> None:
        bands, note = likelihood_bands(tmp_path)
        assert bands == {}
        assert note and "no git history" in note


class TestRankFindings:
    def test_without_impact_file_impact_is_drafted_and_assumed(self, tmp_path: Path) -> None:
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        _write(tmp_path, "app/utils/text.py", "def f():\n    return 1\n")
        billing = _finding("app/billing/charge.py")
        utils = _finding("app/utils/text.py", id="TG-002")
        rank_findings([billing, utils], tmp_path)
        assert billing.impact == 5
        assert utils.impact == 2
        assert billing.impact_assumed and utils.impact_assumed
        assert any("impact assumed" in n for n in billing.rank_notes)

    def test_confirmed_area_is_not_assumed(self, tmp_path: Path) -> None:
        _write(tmp_path, "app/utils/text.py", "def f():\n    return 1\n")
        save_impact(
            tmp_path,
            [
                {
                    "path": "app/utils/**",
                    "impact": 4,
                    "source": "confirmed",
                    "answer": "x",
                    "because": [],
                    "evidence": [],
                }
            ],
        )
        finding = _finding("app/utils/text.py")
        rank_findings([finding], tmp_path)
        assert finding.impact == 4
        assert not finding.impact_assumed

    def test_exposure_is_impact_times_likelihood(self, tmp_path: Path) -> None:
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        finding = _finding("app/billing/charge.py")
        rank_findings([finding], tmp_path)
        assert finding.exposure == finding.impact * finding.likelihood
        assert finding.tier in TIERS

    def test_changed_untested_adds_one_to_likelihood(self, tmp_path: Path) -> None:
        _write(tmp_path, "a.py", "a = 0\n")
        plain = _finding("a.py")
        rank_findings([plain], tmp_path)
        base = plain.likelihood
        gap = _finding("a.py", id="TG-002")
        changed = _finding("a.py", id="TG-003", rule_id="lacuna-changed-untested")
        rank_findings([gap, changed], tmp_path)
        assert gap.likelihood == min(5, base + 1)

    def test_low_confidence_high_exposure_is_check(self, tmp_path: Path) -> None:
        _write(tmp_path, "app/billing/charge.py", "import stripe\n")
        finding = _finding("app/billing/charge.py", confidence=Confidence.LOW)
        rank_findings([finding], tmp_path)
        assert finding.tier == "CHECK"


class TestScanScoresEveryStore:
    def test_every_finding_in_findings_json_is_ranked(self, tmp_path: Path) -> None:
        _write(tmp_path, "src/app.py", "def main():\n    return 1\n")
        _write(tmp_path, "pyproject.toml", "[project]\nname = 'fixture'\n")
        _write(tmp_path, "Makefile", "test:\n\tpytest | tee out.log\n")
        (tmp_path / "tests").mkdir()
        run_scan(str(tmp_path))
        findings = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())["findings"]
        stores = {f["id"].split("-")[0] for f in findings}
        assert {"TG", "LG"} <= stores
        for f in findings:
            assert f["tier"] in TIERS
            assert f["exposure"] == f["impact"] * f["likelihood"]


class TestRankKey:
    """rank_key orders findings for plans and exports (LCN-15, replaces the v1 score sort)."""

    def test_orders_by_tier_then_exposure(self) -> None:
        from lacuna_mcp_server.tools.ranking import rank_key

        later = _finding("a.py", id="TG-001", tier="LATER", exposure=6)
        check = _finding("b.py", id="TG-002", tier="CHECK", exposure=20)
        next_low = _finding("c.py", id="TG-003", tier="NEXT", exposure=8)
        next_high = _finding("d.py", id="TG-004", tier="NEXT", exposure=12)
        now = _finding("e.py", id="TG-005", tier="NOW", exposure=16)
        ordered = sorted([later, check, next_low, next_high, now], key=rank_key)
        assert [f.id for f in ordered] == ["TG-005", "TG-004", "TG-003", "TG-002", "TG-001"]

    def test_unranked_findings_sort_last(self) -> None:
        from lacuna_mcp_server.tools.ranking import rank_key

        unranked = _finding("a.py", id="TG-001")
        later = _finding("b.py", id="TG-002", tier="LATER", exposure=1)
        assert [f.id for f in sorted([unranked, later], key=rank_key)] == ["TG-002", "TG-001"]

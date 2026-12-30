"""Tests for `lacuna impact draft` (LCN-10 step 3, ADR-001 decision 3).

The draft reads imports, calls and class names, groups files into areas and
proposes an impact level per area. These tests pin the behaviours the ticket
lists: spread across levels, login-only pages not drafted as access code,
the longer path winning, and identical output on two runs.
"""

import json
from pathlib import Path

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.impact.draft import draft_areas, impact_for_path, run_impact_draft
from lacuna_mcp_server.impact.store import IMPACT_FILENAME, load_impact


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _repo(root: Path) -> Path:
    """A small app: payments (5), login (5), a login-only page, a writer (3), utils (2)."""
    _write(root, "app/billing/charge.py", "import stripe\n\ndef charge():\n    stripe.Charge.create()\n")
    _write(root, "app/auth/tokens.py", "import jwt\n\ndef make():\n    return jwt.encode({}, 'k')\n")
    _write(
        root,
        "app/pages/dashboard.py",
        "from django.contrib.auth.decorators import login_required\n\n"
        "@login_required\ndef dashboard(request):\n    return None\n",
    )
    _write(root, "app/store/save.py", "def put(session, row):\n    session.add(row)\n    session.commit()\n")
    _write(root, "app/utils/text.py", "def slug(s):\n    return s.lower()\n")
    _write(root, "tests/test_text.py", "import stripe\n")
    return root


def _level(areas: list[dict], path: str) -> int:
    return next(a["impact"] for a in areas if a["path"] == path)


class TestDraftAreas:
    def test_levels_follow_what_the_code_does(self, tmp_path: Path) -> None:
        areas = draft_areas(_repo(tmp_path))
        assert _level(areas, "app/billing/**") == 5
        assert _level(areas, "app/auth/**") == 5
        assert _level(areas, "app/store/**") == 3
        assert _level(areas, "app/utils/**") == 2

    def test_findings_spread_across_levels(self, tmp_path: Path) -> None:
        levels = {a["impact"] for a in draft_areas(_repo(tmp_path))}
        assert len(levels) >= 3

    def test_login_only_page_is_not_drafted_as_access_code(self, tmp_path: Path) -> None:
        areas = draft_areas(_repo(tmp_path))
        assert _level(areas, "app/pages/**") < 5

    def test_every_area_is_drafted_with_evidence(self, tmp_path: Path) -> None:
        for area in draft_areas(_repo(tmp_path)):
            assert area["source"] == "drafted"
            assert area["because"]

    def test_test_files_are_ignored(self, tmp_path: Path) -> None:
        paths = {a["path"] for a in draft_areas(_repo(tmp_path))}
        assert not any(p.startswith("tests") for p in paths)

    def test_money_area_sorts_first(self, tmp_path: Path) -> None:
        assert draft_areas(_repo(tmp_path))[0]["path"] == "app/billing/**"


class TestImpactForPath:
    def test_longer_path_wins(self) -> None:
        areas = [
            {"path": "app/**", "impact": 2, "source": "drafted"},
            {"path": "app/billing/**", "impact": 5, "source": "confirmed"},
        ]
        assert impact_for_path("app/billing/charge.py", areas)["impact"] == 5
        assert impact_for_path("app/other.py", areas)["impact"] == 2

    def test_no_match_returns_none(self) -> None:
        assert impact_for_path("lib/x.py", [{"path": "app/**", "impact": 3}]) is None

    def test_root_area_matches_everything(self) -> None:
        assert impact_for_path("x.py", [{"path": "*", "impact": 2}])["impact"] == 2


class TestRunImpactDraft:
    def test_writes_impact_file(self, tmp_path: Path) -> None:
        assert run_impact_draft(str(_repo(tmp_path))) == 0
        data = load_impact(tmp_path)
        assert data is not None
        assert data["schema_version"] == "1.0"
        assert any(a["path"] == "app/billing/**" for a in data["areas"])

    def test_two_runs_give_identical_output(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        run_impact_draft(str(tmp_path))
        first = (tmp_path / ".lacuna" / IMPACT_FILENAME).read_bytes()
        run_impact_draft(str(tmp_path))
        assert (tmp_path / ".lacuna" / IMPACT_FILENAME).read_bytes() == first

    def test_redraft_keeps_confirmed_areas(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        run_impact_draft(str(tmp_path))
        path = tmp_path / ".lacuna" / IMPACT_FILENAME
        data = json.loads(path.read_text())
        for area in data["areas"]:
            if area["path"] == "app/utils/**":
                area.update(impact=4, source="confirmed", answer="Customers are blocked and someone must fix it now")
        path.write_text(json.dumps(data))
        run_impact_draft(str(tmp_path))
        kept = next(a for a in load_impact(tmp_path)["areas"] if a["path"] == "app/utils/**")
        assert kept["source"] == "confirmed"
        assert kept["impact"] == 4

    def test_cli_impact_draft(self, tmp_path: Path, capsys) -> None:
        assert main(["impact", "draft", str(_repo(tmp_path))]) == 0
        assert "areas drafted" in capsys.readouterr().out

    def test_missing_directory_is_a_tool_error(self, tmp_path: Path) -> None:
        assert main(["impact", "draft", str(tmp_path / "nope")]) == 2

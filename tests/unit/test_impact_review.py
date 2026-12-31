"""Tests for the review screen and its MCP tools in `impact/review.py` (LCN-21).

Spec: docs/research/impact-rating-learning-loop-spec.md, section 4.5 (the
review screen, the Friday night question, the reason rule, the one-third
check, the two MCP tools) and tests T-24, T-25, T-29 and T-35 in section
6.1. The terminal screen is driven by a scripted `ask` function, so every
prompt it shows is recorded and checked.
"""

import json
import re
from pathlib import Path

import pytest

from lacuna_mcp_server import core_tools
from lacuna_mcp_server.cli import main
from lacuna_mcp_server.impact import review, store


@pytest.fixture(autouse=True)
def _lacuna_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec 6.1: no test may touch the user's real Lacuna home or database."""
    monkeypatch.setenv("LACUNA_HOME", str(tmp_path_factory.mktemp("lacuna-home")))


def _write(root: Path, rel: str, text: str = "x = 1\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


# A file the built-in rules rate 4 (stores-personal-data).
_PERSONAL = "class C:\n    email = CharField()\n"


def _repo(root: Path) -> Path:
    """Three areas: app/pay (rules 5), app/users (rules 4), lib (rules 2)."""
    _write(root, "app/pay/charge.py", "import stripe\n")
    _write(root, "app/users/models.py", _PERSONAL)
    _write(root, "lib/util.py")
    return root


class _Script:
    """A scripted person: returns replies in order and records every prompt."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.replies.pop(0) if self.replies else ""


def _entries(root: Path) -> dict[str, dict]:
    return {e["path"]: e for e in store.load_entries(root)}


class TestRows:
    def test_rows_hold_only_areas_with_level_four_or_five(self, tmp_path: Path) -> None:
        rows = review.review_rows(_repo(tmp_path))
        assert [r["area"] for r in rows] == ["app/pay", "app/users"]
        pay = rows[0]
        assert (pay["at_5"], pay["at_4"]) == (1, 0)
        assert pay["says"] == ["moves money"]
        assert pay["top_files"][0]["path"] == "app/pay/charge.py"

    def test_impact_review_tool_returns_rows_and_text_answers(self, tmp_path: Path) -> None:
        data = json.loads(core_tools._impact_review(str(_repo(tmp_path))))
        assert data["question"] == review.QUESTION
        assert [r["area"] for r in data["rows"]] == ["app/pay", "app/users"]
        assert data["answers"][-1] == {"answer": "not_sure", "text": "Not sure"}
        assert len(data["open_questions"]) == 2


class TestScreen:
    def test_t24_scripted_review_never_asks_for_a_level_or_a_digit_range(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        script = _Script(
            [
                "s",  # app/pay: rate the whole area
                "workaround",  # chosen by text -> level 3, lowers a rules-5 area
                "stub client only in this repo",  # reason, 10+ characters
                "o",  # app/users: file by file
                "s",
                "money",  # -> level 5
                "billing payments",  # open question 1
                "app/pay",  # pick from the list
                "",  # not sure: nothing written
                "",  # open question 2: skipped
            ]
        )
        assert review.run_impact_review(str(root), ask=script) == 0
        for prompt in script.prompts:
            assert not re.search(r"\d\s*(-|–|to)\s*\d", prompt), prompt
            assert "level" not in prompt.lower(), prompt
        entries = _entries(root)
        assert set(entries) == {"app/pay/**", "app/users/models.py"}
        assert (entries["app/pay/**"]["level"], entries["app/pay/**"]["answer"]) == (3, 3)
        assert entries["app/pay/**"]["reason"] == "stub client only in this repo"
        assert entries["app/pay/**"]["blob"] is None
        assert entries["app/users/models.py"]["level"] == 5
        assert entries["app/users/models.py"]["blob"] is not None

    def test_enter_writes_nothing(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        assert review.run_impact_review(str(root), ask=_Script([])) == 0
        assert not (root / ".lacuna" / "impact.json").exists()

    def test_t29_not_sure_on_an_area_writes_no_entry(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        assert review.run_impact_review(str(root), ask=_Script(["s", ""])) == 0
        assert not (root / ".lacuna" / "impact.json").exists()
        assert review.record_answer(root, "app/pay", "not_sure") == []
        assert not (root / ".lacuna" / "impact.json").exists()

    def test_short_reason_in_terminal_keeps_rules_level(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        assert review.run_impact_review(str(root), ask=_Script(["s", "team", "meh!"])) == 0
        assert "app/pay/**" not in _entries(root)

    def test_one_third_check_keeps_picked_areas_and_lowers_the_rest(self, tmp_path: Path) -> None:
        for name in ("a", "b", "c"):
            _write(tmp_path, f"app/{name}/m.py", _PERSONAL)
        script = _Script(["s", "money", "s", "money", "s", "money", "", "", "app/b"])
        assert review.run_impact_review(str(tmp_path), ask=script) == 0
        assert any("3 of 3" in p for p in script.prompts)
        levels = {p: e["level"] for p, e in _entries(tmp_path).items()}
        assert levels == {"app/a/**": 4, "app/b/**": 5, "app/c/**": 4}

    def test_one_third_check_reason_keeps_them_all(self, tmp_path: Path) -> None:
        for name in ("a", "b", "c"):
            _write(tmp_path, f"app/{name}/m.py", _PERSONAL)
        script = _Script(["s", "money", "s", "money", "s", "money", "", "", "all three hold card data"])
        assert review.run_impact_review(str(tmp_path), ask=script) == 0
        entries = _entries(tmp_path)
        assert {e["level"] for e in entries.values()} == {5}
        assert entries["app/a/**"]["reason"] == "all three hold card data"

    def test_files_area_sets_one_entry_per_file(self, tmp_path: Path) -> None:
        _write(tmp_path, "one.py", "import stripe\n")
        _write(tmp_path, "two.py", _PERSONAL)
        assert review.record_answer(tmp_path, ".", 1)  # area "." is a files area
        assert set(_entries(tmp_path)) == {"one.py", "two.py"}

    def test_no_terminal_exits_two(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("sys.stdin.isatty", lambda: False)
        assert main(["impact", "review", str(_repo(tmp_path))]) == 2


class TestRecordAnswer:
    def test_t25_lowering_rules_five_with_four_char_reason_is_refused(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        with pytest.raises(review.ReviewError, match="10"):
            review.record_answer(root, "app/pay", 4, reason="meh!")
        assert not (root / ".lacuna" / "impact.json").exists()

    def test_lowering_rules_five_with_ten_char_reason_is_saved(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        written = review.record_answer(root, "app/pay", 4, reason="test double")
        assert written[0]["reason"] == "test double"
        assert _entries(root)["app/pay/**"]["level"] == 2

    def test_raising_needs_no_reason(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        review.record_answer(root, "lib/util.py", 1)
        assert _entries(root)["lib/util.py"]["source"] == "confirmed"

    def test_unknown_path_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(review.ReviewError):
            review.record_answer(_repo(tmp_path), "nowhere/x.py", 1)

    def test_bad_answer_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(review.ReviewError):
            review.record_answer(_repo(tmp_path), "app/pay", 7)


class TestRecordAnswerTool:
    def test_t35_empty_quote_is_refused(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        for quote in ("", "   "):
            with pytest.raises(review.ReviewError, match="quote"):
                review.impact_record_answer(root, "lib/util.py", 1, reason="", quote=quote)
            out = core_tools._impact_record_answer(str(root), "lib/util.py", "1", quote=quote)
            assert out.startswith("Refused")
        assert not (root / ".lacuna" / "impact.json").exists()

    def test_quote_and_answer_saves_confirmed_entry(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        out = core_tools._impact_record_answer(str(root), "lib/util.py", "1", quote="money leaks if this breaks")
        assert "lib/util.py" in out
        assert _entries(root)["lib/util.py"]["level"] == 5

    def test_not_sure_through_tool_writes_nothing(self, tmp_path: Path) -> None:
        root = _repo(tmp_path)
        out = core_tools._impact_record_answer(str(root), "app/pay", "not_sure", quote="no idea really")
        assert "nothing" in out
        assert not (root / ".lacuna" / "impact.json").exists()

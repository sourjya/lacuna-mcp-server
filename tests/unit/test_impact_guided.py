"""Tests for `lacuna impact init` and its MCP tools (LCN-10 step 5, ADR-001 decision 3).

Guards from the ticket: an agent may ask but never answer; "not sure" keeps
the draft; lowering a level-5 area needs a reason. A person confirms by
picking what would happen if the area broke, never by typing a number.
"""

import json
from pathlib import Path

import pytest

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.impact.guided import (
    ANSWERS,
    MAX_QUESTIONS,
    NOT_SURE,
    OPEN_QUESTIONS,
    TIE_BREAK_QUESTION,
    ImpactAnswerError,
    impact_questions,
    record_impact_answer,
    record_tie_break,
    run_impact_init,
    tie_break_question,
)
from lacuna_mcp_server.impact.store import load_impact

_MONEY = ANSWERS[0][0]  # level 5
_TEAM_ONLY = ANSWERS[3][0]  # level 2


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _repo(root: Path) -> Path:
    _write(root, "app/billing/charge.py", "import stripe\n")
    _write(root, "app/store/save.py", "def put(s):\n    s.commit()\n")
    _write(root, "app/utils/text.py", "def f():\n    return 1\n")
    return root


def _area(root: Path, path: str) -> dict:
    return next(a for a in load_impact(root)["areas"] if a["path"] == path)


class TestQuestions:
    def test_at_most_six_areas_highest_first(self, tmp_path: Path) -> None:
        for n in range(9):
            _write(tmp_path, f"pkg{n}/m.py", "x = 1\n")
        _repo(tmp_path)
        data = impact_questions(tmp_path)
        assert len(data["areas"]) <= MAX_QUESTIONS
        assert data["areas"][0]["path"] == "app/billing/**"

    def test_offers_every_answer_and_not_sure(self, tmp_path: Path) -> None:
        data = impact_questions(_repo(tmp_path))
        assert data["answers"] == [label for label, _ in ANSWERS] + [NOT_SURE]
        assert data["open_questions"] == list(OPEN_QUESTIONS)
        assert "Friday night" in data["question"]

    def test_confirmed_area_is_not_asked_again(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/billing/**", _MONEY, answered_by="person")
        paths = [a["path"] for a in impact_questions(tmp_path)["areas"]]
        assert "app/billing/**" not in paths


class TestGuards:
    def test_agent_cannot_confirm_an_area(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        with pytest.raises(ImpactAnswerError, match="never answer"):
            record_impact_answer(tmp_path, "app/utils/**", _MONEY, answered_by="agent")
        data = load_impact(tmp_path)
        assert data is None or all(a["source"] == "drafted" for a in data["areas"])

    def test_empty_answer_is_refused(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        with pytest.raises(ImpactAnswerError):
            record_impact_answer(tmp_path, "app/utils/**", "", answered_by="person")

    def test_unknown_answer_is_refused(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        with pytest.raises(ImpactAnswerError, match="one of"):
            record_impact_answer(tmp_path, "app/utils/**", "5", answered_by="person")

    def test_not_sure_keeps_drafted_level_and_source(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/store/**", NOT_SURE, answered_by="person")
        area = _area(tmp_path, "app/store/**")
        assert area["impact"] == 3
        assert area["source"] == "drafted"

    def test_lowering_level_five_without_reason_is_refused(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        with pytest.raises(ImpactAnswerError, match="reason"):
            record_impact_answer(tmp_path, "app/billing/**", _TEAM_ONLY, answered_by="person")

    def test_lowering_level_five_with_reason_is_saved(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/billing/**", _TEAM_ONLY, answered_by="person", reason="sandbox keys only")
        area = _area(tmp_path, "app/billing/**")
        assert area["impact"] == 2
        assert area["reason"] == "sandbox keys only"


class TestRecording:
    def test_answer_confirms_area_with_the_answer_saved(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/utils/**", _MONEY, answered_by="person")
        area = _area(tmp_path, "app/utils/**")
        assert area == {**area, "impact": 5, "source": "confirmed", "answer": _MONEY}

    def test_open_question_answer_can_name_a_new_area(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/legal/**", _MONEY, answered_by="person")
        assert _area(tmp_path, "app/legal/**")["source"] == "confirmed"

    def test_other_areas_keep_their_draft(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/utils/**", _MONEY, answered_by="person")
        assert _area(tmp_path, "app/store/**")["source"] == "drafted"


class TestTerminal:
    def test_init_records_answers_and_skips_not_sure(self, tmp_path: Path, capsys) -> None:
        _repo(tmp_path)
        # First area (billing, level 5): pick "Customers notice" (3), then a
        # reason. Every later area is "not sure"; open questions are skipped.
        script = iter(["3", "sandbox only"])

        def ask(prompt: str) -> str:
            try:
                return next(script)
            except StopIteration:
                return "" if "folder" in prompt.lower() else "6"

        assert run_impact_init(str(tmp_path), ask=ask) == 0
        billing = _area(tmp_path, "app/billing/**")
        assert billing["source"] == "confirmed" and billing["impact"] == 3
        assert billing["reason"] == "sandbox only"
        assert _area(tmp_path, "app/store/**")["source"] == "drafted"
        assert "Friday night" in capsys.readouterr().out

    def test_cli_wires_impact_init(self, tmp_path: Path, monkeypatch) -> None:
        _repo(tmp_path)
        monkeypatch.setattr("builtins.input", lambda prompt="": "6")
        assert main(["impact", "init", str(tmp_path)]) == 0
        data = json.loads((tmp_path / ".lacuna" / "impact.json").read_text())
        assert all(a["source"] == "drafted" for a in data["areas"])


class TestMcpTools:
    def test_impact_questions_tool_returns_json(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.core_tools import _impact_questions

        data = json.loads(_impact_questions(str(_repo(tmp_path))))
        assert data["areas"]

    def test_record_tool_refuses_agent_answers(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.core_tools import _record_impact_answer

        result = _record_impact_answer(str(_repo(tmp_path)), "app/utils/**", _MONEY, answered_by="agent")
        assert result.startswith("Refused")

    def test_record_tool_saves_person_answer(self, tmp_path: Path) -> None:
        from lacuna_mcp_server.core_tools import _record_impact_answer

        result = _record_impact_answer(str(_repo(tmp_path)), "app/utils/**", _MONEY, answered_by="person")
        assert "confirmed" in result


# ──────────────────────────────────────────────
# Tie-break when every area is level 5 (LCN-17)
# ──────────────────────────────────────────────


def _all_five(root: Path) -> list[str]:
    """Confirm every drafted area of the sample repo at level 5; return the paths."""
    _repo(root)
    paths = [a["path"] for a in impact_questions(root)["areas"]]
    for path in paths:
        record_impact_answer(root, path, _MONEY, answered_by="person")
    return paths


class TestTieBreak:
    def test_no_question_when_levels_already_differ(self, tmp_path: Path) -> None:
        _repo(tmp_path)
        record_impact_answer(tmp_path, "app/utils/**", _TEAM_ONLY, answered_by="person")
        assert tie_break_question(tmp_path) is None

    def test_question_when_every_area_is_five(self, tmp_path: Path) -> None:
        paths = _all_five(tmp_path)
        data = tie_break_question(tmp_path)
        assert data is not None
        assert data["question"] == TIE_BREAK_QUESTION
        assert sorted(data["areas"]) == sorted(paths)

    def test_pick_keeps_one_at_five_and_demotes_the_rest(self, tmp_path: Path) -> None:
        paths = _all_five(tmp_path)
        record_tie_break(tmp_path, "app/billing/**", answered_by="person")
        levels = {a["path"]: a["impact"] for a in load_impact(tmp_path)["areas"]}
        assert levels["app/billing/**"] == 5
        assert all(levels[p] == 4 for p in paths if p != "app/billing/**")
        assert "app/billing/**" in _area(tmp_path, "app/store/**")["reason"]

    def test_not_sure_keeps_every_area_at_five(self, tmp_path: Path) -> None:
        paths = _all_five(tmp_path)
        record_tie_break(tmp_path, NOT_SURE, answered_by="person")
        assert all(_area(tmp_path, p)["impact"] == 5 for p in paths)

    def test_agent_cannot_answer_the_tie_break(self, tmp_path: Path) -> None:
        _all_five(tmp_path)
        with pytest.raises(ImpactAnswerError):
            record_tie_break(tmp_path, "app/billing/**", answered_by="agent")
        assert _area(tmp_path, "app/store/**")["impact"] == 5

    def test_unknown_area_is_refused(self, tmp_path: Path) -> None:
        _all_five(tmp_path)
        with pytest.raises(ImpactAnswerError):
            record_tie_break(tmp_path, "nowhere/**", answered_by="person")

    def test_terminal_asks_tie_break_after_all_fives(self, tmp_path: Path, capsys) -> None:
        _repo(tmp_path)

        def ask(prompt: str) -> str:
            if "folder" in prompt.lower():
                return ""
            if "fix first" in prompt.lower():
                return "1"
            return "1"  # every area: money at risk (level 5)

        assert run_impact_init(str(tmp_path), ask=ask) == 0
        levels = sorted(a["impact"] for a in load_impact(tmp_path)["areas"])
        assert levels.count(5) == 1 and all(level == 4 for level in levels[:-1])
        assert TIE_BREAK_QUESTION in capsys.readouterr().out

    def test_terminal_skip_keeps_all_fives(self, tmp_path: Path) -> None:
        _repo(tmp_path)

        def ask(prompt: str) -> str:
            if "folder" in prompt.lower() or "fix first" in prompt.lower():
                return ""
            return "1"

        assert run_impact_init(str(tmp_path), ask=ask) == 0
        assert all(a["impact"] == 5 for a in load_impact(tmp_path)["areas"])

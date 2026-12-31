"""Tests for impact rule validation and matching (LCN-19, phase 1).

Spec: docs/research/impact-rating-learning-loop-spec.md, section 4.3 (rule
form, match modes, built-in rules) and tests T-12, T-13 and T-17 in 6.1.
A broken rule must stop `lacuna impact draft` with exit 2 and a message that
names the rule id and the bad key.
"""

import json
from pathlib import Path

import pytest

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.impact.facts import Fact
from lacuna_mcp_server.impact.rules import (
    RuleError,
    builtin_rules,
    load_rules,
    matches,
    validate_rule,
)


def _rule(**overrides: object) -> dict:
    """A valid learned rule, changed by `overrides`."""
    rule: dict[str, object] = {
        "id": "uses-templates",
        "fact": "imports",
        "names": ["jinja2"],
        "match": "prefix",
        "level": 4,
        "says": "renders templates",
        "origin": "learned",
    }
    rule.update(overrides)
    return rule


def _repo_with_learned(root: Path, rules: list[dict]) -> Path:
    """A one-file repo with `.lacuna/learned-rules.json` holding `rules`."""
    (root / "app.py").write_text("x = 1\n")
    (root / ".lacuna").mkdir()
    (root / ".lacuna" / "learned-rules.json").write_text(json.dumps({"schema_version": "1.0", "rules": rules}))
    return root


# ──────────────────────────────────────────────
# Built-in rules file
# ──────────────────────────────────────────────


class TestBuiltinRules:
    def test_twelve_valid_builtin_rules(self) -> None:
        rules = builtin_rules()
        assert len(rules) == 12
        assert all(r.origin == "builtin" for r in rules)
        assert len({r.id for r in rules}) == 12

    def test_security_config_skips_dev_folders(self) -> None:
        rule = next(r for r in builtin_rules() if r.id == "sets-security-config")
        assert rule.not_in == ("scripts", "dev", "tools", "project_template")


# ──────────────────────────────────────────────
# T-12, T-13: rule form
# ──────────────────────────────────────────────


class TestValidation:
    def test_extra_key_is_refused_naming_id_and_key(self) -> None:
        with pytest.raises(RuleError) as err:
            validate_rule(_rule(colour="red"))
        assert "uses-templates" in str(err.value)
        assert "colour" in str(err.value)

    def test_level_six_is_refused_naming_id_and_key(self) -> None:
        with pytest.raises(RuleError) as err:
            validate_rule(_rule(level=6))
        assert "uses-templates" in str(err.value)
        assert "level" in str(err.value)

    def test_cap_level_must_be_one_to_three(self) -> None:
        with pytest.raises(RuleError):
            validate_rule(_rule(action="cap", level=4))
        assert validate_rule(_rule(action="cap", level=2)).level == 2

    def test_regex_match_is_refused(self) -> None:
        with pytest.raises(RuleError) as err:
            validate_rule(_rule(match="regex"))
        assert "match" in str(err.value)

    def test_missing_required_key_is_refused(self) -> None:
        rule = _rule()
        del rule["says"]
        with pytest.raises(RuleError) as err:
            validate_rule(rule)
        assert "says" in str(err.value)

    def test_bad_id_is_refused(self) -> None:
        with pytest.raises(RuleError):
            validate_rule(_rule(id="Uses Templates"))

    def test_names_must_hold_one_to_twenty_strings(self) -> None:
        with pytest.raises(RuleError):
            validate_rule(_rule(names=[]))
        with pytest.raises(RuleError):
            validate_rule(_rule(names=[f"n{i}" for i in range(21)]))
        with pytest.raises(RuleError):
            validate_rule(_rule(names=[3]))

    def test_unknown_fact_is_refused(self) -> None:
        with pytest.raises(RuleError):
            validate_rule(_rule(fact="file_name"))

    def test_duplicate_id_is_refused(self) -> None:
        with pytest.raises(RuleError) as err:
            load_rules({"schema_version": "1.0", "rules": [_rule(), _rule()]})
        assert "uses-templates" in str(err.value)

    def test_cli_exits_two_on_extra_key(self, tmp_path: Path, capsys) -> None:
        root = _repo_with_learned(tmp_path, [_rule(colour="red")])
        assert main(["impact", "draft", str(root)]) == 2
        err = capsys.readouterr().err
        assert "uses-templates" in err and "colour" in err

    def test_cli_exits_two_on_level_six(self, tmp_path: Path, capsys) -> None:
        root = _repo_with_learned(tmp_path, [_rule(level=6)])
        assert main(["impact", "draft", str(root)]) == 2
        err = capsys.readouterr().err
        assert "uses-templates" in err and "level" in err

    def test_cli_exits_two_on_regex(self, tmp_path: Path) -> None:
        root = _repo_with_learned(tmp_path, [_rule(match="regex")])
        assert main(["impact", "draft", str(root)]) == 2


# ──────────────────────────────────────────────
# Match modes, T-17
# ──────────────────────────────────────────────


def _fact(kind: str, name: str) -> Fact:
    return Fact(kind=kind, name=name, line=1)


class TestMatching:
    def test_import_prefix_ends_at_dot_or_end(self) -> None:
        rule = validate_rule(_rule(names=["stripe"]))
        assert matches(rule, _fact("imports", "stripe"))
        assert matches(rule, _fact("imports", "stripe.error"))
        assert not matches(rule, _fact("imports", "stripes"))

    def test_import_stripes_is_not_moves_money(self) -> None:
        money = next(r for r in builtin_rules() if r.id == "moves-money")
        assert not matches(money, _fact("imports", "stripes"))

    def test_exact_is_case_sensitive(self) -> None:
        rule = validate_rule(_rule(fact="calls", names=["save"], match="exact", level=3))
        assert matches(rule, _fact("calls", "save"))
        assert not matches(rule, _fact("calls", "Save"))
        assert not matches(rule, _fact("calls", "save_all"))

    def test_suffix(self) -> None:
        rule = validate_rule(_rule(fact="inherits", names=["View"], match="suffix", level=3))
        assert matches(rule, _fact("inherits", "TemplateView"))
        assert not matches(rule, _fact("inherits", "Viewer"))

    def test_word_splits_on_underscore_and_lowers(self) -> None:
        rule = validate_rule(_rule(fact="stores_field", names=["token"], match="word", level=5))
        assert matches(rule, _fact("stores_field", "API_Token"))
        assert not matches(rule, _fact("stores_field", "tokens"))
        assert not matches(rule, _fact("stores_field", "monkey"))

    def test_other_fact_kind_never_matches(self) -> None:
        rule = validate_rule(_rule(names=["stripe"]))
        assert not matches(rule, _fact("calls", "stripe"))

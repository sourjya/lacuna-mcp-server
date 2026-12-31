"""Tests for the LCN-13 CLI ergonomics: filters, SARIF, explain, config, diff, watch.

Each class covers one checklist item of LCN-13. The fixture repo yields two
findings, both tier LATER: `LG-02` (Makefile hides a failure with
`|| true`) and `lacuna-unmapped-source` (src/app.py has no test).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from lacuna_mcp_server.cli import main


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """Build a tiny repo whose scan yields LG-02 and lacuna-unmapped-source."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main():\n    return 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'fixture'\n")
    (tmp_path / "Makefile").write_text("test:\n\tpytest || true\n")
    return tmp_path


def _json_rules(capsys) -> list[str]:
    """Return the rule IDs of the JSON findings document printed to stdout."""
    return [f["rule_id"] for f in json.loads(capsys.readouterr().out)["findings"]]


class TestRuleAndSeverityFilters:
    def test_rule_filter_keeps_only_that_rule(self, repo: Path, capsys) -> None:
        assert main(["scan", str(repo), "--format", "json", "--rule", "LG-02"]) == 0
        assert _json_rules(capsys) == ["LG-02"]

    def test_rule_filter_accepts_a_comma_list(self, repo: Path, capsys) -> None:
        main(["scan", str(repo), "--format", "json", "--rule", "LG-02,lacuna-unmapped-source"])
        assert sorted(_json_rules(capsys)) == ["LG-02", "lacuna-unmapped-source"]

    def test_severity_filter_drops_other_tiers(self, repo: Path, capsys) -> None:
        main(["scan", str(repo), "--format", "json", "--severity", "NOW"])
        assert _json_rules(capsys) == []

    def test_severity_filter_keeps_matching_tier_case_insensitive(self, repo: Path, capsys) -> None:
        main(["scan", str(repo), "--format", "json", "--severity", "later"])
        assert len(_json_rules(capsys)) == 2

    def test_unknown_severity_is_a_usage_error(self, repo: Path, capsys) -> None:
        assert main(["scan", str(repo), "--severity", "HIGH"]) == 2
        assert "severity" in capsys.readouterr().err

    def test_filters_never_change_findings_json(self, repo: Path, capsys) -> None:
        main(["scan", str(repo), "--rule", "LG-02"])
        data = json.loads((repo / ".lacuna" / "findings.json").read_text())
        assert len(data["findings"]) == 2


class TestSarifFormat:
    def test_sarif_document_shape(self, repo: Path, capsys) -> None:
        assert main(["scan", str(repo), "--format", "sarif"]) == 0
        doc = json.loads(capsys.readouterr().out)
        assert doc["version"] == "2.1.0"
        run = doc["runs"][0]
        assert run["tool"]["driver"]["name"] == "lacuna"
        rule_ids = {r["id"] for r in run["tool"]["driver"]["rules"]}
        assert {"LG-02", "lacuna-unmapped-source"} <= rule_ids
        result = next(r for r in run["results"] if r["ruleId"] == "LG-02")
        location = result["locations"][0]["physicalLocation"]
        assert location["artifactLocation"]["uri"] == "Makefile"
        assert location["region"]["startLine"] == 2
        assert result["partialFingerprints"]["lacuna/v1"]
        assert result["level"] in {"error", "warning", "note"}

    def test_sarif_respects_filters(self, repo: Path, capsys) -> None:
        main(["scan", str(repo), "--format", "sarif", "--rule", "LG-02"])
        doc = json.loads(capsys.readouterr().out)
        assert [r["ruleId"] for r in doc["runs"][0]["results"]] == ["LG-02"]


class TestExplain:
    def test_explain_known_rule(self, capsys) -> None:
        assert main(["explain", "lacuna-unmapped-source"]) == 0
        out = capsys.readouterr().out
        assert "why:" in out and "fix:" in out

    def test_explain_unknown_rule_exits_two(self, capsys) -> None:
        assert main(["explain", "no-such-rule"]) == 2
        assert "unknown rule" in capsys.readouterr().err


class TestConfigFile:
    def test_config_sets_default_format_and_rule(self, repo: Path, capsys) -> None:
        (repo / ".lacuna").mkdir()
        (repo / ".lacuna" / "config.toml").write_text('[scan]\nformat = "json"\nrule = ["LG-02"]\n')
        main(["scan", str(repo)])
        assert _json_rules(capsys) == ["LG-02"]

    def test_flag_beats_config(self, repo: Path, capsys) -> None:
        (repo / ".lacuna").mkdir()
        (repo / ".lacuna" / "config.toml").write_text('[scan]\nformat = "hints"\n')
        main(["scan", str(repo), "--format", "json"])
        assert len(_json_rules(capsys)) == 2

    def test_unknown_config_key_is_a_usage_error(self, repo: Path, capsys) -> None:
        (repo / ".lacuna").mkdir()
        (repo / ".lacuna" / "config.toml").write_text("[scan]\nformatt = 'json'\n")
        assert main(["scan", str(repo)]) == 2
        assert "formatt" in capsys.readouterr().err

    def test_bad_toml_is_a_usage_error(self, repo: Path, capsys) -> None:
        (repo / ".lacuna").mkdir()
        (repo / ".lacuna" / "config.toml").write_text("[scan\n")
        assert main(["scan", str(repo)]) == 2
        assert "config.toml" in capsys.readouterr().err


def _git(repo: Path, *args: str) -> None:
    """Run a git command in the fixture repo with a fixed identity."""
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


class TestDiffAndColor:
    def test_diff_is_scan_changed(self, repo: Path, capsys) -> None:
        _git(repo, "init", "-q")
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", "init")
        (repo / "src" / "app.py").write_text("def main():\n    return 2\n")
        assert main(["diff", "HEAD", str(repo), "--format", "json"]) == 0
        doc = json.loads(capsys.readouterr().out)
        assert [f["rule_id"] for f in doc["findings"]] == ["lacuna-unmapped-source"]
        scoped = json.loads((repo / ".lacuna" / "findings.scoped.json").read_text())
        assert scoped["scope"] == {"changed": "HEAD"}

    def test_hints_have_no_color_when_not_a_tty(self, repo: Path, capsys) -> None:
        main(["scan", str(repo)])
        assert "\x1b[" not in capsys.readouterr().out

    def test_color_on_tty_and_off_with_no_color(self, monkeypatch) -> None:
        from lacuna_mcp_server import scan

        class _Tty:
            def isatty(self) -> bool:
                return True

        monkeypatch.delenv("NO_COLOR", raising=False)
        assert scan.use_color(_Tty()) is True
        monkeypatch.setenv("NO_COLOR", "1")
        assert scan.use_color(_Tty()) is False


class TestWatch:
    def test_watch_rescans_only_after_a_change(self, repo: Path, monkeypatch) -> None:
        from lacuna_mcp_server import watch

        scans: list[str] = []
        monkeypatch.setattr(watch, "run_scan", lambda **kw: scans.append(kw["directory"]) or 0)
        ticks = iter(range(3))

        def fake_sleep(_seconds: float) -> None:
            # Change a file after the first idle tick only.
            if next(ticks) == 0:
                (repo / "src" / "app.py").write_text("def main():\n    return 3\n# edit\n")

        code = watch.run_watch(str(repo), {}, interval=0.01, max_cycles=3, sleep=fake_sleep)
        assert code == 0
        # One scan at start, one after the single change, none for idle ticks.
        assert len(scans) == 2

    def test_watch_ignores_lacuna_dir(self, repo: Path) -> None:
        from lacuna_mcp_server import watch

        before = watch.snapshot(repo)
        (repo / ".lacuna").mkdir()
        (repo / ".lacuna" / "findings.json").write_text("{}")
        assert watch.snapshot(repo) == before

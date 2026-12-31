"""Tests for file-level impact rating and `lacuna impact draft` (LCN-19).

Spec: docs/research/impact-rating-learning-loop-spec.md, sections 4.3 (a
file's level), 4.5 (impact file entries, finding fields) and tests T-02,
T-10, T-11, T-16, T-18 and T-20 to T-23 in section 6.1. Each test builds a
small repo in a temporary folder; none uses the network.
"""

import hashlib
import json
import socket
import sqlite3
import subprocess
from pathlib import Path

import pytest

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.impact import rate
from lacuna_mcp_server.impact.rate import rate_repo
from lacuna_mcp_server.scan import run_scan


@pytest.fixture(autouse=True)
def _lacuna_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec 6.1: no test may touch the user's real Lacuna home or database."""
    monkeypatch.setenv("LACUNA_HOME", str(tmp_path_factory.mktemp("lacuna-home")))


def _write(root: Path, rel: str, text: str = "x = 1\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _git_repo(root: Path) -> None:
    """Make `root` a git repo and commit everything in it."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"],
        check=True,
    )


def _blob(text: str) -> str:
    """The git blob id of `text`, as `git hash-object` gives it."""
    data = text.encode()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's own id


# ──────────────────────────────────────────────
# T-02, T-10, T-11, T-16, T-18: a file's level
# ──────────────────────────────────────────────


# One file per built-in rule: (path, source, rule id, level, line).
_ONE_PER_RULE = [
    ("f01.py", "import stripe\n", "moves-money", 5, 1),
    ("f02.py", "x = 1\nimport jwt\n", "uses-auth-library", 5, 2),
    ("f03.py", "def authenticate():\n    pass\n", "defines-access-check", 5, 1),
    ("f04.py", "class P(BasePermission):\n    pass\n", "defines-access-class", 5, 1),
    ("f05.py", "class U:\n    password = CharField()\n", "stores-secrets", 5, 2),
    ("f06.py", "class O:\n    total_amount = DecimalField()\n", "stores-money", 5, 2),
    ("f07.py", "class C:\n    email = CharField()\n", "stores-personal-data", 4, 2),
    ("f08.py", "obj.delete()\n", "deletes-data", 4, 1),
    ("f09.py", "SECRET_KEY = 'k'\n", "sets-security-config", 4, 1),
    ("f10.py", "obj.save()\n", "saves-data", 3, 1),
    ("f11.py", "class V(View):\n    pass\n", "entry-class", 3, 1),
    ("f12.py", "@app.route('/')\ndef f():\n    pass\n", "entry-function", 3, 1),
]


class TestFileLevel:
    def test_t02_one_file_repo_has_one_area_and_a_level(self, tmp_path: Path) -> None:
        _write(tmp_path, "app.py")
        result = rate_repo(tmp_path)
        assert list(result.areas) == ["."]
        assert result.areas["."] == ["app.py"]
        assert result.ratings["app.py"].level == 2

    def test_t10_each_builtin_rule_sets_its_level_with_id_and_line(self, tmp_path: Path) -> None:
        for path, text, _, _, _ in _ONE_PER_RULE:
            _write(tmp_path, path, text)
        ratings = rate_repo(tmp_path).ratings
        for path, _, rule_id, level, line in _ONE_PER_RULE:
            rating = ratings[path]
            assert rating.level == level, path
            assert rating.source == "rules"
            assert {"rule": rule_id, "line": line} in [{"rule": r.rule, "line": r.line} for r in rating.reasons], path

    def test_t11_file_names_do_not_set_a_level(self, tmp_path: Path) -> None:
        for name in ("payment.py", "auth.py", "monkey.py"):
            _write(tmp_path, name, "x = 1\n")
        ratings = rate_repo(tmp_path).ratings
        assert [ratings[n].level for n in ("payment.py", "auth.py", "monkey.py")] == [2, 2, 2]

    def test_t16_admin_helper_is_not_an_access_check(self, tmp_path: Path) -> None:
        _write(tmp_path, "admin.py", "class A:\n    def has_add_permission(self, request):\n        return True\n")
        rating = rate_repo(tmp_path).ratings["admin.py"]
        assert rating.level == 2
        assert "defines-access-check" not in [r.rule for r in rating.reasons]

    def test_t17_import_stripes_stays_level_two(self, tmp_path: Path) -> None:
        _write(tmp_path, "pay.py", "import stripes\n")
        assert rate_repo(tmp_path).ratings["pay.py"].level == 2

    def test_t18_cap_rule_lowers_a_scripts_file(self, tmp_path: Path) -> None:
        _write(tmp_path, "scripts/charge.py", "import stripe\n")
        _write(
            tmp_path,
            ".lacuna/learned-rules.json",
            json.dumps(
                {
                    "schema_version": "1.0",
                    "rules": [
                        {
                            "id": "dev-scripts",
                            "fact": "path_part",
                            "names": ["scripts"],
                            "action": "cap",
                            "level": 2,
                            "says": "developer scripts",
                            "origin": "learned",
                        }
                    ],
                }
            ),
        )
        rating = rate_repo(tmp_path).ratings["scripts/charge.py"]
        assert rating.level == 2
        assert [r.rule for r in rating.reasons] == ["dev-scripts"]

    def test_security_config_in_scripts_is_skipped(self, tmp_path: Path) -> None:
        _write(tmp_path, "scripts/settings.py", "SECRET_KEY = 'k'\n")
        assert rate_repo(tmp_path).ratings["scripts/settings.py"].level == 2

    def test_unparseable_file_is_level_two_could_not_parse(self, tmp_path: Path) -> None:
        _write(tmp_path, "bad.py", "def (:\n")
        rating = rate_repo(tmp_path).ratings["bad.py"]
        assert rating.level == 2
        assert [r.says for r in rating.reasons] == ["could not parse"]

    def test_highest_raise_wins(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py", "obj.save()\nimport stripe\n")
        rating = rate_repo(tmp_path).ratings["m.py"]
        assert rating.level == 5
        assert [r.rule for r in rating.reasons] == ["moves-money"]

    def test_reach_is_on(self) -> None:
        # Gate A5 passed on 2026-12-31 (LCN-20): reach stays on.
        assert rate.REACH_ENABLED is True


# ──────────────────────────────────────────────
# Step 5: `.lacuna/impact.json` entries
# ──────────────────────────────────────────────


def _impact_file(root: Path, entries: list[dict]) -> None:
    _write(root, ".lacuna/impact.json", json.dumps({"schema_version": "2.0", "entries": entries}))


def _entry(path: str, level: int, source: str, blob: str | None = None) -> dict:
    return {"path": path, "level": level, "source": source, "answer": None, "reason": "", "cites": [], "blob": blob}


class TestImpactFileEntries:
    def test_confirmed_entry_wins(self, tmp_path: Path) -> None:
        _write(tmp_path, "pay.py", "import stripe\n")
        _impact_file(tmp_path, [_entry("pay.py", 3, "confirmed", _blob("import stripe\n"))])
        rating = rate_repo(tmp_path).ratings["pay.py"]
        assert (rating.level, rating.source) == (3, "confirmed")

    def test_model_entry_cannot_lower(self, tmp_path: Path) -> None:
        _write(tmp_path, "c.py", "class C:\n    email = CharField()\n")
        _impact_file(tmp_path, [_entry("c.py", 3, "model", _blob("class C:\n    email = CharField()\n"))])
        rating = rate_repo(tmp_path).ratings["c.py"]
        assert (rating.level, rating.source) == (4, "rules")

    def test_model_entry_with_wrong_blob_is_ignored(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py", "x = 1\n")
        _impact_file(tmp_path, [_entry("m.py", 5, "model", "0" * 40)])
        assert rate_repo(tmp_path).ratings["m.py"].level == 2

    def test_model_entry_with_current_blob_raises(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py", "x = 1\n")
        _impact_file(tmp_path, [_entry("m.py", 4, "model", _blob("x = 1\n"))])
        rating = rate_repo(tmp_path).ratings["m.py"]
        assert (rating.level, rating.source) == (4, "model")

    def test_exact_entry_beats_directory_entry(self, tmp_path: Path) -> None:
        _write(tmp_path, "app/a.py")
        _write(tmp_path, "app/b.py")
        _impact_file(
            tmp_path,
            [_entry("app/**", 2, "confirmed"), _entry("app/a.py", 5, "confirmed", _blob("x = 1\n"))],
        )
        ratings = rate_repo(tmp_path).ratings
        assert (ratings["app/a.py"].level, ratings["app/b.py"].level) == (5, 2)

    def test_legacy_area_file_is_not_read_as_entries(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py")
        _write(tmp_path, ".lacuna/impact.json", json.dumps({"schema_version": "1.0", "areas": []}))
        assert rate_repo(tmp_path).ratings["m.py"].level == 2


# ──────────────────────────────────────────────
# `lacuna impact draft`, T-20
# ──────────────────────────────────────────────


class TestDraftCommand:
    def test_text_output_has_not_read_line_and_levels(self, tmp_path: Path, capsys) -> None:
        _write(tmp_path, "pay.py", "import stripe\n")
        _write(tmp_path, "web/app.ts", "x\n")
        assert main(["impact", "draft", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "Rated 1 of 1 Python files. Generated, skipped: 0. Not read: 1 .ts." in out
        assert "pay.py" in out and "moves-money" in out

    def test_draft_writes_nothing(self, tmp_path: Path) -> None:
        _write(tmp_path, "pay.py", "import stripe\n")
        assert main(["impact", "draft", str(tmp_path), "--json"]) == 0
        assert not (tmp_path / ".lacuna").exists()

    def test_json_output_lists_every_file(self, tmp_path: Path, capsys) -> None:
        _write(tmp_path, "pay.py", "import stripe\n")
        _write(tmp_path, "util.py")
        assert main(["impact", "draft", str(tmp_path), "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        by_path = {f["path"]: f for f in data["files"]}
        assert by_path["pay.py"]["level"] == 5
        assert by_path["pay.py"]["reasons"][0]["rule"] == "moves-money"
        assert by_path["util.py"]["level"] == 2
        assert by_path["util.py"]["area"] == "."

    def test_t20_two_folders_same_commit_identical_bytes(self, tmp_path: Path, capsys) -> None:
        first = tmp_path / "one"
        _write(first, "app/pay.py", "import stripe\n")
        _write(first, "app/views.py", "class V(View):\n    pass\n")
        _write(first, "lib/util.py", "x = 1\n" * 30)
        _git_repo(first)
        second = tmp_path / "elsewhere" / "two"
        second.parent.mkdir()
        subprocess.run(["git", "clone", "-q", str(first), str(second)], check=True)
        assert main(["impact", "draft", str(first), "--json"]) == 0
        out_one = capsys.readouterr().out
        assert main(["impact", "draft", str(second), "--json"]) == 0
        out_two = capsys.readouterr().out
        assert out_one == out_two
        assert str(tmp_path) not in out_one


# ──────────────────────────────────────────────
# T-21, T-22, T-23: scan isolation and finding fields
# ──────────────────────────────────────────────


def _scan_repo(root: Path) -> None:
    """A repo with one unmapped source file that imports stripe (level 5)."""
    _write(root, "src/app.py", "import stripe\n\n\ndef main():\n    return 1\n")
    (root / "tests").mkdir()
    _write(root, "pyproject.toml", "[project]\nname = 'fixture'\n")


class TestScanIsolation:
    def test_t21_scan_finishes_with_socket_patched_to_raise(self, tmp_path: Path, monkeypatch) -> None:
        _scan_repo(tmp_path)

        def _no_socket(*args: object, **kwargs: object) -> None:
            raise AssertionError("socket opened during scan")

        monkeypatch.setattr(socket, "socket", _no_socket)
        assert run_scan(str(tmp_path)) == 0
        assert (tmp_path / ".lacuna" / "findings.json").exists()

    def test_t22_scan_finishes_with_sqlite_patched_to_raise(self, tmp_path: Path, monkeypatch) -> None:
        _scan_repo(tmp_path)
        assert run_scan(str(tmp_path)) == 0
        before = (tmp_path / ".lacuna" / "findings.json").read_bytes()

        def _no_db(*args: object, **kwargs: object) -> None:
            raise AssertionError("database opened during scan")

        monkeypatch.setattr(sqlite3, "connect", _no_db)
        assert run_scan(str(tmp_path)) == 0
        assert (tmp_path / ".lacuna" / "findings.json").read_bytes() == before

    def test_t23_finding_in_level_five_file_carries_impact(self, tmp_path: Path) -> None:
        _scan_repo(tmp_path)
        assert run_scan(str(tmp_path)) == 0
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        on_app = [f for f in data["findings"] if f["location"].startswith("src/app.py")]
        assert on_app
        assert all(f["impact"] == 5 and f["impact_source"] == "rules" for f in on_app)

    def test_every_finding_has_impact_source(self, tmp_path: Path) -> None:
        _scan_repo(tmp_path)
        assert run_scan(str(tmp_path)) == 0
        data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
        assert all(f["impact_source"] in ("rules", "model", "confirmed") for f in data["findings"])


# ──────────────────────────────────────────────
# T-14, T-15: reach (spec 4.4, LCN-20)
# ──────────────────────────────────────────────

_SECRETS_MODEL = "class User(Model):\n    password = CharField()\n"
_VIEW = "from models.user import User\n\nclass UserView(View):\n    pass\n"


class TestReach:
    """An entry file inherits one hop from what it imports, minus 1."""

    def test_t14_view_importing_secrets_is_level_4_when_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rate, "REACH_ENABLED", True)
        _write(tmp_path, "models/user.py", _SECRETS_MODEL)
        _write(tmp_path, "views/user_view.py", _VIEW)
        ratings = rate_repo(tmp_path).ratings
        assert ratings["models/user.py"].level == 5
        view = ratings["views/user_view.py"]
        assert view.level == 4
        assert [(r.rule, r.line) for r in view.reasons] == [("reach", 1)]
        assert "models/user.py" in view.reasons[0].says

    def test_t15_same_view_is_level_3_when_off(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rate, "REACH_ENABLED", False)
        _write(tmp_path, "models/user.py", _SECRETS_MODEL)
        _write(tmp_path, "views/user_view.py", _VIEW)
        view = rate_repo(tmp_path).ratings["views/user_view.py"]
        assert view.level == 3
        assert [r.rule for r in view.reasons] == ["entry-class"]

    def test_non_entry_file_gets_no_reach(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rate, "REACH_ENABLED", True)
        _write(tmp_path, "models/user.py", _SECRETS_MODEL)
        _write(tmp_path, "services/helper.py", "from models.user import User\n")
        assert rate_repo(tmp_path).ratings["services/helper.py"].level == 2

    def test_one_hop_only(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rate, "REACH_ENABLED", True)
        _write(tmp_path, "models/user.py", _SECRETS_MODEL)
        _write(tmp_path, "services/helper.py", "from models.user import User\n")
        _write(tmp_path, "views/v.py", "import services.helper\n\nclass V(View):\n    pass\n")
        assert rate_repo(tmp_path).ratings["views/v.py"].level == 3

    def test_import_of_name_inside_module_counts(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # `import app.models.user` with the file at src/app/models/user.py:
        # the leading `src` part is stripped to find the module.
        monkeypatch.setattr(rate, "REACH_ENABLED", True)
        _write(tmp_path, "src/app/models/user.py", _SECRETS_MODEL)
        _write(tmp_path, "src/app/views.py", "import app.models.user\n\n@app.get('/')\ndef index():\n    pass\n")
        assert rate_repo(tmp_path).ratings["src/app/views.py"].level == 4

    def test_cap_still_lowers_reach(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rate, "REACH_ENABLED", True)
        _write(tmp_path, "models/user.py", _SECRETS_MODEL)
        _write(tmp_path, "views/user_view.py", _VIEW)
        rule = {
            "id": "views-low",
            "fact": "path_part",
            "names": ["views"],
            "action": "cap",
            "level": 3,
            "says": "views are low",
            "origin": "learned",
        }
        _write(tmp_path, ".lacuna/learned-rules.json", json.dumps({"schema_version": "1.0", "rules": [rule]}))
        assert rate_repo(tmp_path).ratings["views/user_view.py"].level == 3

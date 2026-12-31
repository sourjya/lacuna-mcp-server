"""Tests for the schema 2.0 impact file in `impact/store.py` (LCN-21).

Spec: docs/research/impact-rating-learning-loop-spec.md, section 4.5 (the
impact file: which entry wins, model entries raise only, write format) and
tests T-26, T-27 and T-28 in section 6.1. Each test builds a small repo in
a temporary folder.
"""

import hashlib
import json
from pathlib import Path

import pytest

from lacuna_mcp_server.impact import store
from lacuna_mcp_server.impact.rate import rate_repo


@pytest.fixture(autouse=True)
def _lacuna_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec 6.1: no test may touch the user's real Lacuna home or database."""
    monkeypatch.setenv("LACUNA_HOME", str(tmp_path_factory.mktemp("lacuna-home")))


def _write(root: Path, rel: str, text: str = "x = 1\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _blob(text: str) -> str:
    """The git blob id of `text`, as `git hash-object` gives it."""
    data = text.encode()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's own id


def _entry(path: str, level: int, source: str, blob: str | None = None) -> dict:
    return {"path": path, "level": level, "source": source, "answer": None, "reason": "", "cites": [], "blob": blob}


# A file the built-in rules rate 4 (stores-personal-data).
_PERSONAL = "class C:\n    email = CharField()\n"


class TestWhichEntryWins:
    def test_t26_model_entry_below_rules_level_is_ignored(self, tmp_path: Path) -> None:
        _write(tmp_path, "c.py", _PERSONAL)
        entries = [_entry("c.py", 3, "model", _blob(_PERSONAL))]
        assert store.winning_entry(tmp_path, "c.py", 4, entries) is None
        store.save_entries(tmp_path, entries)
        assert rate_repo(tmp_path).ratings["c.py"].level == 4

    def test_t27_model_entry_with_wrong_blob_is_ignored(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py")
        entries = [_entry("m.py", 5, "model", "0" * 40)]
        assert store.winning_entry(tmp_path, "m.py", 2, entries) is None
        store.save_entries(tmp_path, entries)
        assert rate_repo(tmp_path).ratings["m.py"].level == 2

    def test_model_entry_with_current_blob_raises(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py")
        entries = [_entry("m.py", 4, "model", _blob("x = 1\n"))]
        assert store.winning_entry(tmp_path, "m.py", 2, entries)["level"] == 4

    def test_t28_exact_file_beats_directory_and_neighbours_keep_directory(self, tmp_path: Path) -> None:
        for name in ("a.py", "b.py", "c.py"):
            _write(tmp_path, f"app/{name}")
        store.save_entries(
            tmp_path,
            [_entry("app/**", 2, "confirmed"), _entry("app/a.py", 5, "confirmed", _blob("x = 1\n"))],
        )
        ratings = rate_repo(tmp_path).ratings
        assert [ratings[f"app/{n}"].level for n in ("a.py", "b.py", "c.py")] == [5, 2, 2]

    def test_longest_directory_entry_wins(self, tmp_path: Path) -> None:
        entries = [_entry("app/**", 2, "confirmed"), _entry("app/pay/**", 5, "confirmed")]
        assert store.winning_entry(tmp_path, "app/pay/x.py", 2, entries)["path"] == "app/pay/**"

    def test_confirmed_beats_model_on_same_path(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py")
        blob = _blob("x = 1\n")
        entries = [_entry("m.py", 5, "model", blob), _entry("m.py", 3, "confirmed", blob)]
        assert store.winning_entry(tmp_path, "m.py", 2, entries)["source"] == "confirmed"

    def test_confirmed_entry_with_old_blob_still_applies(self, tmp_path: Path) -> None:
        _write(tmp_path, "m.py")
        entries = [_entry("m.py", 1, "confirmed", "0" * 40)]
        assert store.winning_entry(tmp_path, "m.py", 2, entries)["level"] == 1


class TestWriting:
    def test_entries_sorted_by_path_two_space_indent_newline_at_end(self, tmp_path: Path) -> None:
        store.save_entries(tmp_path, [_entry("b.py", 3, "confirmed"), _entry("a/**", 4, "confirmed")])
        text = (tmp_path / ".lacuna" / "impact.json").read_text()
        assert text.endswith("}\n")
        assert '\n  "entries": [' in text
        data = json.loads(text)
        assert data["schema_version"] == "2.0"
        assert [e["path"] for e in data["entries"]] == ["a/**", "b.py"]
        assert list(data["entries"][0]) == ["path", "level", "source", "answer", "reason", "cites", "blob"]

    def test_upsert_replaces_same_path_and_keeps_others(self, tmp_path: Path) -> None:
        store.save_entries(tmp_path, [_entry("a.py", 3, "confirmed"), _entry("b.py", 3, "confirmed")])
        store.upsert_entries(tmp_path, [_entry("a.py", 5, "confirmed")])
        levels = {e["path"]: e["level"] for e in store.load_entries(tmp_path)}
        assert levels == {"a.py": 5, "b.py": 3}

    def test_upsert_over_legacy_file_keeps_its_confirmed_areas(self, tmp_path: Path) -> None:
        legacy = {
            "schema_version": "1.0",
            "areas": [
                {"path": "app/pay/**", "impact": 5, "source": "confirmed", "reason": "takes cards"},
                {"path": "app/x/**", "impact": 3, "source": "drafted"},
            ],
        }
        _write(tmp_path, ".lacuna/impact.json", json.dumps(legacy))
        store.upsert_entries(tmp_path, [_entry("a.py", 4, "confirmed")])
        entries = {e["path"]: e for e in store.load_entries(tmp_path)}
        assert set(entries) == {"a.py", "app/pay/**"}
        assert (entries["app/pay/**"]["level"], entries["app/pay/**"]["reason"]) == (5, "takes cards")

    def test_legacy_reader_sees_no_file_once_schema_two(self, tmp_path: Path) -> None:
        store.save_entries(tmp_path, [_entry("a.py", 4, "confirmed")])
        assert store.load_impact(tmp_path) is None

    def test_legacy_writer_refuses_to_overwrite_schema_two(self, tmp_path: Path) -> None:
        store.save_entries(tmp_path, [_entry("a.py", 4, "confirmed")])
        with pytest.raises(ValueError, match="impact review"):
            store.save_impact(tmp_path, [])
        assert store.load_entries(tmp_path)[0]["path"] == "a.py"

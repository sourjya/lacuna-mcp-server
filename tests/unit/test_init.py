"""Tests for `lacuna init`, the project bootstrap command.

Covers the one-command bootstrap: the `.lacuna/` directory with empty
findings, baseline and config files, the `.gitignore` entry, the summary
box, and idempotency on re-run.
"""

import json
from pathlib import Path

from lacuna_mcp_server.cli import main
from lacuna_mcp_server.init import run_init
from lacuna_mcp_server.scan import SCHEMA_VERSION


def _lacuna(root: Path, name: str) -> dict:
    """Load one JSON file from root/.lacuna/."""
    return json.loads((root / ".lacuna" / name).read_text())


class TestFreshProject:
    def test_creates_all_files_and_gitignore_entry(self, tmp_path: Path, capsys) -> None:
        assert run_init(str(tmp_path)) == 0

        assert _lacuna(tmp_path, "findings.json") == {
            "findings": [], "schema_version": SCHEMA_VERSION,
        }
        assert _lacuna(tmp_path, "baseline.json") == {
            "fingerprints": [], "schema_version": SCHEMA_VERSION,
        }
        assert _lacuna(tmp_path, "config.json") == {
            "schema_version": SCHEMA_VERSION, "tool_profile": "core",
        }
        assert (tmp_path / ".gitignore").read_text() == ".lacuna/\n"
        # Run history (spec change: init now prepares it for `lacuna scan`).
        assert (tmp_path / ".lacuna" / "runs").is_dir()
        assert _lacuna(tmp_path, "index.json") == {"runs": [], "schema_version": SCHEMA_VERSION}

        out = capsys.readouterr().out
        assert "Lacuna initialized" in out
        assert "Created .lacuna/" in out
        assert "Added .lacuna/ to .gitignore" in out
        assert "lacuna scan" in out
        assert out.rstrip().endswith("Done")

    def test_cli_init_subcommand(self, tmp_path: Path) -> None:
        assert main(["init", str(tmp_path)]) == 0
        assert (tmp_path / ".lacuna" / "config.json").is_file()

    def test_missing_directory_is_a_tool_error(self, tmp_path: Path, capsys) -> None:
        assert main(["init", str(tmp_path / "nope")]) == 2
        assert "error" in capsys.readouterr().err.lower()


class TestIdempotent:
    def test_second_run_changes_nothing_and_reports_skips(self, tmp_path: Path, capsys) -> None:
        run_init(str(tmp_path))
        before = {p.name: p.read_text() for p in (tmp_path / ".lacuna").iterdir() if p.is_file()}
        gitignore = (tmp_path / ".gitignore").read_text()
        capsys.readouterr()

        assert run_init(str(tmp_path)) == 0

        after = {p.name: p.read_text() for p in (tmp_path / ".lacuna").iterdir() if p.is_file()}
        assert after == before
        assert (tmp_path / ".gitignore").read_text() == gitignore
        out = capsys.readouterr().out
        assert "Skipped" in out
        assert "findings.json" in out and "already exists" in out
        assert ".gitignore already ignores .lacuna/" in out
        assert ".lacuna/runs/ already exists" in out
        assert "Created" not in out

    def test_non_empty_findings_not_overwritten(self, tmp_path: Path) -> None:
        (tmp_path / ".lacuna").mkdir()
        real = '{"findings": [{"id": "TG-001"}], "schema_version": "1.0"}\n'
        (tmp_path / ".lacuna" / "findings.json").write_text(real)

        run_init(str(tmp_path))

        assert (tmp_path / ".lacuna" / "findings.json").read_text() == real
        # The missing files are still filled in.
        assert (tmp_path / ".lacuna" / "baseline.json").is_file()
        assert (tmp_path / ".lacuna" / "config.json").is_file()


class TestGitignore:
    def test_appends_to_existing_gitignore(self, tmp_path: Path) -> None:
        # No trailing newline: the entry must still land on its own line.
        (tmp_path / ".gitignore").write_text("node_modules/\n*.pyc")
        run_init(str(tmp_path))
        assert (tmp_path / ".gitignore").read_text() == "node_modules/\n*.pyc\n.lacuna/\n"

    def test_does_not_duplicate_existing_entry(self, tmp_path: Path) -> None:
        for existing in (".lacuna/", ".lacuna", "/.lacuna/", "/.lacuna"):
            (tmp_path / ".gitignore").write_text(f"dist/\n{existing}\n")
            run_init(str(tmp_path))
            assert (tmp_path / ".gitignore").read_text() == f"dist/\n{existing}\n", existing

    def test_commented_entry_does_not_count(self, tmp_path: Path) -> None:
        (tmp_path / ".gitignore").write_text("# .lacuna/\n")
        run_init(str(tmp_path))
        assert (tmp_path / ".gitignore").read_text() == "# .lacuna/\n.lacuna/\n"

"""Tests for lacuna_mcp_server.utils.file_utils.

Covers ensure_lacuna_dir() and detect_code_in_directory() - the two
file-system helpers used by the server skeleton for output directory
management and code detection.
"""

from pathlib import Path

from lacuna_mcp_server.utils.file_utils import (
    detect_code_in_directory,
    ensure_lacuna_dir,
)

# ──────────────────────────────────────────────
# ensure_lacuna_dir
# ──────────────────────────────────────────────


class TestEnsureLacunaDir:
    """Tests for ensure_lacuna_dir() - creates .lacuna/ output directory."""

    def test_creates_lacuna_dir_when_missing(self, tmp_path: Path) -> None:
        """Should create .lacuna/ under the given base path."""
        result = ensure_lacuna_dir(str(tmp_path))
        expected = tmp_path / ".lacuna"
        assert result == str(expected)
        assert expected.is_dir()

    def test_returns_existing_lacuna_dir(self, tmp_path: Path) -> None:
        """Should return path without error if .lacuna/ already exists."""
        (tmp_path / ".lacuna").mkdir()
        result = ensure_lacuna_dir(str(tmp_path))
        assert result == str(tmp_path / ".lacuna")

    def test_returns_absolute_path(self, tmp_path: Path) -> None:
        """Returned path should always be absolute to avoid ambiguity."""
        result = ensure_lacuna_dir(str(tmp_path))
        assert Path(result).is_absolute()


# ──────────────────────────────────────────────
# detect_code_in_directory
# ──────────────────────────────────────────────


class TestDetectCodeInDirectory:
    """Tests for detect_code_in_directory() - glob-based code file detection."""

    def test_detects_python_files(self, tmp_path: Path) -> None:
        """Should return True when .py files exist."""
        (tmp_path / "app.py").write_text("print('hello')")
        assert detect_code_in_directory(str(tmp_path)) is True

    def test_detects_javascript_files(self, tmp_path: Path) -> None:
        """Should return True when .js files exist."""
        (tmp_path / "index.js").write_text("console.log('hi')")
        assert detect_code_in_directory(str(tmp_path)) is True

    def test_detects_typescript_files(self, tmp_path: Path) -> None:
        """Should return True when .ts files exist."""
        (tmp_path / "main.ts").write_text("const x = 1")
        assert detect_code_in_directory(str(tmp_path)) is True

    def test_returns_false_for_empty_directory(self, tmp_path: Path) -> None:
        """Should return False when no code files are found."""
        assert detect_code_in_directory(str(tmp_path)) is False

    def test_returns_false_for_non_code_files(self, tmp_path: Path) -> None:
        """Should return False when only non-code files exist (e.g. .md, .txt)."""
        (tmp_path / "readme.md").write_text("# Hello")
        (tmp_path / "notes.txt").write_text("some notes")
        assert detect_code_in_directory(str(tmp_path)) is False

    def test_detects_files_in_subdirectories(self, tmp_path: Path) -> None:
        """Should find code files recursively in subdirectories."""
        sub = tmp_path / "src" / "lib"
        sub.mkdir(parents=True)
        (sub / "util.py").write_text("pass")
        assert detect_code_in_directory(str(tmp_path)) is True

    def test_custom_patterns(self, tmp_path: Path) -> None:
        """Should respect custom glob patterns when provided."""
        (tmp_path / "main.rs").write_text("fn main() {}")
        # Default patterns don't include .rs, so should be False
        assert detect_code_in_directory(str(tmp_path)) is False
        # With custom pattern, should be True
        assert detect_code_in_directory(str(tmp_path), patterns=["*.rs"]) is True

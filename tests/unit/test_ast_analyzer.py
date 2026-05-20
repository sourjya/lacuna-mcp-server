"""Tests for AST-based analysis (spec-24).

Covers: test classification by imports, test-to-code mapping via imports,
anti-pattern detection, fallback when tree-sitter unavailable.
"""

from unittest.mock import MagicMock, patch

from lacuna_mcp_server.tools.ast_analyzer import (
    SIZE_INDICATORS,
    _build_ast_test_map,
    _classify_test_by_ast,
    _detect_test_anti_patterns,
    _get_rules_dir,
    _run_semgrep_rules,
)
from lacuna_mcp_server.tools.test_inventory import _add_source_entry, _add_test_entry

# ──────────────────────────────────────────────
# Size indicators config
# ──────────────────────────────────────────────


class TestSizeIndicators:
    """Verify SIZE_INDICATORS constants."""

    def test_large_indicators_exist(self) -> None:
        assert "large" in SIZE_INDICATORS
        assert "requests" in SIZE_INDICATORS["large"] or any(
            "request" in i for i in SIZE_INDICATORS["large"]
        )

    def test_medium_indicators_exist(self) -> None:
        assert "medium" in SIZE_INDICATORS
        assert any("sqlite" in i or "psycopg" in i for i in SIZE_INDICATORS["medium"])

    def test_small_is_default(self) -> None:
        """Small has no indicators - it's the fallback."""
        assert SIZE_INDICATORS.get("small") == [] or "small" in SIZE_INDICATORS


# ──────────────────────────────────────────────
# Test classification
# ──────────────────────────────────────────────


class TestClassifyByAST:
    """Test _classify_test_by_ast."""

    def test_classify_small_unit_test(self, tmp_path) -> None:
        """A test with no external imports should be classified as small."""
        test_file = tmp_path / "test_simple.py"
        test_file.write_text("def test_add():\n    assert 1 + 1 == 2\n")
        result = _classify_test_by_ast(str(test_file))
        assert result["size"] == "small"

    def test_classify_medium_test(self, tmp_path) -> None:
        """A test importing sqlite3 should be classified as medium."""
        test_file = tmp_path / "test_db.py"
        test_file.write_text("import sqlite3\ndef test_db():\n    conn = sqlite3.connect(':memory:')\n")
        result = _classify_test_by_ast(str(test_file))
        assert result["size"] == "medium"

    def test_classify_large_test(self, tmp_path) -> None:
        """A test importing requests should be classified as large."""
        test_file = tmp_path / "test_api.py"
        test_file.write_text("import requests\ndef test_api():\n    requests.get('http://example.com')\n")
        result = _classify_test_by_ast(str(test_file))
        assert result["size"] == "large"

    def test_nonexistent_file(self) -> None:
        """Should handle missing file gracefully."""
        result = _classify_test_by_ast("/nonexistent/test.py")
        assert "error" in result.get("error", "").lower() or result["size"] == "unknown"

    def test_includes_indicators(self, tmp_path) -> None:
        """Result should include which indicators triggered the classification."""
        test_file = tmp_path / "test_net.py"
        test_file.write_text("import requests\nimport socket\ndef test_net():\n    pass\n")
        result = _classify_test_by_ast(str(test_file))
        assert "indicators" in result
        assert len(result["indicators"]) > 0


# ──────────────────────────────────────────────
# Test-to-code mapping
# ──────────────────────────────────────────────


class TestBuildASTMap:
    """Test _build_ast_test_map."""

    def test_maps_imports_to_source(self, tmp_path) -> None:
        """Should map test files to source files based on imports."""
        # Create source and test files
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "auth.py").write_text("def login(): pass\n")
        test_dir = tmp_path / "tests"
        test_dir.mkdir()
        (test_dir / "test_auth.py").write_text("from src.auth import login\ndef test_login():\n    login()\n")

        # Register in inventory (file_path, test_name, level, size, framework)
        _add_source_entry(str(test_dir / "test_auth.py"), "Python")
        _add_test_entry(str(test_dir / "test_auth.py"), "test_login", "unit", "small")
        _add_source_entry(str(src_dir / "auth.py"), "Python")

        result = _build_ast_test_map(str(tmp_path))
        assert "mapped" in result.lower() or "map" in result.lower()


# ──────────────────────────────────────────────
# Anti-pattern detection
# ──────────────────────────────────────────────


class TestAntiPatterns:
    """Test _detect_test_anti_patterns."""

    def test_detects_sleep(self, tmp_path) -> None:
        """Should detect time.sleep as a brittle pattern."""
        test_file = tmp_path / "test_slow.py"
        test_file.write_text("import time\ndef test_wait():\n    time.sleep(5)\n    assert True\n")
        result = _detect_test_anti_patterns(str(test_file))
        assert any("sleep" in p.get("pattern_type", "") or "sleep" in p.get("message", "").lower()
                   for p in result)

    def test_detects_real_http(self, tmp_path) -> None:
        """Should detect real HTTP calls as a brittle pattern."""
        test_file = tmp_path / "test_http.py"
        test_file.write_text("import requests\ndef test_api():\n    requests.get('http://example.com')\n")
        result = _detect_test_anti_patterns(str(test_file))
        assert any("http" in p.get("pattern_type", "") or "request" in p.get("message", "").lower()
                   for p in result)

    def test_clean_test_no_patterns(self, tmp_path) -> None:
        """A clean test should have no anti-patterns."""
        test_file = tmp_path / "test_clean.py"
        test_file.write_text("def test_add():\n    assert 1 + 1 == 2\n")
        result = _detect_test_anti_patterns(str(test_file))
        assert result == []

    def test_nonexistent_file(self) -> None:
        """Should handle missing file gracefully."""
        result = _detect_test_anti_patterns("/nonexistent/test.py")
        assert result == []


# ──────────────────────────────────────────────
# Semgrep rule scanning
# ──────────────────────────────────────────────


class TestSemgrepRules:
    """Test _run_semgrep_rules and rule file infrastructure."""

    def test_rules_dir_exists(self) -> None:
        """Bundled rules directory should exist."""
        rules_dir = _get_rules_dir()
        assert rules_dir.exists()

    def test_python_rules_file_exists(self) -> None:
        """Python anti-pattern rules file should be bundled."""
        rules_dir = _get_rules_dir()
        assert (rules_dir / "python_test_anti_patterns.yml").exists()

    def test_js_rules_file_exists(self) -> None:
        """JS/TS anti-pattern rules file should be bundled."""
        rules_dir = _get_rules_dir()
        assert (rules_dir / "js_test_anti_patterns.yml").exists()

    def test_unsupported_language(self) -> None:
        """Should return error for unsupported language."""
        result = _run_semgrep_rules(".", "rust")
        assert "unsupported" in result.lower() or "error" in result.lower()

    @patch("shutil.which", return_value=None)
    def test_semgrep_not_installed(self, mock_which: MagicMock) -> None:
        """Should return install instructions when semgrep not found."""
        result = _run_semgrep_rules(".", "python")
        assert "not found" in result.lower() or "install" in result.lower()

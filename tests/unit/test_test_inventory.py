"""Tests for lacuna_mcp_server.tools.test_inventory.

Covers the 7 MCP tools: run_inventory_scan, add_test_entry, add_source_entry,
list_test_entries, list_source_entries, get_inventory_summary, clear_inventory.
"""

from pathlib import Path

from lacuna_mcp_server.models.inventory_models import TestLevel
from lacuna_mcp_server.tools.test_inventory import (
    _add_source_entry,
    _add_test_entry,
    _clear_inventory,
    _get_inventory_summary,
    _list_source_entries,
    _list_test_entries,
    _run_inventory_scan,
    _source_entries,
    _test_entries,
)

# ──────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────



def _make_python_project(tmp_path: Path) -> Path:
    """Create a minimal Python project structure for scan tests.

    Creates src/ with .py files and tests/unit/ with test_*.py files,
    plus a conftest.py and a CI workflow file.
    """
    # Source files
    src = tmp_path / "src"
    src.mkdir()
    (src / "app.py").write_text("def main(): pass")
    (src / "utils.py").write_text("def helper(): pass")

    # Test files
    tests = tmp_path / "tests"
    tests.mkdir()
    unit = tests / "unit"
    unit.mkdir()
    (unit / "test_app.py").write_text("def test_main(): pass")
    (unit / "test_utils.py").write_text("def test_helper(): pass")

    integration = tests / "integration"
    integration.mkdir()
    (integration / "test_api.py").write_text("def test_api(): pass")

    # CI
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text("name: CI")

    # Coverage artifact
    (tmp_path / "coverage.xml").write_text("<coverage/>")

    return tmp_path


# ──────────────────────────────────────────────
# run_inventory_scan
# ──────────────────────────────────────────────


class TestRunInventoryScan:
    """Tests for _run_inventory_scan()."""

    def test_discovers_source_files(self, tmp_path: Path) -> None:
        """Should find .py files in src/ as source entries."""
        proj = _make_python_project(tmp_path)
        result = _run_inventory_scan(str(proj))
        assert len(_source_entries) >= 2
        assert isinstance(result, str)

    def test_discovers_test_files(self, tmp_path: Path) -> None:
        """Should find test_*.py files as test entries."""
        proj = _make_python_project(tmp_path)
        _run_inventory_scan(str(proj))
        assert len(_test_entries) >= 3

    def test_classifies_unit_tests(self, tmp_path: Path) -> None:
        """Tests in unit/ directory should be classified as UNIT level."""
        proj = _make_python_project(tmp_path)
        _run_inventory_scan(str(proj))
        unit_tests = [t for t in _test_entries.values() if t.level == TestLevel.UNIT]
        assert len(unit_tests) >= 2

    def test_classifies_integration_tests(self, tmp_path: Path) -> None:
        """Tests in integration/ directory should be classified as INTEGRATION."""
        proj = _make_python_project(tmp_path)
        _run_inventory_scan(str(proj))
        int_tests = [t for t in _test_entries.values() if t.level == TestLevel.INTEGRATION]
        assert len(int_tests) >= 1

    def test_discovers_ci_files(self, tmp_path: Path) -> None:
        """Should find CI configuration files."""
        proj = _make_python_project(tmp_path)
        _run_inventory_scan(str(proj))
        summary = _get_inventory_summary()
        assert "ci.yml" in summary or ".github" in summary

    def test_discovers_coverage_artifacts(self, tmp_path: Path) -> None:
        """Should find coverage report files."""
        proj = _make_python_project(tmp_path)
        _run_inventory_scan(str(proj))
        summary = _get_inventory_summary()
        assert "coverage" in summary.lower()

    def test_handles_empty_directory(self, tmp_path: Path) -> None:
        """Should handle empty directories without error."""
        result = _run_inventory_scan(str(tmp_path))
        assert isinstance(result, str)
        assert len(_test_entries) == 0
        assert len(_source_entries) == 0

    def test_returns_markdown_summary(self, tmp_path: Path) -> None:
        """Should return a markdown-formatted scan summary."""
        proj = _make_python_project(tmp_path)
        result = _run_inventory_scan(str(proj))
        assert "#" in result


# ──────────────────────────────────────────────
# add_test_entry / add_source_entry
# ──────────────────────────────────────────────


class TestAddEntries:
    """Tests for manual entry addition."""

    def test_add_test_entry(self) -> None:
        """Should add a test entry and return confirmation with ID."""
        result = _add_test_entry(
            file_path="tests/test_new.py",
            test_name="test_new",
            level="unit",
            size="small",
        )
        assert isinstance(result, str)
        assert len(_test_entries) == 1

    def test_add_test_entry_generates_id(self) -> None:
        """Should generate a stable T-NNN ID."""
        _add_test_entry("tests/a.py", "test_a", "unit", "small")
        entry = list(_test_entries.values())[0]
        assert entry.id.startswith("T-")

    def test_add_source_entry(self) -> None:
        """Should add a source entry and return confirmation."""
        result = _add_source_entry(
            file_path="src/new.py",
            language="Python",
            line_count=100,
        )
        assert isinstance(result, str)
        assert len(_source_entries) == 1

    def test_add_source_entry_generates_id(self) -> None:
        """Should generate a stable S-NNN ID."""
        _add_source_entry("src/a.py", "Python")
        entry = list(_source_entries.values())[0]
        assert entry.id.startswith("S-")


# ──────────────────────────────────────────────
# list_test_entries / list_source_entries
# ──────────────────────────────────────────────


class TestListEntries:
    """Tests for listing and filtering entries."""

    def test_list_test_entries_empty(self) -> None:
        """Should return a message when no entries exist."""
        result = _list_test_entries()
        assert isinstance(result, str)

    def test_list_test_entries_with_data(self) -> None:
        """Should list added entries."""
        _add_test_entry("tests/test_a.py", "test_a", "unit", "small")
        result = _list_test_entries()
        assert "test_a" in result

    def test_list_test_entries_filter_by_level(self) -> None:
        """Should filter by test level."""
        _add_test_entry("tests/test_a.py", "test_a", "unit", "small")
        _add_test_entry("tests/test_b.py", "test_b", "integration", "medium")
        result = _list_test_entries(level="unit")
        assert "test_a" in result
        assert "test_b" not in result

    def test_list_source_entries_empty(self) -> None:
        result = _list_source_entries()
        assert isinstance(result, str)

    def test_list_source_entries_with_data(self) -> None:
        _add_source_entry("src/app.py", "Python")
        result = _list_source_entries()
        assert "app.py" in result

    def test_list_source_entries_filter_by_language(self) -> None:
        _add_source_entry("src/app.py", "Python")
        _add_source_entry("src/index.js", "JavaScript")
        result = _list_source_entries(language="Python")
        assert "app.py" in result
        assert "index.js" not in result


# ──────────────────────────────────────────────
# get_inventory_summary / clear_inventory
# ──────────────────────────────────────────────


class TestSummaryAndClear:
    """Tests for summary and clear operations."""

    def test_summary_returns_markdown(self) -> None:
        result = _get_inventory_summary()
        assert isinstance(result, str)

    def test_summary_reflects_entries(self) -> None:
        _add_test_entry("tests/test_a.py", "test_a", "unit", "small")
        _add_source_entry("src/app.py", "Python")
        result = _get_inventory_summary()
        assert "1" in result  # At least shows counts

    def test_clear_resets_everything(self) -> None:
        _add_test_entry("tests/test_a.py", "test_a", "unit", "small")
        _add_source_entry("src/app.py", "Python")
        _clear_inventory()
        assert len(_test_entries) == 0
        assert len(_source_entries) == 0

    def test_clear_returns_confirmation(self) -> None:
        result = _clear_inventory()
        assert isinstance(result, str)


# ──────────────────────────────────────────────
# LCN-9 item 11: a test_*.py name alone does not make a test
# ──────────────────────────────────────────────


class TestTestFileNeedsFolderOrTestFunction:
    """Source files named test_*.py (tools/test_inventory.py) stay source."""

    def _scan(self, tmp_path, files: dict[str, str]) -> tuple[set[str], set[str]]:
        from lacuna_mcp_server.tools.test_inventory import _run_inventory_scan, _source_entries, _test_entries

        for rel, text in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        _run_inventory_scan(str(tmp_path))
        return ({e.file_path for e in _test_entries.values()}, {e.file_path for e in _source_entries.values()})

    def test_source_named_test_star_is_source(self, tmp_path) -> None:
        tests, sources = self._scan(tmp_path, {"pkg/tools/test_inventory.py": "def scan():\n    return 1\n"})
        assert "pkg/tools/test_inventory.py" in sources
        assert tests == set()

    def test_file_in_tests_folder_is_test(self, tmp_path) -> None:
        tests, _ = self._scan(tmp_path, {"tests/test_helpers.py": "import os\n"})
        assert tests == {"tests/test_helpers.py"}

    def test_file_with_test_function_is_test(self, tmp_path) -> None:
        tests, _ = self._scan(tmp_path, {"pkg/test_add.py": "def test_add():\n    assert 1 + 1 == 2\n"})
        assert tests == {"pkg/test_add.py"}

    def test_js_spec_outside_test_folder_needs_a_test_call(self, tmp_path) -> None:
        files = {"src/a.test.ts": "it('adds', () => { expect(1).toBe(1) })\n", "src/b.test.ts": "export const x = 1\n"}
        tests, sources = self._scan(tmp_path, files)
        assert tests == {"src/a.test.ts"}
        assert "src/b.test.ts" in sources

    def test_test_words_in_comments_or_strings_do_not_count(self, tmp_path) -> None:
        """Dogfood (LCN-9): a `#[test]` comment or a generated `describe(` string is not a test."""
        files = {
            "pkg/tools/test_inventory.py": "# Rust `#[test]` or JS `it(` calls\ndef scan():\n    return 1\n",
            "pkg/utils/test_skeleton.py": 'TEMPLATE = (\n    f"describe(x, () => {{\\n"\n)\n',
        }
        tests, sources = self._scan(tmp_path, files)
        assert tests == set()
        assert set(files) <= sources

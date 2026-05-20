"""Tests for lacuna_mcp_server.models.coverage_models.

Covers: FileCoverage creation, defaults, field validation.
"""

from lacuna_mcp_server.models.coverage_models import FileCoverage


class TestFileCoverage:
    """Test FileCoverage dataclass."""

    def test_creation_with_required_fields(self) -> None:
        """Should create with just file_path and line_rate."""
        fc = FileCoverage(file_path="src/auth.py", line_rate=0.85)
        assert fc.file_path == "src/auth.py"
        assert fc.line_rate == 0.85

    def test_branch_rate_default(self) -> None:
        """Branch rate should default to -1.0 (unavailable)."""
        fc = FileCoverage(file_path="src/a.py", line_rate=0.5)
        assert fc.branch_rate == -1.0

    def test_line_counts_default_zero(self) -> None:
        """Line count fields should default to 0."""
        fc = FileCoverage(file_path="src/a.py", line_rate=0.5)
        assert fc.lines_covered == 0
        assert fc.lines_total == 0

    def test_full_construction(self) -> None:
        """Should accept all fields."""
        fc = FileCoverage(
            file_path="src/db.py",
            line_rate=0.92,
            branch_rate=0.75,
            lines_covered=46,
            lines_total=50,
            branches_covered=15,
            branches_total=20,
        )
        assert fc.branch_rate == 0.75
        assert fc.lines_covered == 46
        assert fc.branches_total == 20

    def test_zero_coverage(self) -> None:
        """Should handle 0% coverage."""
        fc = FileCoverage(file_path="src/new.py", line_rate=0.0)
        assert fc.line_rate == 0.0

    def test_full_coverage(self) -> None:
        """Should handle 100% coverage."""
        fc = FileCoverage(file_path="src/simple.py", line_rate=1.0, branch_rate=1.0)
        assert fc.line_rate == 1.0
        assert fc.branch_rate == 1.0

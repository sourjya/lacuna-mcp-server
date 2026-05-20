"""Tests for lacuna_mcp_server.utils.finding_store.

Covers: add, get, delete, clear, count, ID generation, invalid inputs.
"""

import pytest

from lacuna_mcp_server.utils.finding_store import FindingStore


class TestFindingStore:
    """Test FindingStore CRUD operations."""

    def test_add_returns_id(self) -> None:
        """Add should return a prefixed ID."""
        store = FindingStore("TEST")
        fid = store.add("unit", "title", "summary", "missing")
        assert fid == "TEST-001"

    def test_add_increments_id(self) -> None:
        """Sequential adds should produce incrementing IDs."""
        store = FindingStore("X")
        assert store.add("unit", "t1", "s1", "missing") == "X-001"
        assert store.add("unit", "t2", "s2", "weak") == "X-002"

    def test_get_existing(self) -> None:
        """Get should return the Finding object."""
        store = FindingStore("F")
        fid = store.add("unit", "title", "summary", "missing", risk=3)
        finding = store.get(fid)
        assert finding is not None
        assert finding.title == "title"
        assert finding.risk == 3

    def test_get_nonexistent(self) -> None:
        """Get should return None for unknown ID."""
        store = FindingStore("F")
        assert store.get("F-999") is None

    def test_delete_existing(self) -> None:
        """Delete should remove the finding and return True."""
        store = FindingStore("D")
        fid = store.add("unit", "title", "summary", "missing")
        assert store.delete(fid) is True
        assert store.get(fid) is None

    def test_delete_nonexistent(self) -> None:
        """Delete should return False for unknown ID."""
        store = FindingStore("D")
        assert store.delete("D-999") is False

    def test_count(self) -> None:
        """Count should reflect number of findings."""
        store = FindingStore("C")
        assert store.count == 0
        store.add("unit", "t1", "s1", "missing")
        assert store.count == 1
        store.add("unit", "t2", "s2", "weak")
        assert store.count == 2

    def test_clear(self) -> None:
        """Clear should remove all findings and reset IDs."""
        store = FindingStore("CL")
        store.add("unit", "t1", "s1", "missing")
        store.add("unit", "t2", "s2", "weak")
        store.clear()
        assert store.count == 0
        # ID should reset
        assert store.add("unit", "t3", "s3", "missing") == "CL-001"

    def test_findings_property(self) -> None:
        """Findings property should expose the internal dict."""
        store = FindingStore("P")
        store.add("unit", "title", "summary", "missing")
        assert len(store.findings) == 1
        assert "P-001" in store.findings

    def test_invalid_category_raises(self) -> None:
        """Invalid category should raise ValueError."""
        store = FindingStore("E")
        with pytest.raises(ValueError):
            store.add("invalid_category", "title", "summary", "missing")

    def test_invalid_gap_type_raises(self) -> None:
        """Invalid gap_type should raise ValueError."""
        store = FindingStore("E")
        with pytest.raises(ValueError):
            store.add("unit", "title", "summary", "invalid_gap")

    def test_evidence_files_stored(self) -> None:
        """Evidence files should be stored on the finding."""
        store = FindingStore("EV")
        fid = store.add("unit", "title", "summary", "missing", evidence_files=["src/auth.py"])
        finding = store.get(fid)
        assert "src/auth.py" in finding.evidence.files

"""Tests for lacuna_mcp_server.utils.id_generator.

Covers: sequential generation, prefix formatting, zero-padding, reset behavior.
"""

from lacuna_mcp_server.utils.id_generator import SequentialIdGenerator


class TestSequentialIdGenerator:
    """Test SequentialIdGenerator."""

    def test_first_id(self) -> None:
        """First ID should be prefix-001."""
        gen = SequentialIdGenerator("TG")
        assert gen.next() == "TG-001"

    def test_sequential(self) -> None:
        """IDs should increment sequentially."""
        gen = SequentialIdGenerator("DC")
        assert gen.next() == "DC-001"
        assert gen.next() == "DC-002"
        assert gen.next() == "DC-003"

    def test_zero_padding(self) -> None:
        """IDs should be zero-padded to 3 digits."""
        gen = SequentialIdGenerator("X")
        for _ in range(99):
            gen.next()
        assert gen.next() == "X-100"

    def test_reset(self) -> None:
        """Reset should restart counter at 1."""
        gen = SequentialIdGenerator("CI")
        gen.next()
        gen.next()
        gen.reset()
        assert gen.next() == "CI-001"

    def test_different_prefixes_independent(self) -> None:
        """Different instances should have independent counters."""
        gen_a = SequentialIdGenerator("A")
        gen_b = SequentialIdGenerator("B")
        gen_a.next()
        gen_a.next()
        assert gen_b.next() == "B-001"

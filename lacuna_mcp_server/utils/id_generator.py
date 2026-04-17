"""Sequential ID generator for stable, prefixed identifiers.

Provides a reusable ID generator used by all modules that need
sequential IDs (TG-001, DC-001, CI-001, T-001, S-001). Replaces
5 identical copy-pasted implementations across the codebase.

See also: code-review-2026-04-17.md finding F-01
"""


class SequentialIdGenerator:
    """Generates sequential IDs with a configurable prefix.

    Each instance maintains its own counter. IDs are zero-padded
    to 3 digits (e.g. TG-001, TG-002). The counter resets to 1
    on reset().

    Used by: gap_detector (TG-), deep_checks (DC-), ci_auditor (CI-),
    test_inventory (T-, S-).
    """

    def __init__(self, prefix: str) -> None:
        self._prefix = prefix
        self._counter = 1

    def next(self) -> str:
        """Generate the next sequential ID.

        Returns:
            ID string like "TG-001".

        Side effects:
            Increments the internal counter.
        """
        fid = f"{self._prefix}-{self._counter:03d}"
        self._counter += 1
        return fid

    def reset(self) -> None:
        """Reset the counter to 1.

        Called by clear functions to restart ID numbering.
        """
        self._counter = 1

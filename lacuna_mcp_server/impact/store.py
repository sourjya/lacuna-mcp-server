"""Read and write `.lacuna/impact.json` (LCN-10, ADR-001 decision 3).

Architecture role: the one place that knows the impact file's name, shape
and on-disk format, shared by the draft command, the guided setup and the
ranking engine. Output is sorted and has no timestamps, so drafting twice
on one commit gives a byte-identical file (a ticket requirement).

File shape (schema 1.0, independent of findings.json's schema):
    {"schema_version": "1.0", "areas": [{"path": "src/billing/**",
     "impact": 5, "source": "drafted"|"confirmed", "because": [...],
     "evidence": [...], "answer"?: str, "reason"?: str}]}
"""

from __future__ import annotations

import json
from pathlib import Path

from lacuna_mcp_server.scan import _atomic_write_text

IMPACT_FILENAME = "impact.json"
# The impact file has its own version: it is a separate document from
# findings.json and changes on its own schedule.
IMPACT_SCHEMA_VERSION = "1.0"
# Area sources. "drafted" came from code heuristics; "confirmed" carries a
# person's recorded answer. Only "confirmed" lifts the "impact assumed" mark.
SOURCE_DRAFTED = "drafted"
SOURCE_CONFIRMED = "confirmed"


def impact_path(root: Path) -> Path:
    """Return the path of the impact file under a repo root."""
    return root / ".lacuna" / IMPACT_FILENAME


def load_impact(root: Path) -> dict | None:
    """Load the impact file, or return None when it is missing.

    Raises:
        ValueError: when the file exists but is not an object with an
            `areas` list. A broken file is a person's edit gone wrong and
            must be fixed, not silently replaced by the draft.
    """
    path = impact_path(root)
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or not isinstance(data.get("areas"), list):
        raise ValueError(f"{path} must be an object with an 'areas' list")
    return data


def save_impact(root: Path, areas: list[dict]) -> Path:
    """Write the impact file deterministically and return its path.

    Areas are sorted by path so the order never depends on how they were
    built. Side effects: creates `.lacuna/` and rewrites the file atomically.
    """
    path = impact_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"schema_version": IMPACT_SCHEMA_VERSION, "areas": sorted(areas, key=lambda a: a["path"])}
    _atomic_write_text(path, json.dumps(document, indent=2, sort_keys=True) + "\n")
    return path

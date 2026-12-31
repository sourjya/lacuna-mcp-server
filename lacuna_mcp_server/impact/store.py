"""Read and write `.lacuna/impact.json` (LCN-10, LCN-21, spec 4.5).

Architecture role: the one place that knows the impact file's name, shape
and on-disk format. The rater (`rate.py`) reads its entries; the review
screen (`review.py`) writes them. The scan may import this module (spec
4.10), so it does no network, database or model work.

Schema 2.0 (spec 4.5, current):
    {"schema_version": "2.0", "entries": [{"path": "src/billing/**" | file,
     "level": 1-5, "source": "confirmed"|"model", "answer": 1-5|null,
     "reason": str, "cites": [...], "blob": git blob id|null}]}

Which entry wins for a file: an exact file entry beats a `/**` entry, a
longer `/**` path beats a shorter one, `confirmed` beats `model`. A `model`
entry only raises, and is ignored once the file's blob changes.

Schema 1.0 (legacy areas, written by `impact init` / `guided.py` until
phase 4, LCN-25): `{"schema_version": "1.0", "areas": [...]}`. The two
flows share one path, so each side guards the other: the legacy reader
treats a 2.0 file as absent, the legacy writer refuses to overwrite one,
and the first 2.0 write carries the 1.0 file's confirmed areas over so a
person's answers are never lost.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath

from lacuna_mcp_server.scan import _atomic_write_text

IMPACT_FILENAME = "impact.json"

# ──────────────────────────────────────────────
# Schema 2.0: entries (spec 4.5)
# ──────────────────────────────────────────────

ENTRIES_SCHEMA_VERSION = "2.0"
# Where an entry came from. `confirmed`: a person set it. `model`: an
# agent's label that survived the challenge in spec 4.7, not yet confirmed.
SOURCE_MODEL = "model"
SOURCE_CONFIRMED = "confirmed"
# A `/**` entry covers every file under its folder.
DIR_SUFFIX = "/**"
# Written key order: the order the spec shows, so diffs read the same way.
ENTRY_KEYS = ("path", "level", "source", "answer", "reason", "cites", "blob")

# ──────────────────────────────────────────────
# Schema 1.0: legacy areas (removed in phase 4)
# ──────────────────────────────────────────────

# The legacy impact file's version, independent of findings.json's schema.
IMPACT_SCHEMA_VERSION = "1.0"
# Legacy area source: "drafted" came from code heuristics.
SOURCE_DRAFTED = "drafted"


def impact_path(root: Path) -> Path:
    """Return the path of the impact file under a repo root."""
    return root / ".lacuna" / IMPACT_FILENAME


def _read_json(root: Path) -> object | None:
    """The parsed impact file, or None when it is missing.

    Raises:
        ValueError: the file is not valid JSON (the CLI exits 2).
    """
    path = impact_path(root)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"impact.json: not valid JSON ({exc.msg} at line {exc.lineno})") from exc


def _is_schema_two(data: object) -> bool:
    """Whether parsed impact file data is schema 2.0."""
    return isinstance(data, dict) and data.get("schema_version") == ENTRIES_SCHEMA_VERSION


def git_blob_id(path: Path) -> str:
    """The git blob id of a file, computed as `git hash-object` does.

    Computed in-process so rating needs no git binary and no subprocess.
    """
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's own id scheme


def load_entries(root: Path) -> list[dict]:
    """The `entries` of the impact file when it is schema 2.0, else [].

    A schema 1.0 (area) file belongs to the legacy flow and is skipped.

    Raises:
        ValueError: when a schema 2.0 file is not valid (the CLI exits 2).
    """
    data = _read_json(root)
    if not _is_schema_two(data):
        return []
    entries = data.get("entries")
    if not isinstance(entries, list):
        raise ValueError("impact.json: 'entries' must be a list")
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise ValueError(f"impact.json: entry {entry!r} needs a string 'path'")
        level = entry.get("level")
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 5:
            raise ValueError(f"impact.json: entry {entry['path']!r} 'level' must be 1 to 5")
        if entry.get("source") not in (SOURCE_MODEL, SOURCE_CONFIRMED):
            raise ValueError(f"impact.json: entry {entry['path']!r} 'source' must be model or confirmed")
    return entries


def covers(entry_path: str, rel_path: str) -> bool:
    """Whether an entry path names this file, or a folder above it via `/**`."""
    if entry_path.endswith(DIR_SUFFIX):
        folder = entry_path[: -len(DIR_SUFFIX)]
        return PurePosixPath(rel_path).is_relative_to(folder) if folder else True
    return entry_path == rel_path


def winning_entry(root: Path, rel_path: str, rules_level: int, entries: list[dict]) -> dict | None:
    """The entry that sets this file's level, or None when none applies.

    Args:
        root: Repo root, to read the file's blob for `model` entries.
        rel_path: POSIX path of the file, relative to `root`.
        rules_level: The level the rules give the file (spec 4.3 steps 1-4).
        entries: The impact file's entries (`load_entries`).

    A `model` entry is skipped when it does not raise `rules_level` or when
    its blob is not the file's current blob, so a model can never lower a
    level or ride on stale code (spec R-11, T-26, T-27). `confirmed`
    entries always apply, even with an old blob; the review screen marks
    those files "changed since confirmed".
    """
    blob: str | None = None
    usable: list[dict] = []
    for entry in entries:
        if not covers(entry["path"], rel_path):
            continue
        if entry["source"] == SOURCE_MODEL:
            if entry["level"] <= rules_level:
                continue
            if blob is None:
                blob = git_blob_id(root / rel_path)
            if entry.get("blob") != blob:
                continue
        usable.append(entry)
    if not usable:
        return None

    def rank(entry: dict) -> tuple[int, int, int]:
        exact = not entry["path"].endswith(DIR_SUFFIX)
        return (int(exact), len(entry["path"]), int(entry["source"] == SOURCE_CONFIRMED))

    return max(usable, key=rank)


def save_entries(root: Path, entries: list[dict]) -> Path:
    """Write a schema 2.0 impact file and return its path.

    Entries are sorted by path, written with a 2-space indent and the
    spec's key order, and the file ends with a newline (spec 4.5), so the
    same entries always give the same bytes.

    Side effects: creates `.lacuna/` and rewrites the file atomically.
    """
    path = impact_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = [{key: entry.get(key) for key in ENTRY_KEYS} for entry in sorted(entries, key=lambda e: e["path"])]
    document = {"schema_version": ENTRIES_SCHEMA_VERSION, "entries": ordered}
    _atomic_write_text(path, json.dumps(document, indent=2) + "\n")
    return path


def _legacy_confirmed_entries(data: object) -> list[dict]:
    """Confirmed areas of a schema 1.0 file, as schema 2.0 entries.

    Justification: the review screen replaces `impact init`; a person who
    answered the old questions must not lose those answers on the first
    review write. The old text answer has no 1-5 id, so `answer` is null.
    """
    if not isinstance(data, dict) or not isinstance(data.get("areas"), list):
        return []
    return [
        {
            "path": area["path"],
            "level": int(area["impact"]),
            "source": SOURCE_CONFIRMED,
            "answer": None,
            "reason": area.get("reason", ""),
            "cites": [],
            "blob": None,
        }
        for area in data["areas"]
        if isinstance(area, dict) and area.get("source") == SOURCE_CONFIRMED
    ]


def upsert_entries(root: Path, new_entries: list[dict]) -> Path:
    """Add entries to the impact file, replacing any with the same path.

    A schema 1.0 file is converted on this first write: its confirmed
    areas become confirmed entries and its drafted areas are dropped
    (the rules now rate files directly).

    Raises:
        ValueError: the current file is broken.

    Side effects: rewrites `.lacuna/impact.json`.
    """
    data = _read_json(root)
    current = load_entries(root) if _is_schema_two(data) else _legacy_confirmed_entries(data)
    replaced = {entry["path"] for entry in new_entries}
    return save_entries(root, [e for e in current if e["path"] not in replaced] + list(new_entries))


# ──────────────────────────────────────────────
# Schema 1.0 reader and writer (legacy `impact init`)
# ──────────────────────────────────────────────


def load_impact(root: Path) -> dict | None:
    """Load a legacy schema 1.0 impact file, or return None when it is missing.

    A schema 2.0 file also returns None: to the legacy flow it holds no
    areas, and the rater reads it through `load_entries` instead.

    Raises:
        ValueError: when the file exists but is not an object with an
            `areas` list. A broken file is a person's edit gone wrong and
            must be fixed, not silently replaced by the draft.
    """
    data = _read_json(root)
    if data is None or _is_schema_two(data):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("areas"), list):
        raise ValueError(f"{impact_path(root)} must be an object with an 'areas' list")
    return data


def save_impact(root: Path, areas: list[dict]) -> Path:
    """Write the legacy schema 1.0 impact file deterministically and return its path.

    Areas are sorted by path so the order never depends on how they were
    built. Side effects: creates `.lacuna/` and rewrites the file atomically.

    Raises:
        ValueError: the file is already schema 2.0. Overwriting it would
            drop answers given in `lacuna impact review`.
    """
    path = impact_path(root)
    if _is_schema_two(_read_json(root)):
        raise ValueError(f"{path} is schema 2.0; use `lacuna impact review` to change it")
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"schema_version": IMPACT_SCHEMA_VERSION, "areas": sorted(areas, key=lambda a: a["path"])}
    _atomic_write_text(path, json.dumps(document, indent=2, sort_keys=True) + "\n")
    return path

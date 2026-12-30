"""`lacuna init`: one-command project bootstrap for Lacuna.

Architecture role:
    Called by cli.py beside `lacuna scan`. It prepares a repo so the first
    scan, CI gate and editor hook find the files they expect:

    - `.lacuna/findings.json`  empty findings document (scan contract v1.0)
    - `.lacuna/baseline.json`  empty accepted-fingerprint list
    - `.lacuna/config.json`    starter config (tool profile "core")
    - `.lacuna/index.json`     empty run index (one row per full scan)
    - `.lacuna/runs/`          timestamped copies of findings per full scan
    - a `.lacuna/` line in `.gitignore`, because the folder holds
      per-machine scan output that must not be committed

Key design decisions:
    - No prompts. Unlike interactive bootstrappers, init only writes files,
      so it is safe in scripts and CI images.
    - Idempotent. Every step checks first and is skipped when already done;
      an existing file is never overwritten, so a re-run cannot wipe real
      findings or a reviewed baseline. Files are created with mode "x" so
      the existence check and the create are one atomic call.
    - The schema_version is scan.SCHEMA_VERSION, so these files match what
      `lacuna scan` itself writes.
    - `.lacuna/runs/` and an empty `.lacuna/index.json` are created so the
      run history `lacuna scan` records has a home from the first run.

See also: scan.py for the findings and baseline formats.
"""

from __future__ import annotations

import json
from pathlib import Path

from lacuna_mcp_server.scan import RUNS_DIRNAME, SCHEMA_VERSION, empty_index

# The gitignore line init adds. Written with a trailing slash so git only
# ignores a directory of that name.
GITIGNORE_ENTRY = ".lacuna/"

# Lines that already ignore the folder at the repo root or anywhere below it.
# A match means init leaves .gitignore alone.
_EQUIVALENT_ENTRIES = {".lacuna", ".lacuna/", "/.lacuna", "/.lacuna/"}


def _starter_files() -> dict[str, dict[str, object]]:
    """Return the files init creates in `.lacuna/`, keyed by file name.

    The dicts are built fresh on each call so a caller can never mutate a
    shared default.
    """
    return {
        "findings.json": {"findings": [], "schema_version": SCHEMA_VERSION},
        "baseline.json": {"fingerprints": [], "schema_version": SCHEMA_VERSION},
        "config.json": {"schema_version": SCHEMA_VERSION, "tool_profile": "core"},
        "index.json": empty_index(),
    }


def _write_new(path: Path, document: dict[str, object]) -> bool:
    """Create path with document as JSON, unless the file already exists.

    Returns:
        True when the file was created, False when it already existed.

    Side effects: creates the file. Uses the same formatting as scan.py
    (indent 2, sorted keys, one trailing newline) so the files diff cleanly.
    """
    try:
        with path.open("x") as handle:
            handle.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
    except FileExistsError:
        return False
    return True


def _ensure_gitignore(root: Path) -> bool:
    """Make sure `.gitignore` in root ignores `.lacuna/`.

    Appends the entry, never rewrites existing lines. Creates the file
    when it does not exist. A commented-out entry does not count.

    Returns:
        True when the entry was added, False when it was already present.

    Side effects: creates or appends to root/.gitignore.
    """
    path = root / ".gitignore"
    existing = path.read_text() if path.exists() else ""
    if any(line.strip() in _EQUIVALENT_ENTRIES for line in existing.splitlines()):
        return False
    # Keep the new entry on its own line when the file lacks a final newline.
    prefix = "" if not existing or existing.endswith("\n") else "\n"
    with path.open("a") as handle:
        handle.write(f"{prefix}{GITIGNORE_ENTRY}\n")
    return True


def run_init(directory: str = ".") -> int:
    """Bootstrap a repo for Lacuna and print a summary box.

    Args:
        directory: Project root to initialise.

    Returns:
        0 on success. Errors raise instead, and cli.py maps them to exit 2.

    Raises:
        FileNotFoundError: if directory does not exist.
        OSError: if a file cannot be created or appended.

    Side effects: creates `.lacuna/` and its starter files, edits
    `.gitignore`, prints to stdout.
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"init directory not found: {directory}")

    created: list[str] = []
    skipped: list[str] = []

    lacuna_dir = root / ".lacuna"
    if lacuna_dir.is_dir():
        skipped.append(".lacuna/ already exists")
    else:
        lacuna_dir.mkdir()
        created.append("Created .lacuna/ directory")

    runs_dir = lacuna_dir / RUNS_DIRNAME
    if runs_dir.is_dir():
        skipped.append(f".lacuna/{RUNS_DIRNAME}/ already exists")
    else:
        runs_dir.mkdir()
        created.append(f"Created .lacuna/{RUNS_DIRNAME}/ directory")

    for name, document in _starter_files().items():
        if _write_new(lacuna_dir / name, document):
            created.append(f"Created .lacuna/{name}")
        else:
            skipped.append(f".lacuna/{name} already exists")

    if _ensure_gitignore(root):
        created.append(f"Added {GITIGNORE_ENTRY} to .gitignore")
    else:
        skipped.append(f".gitignore already ignores {GITIGNORE_ENTRY}")

    lines = ["┌  Lacuna initialized", "│"]
    lines += [f"◇  {item}" for item in created]
    lines += [f"◇  Skipped: {item}" for item in skipped]
    lines += ["│", "◇  Next: run `lacuna scan` to find testing gaps", "│", "└  Done"]
    print("\n".join(lines))
    return 0

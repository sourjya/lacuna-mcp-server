"""`lacuna watch`: re-run the scan whenever a file in the repo changes (LCN-13).

Architecture role: cli.py parses the flags and calls run_watch(), which
calls scan.run_scan() once at start and again after each change.

Design decision: polling, not inotify. Polling needs no new dependency and
works the same on Linux, macOS, Windows and WSL mounts, where inotify does
not see edits made from the Windows side. A snapshot is a dict of
path -> (mtime_ns, size); comparing two snapshots finds edits, new files and
deletions.
shortcut: a full tree walk each interval; move to watchdog if repos with
100k+ files make the walk slow.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable

from lacuna_mcp_server.scan import run_scan

DEFAULT_INTERVAL_SECONDS = 1.0
# Directories never watched: lacuna's own output (a scan writes findings and
# would re-trigger itself forever), VCS data, caches and dependency trees.
_SKIP_DIRS = frozenset(
    {
        ".lacuna",
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
    }
)


def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    """Return path -> (mtime_ns, size) for every watched file under root.

    Files that vanish between listing and stat are skipped, since an editor
    replacing a file on save can race the walk.
    """
    state: dict[str, tuple[int, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for name in filenames:
            path = os.path.join(dirpath, name)
            try:
                info = os.stat(path)
            except OSError:
                continue
            state[path] = (info.st_mtime_ns, info.st_size)
    return state


def _scan_once(directory: str, scan_kwargs: dict) -> int:
    """Run one scan, printing a tool error instead of stopping the watch."""
    try:
        return run_scan(directory=directory, **scan_kwargs)
    except Exception as exc:  # noqa: BLE001 - one bad scan must not end the watch; it is printed.
        print(f"lacuna watch: scan error: {exc}", file=sys.stderr)
        return 2


def run_watch(
    directory: str,
    scan_kwargs: dict,
    interval: float = DEFAULT_INTERVAL_SECONDS,
    max_cycles: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Scan now, then re-scan after each change until interrupted.

    Args:
        directory: Repo root to watch and scan.
        scan_kwargs: Extra run_scan arguments (format, filters, baseline...).
        interval: Seconds between snapshots; must be above zero.
        max_cycles: Stop after this many polls (tests); None runs forever.
        sleep: Sleep function, injectable so tests need no real waiting.

    Returns:
        0 when stopped by Ctrl-C or max_cycles. Scan exit codes are printed
        per run, not returned, because a watch is not a gate.

    Raises:
        FileNotFoundError: if directory does not exist.
        ValueError: if interval is not above zero.
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"watch directory not found: {directory}")
    if interval <= 0:
        raise ValueError("interval must be above zero")
    print(f"lacuna watch: watching {root} every {interval}s (Ctrl-C stops)", file=sys.stderr)
    _scan_once(directory, scan_kwargs)
    before = snapshot(root)
    cycles = 0
    try:
        while max_cycles is None or cycles < max_cycles:
            sleep(interval)
            cycles += 1
            after = snapshot(root)
            if after != before:
                # Taken before the scan, so an edit made while it runs still
                # differs from `before` next cycle and triggers another scan.
                before = after
                print("lacuna watch: change seen, scanning", file=sys.stderr)
                _scan_once(directory, scan_kwargs)
    except KeyboardInterrupt:
        print("lacuna watch: stopped", file=sys.stderr)
    return 0

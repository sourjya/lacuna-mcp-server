"""`lacuna pseudo-test`: the opt-in pseudo-tested check (LCN-14, ADR-001 step 8b).

A function is pseudo-tested when tests run its code but none of them fails
if its body is replaced by a bare `return <value>`. That is extreme
mutation testing: one mutant per function, no mutation tool needed. It
proves weak assertions instead of guessing them (rule `lacuna-pseudo-tested`,
pillars R and T in rules/registry.json).

Why a separate command and not part of `lacuna scan`: it edits the user's
source files and runs their tests, so it never runs unless asked (agreed
with the conductor on 2026-12-30; see the LCN-14 ticket).

Flow:
1. Restore any backup left by a run that was killed (SIGKILL, power loss).
2. Refuse to start on a dirty git tree (tracked changes), so a restore can
   never mix with the user's own uncommitted edits.
3. Read coverage.py JSON with per-test contexts (`--cov-context=test`, then
   `coverage json --show-contexts`). Without contexts, stop: there is no
   safe way to pick the tests for a function.
4. Pick functions: those overlapping lines changed since REF (default
   HEAD~1), or every covered function with --all.
5. For each function: back the file up, write the emptied body, run only
   the covering tests with a timeout, restore, check the file's hash.

Crash safety: SourceGuard keeps the original bytes in memory and on disk
under `.lacuna/pseudo-test-backup/`, restores them in `finally`, and SIGTERM
is turned into an exception so `finally` runs. Only SIGKILL skips it; step 1
covers that on the next run.

Prototype: docs/research/evidence/pseudo_tested.py.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from lacuna_mcp_server.utils.fingerprint import compute_fingerprint, normalize_repo_path

RULE_ID = "lacuna-pseudo-tested"
DEFAULT_COVERAGE_FILE = "coverage.json"
DEFAULT_CHANGED_REF = "HEAD~1"
# Seconds each covering-test run may take before it is stopped. The tests
# for one function are a handful; 60s leaves room for slow fixtures.
DEFAULT_TIMEOUT_SECONDS = 60.0
BACKUP_DIRNAME = "pseudo-test-backup"
# Exit code for an interrupted run (128 + SIGINT), the shell convention.
INTERRUPTED_EXIT = 130
_HOW_TO_GET_CONTEXTS = (
    "run `pytest --cov --cov-context=test` then `coverage json --show-contexts` to write coverage.json"
)
# Rule text lives once, in rules/registry.json (LCN-11), like every rule.
_RULE = next(
    rule
    for rule in json.loads((Path(__file__).parent / "rules" / "registry.json").read_text(encoding="utf-8"))["rules"]
    if rule["id"] == RULE_ID
)
WHY = _RULE["why"]
FIX = _RULE["fix"]

# Return values tried per return annotation, like the prototype. Every value
# must leave the tests green for the function to count as pseudo-tested.
_VALUES_BY_RETURN = {
    "str": ["''", "'x'"],
    "bool": ["True", "False"],
    "int": ["0", "1"],
    "float": ["0.0", "1.0"],
    "None": ["None"],
}

# ──────────────────────────────────────────────
# Data
# ──────────────────────────────────────────────


@dataclass
class Target:
    """One function to check.

    Attributes:
        path: Repo-relative POSIX path of the source file.
        name: Qualified name, e.g. `Class.method` or `func`.
        line: Line of the `def`.
        body_start: First body line after any docstring (1-based).
        end: Last line of the function (1-based).
        indent: Indentation of the body, reused for the replacement line.
        values: Return expressions to try.
        tests: Pytest node IDs whose context covers the body.
    """

    path: str
    name: str
    line: int
    body_start: int
    end: int
    indent: str
    values: list[str]
    tests: list[str] = field(default_factory=list)


class _Terminated(BaseException):
    """Raised from the SIGTERM handler so `finally` blocks restore files."""


# ──────────────────────────────────────────────
# Safe source editing
# ──────────────────────────────────────────────


def _sha256(data: bytes) -> str:
    """Return the hex SHA-256 of data."""
    return hashlib.sha256(data).hexdigest()


class SourceGuard:
    """Context manager that guarantees a source file is put back as it was.

    Why a class: the original bytes, their hash and the on-disk backup must
    live together for the whole edit, and `with` gives a restore on every
    exit path (normal, exception, KeyboardInterrupt, _Terminated).

    The backup file is written before any edit and removed only after the
    restored file's hash matches. If the hash does not match, the backup is
    kept and RuntimeError is raised, so nothing is lost.
    """

    def __init__(self, path: Path, backup: Path) -> None:
        self.path = path  # the source file being edited
        self.backup = backup  # its copy under .lacuna/pseudo-test-backup/
        self.original = b""  # bytes read on enter; written back on exit
        self.digest = ""  # SHA-256 of the bytes on enter

    def __enter__(self) -> SourceGuard:
        self.original = self.path.read_bytes()
        self.digest = _sha256(self.original)
        self.backup.parent.mkdir(parents=True, exist_ok=True)
        self.backup.write_bytes(self.original)
        return self

    def __exit__(self, *_exc: object) -> None:
        self.path.write_bytes(self.original)
        if _sha256(self.path.read_bytes()) != self.digest:
            raise RuntimeError(f"{self.path} hash differs after restore; the original is kept at {self.backup}")
        self.backup.unlink()


def recover_backups(root: Path) -> list[str]:
    """Put back any file a killed earlier run left emptied, and remove its backup.

    Returns:
        Repo-relative paths restored.
    """
    backup_root = root / ".lacuna" / BACKUP_DIRNAME
    if not backup_root.is_dir():
        return []
    restored = []
    for backup in sorted(p for p in backup_root.rglob("*") if p.is_file()):
        relative = backup.relative_to(backup_root)
        (root / relative).write_bytes(backup.read_bytes())
        backup.unlink()
        restored.append(relative.as_posix())
    for directory in sorted((p for p in backup_root.rglob("*") if p.is_dir()), reverse=True):
        directory.rmdir()
    backup_root.rmdir()
    return restored


# ──────────────────────────────────────────────
# Inputs: git and coverage contexts
# ──────────────────────────────────────────────


def _git(root: Path, *args: str) -> str:
    """Run git in root and return stdout; raise RuntimeError on failure."""
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30, check=True)
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"git {' '.join(args)} failed: {exc}") from exc
    return result.stdout


def require_clean_tree(root: Path) -> None:
    """Raise RuntimeError when tracked files have uncommitted changes."""
    dirty = _git(root, "status", "--porcelain", "--untracked-files=no").strip()
    if dirty:
        raise RuntimeError("the git tree must be clean before pseudo-test edits files; commit or stash first")


def load_contexts(root: Path, coverage_file: str) -> dict[str, dict[int, set[str]]]:
    """Return path -> line -> covering test node IDs from coverage.py JSON.

    A context looks like `tests/test_x.py::test_a|run`; the part before `|`
    is the pytest node ID. The empty context ("") means no per-test data.

    Raises:
        RuntimeError: when the file is missing or holds no test contexts.
    """
    path = Path(coverage_file)
    if not path.is_absolute():
        path = root / path
    if not path.is_file():
        raise RuntimeError(f"no coverage file at {path}; {_HOW_TO_GET_CONTEXTS}")
    data = json.loads(path.read_text(encoding="utf-8"))
    result: dict[str, dict[int, set[str]]] = {}
    for file_path, info in data.get("files", {}).items():
        lines: dict[int, set[str]] = {}
        for line, contexts in (info.get("contexts") or {}).items():
            tests = {c.split("|")[0] for c in contexts if c and c.split("|")[0]}
            if tests:
                lines[int(line)] = tests
        if lines:
            candidate = Path(file_path)
            if candidate.is_absolute():
                try:
                    file_path = candidate.resolve().relative_to(root.resolve()).as_posix()
                except ValueError:
                    continue
            result[normalize_repo_path(file_path)] = lines
    if not result:
        raise RuntimeError(f"{path} has no per-test contexts; {_HOW_TO_GET_CONTEXTS}")
    return result


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def changed_lines(root: Path, ref: str, path: str) -> set[int]:
    """Return lines of path added or changed since ref, from `git diff -U0`."""
    diff = _git(root, "diff", "-U0", ref, "--", path)
    lines: set[int] = set()
    for match in _HUNK.finditer(diff):
        start, count = int(match.group(1)), int(match.group(2) or "1")
        lines.update(range(start, start + count))
    return lines


# ──────────────────────────────────────────────
# Targets
# ──────────────────────────────────────────────


def _values_for(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Pick the return expressions to try from the return annotation."""
    ret = ast.unparse(func.returns) if func.returns else "None"
    if ret in _VALUES_BY_RETURN:
        return _VALUES_BY_RETURN[ret]
    for prefix, value in (("list", "[]"), ("dict", "{}"), ("set", "set()"), ("tuple", "()")):
        if ret.startswith(prefix):
            return [value]
    return ["None"]


def find_targets(root: Path, path: str, lines: dict[int, set[str]]) -> list[Target]:
    """Return covered functions in one file, with the tests covering their body.

    Generators are skipped: a bare return changes them in ways the return
    values above cannot model.
    """
    source = (root / path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    targets: list[Target] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, f"{prefix}{child.name}.")
                body = child.body
                if isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                    body = body[1:]
                if not body or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(child)):
                    continue
                end = child.end_lineno or body[-1].lineno
                tests = sorted({t for line in range(body[0].lineno, end + 1) for t in lines.get(line, ())})
                if tests:
                    targets.append(
                        Target(
                            path=path,
                            name=f"{prefix}{child.name}",
                            line=child.lineno,
                            body_start=body[0].lineno,
                            end=end,
                            indent=" " * body[0].col_offset,
                            values=_values_for(child),
                            tests=tests,
                        )
                    )

    visit(tree, "")
    return targets


def select_targets(root: Path, contexts: dict[str, dict[int, set[str]]], ref: str | None) -> list[Target]:
    """Return targets in every covered non-test file; with ref, only changed functions."""
    targets: list[Target] = []
    for path in sorted(contexts):
        name = Path(path).name
        if not path.endswith(".py") or name.startswith("test_") or name.endswith("_test.py"):
            continue
        if not (root / path).is_file():
            continue
        found = find_targets(root, path, contexts[path])
        if ref is not None:
            changed = changed_lines(root, ref, path)
            found = [t for t in found if changed & set(range(t.line, t.end + 1))]
        targets.extend(found)
    return targets


# ──────────────────────────────────────────────
# Running
# ──────────────────────────────────────────────


def run_tests(root: Path, tests: list[str], timeout: float) -> str:
    """Run the given pytest node IDs; return "pass", "fail" or "timeout".

    -p no:cacheprovider keeps the run from writing .pytest_cache into the
    tree; PYTHONDONTWRITEBYTECODE keeps the emptied module out of
    __pycache__, so a stale mutant can never be imported later.
    """
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return "timeout"
    return "pass" if result.returncode == 0 else "fail"


def _mutant(lines: list[str], target: Target, value: str) -> str:
    """Return the file text with the target's body replaced by `return value`."""
    replaced = lines[: target.body_start - 1] + [f"{target.indent}return {value}\n"] + lines[target.end :]
    return "".join(replaced)


def check_target(root: Path, target: Target, timeout: float, runner: Callable[..., str]) -> str:
    """Empty one function, run its tests, restore it. Return its verdict.

    Returns:
        "pseudo-tested" if every replacement value left the tests green,
        "tested" if one made a test fail, "timeout" if a run timed out.
    """
    path = root / target.path
    backup = root / ".lacuna" / BACKUP_DIRNAME / target.path
    with SourceGuard(path, backup) as guard:
        lines = guard.original.decode("utf-8").splitlines(keepends=True)
        for value in target.values:
            path.write_text(_mutant(lines, target, value), encoding="utf-8")
            outcome = runner(root, target.tests, timeout)
            if outcome == "timeout":
                return "timeout"
            if outcome == "fail":
                return "tested"
    return "pseudo-tested"


def _hint(target: Target) -> str:
    """Render one pseudo-tested function as the scan's three-line hint."""
    fingerprint = compute_fingerprint(RULE_ID, target.path, target.name)
    return f"{RULE_ID} weak {target.path}:{target.line} [{fingerprint}] {target.name}\nwhy: {WHY}\nfix: {FIX}"


def _on_sigterm(_signum: int, _frame: object) -> None:
    """Turn SIGTERM into an exception so SourceGuard restores the file."""
    raise _Terminated()


def run_pseudo_test(
    directory: str = ".",
    changed: str | None = DEFAULT_CHANGED_REF,
    coverage_file: str = DEFAULT_COVERAGE_FILE,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    dry_run: bool = False,
) -> int:
    """Run the pseudo-tested check and return an exit code.

    Args:
        directory: Repo root.
        changed: Git ref; only functions changed since it are checked.
            None checks every covered function (--all).
        coverage_file: coverage.py JSON with contexts, relative to directory.
        timeout: Seconds per covering-test run.
        dry_run: List the functions and their tests; edit nothing.

    Returns:
        0 when the check finished (the rule is advisory, never blocking),
        130 when interrupted (Ctrl-C or SIGTERM), after restoring files.

    Raises:
        FileNotFoundError, RuntimeError, ValueError: tool errors (CLI exit 2).

    Side effects: edits and restores source files; prints hints to stdout.
    """
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"directory not found: {directory}")
    if timeout <= 0:
        raise ValueError("timeout must be above zero")
    for restored in recover_backups(root):
        print(f"lacuna pseudo-test: restored {restored} from a backup left by an interrupted run", file=sys.stderr)
    require_clean_tree(root)
    contexts = load_contexts(root, coverage_file)
    targets = select_targets(root, contexts, changed)

    if dry_run:
        for target in targets:
            print(f"{target.path}::{target.name} ({target.path}:{target.line}) <- {', '.join(target.tests)}")
        print(f"{len(targets)} function(s) would be checked")
        return 0

    previous = signal.signal(signal.SIGTERM, _on_sigterm)
    found: list[Target] = []
    try:
        for target in targets:
            verdict = check_target(root, target, timeout, run_tests)
            if verdict == "pseudo-tested":
                found.append(target)
            elif verdict == "timeout":
                print(f"timeout: {target.path}::{target.name} (tests ran over {timeout}s; not judged)")
    except (KeyboardInterrupt, _Terminated):
        print("lacuna pseudo-test: interrupted; source files restored", file=sys.stderr)
        return INTERRUPTED_EXIT
    finally:
        signal.signal(signal.SIGTERM, previous)
        backup_root = root / ".lacuna" / BACKUP_DIRNAME
        if backup_root.is_dir() and not any(p.is_file() for p in backup_root.rglob("*")):
            recover_backups(root)  # removes the now-empty backup directories

    for target in found:
        print(_hint(target))
    print(f"{len(targets)} function(s) checked, {len(found)} pseudo-tested")
    return 0

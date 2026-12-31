"""AST fact extraction for impact rating (LCN-19, spec 4.3).

A fact is one thing read from a file's parsed code, with the line it is on:
an import, a call, an assignment, a function or class, a base class, a
decorator, a stored model field, or a folder in the file's path. Rules in
`rules.py` match facts; `rate.py` turns the matches into a level.

Design choices (spec docs/research/impact-rating-learning-loop-spec.md 4.3):
- Facts come only from Python's `ast` module. Nothing is executed and no
  regular expression is run over source text, so a scanned repo cannot
  steer the result with comments or strings (spec pitfall P7).
- File names are not facts. Only folder names are (`path_part`), which is
  what keeps `monkey.py` from being rated as security code (P12, T-11).
- Facts are returned in a fixed order (by kind table order, then source
  order), so the same file always gives the same list (R-06).
"""

from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath
from typing import NamedTuple

# ──────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────

# Every fact kind, in the order of the spec 4.3 table. `rules.py` refuses a
# rule whose `fact` is not one of these.
FACT_KINDS = (
    "imports",
    "calls",
    "assigns",
    "defines_function",
    "defines_class",
    "inherits",
    "decorated_with",
    "stores_field",
    "stores_decimal_field",
    "path_part",
)

# A class-body assignment `n = F(...)` stores a field when the last name of
# F ends in one of these: Django (`CharField`, `ForeignKey`), SQLAlchemy
# (`Column`, `mapped_column`, `relationship`) and Pydantic-style `Field`.
_FIELD_SUFFIXES = ("Field", "ForeignKey", "Column", "mapped_column", "relationship")

# A stored field is a decimal (money-like) field when F contains one of these.
_DECIMAL_MARKERS = ("Decimal", "Numeric", "Money", "Price")

# `path_part` facts have no source line; 0 marks "from the path, not the code".
PATH_LINE = 0


class Fact(NamedTuple):
    """One fact read from one file.

    Why a NamedTuple: facts are compared for equality in tests and sorted
    for stable output, and a tuple gives both for free.
    """

    kind: str  # one of FACT_KINDS
    name: str  # the recorded name, e.g. "stripe.error" or "save"
    line: int  # 1-based source line; PATH_LINE for path_part


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────


def _last_name(node: ast.AST) -> str | None:
    """The last name of a dotted target: `x.y.save` gives `save`, `f` gives `f`.

    Anything else (a subscript, a call result, a lambda) has no name and
    gives None, so it records no fact.
    """
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _package_of(rel_path: str) -> list[str]:
    """The package parts a relative import in `rel_path` starts from.

    `pkg/sub/mod.py` is in package `pkg.sub`. `pkg/__init__.py` is the
    package `pkg` itself, so `from .core import k` there means `pkg.core`.
    """
    path = PurePosixPath(rel_path)
    return list(path.parent.parts) if path.parts else []


def _import_names(node: ast.Import | ast.ImportFrom, rel_path: str) -> list[str]:
    """The module paths one import statement gives (spec 4.3 `imports`).

    `import a.b` gives `a.b`. `from a.b import c` gives `a.b` and `a.b.c`.
    A relative import is resolved against the file's own package within
    the repo; one that climbs above the repo root keeps what is left.
    """
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    base: list[str] = []
    if node.level:
        package = _package_of(rel_path)
        keep = len(package) - (node.level - 1)
        base = package[: max(keep, 0)]
    if node.module:
        base = base + node.module.split(".")
    module = ".".join(base)
    names = [module] if module else []
    for alias in node.names:
        if alias.name == "*":
            continue
        names.append(f"{module}.{alias.name}" if module else alias.name)
    return names


def _assign_targets(target: ast.AST) -> list[ast.AST]:
    """Flatten a tuple or list target (`a, b = ...`) into its parts."""
    if isinstance(target, (ast.Tuple, ast.List)):
        out: list[ast.AST] = []
        for element in target.elts:
            out.extend(_assign_targets(element))
        return out
    if isinstance(target, ast.Starred):
        return _assign_targets(target.value)
    return [target]


def _stored_fields(cls: ast.ClassDef) -> list[Fact]:
    """`stores_field` and `stores_decimal_field` facts from one class body.

    Only statements directly in the class body count: `n = F(...)` or
    `n: T = F(...)` where the last name of F ends in a field suffix.
    """
    out: list[Fact] = []
    for stmt in cls.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target, value = stmt.targets[0], stmt.value
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            target, value = stmt.target, stmt.value
        else:
            continue
        if not isinstance(target, ast.Name) or not isinstance(value, ast.Call):
            continue
        factory = _last_name(value.func)
        if factory is None or not factory.endswith(_FIELD_SUFFIXES):
            continue
        out.append(Fact("stores_field", target.id, stmt.lineno))
        if any(marker in factory for marker in _DECIMAL_MARKERS):
            out.append(Fact("stores_decimal_field", target.id, stmt.lineno))
    return out


# ──────────────────────────────────────────────
# Extraction
# ──────────────────────────────────────────────


def extract_facts(source: str, rel_path: str) -> list[Fact]:
    """Return every fact in `source`, a file at `rel_path` in the repo.

    Args:
        source: the file's text.
        rel_path: POSIX path relative to the repo root. Used for relative
            imports and `path_part` facts only, never matched by name.

    Returns:
        Facts grouped by kind in FACT_KINDS order, each group in source
        order (line, then column, then the order names appear).

    Raises:
        SyntaxError, ValueError: when `source` does not parse. Callers
            that rate files use `file_facts`, which maps that to None.
    """
    tree = ast.parse(source, filename=rel_path)
    found: dict[str, list[tuple[int, int, int, str]]] = {kind: [] for kind in FACT_KINDS}
    seq = 0

    def add(kind: str, name: str, node: ast.AST) -> None:
        # Sort key: line, column, then arrival order for names on one node.
        nonlocal seq
        seq += 1
        found[kind].append((node.lineno, node.col_offset, seq, name))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for name in _import_names(node, rel_path):
                add("imports", name, node)
        elif isinstance(node, ast.Call):
            name = _last_name(node.func)
            if name:
                add("calls", name, node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for part in _assign_targets(target):
                    name = _last_name(part)
                    if name:
                        add("assigns", name, node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add("defines_function", node.name, node)
        elif isinstance(node, ast.ClassDef):
            add("defines_class", node.name, node)
            for base in node.bases:
                name = _last_name(base)
                if name:
                    add("inherits", name, node)
            for fact in _stored_fields(node):
                found[fact.kind].append((fact.line, 0, (seq := seq + 1), fact.name))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                name = _last_name(target)
                if name:
                    add("decorated_with", name, decorator)

    facts: list[Fact] = []
    for kind in FACT_KINDS:
        if kind == "path_part":
            continue
        facts.extend(Fact(kind, name, line) for line, _, _, name in sorted(found[kind]))
    facts.extend(Fact("path_part", part, PATH_LINE) for part in PurePosixPath(rel_path).parent.parts)
    return facts


def file_facts(root: Path | str, rel_path: str) -> list[Fact] | None:
    """Read and extract facts from one source file under `root`.

    Returns None when the file does not parse (or is not valid UTF-8 text),
    so the rating can keep it at level 2 with the reason "could not parse"
    (spec 4.2 step 6).
    """
    path = Path(root) / rel_path
    try:
        source = path.read_text(encoding="utf-8")
        return extract_facts(source, rel_path)
    except (SyntaxError, ValueError, UnicodeDecodeError, RecursionError):
        return None

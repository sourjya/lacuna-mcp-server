"""Test-code checks that run inside `lacuna scan` (LCN-9 item 12).

Why: the Kiro Rails save hook runs `lacuna scan --file <test>` and promises
hints on missing assertions, sleeps and live HTTP, but the scan only had
Semgrep rules for these, which run through the MCP server's `full` profile.
A test with a 5-second sleep, a live HTTP call and no assertion produced no
hints. These checks use Python's built-in `ast`, so the scan needs no
Semgrep and no model.

Each check reuses the Semgrep rule ID for the same defect, so a finding reads
the same whichever engine produced it and `explain_rule` already knows it:

- lacuna-no-assertion: a test function with no assert statement, no
  `assert*` method call and no `pytest.raises` / `pytest.warns` block.
- lacuna-hardcoded-sleep: `time.sleep(N)` / `asyncio.sleep(N)` / `sleep(N)`
  with a positive number literal inside a test.
- lacuna-real-http-requests: a `requests` / `httpx` call or `urlopen` with a
  literal http(s) URL inside a test.

Scope: Python test files only. JS/TS stay with the Semgrep rules.
Findings go to the shared gap store (gap_detector), so collection, scoping
and clearing work as for every other detector.

See also: lacuna_mcp_server/rules/python_test_anti_patterns.yml
"""

from __future__ import annotations

import ast
from pathlib import Path

from lacuna_mcp_server.tools.gap_detector import _add_finding

# HTTP client modules whose module-level calls make a real request.
_HTTP_MODULES: frozenset[str] = frozenset({"requests", "httpx"})
# Calls that let a test assert without an `assert` statement.
_ASSERTING_CONTEXTS: frozenset[str] = frozenset({"raises", "warns", "deprecated_call"})


def _dotted(node: ast.AST) -> str:
    """Return a dotted name for a call target (`time.sleep`), or ""."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _asserts(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Return True if the test checks anything.

    Counts `assert`, any `*.assert*(...)` / `assert*(...)` call (unittest and
    mock), and a `with pytest.raises(...)` style block.
    """
    for node in ast.walk(func):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            name = _dotted(node.func).rsplit(".", 1)[-1]
            if name.startswith("assert") or name in _ASSERTING_CONTEXTS:
                return True
    return False


def _is_literal_sleep(call: ast.Call) -> bool:
    """Return True for `sleep(N)` with a positive number literal."""
    name = _dotted(call.func)
    if name not in {"time.sleep", "asyncio.sleep", "sleep"} or not call.args:
        return False
    arg = call.args[0]
    return isinstance(arg, ast.Constant) and isinstance(arg.value, (int, float)) and arg.value > 0


def _is_live_http(call: ast.Call) -> bool:
    """Return True for a requests/httpx/urlopen call on a literal http(s) URL."""
    name = _dotted(call.func)
    module = name.split(".", 1)[0]
    if not (module in _HTTP_MODULES and "." in name) and not name.endswith("urlopen"):
        return False
    return any(
        isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith(("http://", "https://"))
        for arg in [*call.args, *(kw.value for kw in call.keywords)]
    )


def _test_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Return module-level `test*` functions and `test*` methods of `Test*` classes."""
    found = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            found.append(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            found += [
                item
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test")
            ]
    return found


def _check_test_code(repo_root: str, test_files: list[str]) -> None:
    """Run the three test-code checks over Python test files.

    Args:
        repo_root: Scan root.
        test_files: Repo-relative test file paths from the inventory.

    Side effects:
        Adds findings to the gap store. Unreadable or unparsable files are
        skipped: they cannot be checked, and the scan reports them nowhere
        else, so a broken file never turns into a false finding.
    """
    root = Path(repo_root)
    for rel in test_files:
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse((root / rel).read_text(errors="ignore"))
        except (OSError, SyntaxError, ValueError):
            continue
        for func in _test_functions(tree):
            if not _asserts(func):
                _add_finding(
                    category="unit",
                    title=f"No assertion in {func.name}",
                    summary=f"{rel}::{func.name} never asserts, so it passes whatever the code does.",
                    gap_type="weak",
                    risk=3,
                    confidence="high",
                    evidence_files=[rel],
                    rule_id="lacuna-no-assertion",
                    why=f"{func.name} has no assertion; it can only fail by crashing.",
                    fix=f"Assert on the result {func.name} is testing.",
                    symbol=func.name,
                    line=func.lineno,
                )
            for node in ast.walk(func):
                if not isinstance(node, ast.Call):
                    continue
                if _is_literal_sleep(node):
                    _add_finding(
                        category="flakiness",
                        title=f"Fixed sleep in {func.name}",
                        summary=f"{rel}::{func.name} sleeps for a fixed time.",
                        gap_type="brittle",
                        risk=2,
                        confidence="high",
                        evidence_files=[rel],
                        rule_id="lacuna-hardcoded-sleep",
                        why="A fixed sleep is slow when the wait is short and flaky when it is long.",
                        fix="Wait for the condition (poll with a timeout) instead of sleeping.",
                        symbol=func.name,
                        line=node.lineno,
                    )
                elif _is_live_http(node):
                    _add_finding(
                        category="flakiness",
                        title=f"Live HTTP call in {func.name}",
                        summary=f"{rel}::{func.name} calls a real URL.",
                        gap_type="brittle",
                        risk=2,
                        confidence="high",
                        evidence_files=[rel],
                        rule_id="lacuna-real-http-requests",
                        why="A real network call makes the test depend on a remote service.",
                        fix="Mock the call (responses, respx, httpx.MockTransport) or use a local fake server.",
                        symbol=func.name,
                        line=node.lineno,
                    )

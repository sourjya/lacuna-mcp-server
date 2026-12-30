"""Local gate audit: deterministic checks for gates that run on a machine.

The hosted CI audit (ci_auditor.py) reads workflow files. This module covers
the gates a developer actually runs: Makefile targets, shell scripts, git
hooks, `.ci-config`, test fixtures and tsconfig files. Every finding is
`misconfigured`; only LG-01 and LG-02 are blocking because they hide a
failing command's exit code.

Rules (contract v1.0):
- LG-01: a test/check command is piped with no pipefail in effect (blocking).
- LG-02: a lint/type-check/test command ends in `|| true` or writes to
  /dev/null (blocking).
- LG-03: a fixture calls pytest.skip inside an except around a connection.
- LG-04: a test-count baseline is below 80% of the tests counted.
- LG-05: a function-scoped fixture creates or drops the whole schema.
- LG-06: an app-build tsconfig has no strict setting.

Architecture role: Phase 7 local counterpart to ci_auditor. Findings use
the shared FindingStore with the LG prefix and are exported by the scan
contract. `_execute_full_audit` calls `_audit_local_gates` after the hosted
CI audit; Part B gates consume the result without a model call.

See also: lacuna_mcp_server/tools/ci_auditor.py for hosted CI checks
See also: docs/engineering/tactiq/lacuna-folder.md for the LCN ticket home
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.utils.finding_store import FindingStore

# ──────────────────────────────────────────────
# Module state and rule metadata
# ──────────────────────────────────────────────

_store = FindingStore("LG")

# Public alias, matching the other finding stores' naming convention.
_local_gate_findings = _store.findings

# One entry per rule. `blocking` follows the contract: only deterministic
# high-confidence rules may block a gate. `why` and `fix` are the exact
# hint lines; LG-04 overrides them with the measured counts.
LOCAL_GATE_RULES: dict[str, dict[str, object]] = {
    "LG-01": {
        "title": "pipe without pipefail",
        "why": "A test/check command is piped, so the shell returns the last command's exit code and hides failures.",
        "fix": "Remove the pipe, or set SHELL := bash and .SHELLFLAGS := -o pipefail -c (or set -o pipefail).",
        "blocking": True,
        "risk": 4,
    },
    "LG-02": {
        "title": "failure swallowed",
        "why": "The gate hides a failing command with `|| true` or discards its output to /dev/null.",
        "fix": "Remove `|| true` and the /dev/null redirect so the gate fails and prints the error.",
        "blocking": True,
        "risk": 4,
    },
    "LG-03": {
        "title": "fixture skips unavailable dependency",
        "why": "A fixture skips the test when a dependency is unavailable, so CI passes without running it.",
        "fix": "Fail the fixture or mark the test xfail with a reason instead of pytest.skip in the except.",
        "blocking": False,
        "risk": 2,
    },
    "LG-04": {
        "title": "test-count baseline too low",
        "why": "The test-count baseline is below 80% of the tests found, so tests can disappear unnoticed.",
        "fix": "Raise the baseline to at least 80% of the collected tests after reviewing the count.",
        "blocking": False,
        "risk": 2,
    },
    "LG-05": {
        "title": "function-scoped schema fixture",
        "why": (
            "A function-scoped fixture rebuilds the whole schema for every test, "
            "making the suite slow and order-dependent."
        ),
        "fix": "Use a session-scoped schema fixture and function-scoped transactions or cleanup.",
        "blocking": False,
        "risk": 2,
    },
    "LG-06": {
        "title": "tsconfig strict mode off",
        "why": "The app tsconfig has no strict setting, so type errors can reach production.",
        "fix": 'Set "strict": true in compilerOptions.',
        "blocking": False,
        "risk": 2,
    },
}

# Directories that never hold project gates. Walking them would be slow and
# would surface third-party files as findings.
_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".lacuna",
    ".worktrees",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
}

# Shell constructs that make a test/check command's result untrustworthy.
_PIPE_RE = re.compile(r"(?<!\|)\|(?!\|)")
_OR_TRUE_RE = re.compile(r"\|\|\s*true\s*(?:#.*)?$")
_DEV_NULL_RE = re.compile(r"(?:&>|>{1,2})\s*/dev/null")

# Commands whose exit code matters. A pipe around `echo` is not a gate.
_TEST_COMMAND_RE = re.compile(
    r"\b(?:"
    r"pytest|py\.test|tox|nox|unittest|"
    r"npm\s+(?:run\s+)?test|yarn\s+test|pnpm\s+test|vitest|jest|"
    r"ruff(?:\s+check)?|mypy|pyright|flake8|pylint|eslint|tsc|"
    r"go\s+test|cargo\s+test|phpunit|rspec|ctest|"
    r"make\s+(?:test|check|lint)"
    r")\b",
    re.IGNORECASE,
)

_CONNECTION_RE = re.compile(
    r"\b(?:connect\w*|create_engine|psycopg\w*|redis|socket|httpx|requests|"
    r"sqlalchemy|mysql|postgres\w*|mongo\w*)\b",
    re.IGNORECASE,
)
_SCHEMA_RE = re.compile(
    r"create_all|drop_all|create_schema|drop_schema|CREATE\s+SCHEMA|DROP\s+SCHEMA",
    re.IGNORECASE,
)
_BASELINE_RE = re.compile(
    r"^\s*(?:export\s+)?([A-Z0-9_]*(?:TEST_)?BASELINE[A-Z0-9_]*)\s*=\s*[\"']?(\d+)",
    re.MULTILINE,
)
_PY_TEST_DEF_RE = re.compile(r"^\s*(?:async\s+)?def\s+test_", re.MULTILINE)
_JS_TEST_RE = re.compile(r"\b(?:it|test)\s*\(")

# Maximum file size to parse. Generated bundles are not gate files.
_MAX_FILE_BYTES = 200_000


# ──────────────────────────────────────────────
# File discovery and small parsers
# ──────────────────────────────────────────────


def _iter_files(root: Path) -> list[Path]:
    """Return project files, skipping dependency and generated directories.

    Args:
        root: Repository root to walk.

    Returns:
        Files no larger than _MAX_FILE_BYTES, sorted for deterministic output.
    """
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        try:
            if path.is_file() and path.stat().st_size <= _MAX_FILE_BYTES:
                files.append(path)
        except OSError:
            continue
    return files


def _relative(path: Path, root: Path) -> str:
    """Return a repo-relative POSIX path, or the original path on failure."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _is_shell_gate(path: Path, text: str) -> bool:
    """Return True when a file is a Makefile, shell script, hook or .ci-config."""
    if path.name in {"Makefile", "makefile", "GNUmakefile", ".ci-config", ".ci-config.template"}:
        return True
    if path.suffix in {".sh", ".bash", ".mk"}:
        return True
    if path.parent.name in {".githooks", ".husky", "hooks"}:
        return True
    if path.name in {"pre-commit", "pre-push", "commit-msg", "post-merge", "pre-rebase"}:
        return True
    first_line = text.splitlines()[0] if text else ""
    return first_line.startswith("#!") and "sh" in first_line


def _is_python_test_file(path: Path) -> bool:
    """Return True for test modules and conftest files."""
    if path.suffix != ".py":
        return False
    if path.name == "conftest.py":
        return True
    return "test" in path.name or "tests" in path.parts or "test" in path.parts


def _enclosing_function(tree: ast.AST, lineno: int) -> str:
    """Return the name of the function containing a line, or "" ."""
    best: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = node.end_lineno or node.lineno
            if node.lineno <= lineno <= end:
                if best is None or node.lineno > best.lineno:
                    best = node
    return best.name if best else ""


def _load_jsonc(text: str) -> dict[str, object]:
    """Parse JSON with comments and trailing commas, as tsconfig allows."""
    without_comments = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.DOTALL)
    without_trailing = re.sub(r",\s*([}\]])", r"\1", without_comments)
    try:
        data = json.loads(without_trailing)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _add_finding(
    rule_id: str,
    rel_path: str,
    line: int,
    symbol: str = "",
    why: str | None = None,
    fix: str | None = None,
) -> None:
    """Create one local-gate finding from the rule metadata.

    Args:
        rule_id: One of LG-01 through LG-06.
        rel_path: Repo-relative file the rule fired on.
        line: 1-based line number for the location.
        symbol: Stable sub-file identity (command, fixture, variable).
        why: Optional measured explanation replacing the rule default.
        fix: Optional measured fix replacing the rule default.

    Side effects: adds a finding to the local gate store.
    """
    rule = LOCAL_GATE_RULES[rule_id]
    why_text = why or str(rule["why"])
    fix_text = fix or str(rule["fix"])
    _store.add(
        category="ci",
        title=f"{rule_id} {rule['title']}: {rel_path}",
        summary=why_text,
        gap_type="misconfigured",
        risk=int(rule["risk"]),
        confidence="high" if rule["blocking"] else "medium",
        recommended_action=fix_text,
        evidence_files=[rel_path],
        rule_id=rule_id,
        why=why_text,
        fix=fix_text,
        symbol=symbol,
        blocking=bool(rule["blocking"]),
        line=line,
    )


# ──────────────────────────────────────────────
# Rule detectors
# ──────────────────────────────────────────────


def _check_lg01(rel_path: str, text: str) -> None:
    """Flag test/check pipes when no pipefail is in effect.

    A `pipefail` setting anywhere in the file is treated as in effect, which
    covers `.SHELLFLAGS := -o pipefail -c`, `set -o pipefail` and
    `set -euo pipefail`. The fixture patterns in the contract put the
    setting at the top of the file.
    """
    if "pipefail" in text:
        return
    for lineno, line in enumerate(text.splitlines(), 1):
        if _PIPE_RE.search(line) and _TEST_COMMAND_RE.search(line):
            _add_finding("LG-01", rel_path, lineno, symbol=line.strip()[:120])


def _check_lg02(rel_path: str, text: str) -> None:
    """Flag `|| true` or /dev/null redirection on test/check commands."""
    for lineno, line in enumerate(text.splitlines(), 1):
        if not _TEST_COMMAND_RE.search(line):
            continue
        if _OR_TRUE_RE.search(line) or _DEV_NULL_RE.search(line):
            _add_finding("LG-02", rel_path, lineno, symbol=line.strip()[:120])


def _check_lg03(rel_path: str, text: str) -> None:
    """Flag pytest.skip in an except block whose try makes a connection."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        body_source = "\n".join(ast.get_source_segment(text, stmt) or "" for stmt in node.body)
        if not _CONNECTION_RE.search(body_source):
            continue
        for handler in node.handlers:
            handler_source = ast.get_source_segment(text, handler) or ""
            if "pytest.skip" in handler_source:
                _add_finding(
                    "LG-03",
                    rel_path,
                    handler.lineno,
                    symbol=_enclosing_function(tree, handler.lineno),
                )


def _count_tests(root: Path, variable: str) -> int:
    """Count tests in the scope named by a baseline variable.

    BACKEND_BASELINE counts backend tests, FRONTEND_BASELINE counts
    frontend tests, and any other name counts the whole repo.

    Args:
        root: Repository root.
        variable: Baseline variable name from the baseline file.

    Returns:
        Number of test functions or test cases found.
    """
    prefix = variable.split("_", 1)[0].lower()
    scope = root / prefix if prefix in {"backend", "frontend"} and (root / prefix).is_dir() else root
    count = 0
    for path in _iter_files(scope):
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        if path.suffix == ".py" and _is_python_test_file(path):
            count += len(_PY_TEST_DEF_RE.findall(text))
        elif path.suffix in {".js", ".jsx", ".ts", ".tsx"} and (
            ".test." in path.name or ".spec." in path.name
        ):
            count += len(_JS_TEST_RE.findall(text))
    return count


def _check_lg04(root: Path, rel_path: str, text: str) -> None:
    """Flag a test-count baseline below 80% of the tests in its scope."""
    for match in _BASELINE_RE.finditer(text):
        variable, raw_value = match.group(1), match.group(2)
        baseline = int(raw_value)
        count = _count_tests(root, variable)
        if count and baseline * 5 < count * 4:
            line = text.count("\n", 0, match.start()) + 1
            _add_finding(
                "LG-04",
                rel_path,
                line,
                symbol=variable,
                why=(
                    f"{variable}={baseline} is below 80% of the {count} tests found, "
                    "so tests can disappear unnoticed."
                ),
                fix=f"Raise {variable} to at least {(count * 4 + 4) // 5} after reviewing the count.",
            )


def _check_lg05(rel_path: str, text: str) -> None:
    """Flag function-scoped fixtures that create or drop the whole schema."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_fixture = False
        function_scoped = True
        for decorator in node.decorator_list:
            decorator_text = ast.unparse(decorator)
            if "fixture" not in decorator_text:
                continue
            is_fixture = True
            if isinstance(decorator, ast.Call):
                for keyword in decorator.keywords:
                    if keyword.arg == "scope" and isinstance(keyword.value, ast.Constant):
                        if str(keyword.value.value) in {"session", "module", "class", "package"}:
                            function_scoped = False
        if not is_fixture or not function_scoped:
            continue
        function_source = ast.get_source_segment(text, node) or ""
        if _SCHEMA_RE.search(function_source):
            _add_finding("LG-05", rel_path, node.lineno, symbol=node.name)


def _check_lg06(rel_path: str, text: str) -> None:
    """Flag an app-build tsconfig whose compilerOptions.strict is not true."""
    data = _load_jsonc(text)
    compiler_options = data.get("compilerOptions", {})
    strict = compiler_options.get("strict") if isinstance(compiler_options, dict) else None
    if strict is not True:
        _add_finding("LG-06", rel_path, 1)


# ──────────────────────────────────────────────
# Audit entry point
# ──────────────────────────────────────────────


def _audit_local_gates(directory: str = ".") -> str:
    """Scan a repository for local gate defects.

    Args:
        directory: Repository root to scan.

    Returns:
        Markdown summary with the number of files checked and findings.

    Side effects:
        Adds findings to _local_gate_findings. Does not clear previous
        findings; callers running a fresh scan should call
        _clear_local_gate_findings first.
    """
    root = Path(directory)
    if not root.is_dir():
        return f"Error: directory not found: {directory}"

    files_checked = 0
    for path in _iter_files(root):
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        rel_path = _relative(path, root)
        files_checked += 1

        if _is_shell_gate(path, text):
            _check_lg01(rel_path, text)
            _check_lg02(rel_path, text)

        if _is_python_test_file(path):
            _check_lg03(rel_path, text)
            _check_lg05(rel_path, text)

        if path.name in {".ci-config", ".ci-config.template", "TEST_BASELINE"} or re.search(
            r"test[-_]?baseline", path.name, re.IGNORECASE
        ):
            _check_lg04(root, rel_path, text)

        if path.name in {"tsconfig.json", "tsconfig.app.json"}:
            _check_lg06(rel_path, text)

    return (
        f"# Local Gate Audit Complete\n\n"
        f"Checked {files_checked} file(s). Found {len(_local_gate_findings)} issue(s)."
    )


def _clear_local_gate_findings() -> str:
    """Clear local gate findings and reset the LG ID counter."""
    _store.clear()
    return "Local gate findings cleared."


def _list_local_gate_findings() -> str:
    """List local gate findings as a markdown bullet list."""
    if not _local_gate_findings:
        return "No local gate findings."
    lines = [f"# Local Gate Findings ({len(_local_gate_findings)})", ""]
    for finding in _local_gate_findings.values():
        lines.append(f"- **{finding.id}** [{finding.rule_id}] {finding.title} (risk:{finding.risk})")
    return "\n".join(lines)


def _get_local_gate_summary() -> str:
    """Return a one-line count of local gate findings."""
    return f"# Local Gate Summary\n\n- **Total findings**: {len(_local_gate_findings)}"


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register the local gate audit tools on the full profile.

    The core profile reaches the same detectors through its `scan` tool.

    Side effects: registers three tools on the provided FastMCP server.
    """

    @mcp.tool()
    async def audit_local_gates(ctx: Context, directory: str = ".") -> str:
        """Audit Makefile, shell, git hook, .ci-config, fixture and tsconfig gates.

        Runs the six deterministic LG rules. No model or network is used.
        """
        return _audit_local_gates(directory)

    @mcp.tool()
    async def list_local_gate_findings(ctx: Context) -> str:
        """List local gate findings with rule IDs and risk scores."""
        return _list_local_gate_findings()

    @mcp.tool()
    async def get_local_gate_summary(ctx: Context) -> str:
        """Return the number of local gate findings."""
        return _get_local_gate_summary()

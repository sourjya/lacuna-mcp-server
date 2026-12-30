"""Local gate audit: deterministic checks for gates that run on a machine.

The hosted CI audit (ci_auditor.py) reads workflow files. This module covers
the gates a developer actually runs: Makefile targets, shell scripts, git
hooks, `.ci-config`, test fixtures and tsconfig files. Every finding is
`misconfigured`. None is blocking in v1.0.1; LG-01 and LG-02 hide a failing
command's exit code and will block again once a full shell parser lands.

Rules (contract v1.0, amended in v1.0.1):
- LG-01: a test/check command is piped with no pipefail in effect.
- LG-02: a lint/type-check/test command's failure is swallowed (`|| true`,
  `|| :`, `|| echo`, `; true`, `set +e` ... `exit 0`, a /dev/null redirect,
  or `continue-on-error: true` on a workflow test step).
- LG-03: a fixture calls pytest.skip inside an except around a connection.
- LG-04: a test-count baseline is below 80% of the tests counted.
- LG-05: a function-scoped fixture creates or drops the whole schema.
- LG-06: an app-build tsconfig has no strict setting.

LG-01 and LG-02 read shell commands token by token (shlex), not line by
line, so quoted text and comments no longer trigger them. They are advisory
(not blocking) until a full shell parser replaces the token heuristics; the
v1.0 line matcher produced mostly false blocking findings. They also run on
`run:` steps in `.github/workflows/*.yml`.

Architecture role: Phase 7 local counterpart to ci_auditor. Findings use
the shared FindingStore with the LG prefix and are exported by the scan
contract. `_execute_full_audit` calls `_audit_local_gates` after the hosted
CI audit; Part B gates consume the result without a model call.

See also: lacuna_mcp_server/tools/ci_auditor.py for hosted CI checks
See also: lacuna_mcp_server/scan.py for how LG findings gate a scan
"""

from __future__ import annotations

import ast
import json
import re
import shlex
from pathlib import Path

from lacuna_mcp_server.utils.finding_store import FindingStore
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module state and rule metadata
# ──────────────────────────────────────────────

_store = FindingStore("LG")

# Public alias, matching the other finding stores' naming convention.
_local_gate_findings = _store.findings

# Files the last _audit_local_gates call looked at. The scan reads it through
# files_checked() and treats zero as a tool error, so an empty or fully
# skipped tree can never pass the gate silently.
_files_checked = 0

# One entry per rule. `blocking` follows the contract: only deterministic
# high-confidence rules may block a gate. `why` and `fix` are the exact
# hint lines; LG-04 overrides them with the measured counts.
LOCAL_GATE_RULES: dict[str, dict[str, object]] = {
    "LG-01": {
        "title": "pipe without pipefail",
        "why": "A test/check command is piped, so the shell returns the last command's exit code and hides failures.",
        "fix": "Remove the pipe, or set SHELL := bash and .SHELLFLAGS := -o pipefail -c (or set -o pipefail).",
        # Advisory until full shell parsing lands; see module docstring.
        "blocking": False,
        "risk": 4,
    },
    "LG-02": {
        "title": "failure swallowed",
        "why": "The gate hides a failing command (`|| true`, `|| echo`, `; true`, `set +e`) or discards its output.",
        "fix": "Let the command's exit code reach the gate: drop the fallback, or end with `|| exit 1`.",
        # Advisory until full shell parsing lands; see module docstring.
        "blocking": False,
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

# Shell tokens that end one command and start the next (shlex groups runs of
# punctuation, so `||` and `|` arrive as distinct tokens).
_COMMAND_SEPARATORS = {";", ";;", "&&", "||", "|", "|&", "&"}
# Redirect operators; followed by /dev/null they discard the gate's output.
_REDIRECT_OPS = {">", ">>", "&>", "&>>", ">|"}
# Leading words that wrap the real command without changing what it runs.
_COMMAND_PREFIX_WORDS = {"(", "{", "!", "if", "then", "else", "elif", "do", "while", "until", "time", "exec"}
# A command starting with one of these does not run a test, even if a test
# tool's name appears later (`command -v ruff`, `echo pytest`).
_NON_RUNNER_WORDS = {
    "echo", "printf", "command", "which", "type", "hash", ":", "true", "false",
    "exit", "return", "export", "local", "set", "cd", "test", "[", "[[",
}
# An environment assignment such as `CI=1` before the command word.
_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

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
        # Compare parts relative to the scan root: a repo that itself lives
        # under a folder named build, dist or venv must still be scanned.
        if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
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


def _logical_lines(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Join backslash-continued lines into one logical shell line.

    Justification: `pytest \\` followed by `  -q || true` is one command; a
    line-by-line check sees neither half as a swallowed failure.

    Args:
        lines: (1-based line number, raw text) pairs in file order.

    Returns:
        (line number of the first physical line, joined text) pairs.
    """
    logical: list[tuple[int, str]] = []
    start = 0
    buffer = ""
    for lineno, raw in lines:
        if not buffer:
            start = lineno
        if raw.rstrip().endswith("\\"):
            buffer += raw.rstrip()[:-1] + " "
            continue
        logical.append((start, buffer + raw))
        buffer = ""
    if buffer:
        logical.append((start, buffer))
    return logical


def _tokenize(line: str) -> list[str]:
    """Split one logical shell line into words and operators.

    shlex drops comments and keeps quoted text as one word, so `# pytest ||
    true` and `echo "run pytest | see docs"` contain no operators.

    shortcut: shlex is not a shell parser (`${#x}` and here-docs confuse it);
    replace with a real shell AST before LG-01/LG-02 become blocking again.

    Returns:
        The tokens, or [] when the line cannot be split (unbalanced quote).
    """
    lexer = shlex.shlex(line.strip().lstrip("@-+"), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return []


def _split_commands(tokens: list[str]) -> list[tuple[list[str], str]]:
    """Split tokens into (command words, operator that follows) pairs.

    The last command's operator is "". Redirect tokens stay in the words so
    the /dev/null check can see them.
    """
    commands: list[tuple[list[str], str]] = []
    words: list[str] = []
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            commands.append((words, token))
            words = []
        else:
            words.append(token)
    if words:
        commands.append((words, ""))
    return commands


def _command_words(words: list[str]) -> list[str]:
    """Drop wrapper words (`if`, `(`, `CI=1`) so words[0] is the program run."""
    index = 0
    while index < len(words) and (words[index] in _COMMAND_PREFIX_WORDS or _ASSIGNMENT_RE.match(words[index])):
        index += 1
    return words[index:]


def _is_test_command(words: list[str]) -> bool:
    """Return True when the command runs a test, lint or type-check tool."""
    program = _command_words(words)
    if not program or program[0] in _NON_RUNNER_WORDS:
        return False
    return bool(_TEST_COMMAND_RE.search(" ".join(program)))


def _fails_on_error(words: list[str]) -> bool:
    """Return True for a fallback that still fails: `exit 1`, `exit`, `false`.

    A bare `exit` or `return` after `||` keeps the failing command's status.
    """
    program = _command_words(words)
    if not program:
        return False
    if program[0] == "false":
        return True
    if program[0] in {"exit", "return"}:
        return len(program) == 1 or program[1] != "0"
    return False


def _fallback_fails(commands: list[tuple[list[str], str]], index: int) -> bool:
    """Decide whether the `||` fallback starting at commands[index] fails.

    A grouped fallback (`|| { echo failed; exit 1; }`) is read up to its
    closing brace or parenthesis; any failing command inside it counts.
    """
    words, _ = commands[index]
    if not words or words[0] not in {"{", "("}:
        return _fails_on_error(words)
    closer = "}" if words[0] == "{" else ")"
    for group_words, _ in commands[index:]:
        if _fails_on_error([w for w in group_words if w not in {"{", "(", closer}]):
            return True
        if closer in group_words:
            break
    return False


def _discards_output(words: list[str]) -> bool:
    """Return True when the command redirects output to /dev/null."""
    return any(op in _REDIRECT_OPS and target == "/dev/null" for op, target in zip(words, words[1:]))


def _sets_pipefail(commands: list[tuple[list[str], str]]) -> bool:
    """Return True for `set -o pipefail` / `set -euo pipefail` / `.SHELLFLAGS`."""
    for words, _ in commands:
        if "pipefail" not in words:
            continue
        program = _command_words(words)
        if program and (program[0] == "set" or program[0].lstrip(".").startswith("SHELLFLAGS")):
            return True
    return False


def _check_shell_commands(rel_path: str, lines: list[tuple[int, str]], pipefail: bool = False) -> None:
    """Run LG-01 and LG-02 over shell lines, reading commands, not text.

    Args:
        rel_path: Repo-relative file the lines came from.
        lines: (line number, raw text) pairs: a whole script, or the lines of
            one workflow `run:` step.
        pipefail: True when the caller knows pipefail is already on (for
            example a workflow step with `shell: bash`).

    Side effects: adds LG-01 / LG-02 findings to the local gate store.
    """
    parsed = [(lineno, text, _split_commands(_tokenize(text))) for lineno, text in _logical_lines(lines)]
    pipefail = pipefail or any(_sets_pipefail(commands) for _, _, commands in parsed)
    errexit_off = False
    # Test commands run while `set +e` is on; a later `exit 0` swallows them.
    unguarded: list[tuple[int, str]] = []

    for position, (lineno, text, commands) in enumerate(parsed):
        symbol = text.strip()[:120]
        next_text = parsed[position + 1][1] if position + 1 < len(parsed) else ""
        uses_pipestatus = "PIPESTATUS" in text or "PIPESTATUS" in next_text
        swallowed = piped = False
        for index, (words, operator) in enumerate(commands):
            program = _command_words(words)
            if program[:1] == ["set"]:
                flags = [w for w in program[1:] if w.startswith(("-", "+")) and not w.startswith(("--", "-o", "+o"))]
                if any(f.startswith("+") and "e" in f for f in flags):
                    errexit_off = True
                elif any(f.startswith("-") and "e" in f for f in flags):
                    errexit_off = False
            if program == ["exit", "0"] and unguarded:
                for guarded_line, guarded_symbol in unguarded:
                    _add_finding("LG-02", rel_path, guarded_line, symbol=guarded_symbol)
                unguarded = []
            if not _is_test_command(words):
                continue
            following = commands[index + 1][0] if index + 1 < len(commands) else []
            if operator == "||" and following and not _fallback_fails(commands, index + 1):
                swallowed = True
            elif operator == ";" and _command_words(following) in (["true"], [":"], ["exit", "0"]):
                swallowed = True
            elif _discards_output(words):
                swallowed = True
            elif operator in {"|", "|&"} and not pipefail and not uses_pipestatus:
                piped = True
            elif errexit_off:
                unguarded.append((lineno, symbol))
        if swallowed:
            _add_finding("LG-02", rel_path, lineno, symbol=symbol)
        if piped:
            _add_finding("LG-01", rel_path, lineno, symbol=symbol)


def _numbered(text: str) -> list[tuple[int, str]]:
    """Return (1-based line number, line) pairs for a whole file."""
    return list(enumerate(text.splitlines(), 1))


# ──────────────────────────────────────────────
# GitHub Actions workflow steps
# ──────────────────────────────────────────────

# `run:`, `shell:` or `continue-on-error:` key, optionally opening a list item.
_WORKFLOW_KEY_RE = re.compile(r"^(\s*)(-\s+)?(run|shell|continue-on-error)\s*:\s*(.*?)\s*$")
_STEPS_KEY_RE = re.compile(r"^(\s*)steps\s*:\s*$")


def _is_workflow(rel_path: str) -> bool:
    """Return True for `.github/workflows/*.yml` and `*.yaml`."""
    return rel_path.startswith(".github/workflows/") and rel_path.endswith((".yml", ".yaml"))


def _unquote(value: str) -> str:
    """Strip one pair of matching YAML quotes around an inline scalar."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _workflow_steps(text: str) -> list[dict[str, object]]:
    """Read the steps of a workflow without a YAML library.

    Justification: the scan must stay dependency-light and model-free, and
    only three step keys matter here. A step starts at a list item directly
    under a `steps:` key; `run: |` and `run: >` block scalars take the lines
    indented deeper than the key.

    shortcut: line-based, so flow-style steps (`- {run: x}`) are not read;
    switch to a YAML parser if that style shows up in real repos.

    Returns:
        One dict per step: `run` ((line number, line) pairs), `shell`
        (str or None) and `continue_on_error` (line number or None).
    """
    lines = text.splitlines()
    steps: list[dict[str, object]] = []
    steps_indent: int | None = None
    item_indent: int | None = None
    current: dict[str, object] | None = None
    index = 0
    while index < len(lines):
        raw = lines[index]
        index += 1
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if _STEPS_KEY_RE.match(raw):
            steps_indent, item_indent, current = indent, None, None
            continue
        if steps_indent is None:
            continue
        is_item = stripped.startswith("- ") or stripped == "-"
        if indent < steps_indent or (indent == steps_indent and not is_item):
            steps_indent, item_indent, current = None, None, None
            continue
        if is_item and (item_indent is None or indent == item_indent):
            item_indent = indent
            current = {"run": [], "shell": None, "continue_on_error": None}
            steps.append(current)
        match = _WORKFLOW_KEY_RE.match(raw)
        if current is None or not match:
            continue
        key, value = match.group(3), match.group(4)
        key_indent = len(match.group(1)) + len(match.group(2) or "")
        if key == "shell":
            current["shell"] = _unquote(value)
        elif key == "continue-on-error":
            if _unquote(value).lower() == "true":
                current["continue_on_error"] = index
        elif value[:1] in {"|", ">"}:
            run_lines: list[tuple[int, str]] = []
            while index < len(lines):
                body = lines[index]
                if body.strip() and len(body) - len(body.lstrip()) <= key_indent:
                    break
                run_lines.append((index + 1, body))
                index += 1
            current["run"] = run_lines
        else:
            current["run"] = [(index, _unquote(value))]
    return steps


def _check_workflow(rel_path: str, text: str) -> None:
    """Apply LG-01/LG-02 to each `run:` step and flag ignored test steps.

    `shell: bash` makes GitHub run the step with `-eo pipefail`, so pipes in
    such a step are not LG-01. `continue-on-error: true` on a step that runs
    a test command lets the job pass when the tests fail, which is LG-02.

    Side effects: adds findings to the local gate store.
    """
    for step in _workflow_steps(text):
        run_lines = step["run"]
        assert isinstance(run_lines, list)
        _check_shell_commands(rel_path, run_lines, pipefail=step["shell"] == "bash")
        coe_line = step["continue_on_error"]
        if not isinstance(coe_line, int):
            continue
        runs_tests = any(
            _is_test_command(words)
            for _, line in _logical_lines(run_lines)
            for words, _ in _split_commands(_tokenize(line))
        )
        if runs_tests:
            _add_finding(
                "LG-02",
                rel_path,
                coe_line,
                symbol="continue-on-error",
                why="A workflow test step has continue-on-error: true, so the job passes when the tests fail.",
                fix="Remove continue-on-error from the test step, or move the optional work to its own step.",
            )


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
    global _files_checked
    _files_checked = 0
    root = Path(directory)
    if not root.is_dir():
        return f"Error: directory not found: {directory}"

    for path in _iter_files(root):
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        rel_path = _relative(path, root)
        _files_checked += 1

        if _is_shell_gate(path, text):
            _check_shell_commands(rel_path, _numbered(text))
        elif _is_workflow(rel_path):
            _check_workflow(rel_path, text)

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
        f"Checked {_files_checked} file(s). Found {len(_local_gate_findings)} issue(s)."
    )


def files_checked() -> int:
    """Return how many files the last local gate audit read (0 if none ran)."""
    return _files_checked


def _clear_local_gate_findings() -> str:
    """Clear local gate findings, the files-checked count and the LG ID counter."""
    global _files_checked
    _files_checked = 0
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

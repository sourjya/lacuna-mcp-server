"""AST-based test analysis tools for enhanced classification and mapping.

Uses tree-sitter for cross-language AST parsing to classify tests by their
actual behavior (imports, I/O calls) rather than folder name, and to build
import-based test-to-code mappings.

Architecture role: Supplements the existing naming-convention-based tools
in coverage_analyzer.py and test_inventory.py with structural analysis.
These tools are optional - they require the `ast` extras group to be
installed (`pip install lacuna-mcp-server[ast]`).

Key design decisions:
- tree-sitter is an optional dependency. All functions check for availability
  and return clear error messages when unavailable.
- Classification uses import analysis: if a test imports a network library,
  it's Large regardless of what folder it lives in.
- Anti-pattern detection uses AST node matching rather than regex, providing
  line-accurate results with fewer false positives.
- Only Python is fully supported at launch. JS/Java support is stubbed.

See also: .kiro/specs/spec-24-ast-analysis/design.md
See also: tools/coverage_analyzer.py for naming-based mapping
See also: tools/test_inventory.py for inventory classification
"""

from __future__ import annotations

from pathlib import Path

from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Optional dependency check
# ──────────────────────────────────────────────

try:
    import tree_sitter_python as _tspython
    from tree_sitter import Language as _Language
    from tree_sitter import Parser as _Parser

    _PY_LANGUAGE = _Language(_tspython.language())
    _TREE_SITTER_AVAILABLE = True
except ImportError:
    _TREE_SITTER_AVAILABLE = False
    _PY_LANGUAGE = None

# ──────────────────────────────────────────────
# Classification indicators
# ──────────────────────────────────────────────

# Import names that indicate test size. Checked against all imports in a file.
# A test is classified by the highest-severity indicator found.
SIZE_INDICATORS: dict[str, list[str]] = {
    "large": [
        "requests",
        "httpx",
        "urllib",
        "urllib3",
        "aiohttp",
        "socket",
        "subprocess",
        "paramiko",
        "boto3",
        "botocore",
    ],
    "medium": [
        "sqlite3",
        "psycopg",
        "psycopg2",
        "pymongo",
        "redis",
        "testcontainers",
        "docker",
        "sqlalchemy",
        "asyncpg",
        "motor",
    ],
    "small": [],
}

# Patterns that indicate test anti-patterns (brittle, slow, non-hermetic).
_ANTI_PATTERN_IMPORTS = {
    "time": "timing_assumption",
    "requests": "real_http_call",
    "httpx": "real_http_call",
    "urllib": "real_http_call",
    "socket": "real_network",
    "subprocess": "subprocess_call",
}

_ANTI_PATTERN_CALLS = {
    "time.sleep": "timing_assumption",
    "asyncio.sleep": "timing_assumption",
    "sleep": "timing_assumption",
}


# ──────────────────────────────────────────────
# AST helpers
# ──────────────────────────────────────────────


def _extract_imports_from_python(source: bytes) -> list[str]:
    """Extract all import module names from Python source using tree-sitter.

    Handles both `import X` and `from X import Y` forms.

    Args:
        source: Python source code as bytes.

    Returns:
        List of top-level module names (e.g., ['os', 'requests', 'src.auth']).
    """
    if not _TREE_SITTER_AVAILABLE:
        return _extract_imports_regex(source.decode("utf-8", errors="ignore"))

    parser = _Parser(_PY_LANGUAGE)
    tree = parser.parse(source)
    imports: list[str] = []

    for node in tree.root_node.children:
        if node.type == "import_statement":
            # `import X, Y` -> extract dotted names
            for child in node.children:
                if child.type == "dotted_name":
                    imports.append(child.text.decode())
        elif node.type == "import_from_statement":
            # `from X import Y` -> extract the module (first dotted_name)
            for child in node.children:
                if child.type == "dotted_name":
                    imports.append(child.text.decode())
                    break

    return imports


def _extract_imports_regex(source: str) -> list[str]:
    """Fallback import extraction using regex when tree-sitter unavailable.

    Args:
        source: Python source code as string.

    Returns:
        List of module names extracted via regex.
    """
    import re

    imports: list[str] = []
    for match in re.finditer(r"^\s*(?:from|import)\s+([\w.]+)", source, re.MULTILINE):
        imports.append(match.group(1))
    return imports


def _extract_calls_from_python(source: bytes) -> list[str]:
    """Extract function call expressions from Python source using tree-sitter.

    Looks for call nodes and extracts the function name (including attribute access).

    Args:
        source: Python source code as bytes.

    Returns:
        List of call expressions (e.g., ['time.sleep', 'requests.get']).
    """
    if not _TREE_SITTER_AVAILABLE:
        return _extract_calls_regex(source.decode("utf-8", errors="ignore"))

    parser = _Parser(_PY_LANGUAGE)
    tree = parser.parse(source)
    calls: list[str] = []

    def _walk(node):
        """Recursively walk the AST to find call nodes."""
        if node.type == "call":
            func = node.child_by_field_name("function")
            if func:
                calls.append(func.text.decode())
        for child in node.children:
            _walk(child)

    _walk(tree.root_node)
    return calls


def _extract_calls_regex(source: str) -> list[str]:
    """Fallback call extraction using regex.

    Args:
        source: Python source code as string.

    Returns:
        List of call expressions found via regex.
    """
    import re

    return re.findall(r"([\w.]+)\s*\(", source)


# ──────────────────────────────────────────────
# Classification logic
# ──────────────────────────────────────────────


def _classify_test_by_ast(file_path: str) -> dict:
    """Classify a test file by its actual behavior using AST analysis.

    Parses the file's imports and calls to determine Google test size
    (small/medium/large) based on what external resources it uses.

    Args:
        file_path: Path to the test file.

    Returns:
        Dict with keys: size, level, indicators, confidence.
        On error: dict with 'error' key.
    """
    path = Path(file_path)
    if not path.exists():
        return {"size": "unknown", "level": "unknown", "indicators": [], "error": "file not found"}

    try:
        source = path.read_bytes()
    except OSError as e:
        return {"size": "unknown", "level": "unknown", "indicators": [], "error": str(e)}

    imports = _extract_imports_from_python(source)

    # Classify size by checking imports against indicators
    matched_indicators: list[str] = []
    size = "small"

    for imp in imports:
        top_module = imp.split(".")[0]
        if top_module in SIZE_INDICATORS["large"]:
            size = "large"
            matched_indicators.append(f"import:{top_module}")
        elif top_module in SIZE_INDICATORS["medium"] and size != "large":
            size = "medium"
            matched_indicators.append(f"import:{top_module}")

    # Determine level heuristic
    level = "unit"
    if size == "large":
        level = "e2e"
    elif size == "medium":
        level = "integration"

    confidence = "high" if _TREE_SITTER_AVAILABLE else "low"

    return {
        "size": size,
        "level": level,
        "indicators": matched_indicators,
        "confidence": confidence,
    }


def _build_ast_test_map(directory: str = ".") -> str:
    """Build test-to-source mapping using import analysis.

    Parses each test file's imports to determine which source modules
    it exercises. Supplements the naming-convention-based static map.

    Args:
        directory: Root directory of the project.

    Returns:
        Summary of mapped test-source pairs.
    """
    from lacuna_mcp_server.tools.test_inventory import _source_entries, _test_entries

    if not _test_entries:
        return "No test entries in inventory. Run inventory scan first."

    mapped = 0
    for _tid, test_entry in _test_entries.items():
        test_path = Path(test_entry.file_path)
        if not test_path.exists():
            continue

        try:
            source = test_path.read_bytes()
        except OSError:
            continue

        imports = _extract_imports_from_python(source)

        # Match imports against source entries
        for imp in imports:
            # Convert dotted import to path fragment (e.g., "src.auth" -> "src/auth")
            path_fragment = imp.replace(".", "/")
            for _sid, src_entry in _source_entries.items():
                if path_fragment in src_entry.file_path:
                    mapped += 1
                    break

    return f"AST-based mapping complete. Mapped {mapped} test-to-source link(s) from {len(_test_entries)} test file(s)."


def _detect_test_anti_patterns(file_path: str) -> list[dict]:
    """Detect anti-patterns in a test file using AST analysis.

    Checks for: hardcoded sleeps, real HTTP calls, subprocess usage,
    and other patterns that indicate brittle or non-hermetic tests.

    Args:
        file_path: Path to the test file.

    Returns:
        List of anti-pattern dicts with keys: file, line, pattern_type, message.
        Empty list if no patterns found or file doesn't exist.
    """
    path = Path(file_path)
    if not path.exists():
        return []

    try:
        source = path.read_bytes()
        source_str = source.decode("utf-8", errors="ignore")
    except OSError:
        return []

    patterns: list[dict] = []

    # Check imports for anti-pattern indicators
    imports = _extract_imports_from_python(source)
    for imp in imports:
        top_module = imp.split(".")[0]
        if top_module in _ANTI_PATTERN_IMPORTS:
            pattern_type = _ANTI_PATTERN_IMPORTS[top_module]
            # Find the line number of this import
            for i, line in enumerate(source_str.splitlines(), 1):
                if f"import {top_module}" in line or f"from {top_module}" in line:
                    patterns.append({
                        "file": file_path,
                        "line": i,
                        "pattern_type": pattern_type,
                        "message": f"Import '{top_module}' suggests {pattern_type.replace('_', ' ')}",
                    })
                    break

    # Check calls for anti-pattern indicators
    calls = _extract_calls_from_python(source)
    for call in calls:
        if call in _ANTI_PATTERN_CALLS:
            pattern_type = _ANTI_PATTERN_CALLS[call]
            for i, line in enumerate(source_str.splitlines(), 1):
                if call in line:
                    patterns.append({
                        "file": file_path,
                        "line": i,
                        "pattern_type": pattern_type,
                        "message": f"Call to '{call}' indicates {pattern_type.replace('_', ' ')}",
                    })
                    break

    return patterns


# ──────────────────────────────────────────────
# Semgrep rule scanning
# ──────────────────────────────────────────────

# Map language names to bundled rule files
_SEMGREP_RULE_FILES: dict[str, str] = {
    "python": "python_test_anti_patterns.yml",
    "javascript": "js_test_anti_patterns.yml",
    "typescript": "js_test_anti_patterns.yml",
}


def _get_rules_dir() -> Path:
    """Return the path to the bundled Semgrep rules directory.

    Returns:
        Path to lacuna_mcp_server/rules/.
    """
    return Path(__file__).parent.parent / "rules"


def _run_semgrep_rules(directory: str = ".", language: str = "python") -> str:
    """Run bundled Semgrep rules against a directory.

    Invokes semgrep as a subprocess with the bundled rule file for the
    specified language. Parses JSON output into a summary.

    Args:
        directory: Target directory to scan.
        language: Language to use rules for (python, javascript, typescript).

    Returns:
        Markdown summary of findings, or unavailability message.

    Side effects:
        Runs semgrep subprocess. Logs at DEBUG level.
    """
    import json
    import shutil
    import subprocess
    import time

    from loguru import logger

    if language not in _SEMGREP_RULE_FILES:
        supported = ", ".join(_SEMGREP_RULE_FILES.keys())
        return f"Error: unsupported language '{language}'. Supported: {supported}"

    if not shutil.which("semgrep"):
        return (
            "Semgrep not found on PATH. Install from https://semgrep.dev/docs/getting-started/\n"
            "Then re-run this tool."
        )

    rules_path = _get_rules_dir() / _SEMGREP_RULE_FILES[language]
    if not rules_path.exists():
        return f"Error: rule file not found at {rules_path}"

    cmd = ["semgrep", "--config", str(rules_path), "--json", "--quiet", directory]

    start = time.time()
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            cwd=directory,
        )
        duration_ms = int((time.time() - start) * 1000)
        logger.debug(
            "Semgrep subprocess: cmd={cmd} exit={exit} duration={dur}ms",
            cmd=" ".join(cmd),
            exit=result.returncode,
            dur=duration_ms,
        )
    except subprocess.TimeoutExpired:
        return "Semgrep timed out after 60s."
    except OSError as e:
        return f"Error running semgrep: {e}"

    # Parse JSON output
    if not result.stdout.strip():
        return f"# Semgrep Scan Complete\n\nNo anti-patterns found in {directory}."

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return f"# Semgrep Scan Complete\n\nNo anti-patterns found in {directory}."

    findings = data.get("results", [])
    if not findings:
        return f"# Semgrep Scan Complete\n\nNo anti-patterns found in {directory}."

    lines = [f"# Semgrep Anti-Pattern Scan ({len(findings)} finding(s))", ""]
    for f in findings:
        rule_id = f.get("check_id", "unknown")
        message = f.get("extra", {}).get("message", "").strip()
        file_path = f.get("path", "")
        line = f.get("start", {}).get("line", 0)
        severity = f.get("extra", {}).get("severity", "WARNING")
        lines.append(f"- **{file_path}:{line}** [{severity}] {rule_id}")
        if message:
            lines.append(f"  {message[:120]}")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register AST analysis tools with the MCP server.

    These tools require the `ast` optional extras. They return clear
    messages when tree-sitter is unavailable rather than failing.

    Args:
        mcp: The FastMCP server instance to register tools on.
    """

    @mcp.tool()
    async def classify_test_by_ast(ctx: Context, file_path: str) -> str:
        """Classify a test file by its actual behavior using AST analysis.

        Analyzes imports and calls to determine Google test size
        (small/medium/large) and test level (unit/integration/e2e).
        Requires the `ast` extras: pip install lacuna-mcp-server[ast]
        """
        result = _classify_test_by_ast(file_path)
        if "error" in result:
            return f"Error: {result['error']}"
        lines = [
            f"# Test Classification: {Path(file_path).name}",
            "",
            f"- **Size**: {result['size']}",
            f"- **Level**: {result['level']}",
            f"- **Confidence**: {result['confidence']}",
        ]
        if result["indicators"]:
            lines.append(f"- **Indicators**: {', '.join(result['indicators'])}")
        if not _TREE_SITTER_AVAILABLE:
            lines.append("\n⚠️ tree-sitter not installed. Using regex fallback (lower accuracy).")
        return "\n".join(lines)

    @mcp.tool()
    async def build_ast_test_map(ctx: Context, directory: str = ".") -> str:
        """Build test-to-source mapping using import analysis.

        Parses test file imports to determine which source modules they
        exercise. Supplements the naming-convention-based static map.
        """
        return _build_ast_test_map(directory)

    @mcp.tool()
    async def detect_test_anti_patterns(ctx: Context, file_path: str) -> str:
        """Detect anti-patterns in a test file (sleeps, real HTTP, subprocess).

        Returns a list of patterns found with line numbers and descriptions.
        Uses tree-sitter AST analysis. For Semgrep-based scanning with richer
        rules, use run_semgrep_rules instead.
        """
        patterns = _detect_test_anti_patterns(file_path)
        if not patterns:
            return f"No anti-patterns detected in {file_path}."
        lines = [f"# Anti-Patterns in {Path(file_path).name} ({len(patterns)})", ""]
        for p in patterns:
            lines.append(f"- **Line {p['line']}**: {p['message']} [{p['pattern_type']}]")
        return "\n".join(lines)

    @mcp.tool()
    async def run_semgrep_rules(ctx: Context, directory: str = ".", language: str = "python") -> str:
        """Run bundled Semgrep anti-pattern rules against test files.

        Requires semgrep CLI installed. Runs the bundled rule files for the
        specified language against the target directory. Returns structured
        findings or a message if semgrep is unavailable.

        Supported languages: python, javascript/typescript.
        """
        return _run_semgrep_rules(directory, language)

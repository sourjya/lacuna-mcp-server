"""Project context tools for Phase 1 of the audit workflow.

Architecture role: This is the entry point of the audit pipeline. It captures
what the server knows about the target project - languages, test runners, CI
system, scope paths, and audit mode. All subsequent phases depend on this
context: test_inventory (Phase 2) uses languages and paths to scope file
discovery, coverage_analyzer (Phases 3-4) uses repo_root to resolve paths,
and the audit_mode controls whether the server can suggest or apply fixes.

Key design decisions:
- A single global ProjectContext instance (_project_context) is mutated in
  place rather than replaced. This ensures any module holding a reference to
  it (e.g. test_inventory reading languages) always sees the latest state.
  The _clear_project_context function resets fields via setattr loop rather
  than reassignment for the same reason.
- Stack detection (_detect_project_stack) is read-only - it reports what it
  found but does NOT modify _project_context. This is intentional: the LLM
  should review detection results and explicitly call set_project_context to
  confirm. Auto-populating would skip the human-in-the-loop validation step.
- Detection uses file-presence heuristics only (checking if files/dirs exist),
  never parsing file contents. This keeps detection fast, avoids encoding
  issues, and means the server doesn't need read access to file internals.
- Enum conversion happens at the tool boundary (in _set_project_context) so
  that core logic works with typed enums, not raw strings. Invalid enum
  values raise ValueError immediately rather than silently storing bad data.

Internal flow:
1. LLM calls detect_project_stack to scan the repo for indicator files.
2. LLM reviews the detection output and calls set_project_context to confirm.
3. LLM calls validate_project_context_completeness to check Phase 1 readiness.
4. Once validated, the step_orchestrator advances to Phase 2.

See also: models/project_models.py for ProjectContext, Language, TestRunner, etc.
See also: tools/step_orchestrator.py for phase advancement logic
"""

from pathlib import Path

from lacuna_mcp_server.models.project_models import (
    AuditMode,
    CISystem,
    Language,
    ProjectContext,
    TestRunner,
)
from lacuna_mcp_server.utils.mcp_compat import Context, FastMCP

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

# The single project context instance for the audit session.
# Mutated in place (not replaced) so cross-module references stay valid.
# Reset via _clear_project_context(). Exported to .lacuna/ on demand by
# comprehensive_exporter.
_project_context = ProjectContext()

# ──────────────────────────────────────────────
# Stack detection heuristics
# File-presence only - no content parsing for speed and safety.
# ──────────────────────────────────────────────

# Maps file/dir presence to detected Language.
# Glob patterns (e.g. "*.csproj") are supported via Path.glob().
# Order doesn't matter - all matches are collected into a set.
_LANGUAGE_INDICATORS: dict[str, Language] = {
    "pyproject.toml": Language.PYTHON,
    "setup.py": Language.PYTHON,
    "setup.cfg": Language.PYTHON,
    "package.json": Language.JAVASCRIPT,
    "Cargo.toml": Language.RUST,
    "go.mod": Language.GO,
    "pom.xml": Language.JAVA,
    "build.gradle": Language.JAVA,
    "*.csproj": Language.CSHARP,
    "Gemfile": Language.RUBY,
    "composer.json": Language.PHP,
}

# Maps file/dir presence to detected TestRunner.
# Multiple config file variants are listed for frameworks that support them
# (e.g. jest.config.js, jest.config.ts, jest.config.mjs).
_RUNNER_INDICATORS: dict[str, TestRunner] = {
    "pytest.ini": TestRunner.PYTEST,
    "conftest.py": TestRunner.PYTEST,
    "jest.config.js": TestRunner.JEST,
    "jest.config.ts": TestRunner.JEST,
    "jest.config.mjs": TestRunner.JEST,
    "vitest.config.ts": TestRunner.VITEST,
    "vitest.config.js": TestRunner.VITEST,
    "Rakefile": TestRunner.RSPEC,
    "phpunit.xml": TestRunner.PHPUNIT,
}

# Maps dir/file presence to detected CISystem.
# Some indicators are directories (e.g. ".github/workflows", ".circleci")
# while others are files. Path.exists() handles both.
_CI_INDICATORS: dict[str, CISystem] = {
    ".github/workflows": CISystem.GITHUB_ACTIONS,
    ".gitlab-ci.yml": CISystem.GITLAB_CI,
    ".circleci": CISystem.CIRCLECI,
    "Jenkinsfile": CISystem.JENKINS,
    "buildspec.yml": CISystem.AWS_CODEBUILD,
}


# ──────────────────────────────────────────────
# Core logic (underscore-prefixed for direct testing)
# ──────────────────────────────────────────────


def _set_project_context(
    description: str | None = None,
    repo_root: str | None = None,
    default_branch: str | None = None,
    languages: list[str] | None = None,
    test_runners: list[str] | None = None,
    ci_system: str | None = None,
    package_managers: list[str] | None = None,
    frameworks: list[str] | None = None,
    paths_included: list[str] | None = None,
    paths_excluded: list[str] | None = None,
    audit_mode: str | None = None,
) -> str:
    """Set project context fields. Only provided (non-None) fields are updated.

    This is the core logic called by the set_project_context MCP tool. It
    accepts raw strings for enum fields and converts them to typed enum values
    via the enum constructor. Invalid values raise ValueError immediately.

    Justification: Partial updates are essential because the LLM builds up
    context incrementally - first from detection, then from user confirmation,
    then from manual adjustments. Requiring all fields at once would force
    the LLM to re-specify unchanged fields on every call.

    Args:
        description: Free-text project description.
        repo_root: Absolute path to repository root. Used by coverage_analyzer
            to resolve relative file paths in coverage reports.
        default_branch: Default git branch name (e.g. "main", "master").
        languages: List of language name strings. Each must match a Language
            enum value (e.g. "Python", "JavaScript"). Case-sensitive.
        test_runners: List of test runner name strings. Each must match a
            TestRunner enum value (e.g. "pytest", "Jest").
        ci_system: CI system name string. Must match a CISystem enum value.
        package_managers: List of package manager names (free-text, no enum).
        frameworks: List of framework names (free-text, no enum).
        paths_included: Paths to include in audit scope. Empty means "all".
        paths_excluded: Paths to exclude from audit scope. Empty means "none".
        audit_mode: Audit mode string. Must match AuditMode enum value
            ("review", "suggest", "apply").

    Returns:
        Confirmation string with count of fields updated.

    Raises:
        ValueError: If any enum string doesn't match its enum's values.

    Side effects:
        Mutates the global _project_context instance in place.
    """
    updated = 0

    if description is not None:
        _project_context.description = description
        updated += 1
    if repo_root is not None:
        _project_context.repo_root = repo_root
        updated += 1
    if default_branch is not None:
        _project_context.default_branch = default_branch
        updated += 1
    if languages is not None:
        _project_context.languages = [Language(lang) for lang in languages]
        updated += 1
    if test_runners is not None:
        _project_context.test_runners = [TestRunner(r) for r in test_runners]
        updated += 1
    if ci_system is not None:
        _project_context.ci_system = CISystem(ci_system)
        updated += 1
    if package_managers is not None:
        _project_context.package_managers = package_managers
        updated += 1
    if frameworks is not None:
        _project_context.frameworks = frameworks
        updated += 1
    if paths_included is not None:
        _project_context.paths_included = paths_included
        updated += 1
    if paths_excluded is not None:
        _project_context.paths_excluded = paths_excluded
        updated += 1
    if audit_mode is not None:
        _project_context.audit_mode = AuditMode(audit_mode)
        updated += 1

    return f"Project context updated: {updated} field(s) set."


def _get_project_context() -> str:
    """Return the current project context as a markdown summary.

    Justification: The LLM needs a human-readable view of the context to
    verify it's correct before proceeding to Phase 2. Markdown formatting
    makes it easy to display in chat.

    Returns:
        Markdown-formatted string showing all context fields and their
        current values. Unset fields show "Not set".
    """
    ctx = _project_context
    langs = ", ".join(lang.value for lang in ctx.languages) or "Not set"
    runners = ", ".join(r.value for r in ctx.test_runners) or "Not set"
    ci = ctx.ci_system.value if ctx.ci_system else "Not set"

    return (
        "# Project Context\n\n"
        f"- **Description**: {ctx.description or 'Not set'}\n"
        f"- **Repo Root**: {ctx.repo_root or 'Not set'}\n"
        f"- **Default Branch**: {ctx.default_branch}\n"
        f"- **Languages**: {langs}\n"
        f"- **Test Runners**: {runners}\n"
        f"- **CI System**: {ci}\n"
        f"- **Package Managers**: {', '.join(ctx.package_managers) or 'Not set'}\n"
        f"- **Frameworks**: {', '.join(ctx.frameworks) or 'Not set'}\n"
        f"- **Paths Included**: {', '.join(ctx.paths_included) or 'All'}\n"
        f"- **Paths Excluded**: {', '.join(ctx.paths_excluded) or 'None'}\n"
        f"- **Audit Mode**: {ctx.audit_mode.value}\n"
    )


def _clear_project_context() -> str:
    """Reset project context to defaults.

    Resets fields in-place via setattr loop rather than replacing the object.
    This preserves any existing references to _project_context held by other
    modules (e.g. test_inventory checking languages during a scan).

    Justification: Object replacement would break cross-module references.
    The setattr approach is slightly more complex but guarantees referential
    integrity across the in-memory state graph.

    Returns:
        Confirmation string.

    Side effects:
        Resets all fields on _project_context to ProjectContext() defaults.
    """
    defaults = ProjectContext()
    for field in ProjectContext.model_fields:
        setattr(_project_context, field, getattr(defaults, field))
    return "Project context cleared."


def _validate_project_context_completeness() -> str:
    """Check that minimum required fields are set for Phase 1 completion.

    Required fields: description, at least one language, at least one test
    runner. These are the minimum the server needs to scope Phase 2 inventory
    scanning. Other fields (repo_root, ci_system, etc.) are useful but not
    blocking.

    Justification: The step_orchestrator checks this before allowing phase
    advancement. Without at least a language and test runner, the inventory
    scanner can't classify files correctly.

    Returns:
        "Ready to proceed" message if complete, or a string listing the
        missing fields with count.
    """
    missing: list[str] = []
    if not _project_context.description:
        missing.append("description")
    if not _project_context.languages:
        missing.append("languages (at least one)")
    if not _project_context.test_runners:
        missing.append("test_runners (at least one)")

    if not missing:
        return "Project context is complete. Ready to proceed to Phase 2."
    return f"Incomplete - {len(missing)} missing field(s): {', '.join(missing)}"


def _detect_project_stack(directory: str = ".") -> str:
    """Detect languages, test runners, and CI from file presence heuristics.

    Scans the given directory for indicator files/dirs defined in the module-level
    _LANGUAGE_INDICATORS, _RUNNER_INDICATORS, and _CI_INDICATORS dicts. Reports
    what was found but does NOT modify _project_context - the LLM should review
    results and explicitly call set_project_context to confirm.

    Justification: Auto-detection saves the LLM from guessing, but auto-populating
    would skip the human-in-the-loop validation step. The two-step flow (detect
    then confirm) prevents silent misconfiguration.

    Args:
        directory: Root directory to scan. Defaults to current directory.
            Typically set to the repo root.

    Returns:
        Markdown-formatted detection results showing detected languages,
        test runners, and CI systems, plus a reminder to confirm via
        set_project_context.
    """
    root = Path(directory)
    languages: set[Language] = set()
    runners: set[TestRunner] = set()
    ci_systems: set[CISystem] = set()

    # Check language indicators - glob patterns (containing "*") use Path.glob(),
    # while exact filenames use Path.exists() for efficiency.
    for indicator, lang in _LANGUAGE_INDICATORS.items():
        if "*" in indicator:
            if list(root.glob(indicator)):
                languages.add(lang)
        elif (root / indicator).exists():
            languages.add(lang)

    # Check test runner indicators - all are exact filenames.
    for indicator, runner in _RUNNER_INDICATORS.items():
        if (root / indicator).exists():
            runners.add(runner)

    # Check CI indicators - some are directories (e.g. ".github/workflows"),
    # some are files. Path.exists() handles both transparently.
    for indicator, ci in _CI_INDICATORS.items():
        if (root / indicator).exists():
            ci_systems.add(ci)

    # Build report
    lines = ["# Detected Project Stack", ""]
    lines.append(f"**Languages**: {', '.join(lang.value for lang in languages) or 'None detected'}")
    lines.append(f"**Test Runners**: {', '.join(r.value for r in runners) or 'None detected'}")
    lines.append(f"**CI Systems**: {', '.join(c.value for c in ci_systems) or 'None detected'}")
    lines.append("")
    lines.append("Use `set_project_context` to confirm or adjust these values.")
    return "\n".join(lines)


# ──────────────────────────────────────────────
# MCP tool registration
# ──────────────────────────────────────────────


def register_tools(mcp: FastMCP) -> None:
    """Register project context tools with the MCP server.

    Follows the register_tools(mcp) pattern used by all tool modules in tools/.
    Each tool is a thin async wrapper around the underscore-prefixed core logic
    functions above. The separation exists so core logic can be tested directly
    without spinning up an MCP server.

    Args:
        mcp: The FastMCP server instance to register tools on.

    Side effects:
        Registers 5 tools on the MCP server: set, get, clear, validate, detect.
    """

    @mcp.tool()
    async def set_project_context(
        ctx: Context,
        description: str | None = None,
        repo_root: str | None = None,
        default_branch: str | None = None,
        languages: list[str] | None = None,
        test_runners: list[str] | None = None,
        ci_system: str | None = None,
        package_managers: list[str] | None = None,
        frameworks: list[str] | None = None,
        paths_included: list[str] | None = None,
        paths_excluded: list[str] | None = None,
        audit_mode: str | None = None,
    ) -> str:
        """Set project context for the audit. Only provided fields are updated.

        Call this to configure the project scope before starting the audit.
        Accepts language names, test runner names, CI system name as strings.
        """
        return _set_project_context(
            description=description,
            repo_root=repo_root,
            default_branch=default_branch,
            languages=languages,
            test_runners=test_runners,
            ci_system=ci_system,
            package_managers=package_managers,
            frameworks=frameworks,
            paths_included=paths_included,
            paths_excluded=paths_excluded,
            audit_mode=audit_mode,
        )

    @mcp.tool()
    async def get_project_context(ctx: Context) -> str:
        """Get the current project context as a markdown summary.

        Shows all configured fields including languages, test runners,
        CI system, scope paths, and audit mode.
        """
        return _get_project_context()

    @mcp.tool()
    async def clear_project_context(ctx: Context) -> str:
        """Reset the project context to defaults.

        Clears all fields. Use this to start over with project configuration.
        """
        return _clear_project_context()

    @mcp.tool()
    async def validate_project_context_completeness(ctx: Context) -> str:
        """Check if the project context has all required fields set.

        Required: description, at least one language, at least one test runner.
        Call this before advancing to Phase 2.
        """
        return _validate_project_context_completeness()

    @mcp.tool()
    async def detect_project_stack(ctx: Context, directory: str = ".") -> str:
        """Auto-detect languages, test runners, and CI from repo files.

        Scans for indicator files (pyproject.toml, package.json, conftest.py,
        .github/workflows/, etc.) and reports findings. Does NOT modify the
        project context - review the results and use set_project_context to confirm.
        """
        return _detect_project_stack(directory=directory)

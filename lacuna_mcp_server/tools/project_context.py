"""Project context tools for Phase 1 of the audit workflow.

Provides 5 MCP tools for managing project metadata: set, get, clear,
validate, and detect. The detect tool uses file-presence heuristics
to identify languages, test runners, and CI systems without parsing
file contents.

Global state: _project_context holds the current ProjectContext instance.
Reset via _clear_project_context(). Exported to .lacuna/ on demand.

See also: models/project_models.py for the data model.
"""

from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP

from lacuna_mcp_server.models.project_models import (
    AuditMode,
    CISystem,
    Language,
    ProjectContext,
    TestRunner,
)

# ──────────────────────────────────────────────
# Module-level state
# ──────────────────────────────────────────────

_project_context = ProjectContext()

# ──────────────────────────────────────────────
# Stack detection heuristics
# File-presence only - no content parsing.
# ──────────────────────────────────────────────

# Maps file/dir presence to detected Language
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

# Maps file/dir presence to detected TestRunner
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

# Maps dir/file presence to detected CISystem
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
    """Set project context fields. Only provided fields are updated.

    Accepts raw strings for enum fields and converts them to enum values.
    This is the core logic called by the MCP tool handler.

    Args:
        description: Free-text project description.
        repo_root: Absolute path to repository root.
        default_branch: Default git branch name.
        languages: List of language names (must match Language enum values).
        test_runners: List of test runner names (must match TestRunner enum).
        ci_system: CI system name (must match CISystem enum).
        package_managers: List of package manager names.
        frameworks: List of framework names.
        paths_included: Paths to include in audit scope.
        paths_excluded: Paths to exclude from audit scope.
        audit_mode: Audit mode string (must match AuditMode enum).

    Returns:
        Confirmation string with count of fields updated.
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
    """Return the current project context as markdown.

    Returns:
        Markdown-formatted string showing all context fields.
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

    Resets fields in-place rather than replacing the object so that
    any existing references (e.g. in tests or other modules) stay valid.

    Returns:
        Confirmation string.
    """
    defaults = ProjectContext()
    for field in ProjectContext.model_fields:
        setattr(_project_context, field, getattr(defaults, field))
    return "Project context cleared."


def _validate_project_context_completeness() -> str:
    """Check that minimum required fields are set.

    Required for Phase 1 completion: description, at least one language,
    and at least one test runner.

    Returns:
        String indicating pass/fail with details on missing fields.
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
    """Detect languages, test runners, and CI from file presence.

    Scans the directory for indicator files/dirs and reports what was
    found. Does NOT modify the global project context - the user should
    review and confirm via set_project_context.

    Args:
        directory: Root directory to scan. Defaults to current directory.

    Returns:
        Markdown-formatted detection results.
    """
    root = Path(directory)
    languages: set[Language] = set()
    runners: set[TestRunner] = set()
    ci_systems: set[CISystem] = set()

    # Check language indicators
    for indicator, lang in _LANGUAGE_INDICATORS.items():
        if "*" in indicator:
            if list(root.glob(indicator)):
                languages.add(lang)
        elif (root / indicator).exists():
            languages.add(lang)

    # Check test runner indicators
    for indicator, runner in _RUNNER_INDICATORS.items():
        if (root / indicator).exists():
            runners.add(runner)

    # Check CI indicators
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

    Follows the register_tools(mcp) pattern used by all tool modules.
    Each tool is a thin async wrapper around the underscore-prefixed
    core logic functions above.

    Args:
        mcp: The FastMCP server instance to register tools on.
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

"""Project context data models for Phase 1 of the audit workflow.

Defines the enums and Pydantic model that capture what the server knows
about the target project: languages, test runners, CI system, scope, and
audit mode. Populated by tools in tools/project_context.py.

Architecture role: This is the first data collected in the audit pipeline.
All subsequent phases (inventory, coverage, gap detection) depend on the
project context to scope their analysis. The context acts as a filter -
paths_included/paths_excluded control what gets scanned.

Key design decisions:
- Enums use str base class so values serialize as human-readable strings
  in JSON output, not integer codes.
- AuditMode defaults to REVIEW (read-only) as a safety measure - the
  server must never write files unless explicitly upgraded to APPLY mode.
- ci_system is Optional[CISystem] rather than defaulting to NONE because
  None means "not yet detected" while NONE means "confirmed no CI exists".

See also: docs/architecture/master-spec.md section 5.1
"""

from enum import Enum

from pydantic import BaseModel, Field

# ──────────────────────────────────────────────
# Enums - constrained values for project metadata
# ──────────────────────────────────────────────


class Language(str, Enum):
    """Programming languages detectable by stack detection.

    OTHER is the escape hatch for languages not explicitly listed.
    Values are human-readable strings shown in reports.
    """

    PYTHON = "Python"
    JAVASCRIPT = "JavaScript"
    TYPESCRIPT = "TypeScript"
    JAVA = "Java"
    GO = "Go"
    RUST = "Rust"
    CSHARP = "C#"
    RUBY = "Ruby"
    PHP = "PHP"
    CPP = "C++"
    OTHER = "Other"


class TestRunner(str, Enum):
    """Test frameworks detectable from config files.

    Detection is file-presence only (e.g. pytest.ini, jest.config.*).
    OTHER covers frameworks not in this list.
    """

    PYTEST = "pytest"
    JEST = "Jest"
    VITEST = "Vitest"
    JUNIT = "JUnit"
    GO_TEST = "go test"
    CARGO_TEST = "cargo test"
    RSPEC = "RSpec"
    PHPUNIT = "PHPUnit"
    OTHER = "Other"


class CISystem(str, Enum):
    """CI/CD platforms detectable from repo config files.

    NONE means the project has no CI - distinct from "not yet detected"
    which is represented by ci_system=None on ProjectContext.
    """

    GITHUB_ACTIONS = "GitHub Actions"
    GITLAB_CI = "GitLab CI"
    CIRCLECI = "CircleCI"
    JENKINS = "Jenkins"
    AWS_CODEBUILD = "AWS CodeBuild"
    OTHER = "Other"
    NONE = "None"


class AuditMode(str, Enum):
    """Permission level for the audit session.

    Controls what the server is allowed to do:
    - review: read-only analysis (safe default)
    - suggest: analysis + draft fixes shown in output (no file writes)
    - apply: analysis + write fixes within scope (requires user approval)
    """

    REVIEW = "review"
    SUGGEST = "suggest"
    APPLY = "apply"


# ──────────────────────────────────────────────
# ProjectContext model
# ──────────────────────────────────────────────


class ProjectContext(BaseModel):
    """Phase 1 audit scope - everything the server knows about the target project.

    Populated by set_project_context or detect_project_stack, then locked
    before proceeding to Phase 2. Analogous to BusinessContext in the
    threat-modeling server.
    """

    description: str = Field(default="", description="Free-text project description")
    repo_root: str = Field(default="", description="Absolute path to repository root")
    default_branch: str = Field(default="main", description="Default git branch name")
    languages: list[Language] = Field(default_factory=list, description="Detected or specified programming languages")
    test_runners: list[TestRunner] = Field(default_factory=list, description="Detected or specified test frameworks")
    ci_system: CISystem | None = Field(default=None, description="CI/CD platform, None means not yet detected")
    package_managers: list[str] = Field(default_factory=list, description="Package managers (e.g. uv, npm, cargo)")
    frameworks: list[str] = Field(default_factory=list, description="Application frameworks (e.g. FastAPI, React)")
    paths_included: list[str] = Field(default_factory=list, description="Paths to include in audit scope")
    paths_excluded: list[str] = Field(default_factory=list, description="Paths to exclude from audit scope")
    audit_mode: AuditMode = Field(default=AuditMode.REVIEW, description="Permission level: review, suggest, or apply")

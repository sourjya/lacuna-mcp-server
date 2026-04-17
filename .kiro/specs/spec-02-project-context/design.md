# spec-02-project-context: Design

## Architecture

```
lacuna_mcp_server/
├── models/
│   └── project_models.py       # Language, TestRunner, CISystem, AuditMode, ProjectContext
└── tools/
    └── project_context.py      # set/get/detect/validate/clear tools
```

## models/project_models.py

```python
class Language(str, Enum):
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
    GITHUB_ACTIONS = "GitHub Actions"
    GITLAB_CI = "GitLab CI"
    CIRCLECI = "CircleCI"
    JENKINS = "Jenkins"
    AWS_CODEBUILD = "AWS CodeBuild"
    OTHER = "Other"
    NONE = "None"

class AuditMode(str, Enum):
    REVIEW = "review"
    SUGGEST = "suggest"
    APPLY = "apply"

class ProjectContext(BaseModel):
    description: str = ""
    repo_root: str = ""
    default_branch: str = "main"
    languages: list[Language] = []
    test_runners: list[TestRunner] = []
    ci_system: CISystem | None = None
    package_managers: list[str] = []
    frameworks: list[str] = []
    paths_included: list[str] = []
    paths_excluded: list[str] = []
    audit_mode: AuditMode = AuditMode.REVIEW
```

## tools/project_context.py

Global state: `project_context = ProjectContext()`

### Stack Detection Logic

File-presence heuristics (no content parsing):

| File | Detects |
|------|---------|
| `pyproject.toml`, `setup.py` | Python |
| `package.json` | JavaScript/TypeScript |
| `Cargo.toml` | Rust |
| `go.mod` | Go |
| `pom.xml`, `build.gradle` | Java |
| `pytest.ini`, `conftest.py`, `[tool.pytest]` in pyproject.toml | pytest |
| `jest.config.*` | Jest |
| `vitest.config.*` | Vitest |
| `.github/workflows/` | GitHub Actions |
| `.gitlab-ci.yml` | GitLab CI |
| `Jenkinsfile` | Jenkins |

### Tools

| Tool | Args | Returns |
|------|------|---------|
| `set_project_context` | All ProjectContext fields | Confirmation + field count |
| `get_project_context` | None | Markdown-formatted context |
| `detect_project_stack` | `directory: str = "."` | Detected stack (does not auto-set) |
| `validate_project_context_completeness` | None | Pass/fail with missing fields |
| `clear_project_context` | None | Confirmation |

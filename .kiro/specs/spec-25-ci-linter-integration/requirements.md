# Spec 25: CI Linter Integration

## Overview

Integrate external CI configuration linters (actionlint for GitHub Actions, GitLab CI Lint API, circleci config validate) into the Phase 7 CI audit. Currently the CI auditor does structural analysis of YAML; this adds syntax and semantic validation via purpose-built linters.

## User Stories

1. **As an auditor**, I want GitHub Actions workflows validated by actionlint, so that syntax errors, invalid expressions, and deprecated features are caught.
   - AC: `lint_ci_config` runs actionlint on `.github/workflows/*.yml` and returns structured findings.

2. **As an auditor**, I want GitLab CI configs validated by the GitLab CI Lint API, so that pipeline syntax errors are caught before they fail in CI.
   - AC: `lint_ci_config` validates `.gitlab-ci.yml` via the lint endpoint (or local `glab` CLI).

3. **As an auditor**, I want CircleCI configs validated by `circleci config validate`, so that config errors are caught.
   - AC: `lint_ci_config` validates `.circleci/config.yml` via the circleci CLI.

4. **As an auditor**, I want linter findings integrated into the CI findings store, so that they appear in the audit report alongside structural findings.
   - AC: Linter issues are stored as CI- prefixed findings with gap_type=Misconfigured.

## Non-Functional Requirements

- Linters are invoked as subprocesses - no Python library dependencies.
- If a linter binary is not installed, skip gracefully and report "linter unavailable" in output.
- Timeout: 30 seconds per linter invocation.
- Output parsing handles actionlint JSON format, GitLab API JSON, and circleci stderr.
- Every subprocess call logs at DEBUG level: command, args, cwd, exit_code, duration_ms, stderr preview (first 500 chars).

## Out of Scope

- Installing linter binaries on behalf of the user.
- Azure DevOps, Jenkins, or other CI systems (future spec).
- Auto-fixing CI config issues.

# Detection rules

[Back to the README](../../README.md) · [Guide index](README.md)

What Lacuna looks for, how it tags each finding, and how it decides what to fix first.

## What gaps does it find?

| Gap Type | What it means | Example |
|----------|--------------|---------|
| **Missing** | No test exists for the code | `src/auth.py` has no test |
| **Weak** | Test exists but assertions are shallow | Checks status 200, never the body |
| **Redundant** | Duplicate coverage | 5 tests all checking the same happy path |
| **Brittle** | Flaky, order-dependent, timing-sensitive | `sleep()`, shared state, retry loops |
| **Slow** | Too slow for its level | Unit test that hits a real database |
| **Misconfigured** | CI or gate setup undermines tests | `make test \| tee log` without `pipefail` |

## Local gate rules (LG-01..06)

Besides hosted CI files, Lacuna checks the gates developers run locally: Makefiles (`*.mk`), shell scripts, `run:` steps in `.github/workflows/*.yml`, git hooks (`.githooks/`, `.husky/`, `hooks/`), `.ci-config` files, test fixtures and tsconfig files. Every finding is `misconfigured`.

| Rule | Detects | Blocking |
|------|---------|:---:|
| LG-01 | A test/check command piped with no `pipefail`, so the pipe hides its exit code | No (advisory in v1.0.1) |
| LG-02 | A lint/type-check/test command whose failure is swallowed (`\|\| true`, `\|\| :`, `\|\| echo`, `; true`, `set +e` ... `exit 0`, `/dev/null`, `continue-on-error: true` on a workflow test step) | No (advisory in v1.0.1) |
| LG-03 | A fixture calling `pytest.skip` inside an `except` around a connection | No |
| LG-04 | A test-count baseline below 80% of the tests counted | No |
| LG-05 | A function-scoped fixture that creates or drops the whole schema | No |
| LG-06 | An app-build tsconfig with no `strict` setting | No |

Only blocking findings fail `lacuna scan`; see [exit codes](scan-cli.md#exit-codes). LG-01 and LG-02 read shell commands token by token, so quoted text and comments do not trigger them; they stay advisory until a full shell parser replaces those heuristics.

## R-QPS classification

Every finding is tagged on four dimensions:

| Dimension | What it measures | Scale |
|-----------|-----------------|-------|
| **R**isk | Business impact if this code fails | 1 (cosmetic) to 5 (security/compliance/money) |
| **Q**uadrant | Agile testing quadrant | Q1 to Q4 |
| **P**yramid | Test pyramid level | Unit / Integration / E2E |
| **S**ize | Google test size | Small / Medium / Large |

Where each dimension comes from is in [Credits](credits.md).

## Priority scoring

```
priority = 0.30 x risk + 0.20 x usage + 0.15 x complexity + 0.15 x testability + 0.20 x roi
```

| Tier | Score | Action |
|------|-------|--------|
| **NOW** | >= 3.5 | Fix this sprint |
| **NEXT** | >= 2.5 | Schedule next sprint |
| **LATER** | < 2.5 | Backlog |

Weights are configurable via `set_scoring_weights` (full profile).

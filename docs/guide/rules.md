# Detection rules

[Back to the README](../../README.md) · [Guide index](README.md)

The single list of every rule Lacuna checks: what it finds, how bad it is, whether it can fail the gate, and how to fix it. [Methodology](methodology.md) explains *why* each rule exists.

This page must match the code. `tests/unit/test_docs_consistency.py` fails when a rule in the code is missing here, when an LG row's Blocking cell disagrees with the code, or when the tier thresholds drift.

## The six gap types

Every finding has one gap type. The type says what kind of fix it needs.

| Gap type | What it means | Example | Usual fix |
|----------|---------------|---------|-----------|
| **Missing** | No test exists for the code, or for a kind of risk (speed, bad input) | `src/auth.py` has no test | Write the test |
| **Weak** | A test exists but proves little | Checks status 200, never the body | Strengthen assertions, cover branches |
| **Redundant** (planned) | Several tests check the same thing | 5 tests on one happy path | Merge or delete |
| **Brittle** | The test can fail for reasons unrelated to the code | `sleep()`, shared state, real network | Isolate it |
| **Slow** (planned) | The test is too slow for its level | A unit test that hits a real database | Move it to the right level |
| **Misconfigured** | CI or a local gate undermines the tests | `make test \| tee log` without `pipefail` | Fix the gate |

Redundant and Slow are **planned**: no `lacuna scan` rule produces them yet (see `redundant-group` and `size-mismatch` on [Pillars](pillars.md)). Today they come only from the guided audit (`full` profile), where an agent adds them as `source: model` findings.

## Rule registry

**Blocking:** only a blocking finding (`blocking: true`, `source: tool`) fails `lacuna scan` with exit code 1; see [exit codes](scan-cli.md#exit-codes). In v1.0.1 **no rule is blocking**. The gate still fails on a stale baseline entry or a tool error.

**Risk** is the R in R-QPS: 1 (cosmetic) to 5 (security, money). It is the rule's default; scoring can raise it.

### Coverage and test-mapping rules

| Rule ID | Gap type | Detects | Risk | Blocking | Fix | Files checked |
|---------|----------|---------|:---:|:---:|-----|---------------|
| `lacuna-unmapped-source` | missing | No test maps to a source file by name or coverage (skips tests/docs/examples, `conftest.py`, files with no executable code) | 2 | No | Add a test file that imports and exercises it | Source files + coverage report |
| `lacuna-low-coverage` | weak | Line coverage below the 50% floor | 3 | No | Add tests for the main branches | Coverage report (`coverage.xml`, lcov) |
| `lacuna-weak-branches` | weak | High line coverage, branch coverage below 50% | 3 | No | Test the untaken branches | Coverage report |
| `lacuna-changed-untested` | missing | With `--changed REF`: lines changed since REF that the coverage report shows no test ran | 3 | No | Test the changed lines, then regenerate coverage | `git diff -U0 REF` + coverage report |
| `lacuna-incidental-coverage` | weak | Only unrelated tests run the file; none targets it | 2 | No | Add a test that imports and asserts on it | Coverage contexts |

### Deep checks

| Rule ID | Gap type | Detects | Risk | Blocking | Fix | Files checked |
|---------|----------|---------|:---:|:---:|-----|---------------|
| `lacuna-mutation-candidate` | weak | Business-critical code covered, but assertions may be shallow | 4 | No | Run mutmut or Stryker; strengthen assertions | Coverage report + risk keywords |
| `lacuna-flaky-test` | brittle | Test name or path suggests timing or shared state | 3 | No | Replace sleeps with polling; isolate state | Test files |
| `lacuna-no-benchmark` | missing | Performance-sensitive path with no benchmark | 2 | No | Add a benchmark or timing-budget test | Source files |
| `lacuna-no-fuzz-test` | missing | Parser or input handler with no fuzz or property test | 3 | No | Add a Hypothesis test with malformed input | Source files |
| `lacuna-isolation-check` | brittle | Large or end-to-end test may share data or state | 2 | No | Function-scoped fixtures; roll back state | Test files |

### Opt-in command: `lacuna pseudo-test`

| Rule ID | Gap type | Detects | Risk | Blocking | Fix | Files checked |
|---------|----------|---------|:---:|:---:|-----|---------------|
| `lacuna-pseudo-tested` | weak | A covered function whose body can be replaced by a bare `return` and no covering test fails | 3 | No | Assert on the function's result or side effect | coverage.py JSON with per-test contexts + the covering tests |

Runs only through `lacuna pseudo-test`, never in `lacuna scan`, because it edits source files (and restores them). See [the scan CLI](scan-cli.md#opt-in-lacuna-pseudo-test).

### Hosted CI rules

These run only on CI files that run a test command (pytest, `npm test`, `go test`, ...), so release, lint and docs workflows are not checked. There is no fail-fast rule: GitHub already defaults `strategy.fail-fast` to true.

| Rule ID | Gap type | Detects | Risk | Blocking | Fix | Files checked |
|---------|----------|---------|:---:|:---:|-----|---------------|
| `lacuna-ci-matrix` | misconfigured | Only one runtime version tested | 2 | No | Add `strategy.matrix` | `.github/workflows/*.yml` |
| `lacuna-ci-artifacts` | misconfigured | Failed test output lost with the runner | 2 | No | Upload reports with `actions/upload-artifact` | `.github/workflows/*.yml` |
| `lacuna-ci-coverage` | misconfigured | Coverage never measured in CI | 3 | No | Run coverage in CI and upload it | `.github/workflows/*.yml` |
| `lacuna-ci-lint` | misconfigured | The CI linter reported a config problem | 2 | No | Apply the linter's change | `.github/workflows/*.yml` |

### Local gate rules (LG-01 to LG-06)

These check the gates developers run on their own machine: Makefiles (`*.mk`), shell scripts, `run:` steps in `.github/workflows/*.yml`, git hooks (`.githooks/`, `.husky/`, `hooks/`), `.ci-config` files, test fixtures and tsconfig files. Every finding is `misconfigured`. Source: `lacuna_mcp_server/tools/local_gate_auditor.py`.

| Rule | Detects | Risk | Fix | Files checked | Blocking |
|------|---------|:---:|-----|---------------|:---:|
| LG-01 | A test/check command piped with no `pipefail`, so the pipe hides its exit code | 4 | Drop the pipe, or set `-o pipefail` | Makefiles, shell, hooks, workflow `run:` | No (advisory since v1.0.1) |
| LG-02 | A lint/type-check/test command whose failure is swallowed (`\|\| true`, `\|\| :`, `\|\| echo`, `; true`, `set +e` ... `exit 0`, `/dev/null`, `continue-on-error: true` on a workflow test step) | 4 | Let the exit code reach the gate | Makefiles, shell, hooks, workflow `run:` | No (advisory since v1.0.1) |
| LG-03 | A fixture calling `pytest.skip` inside an `except` around a connection | 2 | Fail the fixture or `xfail` with a reason | `conftest.py`, test fixtures | No |
| LG-04 | A test-count baseline below 80% of the tests counted | 2 | Raise the baseline to at least 80% | `.ci-config` | No |
| LG-05 | A function-scoped fixture that creates or drops the whole schema | 2 | Session-scoped schema, per-test transactions | `conftest.py`, test fixtures | No |
| LG-06 | An app-build tsconfig with no `strict` setting | 2 | Set `"strict": true` | `tsconfig*.json` | No |

LG-01 and LG-02 read shell commands token by token, so quoted text and comments do not trigger them. In v1.0 they blocked, but the line matcher produced mostly false findings; they stay advisory until a full shell parser replaces the token heuristics.

### Test anti-pattern rules (Semgrep)

Bundled in `lacuna_mcp_server/rules/*.yml`, run with Semgrep through the MCP server, and read by `explain_rule`. Three of them also run in `lacuna scan` as Python `ast` checks with the same rule IDs: `lacuna-no-assertion`, `lacuna-hardcoded-sleep` and `lacuna-real-http-requests` (see [test-code checks](scan-cli.md#test-code-checks)).

| Rule ID | Gap type | Detects | Semgrep severity | Blocking | Files checked |
|---------|----------|---------|:---:|:---:|---------------|
| `lacuna-hardcoded-sleep` | brittle | `time.sleep()` with a literal in a test | WARNING | No | Python tests |
| `lacuna-asyncio-sleep-literal` | brittle | `asyncio.sleep()` with a literal in a test | WARNING | No | Python tests |
| `lacuna-real-http-requests` | brittle | A real `requests` call in a test | WARNING | No | Python tests |
| `lacuna-real-httpx` | brittle | A real `httpx` call in a test | WARNING | No | Python tests |
| `lacuna-subprocess-in-test` | brittle | A test that starts a subprocess | WARNING | No | Python tests |
| `lacuna-no-assertion` | weak | A test function with no assertion | ERROR | No | Python tests |
| `lacuna-shared-mutable-state` | brittle | Module-level mutable state used by tests | WARNING | No | Python tests |
| `lacuna-fixed-retry-count` | brittle | A fixed retry loop hiding flakiness | WARNING | No | Python tests |
| `lacuna-js-settimeout-in-test` | brittle | `setTimeout` in a test | WARNING | No | JS/TS tests |
| `lacuna-js-real-fetch` | brittle | A real `fetch` call in a test | WARNING | No | JS/TS tests |
| `lacuna-js-real-axios` | brittle | A real `axios` call in a test | WARNING | No | JS/TS tests |
| `lacuna-js-no-assertion` | weak | A test with no `expect` | ERROR | No | JS/TS tests |

Ask the MCP server `explain_rule` with any rule ID above for its why and fix lines.

## R-QPS classification

R-QPS is Lacuna's own way to tag a finding. It joins four ideas from testing research into one tag; where each comes from is in [Credits](credits.md).

| Letter | Dimension | What it measures | Scale |
|--------|-----------|------------------|-------|
| **R** | Risk | Harm if this code fails | 1 (cosmetic) to 5 (security, compliance, money) |
| **Q** | Quadrant | Agile testing quadrant | Q1 to Q4 |
| **P** | Pyramid | Test pyramid level | Unit / Integration / E2E |
| **S** | Size | Google test size | Small / Medium / Large |

**Today only Risk is filled in.** Every finding carries a risk score. The Quadrant, Pyramid and Size fields exist in the finding model but no rule sets them yet, so they are empty in `findings.json`.

## Ranking (R-QPS v2)

Every finding gets two levels, each 1 to 5, and their product:

```
exposure = impact x likelihood
```

- **Impact**: how much the finding's area matters, from `.lacuna/impact.json` (or the draft, marked "impact assumed").
- **Likelihood**: how often the file changes (commits in the last 12 months and branch count), +1 when changed lines have no covering test.

Source: `lacuna_mcp_server/tools/ranking.py`. Design: [ADR-001](../decisions/ADR-001-r-qps-v2.md).

| Tier | Rule | Action |
|------|------|--------|
| **NOW** | exposure 15 or more, or a blocking Trust finding | Fix this sprint |
| **NEXT** | exposure 8 to 14, or impact 5 | Schedule next sprint |
| **CHECK** | would be NOW or NEXT, but confidence is low | A person confirms first |
| **LATER** | the rest | Backlog |

Priority decides order, not the gate: a NOW finding that is not blocking does not fail `lacuna scan`.

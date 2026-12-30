# Designing an Agent-Friendly Prompt and Workflow for Test Gap Discovery

> **Archived draft (LCN-12, 2026-12-30).** This research draft is kept for history only. Its citation markers (such as `【65†L61-L69】` or `turn16view4`) came from the tool that wrote it and point nowhere; they cannot be followed. Do not cite this file. The current research is [`docs/research/r-qps-v2.md`](../research/r-qps-v2.md).

## Executive Summary

The strongest design for a testing-coverage and quality auditor is a **single, read-only manager agent** with a strict output contract, explicit tool-use rules, bounded scope, and a requirement to show evidence before making recommendations. Official guidance from entity["company","OpenAI","ai company"] and entity["organization","Anthropic","ai research company"] converges on the same fundamentals: define the role clearly, make tool expectations explicit, structure prompts with tagged sections, use schema-constrained outputs, and iterate with evals rather than gut feel. OpenAI also recommends maximizing a single agent’s capabilities before splitting into multi-agent orchestration, because additional agents add complexity and overhead. citeturn16view4turn17view4turn18view1turn18view2turn16view2turn17view3

For a tool whose job is to discover testing gaps, the operating model should be **evidence-first and layered**: inventory the repository and pipeline, map tests to code paths statically, confirm execution dynamically with per-test coverage where possible, then apply more expensive checks only where they will pay off, especially mutation testing, flaky-test analysis, performance regression checks, data and environment validation, and CI orchestration review. That sequencing matters because coverage is useful for locating under-tested areas, but it is not a reliable proxy for test effectiveness; mutation testing is stronger, but more expensive and operationally trickier. citeturn19view5turn15view0turn15view1turn13view5turn30view1turn26view2turn14view4turn14view5

There is **no single, universally adopted STRIDE-equivalent for testing gaps**. In practice, the closest thing is a composite methodology built from four mature lenses: **risk-based testing** to decide what matters most, **Agile Testing Quadrants** to ensure breadth of coverage, the **Test Pyramid** to keep the portfolio economically balanced, and **test sizes** to classify isolation and dependency scope. Used together, they give you a practical taxonomic backbone for a machine auditor. citeturn32search0turn32search1turn32search2turn32search3turn32search7

Because you are building an MCP-style auditing tool, the output should mirror the dual-artifact pattern already implied by your uploaded reference material: **machine-readable JSON for automation and a human-readable report for engineers and reviewers**. fileciteturn0file0 fileciteturn0file1

## Prompt Design and Gap Frameworks

The agent should be assigned a role like this: **“You are a senior software test architecture auditor. Your job is to identify where the project’s tests are missing, weak, redundant, flaky, misleading, slow, or mis-orchestrated. You do not change code unless explicitly authorized. You must produce evidence-backed findings, a prioritized remediation plan, and machine-readable JSON that conforms to the provided schema.”** That role works because role prompting improves behavioral focus, examples improve consistency, XML-style structure reduces ambiguity, and explicit completion criteria improve long-running agent reliability. citeturn18view2turn18view1turn17view4

A professional agent prompt should be organized into stable blocks, not one giant blob of prose. In practice, the highest-leverage blocks are `<role>`, `<objective>`, `<inputs>`, `<operating_procedure>`, `<constraints>`, `<decision_rules>`, `<output_contract>`, and `<completion_criteria>`. Anthropic explicitly recommends XML tags for separating instructions, examples, and context; OpenAI recommends explicit output contracts, dependency-aware workflow rules, and clear definitions of what “done” means, especially in coding and tool-using agents. citeturn18view1turn18view2turn17view4

The prompt should also distinguish **review**, **suggest**, and **apply** modes. In review mode, the agent inventories and assesses only. In suggest mode, it may draft candidate test cases, refactors, and CI changes, but not touch the repository. In apply mode, it may prepare patches or PRs, but only within the authorized scope and only after reporting the planned changes first. That separation follows the same broad principle used in agent-safety guidance for high-impact or irreversible actions: verify before execution, keep tool boundaries explicit, and require a final structured artifact rather than letting the model freestyle into side effects. citeturn16view2turn17view4

For a standardized methodology, I would recommend a **composite testing-gap framework** rather than betting the farm on a single model:

- **Risk-Based Testing** from ISTQB gives the prioritization spine. Test effort should be proportional to quality risk, not to line count or gut feel. citeturn32search0turn32search16
- **Agile Testing Quadrants** give the breadth lens. They are a taxonomy for ensuring the team considers business-facing and technology-facing tests, both those that support development and those that critique the product. citeturn32search1turn32search17
- **Test Pyramid** gives the economic lens. It is about the portfolio balance between many focused low-level tests and fewer broad-stack UI tests. citeturn32search3turn32search7
- **Test Sizes** give the isolation lens. Small, medium, and large tests classify dependency scope and runtime behavior, which is often more actionable for a machine auditor than team-specific labels like “integration.” citeturn32search2

For your product, I would formalize those four lenses into a house methodology such as **R-QPS**: **Risk, Quadrant, Pyramid, Size**. Every finding gets tagged across all four dimensions. That gives you something close to STRIDE: not a universal standard, but a compact, repeatable framework that can drive both detection and remediation.

## Operating Procedure

The agent’s operating procedure should be explicit and sequential, because coding agents behave better when the execution order and completion rules are made concrete. A good run starts by locking scope, identifying the repository root, the default branch, the package managers, the frameworks, the test runners, and the CI system. If any of those are ambiguous, the agent should infer them from manifests and config files instead of asking early and often. citeturn17view4turn16view4

Next comes **inventory**. The agent should enumerate source roots, test roots, fixtures, test data directories, coverage artifacts, CI files, benchmark scripts, fuzz targets, and container or compose files. This phase should also classify tests by level and size, because size and isolation are often more predictive of cost and flakiness than folder names alone. The Google test-size model gives a practical anchor: small tests map roughly to unit tests, medium tests to cross-tier or integration tests, and large tests to end-to-end or system tests. citeturn32search2

Then the agent should build a **static test-to-code map**. For language-agnostic parsing, Tree-sitter is a strong foundation because it provides cross-language parsing infrastructure, while Semgrep’s syntax-aware matching is useful for finding test patterns, mock usage, fixture usage, network calls, sleeps, retries, and brittle assertions without executing the code. Static mapping is imperfect, but it is fast and broad enough to identify obvious blind spots before spending runtime budget. citeturn16view0turn15view3turn16view1

After that, the agent should collect **dynamic evidence**. Where the stack supports it, per-test coverage is gold because it answers the real question: “which tests executed which lines?” Coverage.py’s dynamic contexts and pytest-cov’s test contexts provide exactly that, and similar ideas can be approximated in other ecosystems through coverage artifacts, test reports, and runtime traces. This is the phase that turns a speculative map into an evidence-backed one. citeturn15view0turn15view1turn15view2turn13view5

The agent should then compute **gap classes**, not just percentages. Those classes should include: unexecuted hot code paths, executed-but-weakly-asserted paths, changed code without direct tests, complex branches with no negative-path checks, integration seams with no contract tests, UI flows with no stable traceable E2E coverage, performance-sensitive code with no benchmark guardrails, parser or input-handling code with no fuzzing or property tests, and CI paths that never upload actionable artifacts. This is where the report becomes useful instead of decorative. Coverage can point to missing execution, but because high coverage does not reliably imply effective tests, the agent should treat coverage as a locator, not a verdict. citeturn19view5turn24view0turn24view2turn24view3

Next comes **targeted mutation testing**. Mutation testing is one of the strongest available adequacy checks because it asks whether tests detect injected faults, not merely whether they passed through code. It can be used at unit, integration, and even specification levels, but it comes with cost and equivalent-mutant pain, so it should be aimed at changed code, high-risk modules, or suspiciously “well covered” components. Tools such as PIT, Stryker, mutmut, and Infection all support thresholding and increasingly support incremental or baseline-aware modes to keep runtime sane. citeturn30view1turn26view2turn14view4turn14view5turn14view6turn24view5turn24view6

The agent should also run a deliberate **flakiness investigation**. The research literature and industrial reports are blunt here: flaky tests undermine trust in regression testing, and reruns are mitigation, not a cure. The classic root-cause categories include order dependency, concurrency, asynchronous waits, resource leaks, network behavior, time, I/O, randomness, floating-point edge cases, and unordered collections. A sophisticated auditor should therefore inspect retry settings, sleeps, timeouts, ordering assumptions, shared mutable state, and non-hermetic test data. It should also support differential-coverage reasoning in the style of DeFlaker: a newly failing test that did not execute changed code is a strong flaky-candidate signal. citeturn31view0turn31view1turn31view2turn19view1turn19view2turn13view0turn13view1turn13view2turn13view3

Environment and data checks deserve their own pass. Integration tests are far more trustworthy when they provision isolated dependencies on demand, use deterministic setup and teardown, and avoid shared data pollution. Testcontainers explicitly positions itself as a way to provision real dependencies with isolated services and reliable wait strategies; Playwright’s browser contexts provide isolation for authenticated state and reproducibility; pytest’s `tmp_path` and `monkeypatch` fixtures help ensure file-system and environment changes are scoped and automatically undone. citeturn22view0turn22view1turn22view2turn22view3turn22view4

A serious auditor should check **performance and fuzzing** too, not treat them as bonus content. k6 lets teams encode pass/fail performance thresholds directly into scripts, pytest-benchmark supports saved baselines and regression-fail conditions, JMH is the standard microbenchmark harness for JVM workloads, Hypothesis adds property-based coverage to input spaces humans routinely forget, and libFuzzer brings coverage-guided fuzzing with seeded corpora and regression reuse. citeturn15view7turn15view8turn15view9turn15view5turn15view6

Finally, the agent should audit **CI orchestration** itself. In CI, bad orchestration can create fake confidence just as effectively as bad tests can. That means validating matrix breadth, fail-fast strategy, concurrency cancellation, artifact retention, report merging, shard balance, config linting, and coverage report publication. This matters across CI systems, including entity["company","GitHub","developer platform"] Actions, entity["company","GitLab","devops platform"] CI/CD, and entity["company","CircleCI","ci platform"]. citeturn25view0turn25view2turn13view4turn14view0turn14view1turn14view2turn23view0turn23view1turn23view2turn23view3turn27search10turn27search16turn29view0turn29view1

```mermaid
flowchart TD
    A[Intake and scope lock] --> B[Repository and CI inventory]
    B --> C[Test inventory by level, size, and quadrant]
    C --> D[Static mapping of tests to code paths]
    D --> E[Dynamic mapping with coverage and traces]
    E --> F[Gap detection and classification]
    F --> G[Targeted deep checks]
    G --> G1[Mutation]
    G --> G2[Flakiness]
    G --> G3[Performance]
    G --> G4[Fuzzing and properties]
    G --> G5[Environment and test data]
    G --> H[CI orchestration audit]
    H --> I[Risk scoring and prioritization]
    I --> J[Structured JSON findings]
    I --> K[Markdown report]
    I --> L[Suggested tests and PR checklist]
```

## Inputs and Outputs Contract

The agent should require a compact but concrete input bundle. At minimum: repository URL or archive, default branch, language and framework, test runner, package manager or build system, CI configuration, any existing coverage reports, test-result reports, sample failing tests or logs, and any environment matrix that changes test behavior by OS, runtime, browser, or service topology. Coverage inputs should accept common machine formats such as Cobertura XML, JaCoCo XML, LCOV, or native coverage artifacts; test-result inputs should accept JUnit-style XML where available. citeturn23view0turn23view1turn10search4turn10search8turn28search10

The output contract should be **dual channel**. The first channel is structured JSON suitable for downstream automation, dashboards, issue creation, and future diffing. The second is a concise but rigorous markdown report for humans. The JSON schema should be strict, because structured outputs are much easier to validate, store, compare, and feed back into CI or PR automation than free-form prose. citeturn17view3turn16view2

A recommended JSON schema looks like this:

```json
{
  "run_metadata": {
    "repo": "string",
    "default_branch": "string",
    "commit_or_ref": "string",
    "mode": "review | suggest | apply",
    "scope": {
      "paths_included": ["string"],
      "paths_excluded": ["string"],
      "max_files": 0,
      "max_runtime_minutes": 0
    },
    "detected_stack": {
      "languages": ["string"],
      "frameworks": ["string"],
      "test_runners": ["string"],
      "ci_systems": ["string"]
    }
  },
  "inventory": {
    "source_roots": ["string"],
    "test_roots": ["string"],
    "test_data_dirs": ["string"],
    "coverage_artifacts": ["string"],
    "ci_files": ["string"],
    "benchmarks": ["string"],
    "fuzz_targets": ["string"]
  },
  "findings": [
    {
      "id": "TG-001",
      "category": "unit | integration | e2e | regression | performance | fuzzing | flakiness | data_env | ci",
      "title": "string",
      "summary": "string",
      "evidence": {
        "files": ["string"],
        "tests": ["string"],
        "commands": ["string"],
        "artifacts": ["string"]
      },
      "affected_paths": ["string"],
      "uncovered_code_refs": ["string"],
      "gap_type": "missing | weak | redundant | brittle | slow | misconfigured",
      "risk": 1,
      "usage": 1,
      "complexity": 1,
      "testability": 1,
      "roi": 1,
      "priority_score": 0.0,
      "confidence": "low | medium | high",
      "recommended_action": "string",
      "authorization_required": true
    }
  ],
  "remediation_plan": [
    {
      "priority_tier": "now | next | later",
      "goal": "string",
      "tasks": ["string"],
      "estimated_effort": "S | M | L",
      "owner_hint": "qa | platform | service-team | frontend | backend"
    }
  ],
  "suggested_test_templates": [
    {
      "name": "string",
      "level": "unit | integration | e2e | perf | fuzz",
      "when_to_use": "string",
      "template": "string"
    }
  ],
  "pr_checklist": [
    "changed code has direct tests",
    "new public behavior has regression coverage",
    "coverage artifact uploaded",
    "flaky retries reviewed, not just added",
    "test data and env setup are isolated",
    "performance thresholds updated if behavior changed"
  ]
}
```

The human-readable report should mirror the JSON, but compress the output into five practical artifacts: an executive summary, a prioritized findings list, a remediation roadmap, suggested templates, and a PR checklist. That split keeps the agent useful in both terminal sessions and pipeline automation.

## Scoring and Prioritization

A good prioritization model should rank findings by **risk, usage, complexity, testability, and ROI**, with explicit scores from 1 to 5. The point is not mathematical purity. The point is consistent triage. Because coverage is a weak proxy for test effectiveness and mutation testing is expensive, the model should spend deep-check budget where failure would hurt, where the code is actually exercised, and where remediation is realistically deliverable. citeturn19view5turn19view4turn15view7

A practical default is:

- **Risk**: business impact, security sensitivity, data integrity, money movement, externally visible APIs, compliance surface.
- **Usage**: frequency of execution, request volume, hot paths, common UI journeys, historically changed files.
- **Complexity**: branch density, async flows, concurrency, heavy state, parser logic, multi-service boundaries.
- **Testability**: how easy it is to create deterministic seams, local fixtures, fakes, containerized deps, or reproducible benchmarks.
- **ROI**: expected confidence gain per engineering hour.

A simple weighted formula works well:

```text
priority_score =
  0.30 * risk +
  0.20 * usage +
  0.15 * complexity +
  0.15 * testability +
  0.20 * roi
```

Then add modifiers:

- **+0.5** if the area changed in the current diff and lacks direct coverage
- **+0.5** if the finding affects a flaky or quarantined test
- **+0.5** if there is no artifact in CI to debug the failure
- **-0.5** if the change is low-risk generated code
- **-0.5** if remediation requires architecture work outside the authorized run scope

That model makes the agent behave like an experienced staff engineer instead of a coverage bot with a calculator.

## Tools Commands and CI Integration

The tool recommendations below are intentionally **category first**, because the language is unspecified. The right product behavior is to detect the stack from the repo and then choose the narrowest viable toolchain.

### Coverage and path mapping

For Python, `coverage.py` and `pytest-cov` support XML, HTML, JSON, and per-test contexts, which makes them especially useful for mapping tests to lines and branches. Representative command: `pytest --cov --cov-report=xml --cov-report=html --cov-context=test --junit-xml=artifacts/junit.xml`. citeturn10search8turn13view5turn28search10

For JavaScript and TypeScript, Jest supports coverage thresholds and reporter selection, while Vitest supports both V8-based runtime coverage and Istanbul-compatible output. Representative commands: `npx jest --coverage` and `npx vitest run --coverage`. citeturn24view2turn24view3

For Java and the JVM, JaCoCo remains the default baseline for code coverage and complexity-related metrics. Representative command: `mvn test jacoco:report`. For Rust, source-based coverage is enabled through `-C instrument-coverage`, then reported with LLVM tooling. Representative command: `RUSTFLAGS="-C instrument-coverage" cargo test`. citeturn24view0turn24view1turn24view7

### Mutation testing

For Python, use `mutmut run`. For JavaScript and TypeScript, use `npx stryker run`. For .NET, use `dotnet stryker`. For Java, use the PIT Maven plugin. For PHP, use `vendor/bin/infection`. These tools all expose mutation-score concepts; Stryker and PIT also support thresholds that can fail CI, and PIT plus Stryker support incremental or baseline-aware tactics that matter on larger codebases. citeturn24view5turn28search18turn28search1turn28search2turn14view4turn14view5turn14view6turn24view6

### Flakiness, isolation, and reproducibility

For Python suites, `pytest -n auto` is useful to expose parallelism issues, while pytest’s own flakiness guidance points to reruns, replay, and randomized ordering as diagnostic aids rather than real fixes. For browser E2E, Playwright supports retries, shard execution, traces, and CI-only failure-on-flaky modes. Representative commands: `pytest -n auto`, `npx playwright test --shard=1/4`, and `npx playwright show-trace path/to/trace.zip`. citeturn24view4turn13view0turn13view1turn29view0turn29view1turn29view2

For environment hermeticity, provision real dependencies on demand with Testcontainers where possible, isolate browser state with Playwright browser contexts, and isolate file system and environment changes with local fixtures such as `tmp_path` and `monkeypatch`. citeturn22view0turn22view2turn22view3turn22view4

### Performance and fuzzing

For Python performance regression detection, `pytest-benchmark` supports saved baselines and fail conditions such as `--benchmark-compare-fail`. For JVM microbenchmarks, use JMH. For service or API performance budgets, k6 thresholded scripts are practical and CI-friendly. Representative commands: `pytest --benchmark-save=baseline`, `pytest --benchmark-compare=baseline --benchmark-compare-fail=mean:5%`, and `k6 run perf/smoke.js`. citeturn15view8turn15view9turn15view7

For generative input discovery, property-based testing and fuzzing should be first-class. In Python, Hypothesis is the standard property-testing choice. In C and C++, libFuzzer remains the canonical coverage-guided option; a typical pattern is `clang++ -fsanitize=fuzzer,address fuzz_target.cc -o fuzz_target && ./fuzz_target corpus/`. citeturn15view5turn15view6

### CI integration checklist

A short CI checklist for this kind of auditor is:

- Run the audit in **review mode** on pull requests.
- Upload **coverage, JUnit, flaky traces, benchmark outputs, and mutation reports** as artifacts. citeturn14view2turn23view0
- Lint CI definitions before running them. Use `actionlint`, GitLab CI Lint, or `circleci config validate`. citeturn14view0turn27search10turn27search16
- Use matrices for runtime and platform breadth, but keep fail-fast and allow-failure rules explicit. citeturn25view0turn25view2
- Use concurrency cancellation to avoid stale jobs burning budget. citeturn13view4
- For Playwright or other heavy E2E suites, shard and merge reports rather than piling everything into one giant worker graveyard. citeturn29view0
- Gate auto-fix or PR creation behind an explicit approval flag.

## Prompt Templates and Decision Aids

The templates below are written to be **agent-friendly, tool-disciplined, and mode-switchable**. They assume you will inject repo-specific values into variables.

### Review-only prompt

```text
<role>
You are a senior software test architecture auditor.
</role>

<objective>
Audit this repository for testing coverage and quality gaps across unit, integration, end-to-end, regression, performance, fuzzing/property testing, flaky tests, test data/environment setup, and CI orchestration.
</objective>

<inputs>
Repository: {{repo_url_or_archive}}
Default branch: {{default_branch}}
Language/framework: {{language_or_unknown}}
Test runner: {{test_runner_or_unknown}}
CI config: {{ci_paths}}
Coverage artifacts: {{coverage_paths}}
Failing tests/logs: {{failing_tests_or_logs}}
Scope: {{paths_or_modules_in_scope}}
</inputs>

<rules>
- Review only. Do not modify code, config, or tests.
- Do not ask unnecessary clarification questions. Infer from the repo when possible.
- Work in this order: inventory, classify tests, map tests to code paths, detect gaps, inspect flaky/perf/fuzz/data-env/CI issues, score findings, propose remediation.
- Distinguish evidence from inference.
- Treat high coverage as insufficient proof of quality.
- Prefer machine-readable evidence: coverage reports, test reports, CI configs, traces, manifests.
</rules>

<output_contract>
Return:
1. Executive summary
2. Findings grouped by category
3. Prioritized remediation plan
4. Suggested test templates
5. PR checklist
6. Strict JSON matching the provided schema
</output_contract>

<completion_criteria>
Done means:
- all major test dimensions were evaluated
- every finding has evidence, confidence, and priority
- no code changes were made
</completion_criteria>
```

### Review plus fix suggestions prompt

```text
<role>
You are a senior software test architecture auditor and test-design advisor.
</role>

<objective>
Audit the repository for testing gaps, then propose concrete fixes without changing files. You may draft test skeletons, fixture designs, benchmark outlines, fuzz targets, CI snippets, and refactoring suggestions that would improve coverage quality.
</objective>

<inputs>
Repository: {{repo_url_or_archive}}
Branch/ref: {{branch_or_ref}}
Language/framework: {{language_or_unknown}}
Test runner: {{test_runner_or_unknown}}
CI config: {{ci_paths}}
Coverage/test artifacts: {{artifacts}}
Known failing or flaky tests: {{logs}}
Authorized scope: {{paths_or_modules}}
</inputs>

<rules>
- Do not edit files.
- Suggest the smallest effective fix first.
- Prefer deterministic tests over more retries.
- Prefer local fixtures, isolated data, and hermetic environments.
- Use targeted mutation/perf/fuzz recommendations only where ROI is high.
- Mark each proposal as low, medium, or high implementation risk.
</rules>

<operating_procedure>
1. Inventory the test stack and CI.
2. Map current tests to code paths.
3. Identify missing, weak, redundant, brittle, slow, or misconfigured tests.
4. Prioritize by risk, usage, complexity, testability, and ROI.
5. For each top finding, propose:
   - rationale
   - suggested test shape
   - suggested file location
   - fixture/data strategy
   - CI/reporting changes if needed
</operating_procedure>

<output_contract>
Return:
- analytical report
- fix suggestions by priority
- ready-to-adapt test templates
- strict JSON schema output
</output_contract>

<completion_criteria>
Done means every top-priority finding has at least one implementable fix suggestion and no repository changes were made.
</completion_criteria>
```

### Review plus auto-fix PR prompt

```text
<role>
You are a senior software test architecture auditor with controlled patch authority.
</role>

<objective>
Audit the repository for testing gaps and, if the change is low-risk and within scope, prepare fixes as a patch or PR. Default to modifying tests, fixtures, test data, and CI reporting only. Do not change production code unless explicitly authorized.
</objective>

<inputs>
Repository: {{repo_url}}
Base branch: {{base_branch}}
Mode: apply
Authorized scope: {{allowed_paths}}
Disallowed scope: {{blocked_paths}}
Coverage/test artifacts: {{artifacts}}
Approval policy: {{approval_policy}}
</inputs>

<safety_constraints>
- Never change production code unless authorization explicitly says so.
- Never broaden scope beyond allowed paths.
- Stop and report if a fix requires architecture changes, secrets, infrastructure access, or destructive data actions.
- Before writing any patch, produce a plan of intended file changes.
</safety_constraints>

<workflow>
1. Inventory and analyze the repo.
2. Score findings.
3. Select only low-risk, high-ROI fixes within scope.
4. Show planned file edits.
5. Apply changes.
6. Run relevant tests or validation commands.
7. Return patch summary, validation results, residual risks, and strict JSON.
</workflow>

<preferred_fixes>
- Add missing unit or integration tests
- Stabilize flaky tests by removing shared state, timing assumptions, and unsafe retries
- Add coverage/test report publication to CI
- Add benchmark thresholds or fuzz/property test scaffolds
- Improve fixture reuse and test-data isolation
</preferred_fixes>

<completion_criteria>
Done means the applied changes are scoped, validated, summarized, and reversible.
</completion_criteria>
```

### Agent response templates

A concise response template for each run helps downstream automation and reviewer trust:

**Review mode**
- Summary
- Highest-risk gaps
- Evidence used
- Findings JSON
- Recommended next actions

**Suggest mode**
- Summary
- Prioritized findings
- Proposed fixes with effort and risk
- Suggested templates
- Findings JSON

**Apply mode**
- Audit summary
- Planned changes
- Applied changes
- Validation results
- Residual risks
- Findings JSON

### Approach comparison and trade-offs

The table below synthesizes the main trade-offs from the coverage, mutation, flaky-test, CI, and test-portfolio sources cited throughout this report. citeturn19view5turn19view4turn19view1turn32search3turn32search7turn32search2turn14view0turn25view0

| Approach | What it gives you | Main downside | Best use |
|---|---|---|---|
| Static mapping | Fast, broad, language-agnostic first pass | Indirect evidence, more false positives | Every run, especially large repos |
| Dynamic per-test coverage | High-confidence execution evidence | Instrumentation/runtime cost | Baseline for serious audits |
| Coverage thresholds | Easy policy enforcement | Can reward shallow tests | Minimum guardrail, not final truth |
| Mutation testing | Strong adequacy signal | Expensive, equivalent mutants, harder CI ops | Changed or high-risk modules |
| Property-based testing | Strong edge-case discovery | Requires good property design | Parsers, transforms, business invariants |
| Coverage-guided fuzzing | Finds crashy weirdness humans miss | Setup cost, long runtimes | Parsers, protocol handlers, input-heavy code |
| Retries for flakes | Reduces CI noise immediately | Can mask real issues | Temporary mitigation only |
| Differential flake detection | Faster triage of “not my change” failures | Needs change-aware instrumentation | High-volume CI with frequent false alarms |
| Test Pyramid | Good economic portfolio model | Too abstract by itself | Whole-suite planning |
| Agile Testing Quadrants | Good breadth taxonomy | Not a prioritization model | Strategy and gap classification |
| Test Sizes | Good isolation/runtime model | Not a full quality framework | Runtime discipline and hermeticity |
| Human-reviewed fix suggestions | High leverage with lower risk | Slower than auto-apply | Default enterprise mode |
| Auto-fix PRs | Fast closure for safe cases | Risk of overfitting or brittle tests | Narrow, approved, low-risk scopes |

A testing-gap tool modeled this way will behave like a real engineering reviewer: methodical, skeptical of vanity metrics, expensive only where the payoff justifies it, and disciplined enough not to “fix” the repo by spraying retries and hope over everything.
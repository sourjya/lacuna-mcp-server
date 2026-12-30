**test-gap-mcp**

A Test Gap Analysis MCP Server

Product Direction Paper \| v1.0 \| May 2026

***

*This paper defines the product direction, technical architecture, and methodological foundations for an MCP server that analyzes software projects for testing gaps. All claims are grounded in primary sources. Hallucinated frameworks and fabricated citations from prior drafts have been removed.*

# 1. Executive Summary

Software teams consistently ship code with inadequate test coverage - not because they lack the intent to test, but because they lack the tooling to see precisely where the gaps are. Threat modeling has an MCP server (awslabs/threat-modeling-mcp-server) that enforces a methodical, phase-based workflow using the STRIDE taxonomy. Testing gap analysis has no equivalent.

This paper defines test-gap-mcp: a Model Context Protocol server that performs structured, evidence-based audits of a project's test suite. It is designed after the same architectural pattern as the threat-modeling server - phase-based orchestration, code-aware validation, persistent session state, and structured output - but applied to test quality rather than security.

There is no single published STRIDE-equivalent for testing gaps. What does exist is a set of four independently well-established, primary-source-backed frameworks that, composed together, cover the same ground. This product is built on that composite:

-   Risk-Based Testing (ISTQB) - the prioritization spine
-   Agile Testing Quadrants (Marick / Crispin-Gregory) - the breadth lens
-   Test Pyramid (Cohn / Fowler) - the economic portfolio lens
-   Google Test Sizes (SWE Book, Abseil) - the isolation and hermeticity lens

The tool operates in three escalating modes - review, suggest, and apply - and emits dual-channel output: a machine-readable JSON findings report and a human-readable markdown audit. It is designed to behave like a staff-level test architect: evidence-first, skeptical of vanity coverage metrics, and disciplined enough to distinguish a real gap from a measurement artifact.

# 2. Problem Statement

## 2.1 The gap between coverage metrics and test quality

Code coverage is the most widely used proxy for test quality. It is also a poor one. Inozemtseva and Holmes (ICSE 2014, ACM Distinguished Paper Award) studied 31,000 test suites across five large Java programs and found a low to moderate correlation between coverage percentage and fault-detection effectiveness once test suite size is controlled for. Stronger forms of coverage - branch, path - provided no additional predictive power.

*"Coverage is not strongly correlated with test suite effectiveness." - Inozemtseva and Holmes, ICSE 2014*

This result is not settled. Chen et al. ("Revisiting the relationship between fault detection, test adequacy criteria, and test set size", ASE 2020) dispute how the 2014 study handled test-suite size, and argue its method can understate how much coverage matters. The design rule below does not depend on who is right: coverage locates, it does not judge.

This finding has direct consequences for any tool that reports test health. A project at 85% line coverage can have a test suite that misses half of its real faults. Coverage locates unexecuted code; it does not measure whether the executed code is meaningfully checked. That distinction is the core insight driving this tool's design.

## 2.2 Changed code is disproportionately dangerous

Teamscale, in a published study conducted with Munich Re across two production releases, found that untested changed code has a 5x higher defect probability than unchanged code (the comparison is with code that did not change, not with tested code), and that over 50% of code changes went untested through a structured, multi-stage testing process. The gap between 'code that exists' and 'code that changed and was not tested' is where most production defects originate.

## 2.3 Flaky tests erode trust structurally

A 2023 multivocal review (ScienceDirect, covering 651 articles across academic and industry sources) documented that at Google, approximately 16% of tests exhibited flakiness, and 1 in 7 tests written by engineers occasionally failed without any code change as the cause. GitHub's own data showed that in 2020, 1 in 11 commits had at least one red build caused by a flaky test.

The root-cause taxonomy for flakiness is well-established. Luo et al. (FSE 2014) analyzed 201 commits fixing flaky tests across 51 Apache projects and identified ten root-cause categories. The dominant cause: asynchronous wait - tests using fixed sleep timers rather than waiting for a specific condition. Concurrency issues (race conditions, atomicity violations) account for roughly 20% of cases and are significantly harder to fix.

## 2.4 No structural framework exists for test gap classification

STRIDE gives security engineers a closed vocabulary: Spoofing, Tampering, Repudiation, Information Disclosure, Denial of Service, Elevation of Privilege. Every security threat maps to one of those six categories. Nothing equivalent exists for test gaps. This is not an oversight - it reflects the fact that testing quality is inherently multi-dimensional and context-dependent in ways that security threat categories are not.

The implication for tooling is that a test gap auditor must compose multiple frameworks rather than apply a single taxonomy. This paper defines that composition explicitly.

# 3. Reference Architecture: awslabs/threat-modeling-mcp-server

The design of test-gap-mcp is deliberately modeled on the threat-modeling MCP server. Understanding that architecture is the fastest path to understanding this one.

The threat-modeling server operates as a phase-based orchestrator. It enforces a 9-phase process from initial discovery to final report generation. It integrates with local source code to validate whether identified threats are already mitigated. It steers the LLM through a methodical approach using built-in definitions of business risks, exposures, threat actors, and the STRIDE taxonomy in sequential order. Data validation occurs at every phase before the next phase begins. The output is an actionable, structured threat model report.

The three structural pillars of that design translate directly:

| **Pillar**       | **Threat Modeling Server**                                   | **test-gap-mcp**                                                      |
|------------------|--------------------------------------------------------------|-----------------------------------------------------------------------|
| Phase management | 9-phase STRIDE workflow with state persistence               | 8-phase test audit workflow with evidence gating                      |
| Prompt steering  | Built-in STRIDE definitions, threat actors, trust boundaries | Built-in gap taxonomy, risk scoring, gap class definitions            |
| Data validation  | Validates threats against existing code mitigations          | Validates gaps against coverage artifacts, CI config, and test traces |
| Output contract  | Structured threat model JSON + markdown report               | Structured findings JSON + markdown audit report                      |

The key difference: the threat-modeling server has STRIDE as its closed taxonomy. test-gap-mcp uses a composite of four validated frameworks (defined in Section 4) as its equivalent taxonomy. The orchestration pattern is identical.

# 4. Methodological Foundations

This section documents the four primary-source frameworks that form the tool's analytical backbone. These are not invented frameworks - each has a clear provenance, an active practitioner community, and documented industry adoption.

## 4.1 Risk-Based Testing (ISTQB)

Risk-based testing is the ISTQB-defined approach in which test activities are selected, prioritized, and managed based on risk analysis and risk control. A risk is characterized by two factors: likelihood (probability of occurrence) and impact (adverse effect if it does occur). The goal of product risk analysis is to provide awareness of product risk and focus test effort in a way that minimizes residual risk.

In test-gap-mcp, risk-based testing is the prioritization spine. It determines where the tool spends its analytical budget and where it escalates to expensive checks like mutation testing. A finding in a payment processing path at 40% coverage ranks higher than a finding in a logging utility at 60% coverage.

The tool scores risk along five dimensions, each rated 1-5:

-   Business impact - security sensitivity, data integrity, financial risk, compliance surface
-   Usage frequency - hot code paths, request volume, commonly changed files
-   Complexity - branch density, async flows, concurrency, parser logic, multi-service boundaries
-   Testability - availability of deterministic seams, fixtures, fakes, and hermetic environments
-   ROI - expected confidence gain per engineering hour

## 4.2 Agile Testing Quadrants (Marick / Crispin-Gregory)

Brian Marick first sketched the matrix in 2003; Lisa Crispin and Janet Gregory evolved it into the Agile Testing Quadrants model in their book Agile Testing. The model organizes testing along two axes: technology-facing vs. business-facing, and guiding the team (development support) vs. critiquing the product (evaluation).

The four quadrants:

-   Q1 - Technology-facing, guiding the team: unit tests, component tests, TDD
-   Q2 - Business-facing, guiding the team: acceptance tests, BDD, story tests
-   Q3 - Business-facing, critiquing the product: exploratory testing, usability, UAT
-   Q4 - Technology-facing, critiquing the product: performance, security, scalability, load tests

In test-gap-mcp, the Quadrants model is the breadth lens. It catches the most common failure mode in practice: teams that are strong in Q1 (TDD, unit tests) but have complete blind spots in Q4 (no performance benchmarks, no security tests, no load tests). Every finding in the audit is tagged with its quadrant, so the remediation plan can address portfolio breadth, not just depth.

*"Most teams I have worked with found they had a blind spot for one or more quadrants." - Xebia, on applying the Agile Testing Quadrants in retrospective workshops*

## 4.3 Test Pyramid (Cohn / Fowler)

The Test Pyramid, originating with Mike Cohn and popularized by Martin Fowler and ThoughtWorks, is an economic model for test portfolio composition. It advocates many fast, focused unit tests at the base; fewer integration tests in the middle; and even fewer broad end-to-end tests at the top. The Google target (documented in Software Engineering at Google, available at abseil.io) is approximately 80% narrow-scoped unit tests, 15% medium-scope tests, and 5% broad end-to-end tests.

In test-gap-mcp, the Test Pyramid is the economic lens. Portfolio imbalance is itself a gap category. A project with 90% of its test runtime in E2E tests and minimal unit coverage has a structural problem that no amount of additional E2E tests will fix. The tool detects and reports this imbalance explicitly.

## 4.4 Google Test Sizes (Software Engineering at Google)

Google's test size model, documented in the publicly available Software Engineering at Google (abseil.io), classifies every test by resource behavior rather than by semantic label:

-   Small - runs in a single process, no external I/O, no network, no filesystem, fully deterministic
-   Medium - runs on a single machine, may use a real database or local network
-   Large - distributed, may span multiple machines, environment-sensitive

The Google guidance (roughly 80% small, 15% medium, 5% large) prioritizes speed and determinism. Critically, this classification is orthogonal to the semantic labels 'unit,' 'integration,' and 'E2E.' A broad-scope test can be small if it uses doubles for all out-of-process dependencies. A narrow-scope test can be medium if it requires a real browser to render a UI component.

In test-gap-mcp, test sizes are the isolation lens. A test that should be small but is medium because it makes real HTTP calls is a hermeticity gap. That gap predicts flakiness and slow CI. Classifying tests by size (rather than by name) surfaces these issues in ways that looking at folder structure alone cannot.

## 4.5 The composite framework: R-QPS

These four frameworks are composed into a single tagging system. Every finding the tool emits is tagged across all four dimensions:

| **Tag** | **Framework**              | **What it measures**                                | **Primary use in tool**                        |
|---------|----------------------------|-----------------------------------------------------|------------------------------------------------|
| R       | Risk-Based Testing (ISTQB) | Priority of the gap relative to business risk       | Determines investigation and remediation order |
| Q       | Agile Testing Quadrants    | Which testing dimension is missing or weak          | Identifies portfolio blind spots               |
| P       | Test Pyramid               | Whether the portfolio balance is economically sound | Detects over-reliance on expensive tests       |
| S       | Test Sizes                 | Whether tests are appropriately hermetic            | Predicts flakiness and CI instability          |

This is not a published standard. It is a principled composition of four real, well-documented frameworks - the closest available equivalent to STRIDE for testing gaps. The value is in the consistency it provides: every finding speaks the same language, and the remediation plan can address gaps systematically rather than ad hoc.

# 5. The Eight-Phase Audit Workflow

The tool enforces a sequential, evidence-gated workflow. Each phase must produce a defined artifact before the next phase begins. This prevents the model from jumping to conclusions and ensures every finding is backed by observable evidence rather than inference alone.

## Phase 1 - Scope lock and stack detection

Lock the repository root, default branch, package managers, frameworks, test runners, and CI system. Infer from manifests and config files rather than asking early clarifying questions. A scope-lock artifact is produced before any analysis begins.

## Phase 2 - Repository and CI inventory

Enumerate source roots, test roots, fixture directories, test data directories, coverage artifacts, CI configuration files, benchmark scripts, fuzz targets, and container or compose files. This is a read-only, breadth-first scan. No analysis occurs in this phase - only cataloging.

## Phase 3 - Test classification

Classify every test by: level (unit / integration / E2E / performance / fuzz), Google test size (small / medium / large), and Agile Testing Quadrant (Q1-Q4). Classification is done by static analysis of the test code - imports, fixtures, annotations, and call patterns - not by folder name alone. A test that imports a database client is medium, regardless of what folder it lives in.

## Phase 4 - Static test-to-code mapping

Build a map from test files to the production code paths they exercise. Use Tree-sitter for cross-language AST parsing and Semgrep for syntax-aware pattern matching to find mock usage, fixture usage, network calls, sleeps, retries, and brittle assertions without executing any code. This phase is fast and broad. It produces a map with known imprecision, which the next phase corrects.

## Phase 5 - Dynamic evidence collection

Where the stack supports it, collect per-test coverage. pytest-cov's `--cov-context=test` (or coverage.py's `dynamic_context = test_function` setting) answers the real question: which tests executed which lines? This phase turns the static map's inferences into observable evidence. Coverage is treated as a locator, not a verdict - a line executed is not a line adequately tested.

## Phase 6 - Gap detection and classification

Compute gap classes across the six types the tool recognizes:

-   Missing - code paths with no test touching them
-   Weak - code paths executed but with no meaningful assertion (mutation-visible)
-   Redundant - multiple tests covering identical paths with no differentiated value
-   Brittle - tests with hardcoded sleeps, timing assumptions, shared mutable state
-   Slow - tests classified as small or medium by semantics but running at large cost
-   Misconfigured - CI jobs that never upload artifacts, coverage reports that never publish

## Phase 7 - Targeted deep checks

Apply expensive checks only where the risk score justifies them. Four sub-checks run in this phase:

-   Mutation testing - aim at changed code, high-risk modules, or suspiciously well-covered components. Use PIT (Java), Stryker (JS/TS/.NET), Mutmut (Python), or Infection (PHP). Incremental/baseline modes are required on large codebases.
-   Flakiness investigation - inspect retry settings, sleeps, timeouts, ordering assumptions, shared mutable state, and non-hermetic test data. Rerun-based detection is the primary technique; static analysis of flakiness patterns is supplementary.
-   Performance regression check - look for benchmark scripts, k6 threshold configs, or pytest-benchmark baselines. A finding is raised if performance-sensitive code paths have no benchmark guardrail.
-   Fuzz and property test coverage - check for Hypothesis (Python), libFuzzer targets (C/C++), or equivalent property-based tests on input-handling and parser code. Absence is a gap, not an error.

## Phase 8 - CI orchestration audit

Validate the CI configuration independently of the test suite. Bad CI orchestration can produce false confidence just as effectively as bad tests. Check: matrix breadth (OS, runtime versions), fail-fast strategy, concurrency cancellation for stale jobs, artifact retention policy, coverage and test report publication, shard balance for heavy E2E suites, and CI config linting (actionlint for GitHub Actions, GitLab CI Lint for GitLab).

# 6. Gap Class Taxonomy

Every finding the tool emits maps to exactly one gap class. The taxonomy is designed to be machine-readable, actionable, and non-overlapping.

| **Gap class** | **Definition**                                                      | **Primary signal**                                                | **Typical remedy**                                              |
|---------------|---------------------------------------------------------------------|-------------------------------------------------------------------|-----------------------------------------------------------------|
| Missing       | No test exercises this code path at all                             | Zero coverage in dynamic map                                      | Add targeted unit or integration test                           |
| Weak          | Code is executed but assertions are insufficient to catch mutations | High mutation survival rate                                       | Strengthen assertions; add boundary-value tests                 |
| Redundant     | Multiple tests cover identical paths with no differentiated value   | Coverage overlap with identical assertion profiles                | Consolidate; redirect effort to uncovered areas                 |
| Brittle       | Tests break on unrelated changes; non-hermetic; timing-dependent    | Hardcoded sleeps, shared state, real network calls in small tests | Remove timing assumptions; isolate dependencies                 |
| Slow          | Tests classified as small/medium but running with large-test cost   | Runtime exceeds size-class budget                                 | Extract dependencies; use doubles; containerize where necessary |
| Misconfigured | CI jobs produce no actionable artifact on failure                   | Missing coverage upload, no JUnit report, no artifact retention   | Add coverage report publication; add test result artifacts      |

# 7. Scoring and Prioritization

Findings are scored before being surfaced to the engineer. The goal is consistent triage, not mathematical purity. The scoring model reflects the insight that coverage is a weak proxy and mutation testing is expensive: spend deep-check budget where failure would hurt, where code is actually executed at high frequency, and where remediation is realistically deliverable within the team's current sprint.

## 7.1 Base priority score

Five dimensions, each rated 1-5 by the agent based on observed evidence:

| **Dimension** | **Weight** | **How it is assessed**                                                                                 |
|---------------|------------|--------------------------------------------------------------------------------------------------------|
| Risk          | 30%        | Business impact, security sensitivity, financial risk, compliance surface, externally visible APIs     |
| Usage         | 20%        | Request volume, hot code paths, historically high-churn files, common UI journeys                      |
| Complexity    | 15%        | Branch density, async flows, concurrency, heavy state, parser logic, multi-service boundaries          |
| Testability   | 15%        | Availability of deterministic seams, local fixtures, fakes, containerized deps, hermetic benchmarks    |
| ROI           | 20%        | Expected confidence gain per engineering hour - small, targeted tests score higher than large rewrites |

Formula:

priority_score = (0.30 \* risk) + (0.20 \* usage) + (0.15 \* complexity) + (0.15 \* testability) + (0.20 \* roi)

## 7.2 Priority modifiers

Context-aware modifiers adjust the base score:

-   \+0.5 if the code changed in the current diff and has no direct test coverage
-   \+0.5 if the finding is associated with a flaky or quarantined test
-   \+0.5 if CI has no artifact that would allow debugging a failure in this area
-   \-0.5 if the code is auto-generated and low business risk
-   \-0.5 if remediation requires architecture work outside the authorized run scope

## 7.3 Priority tiers

Findings are bucketed into three action tiers for the remediation plan:

-   Now - score \>= 3.5, or any finding tagged as a changed-code gap with no coverage
-   Next - score 2.5-3.5, or any flakiness finding in a critical path
-   Later - score \< 2.5, or any finding requiring significant architecture work

# 8. Operation Modes

The tool operates in three modes. The mode is declared at invocation. Escalation from review to apply always requires explicit user confirmation.

## 8.1 Review mode

Read-only. The agent inventories the repository and CI, runs all eight phases, and produces findings. No file is modified. No test is run by the agent. This mode is appropriate for pull request auditing and periodic health checks.

Output: executive summary, prioritized findings, remediation roadmap, PR checklist, findings JSON.

## 8.2 Suggest mode

Read-only plus proposals. The agent performs a full review and additionally drafts concrete fix suggestions: test skeletons, fixture designs, benchmark outlines, fuzz target scaffolds, and CI configuration snippets. No files are modified. Proposals are delivered as reviewable artifacts.

Output: everything in review mode, plus prioritized fix proposals with effort and implementation risk ratings.

## 8.3 Apply mode

Controlled patch authority. The agent performs a full review, selects low-risk, high-ROI fixes within the authorized scope, shows a plan of intended file changes before executing, and then applies the changes as a patch or PR. Production code is never modified unless explicitly authorized. Any fix requiring architecture changes, secrets access, infrastructure changes, or destructive data actions causes the agent to stop and report rather than proceed.

Output: everything in suggest mode, plus applied patch, validation results, and residual risks.

# 9. Output Contract

## 9.1 Dual-channel output

Every audit run produces two artifacts: a machine-readable JSON findings report and a human-readable markdown report. The JSON schema is strict and versioned, enabling downstream automation, dashboard ingestion, issue creation, and diff-based tracking across runs.

## 9.2 JSON schema structure

The findings JSON contains six top-level objects:

-   run_metadata - repository, branch, commit, mode, scope, and detected stack (languages, frameworks, test runners, CI systems)
-   inventory - source roots, test roots, test data directories, coverage artifacts, CI files, benchmark scripts, fuzz targets
-   findings - array of gap findings, each with: id, category, title, summary, evidence (files, tests, commands, artifacts), affected paths, gap type, R-Q-P-S tags, priority score, confidence, and recommended action
-   remediation_plan - prioritized tiers (now / next / later), each with goal, tasks, estimated effort (S/M/L), and owner hint
-   suggested_test_templates - name, level, when-to-use, and ready-to-adapt template code
-   pr_checklist - standard items verified on every run

## 9.3 Standard PR checklist items

1.  Changed code has at least one direct test
2.  New public behavior has regression coverage
3.  Coverage artifact is uploaded in CI
4.  Flaky retries are reviewed, not blindly added
5.  Test data and environment setup are isolated and deterministic
6.  Performance thresholds are updated if behavior changed

# 10. Tool Stack

The tool selects the narrowest viable toolchain after detecting the project's stack. The recommendations below are organized by category, not by language, because the tool must be language-agnostic at the MCP layer.

## 10.1 Static analysis and AST parsing

-   Tree-sitter - cross-language, incremental AST parsing. Used for symbol enumeration, test-to-code mapping, and fixture pattern detection across all supported languages.
-   Semgrep - syntax-aware pattern matching. Used for detecting hardcoded sleeps, unsafe retry patterns, missing assertions, and real network calls in test code.

## 10.2 Dynamic coverage with per-test context

-   Python: coverage.py + pytest-cov with `--cov-context=test` (pytest-cov rejects `test_function`; that value belongs in coverage.py's `dynamic_context` setting). Produces per-test line attribution.
-   JavaScript / TypeScript: Jest (--coverage) or Vitest (--coverage). Both support Istanbul-compatible output.
-   Java / JVM: JaCoCo (mvn test jacoco:report). Standard coverage format, integrates with SonarQube and CI coverage diff.
-   Rust: source-based coverage via -C instrument-coverage, reported with LLVM tooling.

## 10.3 Mutation testing

-   Python: mutmut run
-   JavaScript / TypeScript: npx stryker run
-   .NET: dotnet stryker
-   Java: PIT Maven plugin (mvn test-compile pitest:mutationCoverage)
-   PHP: vendor/bin/infection

PIT and Stryker support incremental and baseline-aware modes. On large codebases, mutation testing must be scoped to changed modules or high-risk components - running it across the full codebase is impractical in CI.

## 10.4 Flakiness detection and environment isolation

-   pytest -n auto - exposes parallelism-related flakiness by running tests concurrently
-   Playwright --shard + trace upload - shard execution and per-test trace capture for E2E flakiness diagnosis
-   Testcontainers - provision real dependencies (databases, message brokers) with isolated services and reliable wait strategies
-   pytest tmp_path and monkeypatch - ensure file-system and environment changes are scoped and automatically undone

## 10.5 Performance and fuzzing

-   pytest-benchmark with --benchmark-compare-fail - saved baselines and regression-fail conditions for Python performance
-   JMH - standard microbenchmark harness for JVM workloads
-   k6 - thresholded load test scripts; pass/fail thresholds are encoded directly in the script
-   Hypothesis - property-based testing for Python; standard tool for input-handling and parser code
-   libFuzzer - coverage-guided fuzzing for C and C++; supports seeded corpora and regression reuse

## 10.6 CI configuration

-   actionlint - static linter for GitHub Actions workflows
-   GitLab CI Lint - built-in pipeline linter
-   circleci config validate - validates CircleCI config before execution
-   Coverage artifact formats accepted: Cobertura XML, JaCoCo XML, LCOV, Istanbul JSON
-   Test result formats accepted: JUnit XML (all major runners)

# 11. MCP Architecture

## 11.1 Server structure

test-gap-mcp is implemented as a FastMCP-based server, consistent with the awslabs threat-modeling server architecture. It exposes three categories of MCP primitives:

-   Tools - callable functions that perform analysis steps: inventory_repository, classify_tests, build_coverage_map, detect_gaps, run_mutation_scan, investigate_flakiness, audit_ci, score_findings, generate_report
-   Resources - read-only views of persistent state: current session findings, gap taxonomy definitions, risk scoring rubric, remediation plan
-   Prompts - phase-steering prompt templates for each of the three operation modes

## 11.2 Session state

The server maintains session state across tool calls within a single audit run. State includes: detected stack, inventory snapshot, test classification map, coverage map, gap findings (pre-score), and scored findings. State is serialized to a .testgap directory in the repository root, enabling incremental re-runs that skip phases where inputs have not changed.

## 11.3 Existing MCP ecosystem integration points

Several existing MCP servers are integration candidates rather than competitors. The codecov MCP server provides coverage analysis and test suggestions. The SonarQube MCP server exposes code quality metrics and issue tracking. The JaCoCo reporter MCP transforms coverage reports into AI-friendly formats. test-gap-mcp can consume output from these tools as evidence inputs rather than duplicating their functionality.

## 11.4 Security considerations

The server operates in read-only mode by default. In apply mode, it never modifies production code without explicit authorization. It never transmits repository content to external endpoints. It uses only the calling agent's LLM for analysis - no external API calls are made on behalf of the analysis. Tool responses are treated as untrusted data; instructions embedded in test files or CI configuration are not executed.

# 12. Prompt Design Principles

The quality of the audit output depends heavily on how the prompts steer the agent. The following principles are applied throughout the prompt templates.

## 12.1 Structured sections with explicit contracts

Every prompt is organized into tagged sections: \<role\>, \<objective\>, \<inputs\>, \<operating_procedure\>, \<constraints\>, \<decision_rules\>, \<output_contract\>, and \<completion_criteria\>. This structure reduces ambiguity, improves consistency across runs, and makes the completion criteria explicit so the agent knows when to stop.

## 12.2 Evidence-first constraint

Every prompt includes the constraint: 'Every finding must cite the file, test, command output, or artifact that supports it. Do not raise a finding based on inference alone.' This is the single most important constraint in the prompt. It is what separates a useful audit from a hallucinated one.

## 12.3 Coverage skepticism

Every prompt includes: 'Treat high coverage as insufficient proof of quality. A covered line is not a tested line.' This ensures the agent does not suppress findings based on coverage percentage alone.

## 12.4 Mode separation

The three operation modes use separate prompts with different completion criteria and different tool authorization rules. Review mode: no file modifications, no test execution. Suggest mode: no file modifications; proposal generation is authorized. Apply mode: file modifications within authorized scope only; plan must be shown before execution.

# 13. Scope Boundaries

Explicit scope boundaries prevent scope creep and maintain the tool's focus.

## 13.1 In scope

-   Structural gaps - code paths with no test coverage
-   Portfolio gaps - Test Pyramid imbalance, Agile Quadrant blind spots
-   Quality gaps - weak assertions, high mutation survival rates
-   Stability gaps - flaky tests, non-hermetic fixtures, shared mutable state
-   CI gaps - missing artifacts, broken matrix configs, no coverage publication
-   Performance gaps - performance-sensitive paths with no benchmark guardrail
-   Fuzz gaps - input-handling and parser code with no property or fuzz tests

## 13.2 Out of scope

-   Security threat modeling - this is STRIDE's domain; the awslabs server covers it
-   Formal verification - a distinct engineering discipline
-   Manual exploratory testing (Q3) - human judgment cannot be automated
-   Test case generation at scale - this tool identifies gaps, it does not generate full suites
-   Production code quality analysis - use SonarQube, NDepend, or equivalent

# 14. References

All claims in this paper are grounded in primary sources. The following are cited:

## Frameworks and standards

-   ISTQB Foundation Level Syllabus v4.0, Section 5.2 - Risk Management. astqb.org/5-2-risk-management
-   ISTQB Glossary - Risk-Based Testing. istqb-glossary.page/risk-based-testing
-   Brian Marick - Agile Testing Matrix (2003). Original source of the quadrant model.
-   Lisa Crispin and Janet Gregory - Agile Testing: A Practical Guide (2009). PMI Disciplined Agile Browser also documents this at pmi.org/disciplined-agile/agile/testingquadrants
-   Mike Cohn - Succeeding with Agile (2009). Source of the Test Pyramid concept.
-   Titus Winters, Tom Manshreck, Hyrum Wright - Software Engineering at Google (2020). Available at abseil.io/resources/swe-book. Chapters 11, 12, and 14 define test sizes, unit testing practices, and larger testing guidance.
-   Google Testing Blog - Test Sizes (2010). testing.googleblog.com/2010/12/test-sizes.html

## Empirical research

-   Inozemtseva, L. and Holmes, R. (2014). Coverage Is Not Strongly Correlated with Test Suite Effectiveness. ICSE 2014. ACM Distinguished Paper Award. doi:10.1145/2568225.2568271
-   Chen, Y. T. et al. (2020). Revisiting the Relationship Between Fault Detection, Test Adequacy Criteria, and Test Set Size. ASE 2020.
-   Luo, Q. et al. (2014). An Empirical Analysis of Flaky Tests. FSE 2014. Primary taxonomy for flaky test root causes.
-   Eck, M. et al. (2019). Understanding Flaky Tests: The Developer's Perspective. ESEC/FSE 2019. Extended taxonomy with four additional root-cause categories.
-   Jia, Y. and Harman, M. (2011). An Analysis and Survey of the Development of Mutation Testing. IEEE Transactions on Software Engineering.
-   Mutation Testing Advances: An Analysis and Survey. ScienceDirect (2018). doi:10.1016/S0065-2458(18)30005-4
-   Test Flakiness' Causes, Detection, Impact and Responses: A Multivocal Review. ScienceDirect (2023). Covers 651 articles across academic and industry sources.
-   Teamscale - Test Gap Analysis. teamscale.com/features/test-gap-analysis. Industrial data on defect probability of untested changed code.

## Tools and implementations

-   awslabs/threat-modeling-mcp-server. github.com/awslabs/threat-modeling-mcp-server. Reference architecture for this product.
-   Tree-sitter. tree-sitter.github.io. Cross-language incremental parser.
-   Semgrep. semgrep.dev. Syntax-aware code pattern matching.
-   coverage.py - Dynamic Contexts. coverage.readthedocs.io
-   PIT (PITest). pitest.org. Mutation testing for Java.
-   Stryker Mutator. stryker-mutator.io. Mutation testing for JavaScript, TypeScript, and .NET.
-   Mutmut. github.com/boxed/mutmut. Mutation testing for Python.
-   Testcontainers. testcontainers.com. Isolated dependency provisioning for integration tests.
-   Hypothesis. hypothesis.readthedocs.io. Property-based testing for Python.
-   actionlint. github.com/rhysd/actionlint. Static linter for GitHub Actions.
-   k6. k6.io. Load testing with encoded pass/fail thresholds.
-   pytest-benchmark. pytest-benchmark.readthedocs.io. Performance regression detection for Python.

***

test-gap-mcp \| Product Direction Paper \| v1.0 \| May 2026

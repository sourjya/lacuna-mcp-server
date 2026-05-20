# Spec 25: CI Linter Integration - Tasks

## Phase 1: Infrastructure

- [ ] Add `CI_LINTERS` dispatch config to `ci_auditor.py`
- [ ] Implement `_check_linter_available(binary)` using `shutil.which`
- [ ] Implement `_run_linter_subprocess(binary, args, target, timeout=30)` with error handling
- [ ] Write tests: binary check (mock shutil.which), subprocess timeout handling

## Phase 2: Output Parsers

- [ ] Implement `_parse_actionlint_output(stdout)` - JSON array to findings
- [ ] Implement `_parse_glab_output(stdout, stderr)` - text to pass/fail + issues
- [ ] Implement `_parse_circleci_output(stdout, stderr)` - text to pass/fail + issues
- [ ] Write tests: parse valid output, parse error output, parse empty output

## Phase 3: Tool Implementation

- [ ] Implement `lint_ci_config` tool in `ci_auditor.py`
- [ ] Convert parsed issues to Finding objects (gap_type=Misconfigured, CI- prefix)
- [ ] Store findings in existing CI FindingStore
- [ ] Register tool, add to SERVER_INSTRUCTIONS
- [ ] Write tests: full flow with mocked subprocess, graceful skip when binary missing

## Phase 4: Integration

- [ ] Update step_orchestrator Phase 7 guidance to mention `lint_ci_config`
- [ ] Update audit_plan to include lint step in Phase 7 sequence
- [ ] Run full test suite
- [ ] Update CHANGELOG

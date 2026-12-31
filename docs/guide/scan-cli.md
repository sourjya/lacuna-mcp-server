# The `lacuna scan` CLI

[Back to the README](../../README.md) · [Guide index](README.md)

`lacuna scan` is the primary interface: a deterministic, model-free CLI for CI pipelines, git hooks and editors. It makes no model or network calls.

```
lacuna scan [DIR] [--changed REF] [--file PATH]
            [--format hints|json|sarif] [--max-hints N]
            [--rule IDS] [--severity TIERS]
            [--baseline FILE] [--update-baseline]
lacuna diff REF [DIR] [output flags]
lacuna watch [DIR] [--interval SECONDS] [output flags]
lacuna explain RULE_ID
```

| Flag | Default | What it does |
|------|---------|--------------|
| `DIR` | `.` | Repo root to scan |
| `--changed REF` | off | Keep only findings on files that differ from git `REF` (plus untracked files). `--changed` and `--file` write `.lacuna/findings.scoped.json` (with a `scope` field) and never rewrite `findings.json`, so hooks and changed-file gates keep the full-repo results |
| `--file PATH` | off | Keep only findings for one file |
| `--format` | `hints` | `hints` prints 3-line hints; `json` prints the findings document; `sarif` prints SARIF 2.1.0 |
| `--max-hints N` | `10` | Maximum hints printed (`0` prints none) |
| `--rule IDS` | all | Keep only these rule IDs, comma-separated (`--rule LG-02,lacuna-no-assertion`) |
| `--severity TIERS` | all | Keep only these tiers, comma-separated: `NOW`, `NEXT`, `CHECK`, `LATER` (any case). Another value is exit `2` |
| `--baseline FILE` | `.lacuna/baseline.json` | Baseline of accepted fingerprints |
| `--update-baseline` | off | Drop baseline fingerprints that no longer appear. Never adds one. Refused (exit `2`) with `--changed` or `--file` |

The output flags (`--format`, `--max-hints`, `--rule`, `--severity`, `--baseline`) work on `scan`, `diff` and `watch`.

## Filters: `--rule` and `--severity`

Filters narrow the printed output (hints, JSON or SARIF) and the new-blocking gate. They never change `findings.json`, `findings.scoped.json` or the run history, and the stale-baseline check still sees every finding, so a filtered run cannot hide a baseline entry that disappeared.

## SARIF output

`--format sarif` prints one SARIF 2.1.0 run for GitHub code scanning or any SARIF viewer. Each result has the rule ID, the location (`artifactLocation.uri`, `region.startLine`), the why and fix in its message, and the lacuna fingerprint in `partialFingerprints["lacuna/v1"]`. Level: a blocking finding is `error`, tiers `NOW` and `NEXT` are `warning`, the rest `note`. Rule names and text come from `rules/registry.json` when the rule is registered there.

```
lacuna scan --format sarif > lacuna.sarif
```

## `lacuna explain RULE_ID`

Prints a rule's why and fix (or its Semgrep pattern, or "planned, not built yet"). It reads `rules/registry.json`, the same source as the `explain_rule` MCP tool. An unknown rule is exit `2`.

## `lacuna diff REF`

Shorthand for `lacuna scan --changed REF`: `lacuna diff origin/main` scans the files that differ from `origin/main` and writes `findings.scoped.json`.

## Colour

Hints colour the rule ID (red for blocking, yellow otherwise) only when stdout is a terminal and `NO_COLOR` is not set. Pipes, files and CI logs get plain text.

## `lacuna watch`

Runs a scan, then polls the tree every `--interval` seconds (default `1`) and scans again after any file is added, edited or removed. `.lacuna/`, `.git/`, virtual environments, `node_modules/` and caches are not watched. A scan error is printed and the watch keeps going; Ctrl-C stops it with exit `0`. It polls rather than using inotify, so it needs no extra dependency and sees edits made from Windows on a WSL mount.

## Opt-in: `lacuna pseudo-test`

```
lacuna pseudo-test [DIR] [--changed REF | --all] [--coverage FILE]
                   [--timeout SECONDS] [--dry-run]
```

For each covered function, it replaces the body with a bare `return` (`None`, `0`/`1`, `''`/`'x'`, `True`/`False`, `[]`... by return type), runs only the tests that cover it, then restores it. If no test fails, it prints a `lacuna-pseudo-tested` hint (pillars R and T): tests run the code but check nothing it does. It never runs as part of `lacuna scan`.

| Flag | Default | What it does |
|------|---------|--------------|
| `--changed REF` | `HEAD~1` | Only functions with lines changed since `REF` |
| `--all` | off | Every covered function |
| `--coverage FILE` | `coverage.json` | coverage.py JSON with per-test contexts |
| `--timeout SECONDS` | `60` | Per test run. A timed-out function prints `timeout:` and is not judged |
| `--dry-run` | off | List each function and its tests; edit nothing |

It needs per-test coverage contexts, and stops (exit `2`) without them:

```
pytest --cov --cov-context=test
coverage json --show-contexts
```

Safety:

- It refuses to start (exit `2`) when tracked files have uncommitted changes.
- Before each edit, the original is copied to `.lacuna/pseudo-test-backup/`. It is restored on every exit, including Ctrl-C and SIGTERM (exit `130`). The file's SHA-256 is checked after the restore; on a mismatch the backup is kept and the run fails.
- After a SIGKILL, the next run restores any leftover backup before anything else.

Exit `0` when the check finished: the rule is advisory, never blocking.

## Config file: `.lacuna/config.toml`

Default output flags can live in `<DIR>/.lacuna/config.toml`, under `[scan]`. A flag on the command line always wins. Allowed keys: `format`, `max_hints`, `rule`, `severity`, `baseline`. `rule` and `severity` take a list or a comma string. An unknown key or bad TOML is exit `2`.

```toml
[scan]
format = "hints"
max_hints = 20
severity = ["NOW", "NEXT"]
```

## Scan modes

| Mode | Command | Typical use |
|------|---------|-------------|
| Full repo | `lacuna scan` | CI job, first audit |
| Changed files | `lacuna scan --changed origin/main` | Pull-request gate, pre-push hook |
| Single file | `lacuna scan --file src/app/auth.py` | Editor or post-edit hook |

Every mode runs the same audit (stack detection, inventory, test mapping, gap detection, CI audit, local gate audit, scoring) and then filters findings to the scope. Deep checks (mutation, flakiness, fuzz) are interactive and run only through the MCP server (see [MCP tools](mcp-tools.md)).

## Coverage

Before it looks for gaps, the scan reads the repo's own coverage report, the first it finds of `coverage.xml`, `coverage/cobertura-coverage.xml`, `lcov.info`, `coverage/lcov.info` or `coverage.json` (coverage.py JSON). Lacuna does not run your tests; generate the report first (for example `pytest --cov --cov-branch --cov-report=xml`).

Report paths are matched to the repo's files: Cobertura `<source>` roots first, then the longest unique path ending, so `cli.py` under a `lacuna_mcp_server` source root becomes `lacuna_mcp_server/cli.py`. The scan prints one line on stderr:

```
coverage: loaded coverage.xml (40 file(s) matched)
coverage: loaded coverage.xml (38 file(s) matched, 2 unmatched: tools/a.py, utils/b.py)
coverage: no coverage report found (looked for coverage.xml, ...)
```

With coverage, a file with any executed line no longer gets `lacuna-unmapped-source`, and `lacuna-low-coverage` and `lacuna-weak-branches` run. A report made without branch measurement (`branches-valid="0"`) gives no branch findings.

## Suite lines (Quadrant and Pyramid)

R-QPS v2 ([ADR-001](../decisions/ADR-001-r-qps-v2.md)) reports Quadrant and Pyramid once per repo, on stderr after the coverage line, instead of as per-finding tags:

```
quadrant: unit or integration (Q1): 55; end-to-end (Q2): none; performance (Q4): none; fuzz or property (Q4): none; Q3 (exploratory, usability) cannot be seen in a repo
pyramid: 55 test files: unit 53 (96%), integration 2 (3%); counts files, not run time
```

The pyramid line adds `top-heavy` when there are more end-to-end than unit test files. Both lines count test files from the inventory; there is no timing data in a static scan.

## Changed lines with no test

With `--changed REF` and a coverage report, the scan joins `git diff -U0 REF` to the report's per-line data and adds `lacuna-changed-untested` for each changed file whose changed lines no test ran, at the first such line. A new, untracked file counts as wholly changed. A file the report does not list gives no finding (no data is not proof). Regenerate the report from the same working tree, or the line numbers will not match.

```
lacuna-changed-untested missing lacuna_mcp_server/tools/changed_untested.py:67 [8c91233f9bfd]
```

## Test-code checks

The scan also reads Python test files with `ast` and reports a test with no assertion (`lacuna-no-assertion`), a fixed `sleep(N)` (`lacuna-hardcoded-sleep`) or a call to a literal http(s) URL with `requests`, `httpx` or `urlopen` (`lacuna-real-http-requests`), each at its exact line. These are the hints the Kiro Rails save hook shows.

A file counts as a test when its name looks like one (`test_*.py`, `*_test.py`, `*.test.ts`, ...) **and** it sits in a test folder or defines a test. "No test for this file" skips tests, docs and examples folders, `conftest.py` and Python files with no executable statements (such as an `__init__.py` of imports).

## Exit codes

| Code | Meaning |
|------|---------|
| `0` | Clean: no new blocking finding, no stale baseline entry |
| `1` | Gate fails: a new blocking finding, or a baseline fingerprint that no longer appears |
| `2` | Usage or internal error, or the scan checked no files (empty or fully skipped tree) |

## Hints

In `hints` format each finding prints three lines, blocking findings first, then by risk and priority:

```
LG-02 misconfigured Makefile:2 [85bd1469f609]
why: The gate hides a failing command with `|| true` or discards its output to /dev/null.
fix: Remove `|| true` and the /dev/null redirect so the gate fails and prints the error.
```

Line 1 is `rule_id gap_type path:line [fingerprint]`. Each line stays under 240 characters. After the hints the scan prints the findings file path, any stale-baseline notice and the count of new blocking findings.

## Contract v1.0

The scan output is a stable contract for tools that consume it.

### `.lacuna/findings.json`

Written on every full scan, to `.lacuna/` in the scanned repo (`--changed` and `--file` write `findings.scoped.json` instead). It is deterministic: findings are sorted by fingerprint, keys are sorted and there are no timestamps, so two scans of the same tree are byte-identical.

Ignore the folder's contents in `.gitignore`, but keep the files you commit. Ignore `.lacuna/*`, not `.lacuna/`: git never looks inside an ignored folder, so a `!` line for a file in it has no effect.

```gitignore
.lacuna/*
!.lacuna/baseline.json
!.lacuna/impact.json   # planned in R-QPS v2; harmless until then
```

```json
{
  "schema_version": "2.0",
  "findings": [
    {
      "fingerprint": "85bd1469f609",
      "rule_id": "LG-02",
      "gap_type": "misconfigured",
      "location": "Makefile:2",
      "why": "The gate hides a failing command ...",
      "fix": "Remove `|| true` and the /dev/null redirect ...",
      "blocking": true,
      "source": "tool",
      "pillars": ["T"],
      "schema_version": "2.0"
    }
  ]
}
```

| Field | Meaning |
|-------|---------|
| `fingerprint` | First 12 hex chars of SHA-256 over rule ID, repo-relative path and symbol/test name. Stable across runs and line moves |
| `rule_id` | Detector rule, e.g. `LG-01`, `lacuna-unmapped-source` |
| `why` | One line: why this is a gap. Never empty |
| `fix` | One line: the concrete fix. Never empty |
| `blocking` | `true` only for deterministic, high-confidence rules. Only blocking findings fail the gate |
| `source` | `tool` (detector) or `model` (added by an agent). A `model` finding is never blocking |
| `location` | Repo-relative `path:line` |

Each entry also keeps the full finding fields (title, risk, priority score, tier, evidence and so on). The `gap_type` values and rule IDs are described in [Detection rules](rules.md).

### Baseline ratchet

`.lacuna/baseline.json` lists fingerprints you have accepted:

```json
{ "schema_version": "2.0", "fingerprints": ["85bd1469f609"] }
```

A bare JSON list also works. A missing file is an empty baseline.

- A blocking finding whose fingerprint is in the baseline does not fail the scan.
- The baseline only shrinks. When a listed finding is fixed, the scan exits `1` until you remove the stale entry; `--update-baseline` removes it for you.
- `--update-baseline` never adds fingerprints. Accepting a finding is a deliberate human edit.
- Stale entries are checked against the whole repo, even in a `--changed` or `--file` run, so baseline entries for files outside the scope are never reported stale.
- `findings.json` and the baseline are written to a temp file and swapped in, so a killed scan never leaves a truncated file.

### Example CI step

```yaml
- run: pip install git+https://github.com/sourjya/lacuna-mcp-server.git
- run: lacuna scan --changed origin/main
```

## Output files

All output goes to `.lacuna/` in the scanned repo (ignore it with `.lacuna/*` and un-ignore the baseline; see [above](#lacunafindingsjson)):

```
.lacuna/
  findings.json                       # full lacuna scan, contract v1.0, deterministic
  findings.scoped.json                # last --changed / --file scan, with its scope
  baseline.json                       # accepted fingerprints (optional, commit this one)
  runs/2026-12-30-211500.json         # copy of findings.json per full scan
  index.json                          # one summary row per full scan
  audit_report_<timestamp>.json/.md   # export_audit_report (full profile)
  findings_<timestamp>.json           # export_findings_json (full profile)
```

`compare_runs` diffs two runs by fingerprint (falling back to title for pre-v1.0 exports): new, resolved and persisting findings.

## Run history

Every **full** `lacuna scan` (no `--changed`, no `--file`) keeps a record:

- **`.lacuna/runs/YYYY-MM-DD-HHMMSS.json`**: a copy of that scan's `findings.json`, named for the time the scan *started* (local time). Two scans in the same second get a `-1`, `-2` suffix. Existing run files are never overwritten.
- **`.lacuna/index.json`**: one row per run, appended at the end of the scan.

```json
{
  "schema_version": "2.0",
  "runs": [
    {
      "timestamp": "2026-12-30T21:15:00+07:00",
      "file": "runs/2026-12-30-211500.json",
      "total": 42,
      "blocking": 8,
      "advisory": 34,
      "duration_ms": 1234
    }
  ]
}
```

`blocking` counts findings that can fail the gate (`blocking: true` and `source: tool`); `advisory` is the rest.

`--changed` and `--file` scans cover only part of the repo, so they add no run and leave the index alone; otherwise the trend would jump for no real reason. A missing or corrupt `index.json` is replaced with a fresh one instead of failing the scan. `lacuna init` creates `runs/` and an empty index up front.

The MCP tool `get_trend_report` reads this index, so it needs no file paths: it shows the finding count per run, the velocity (improving, degrading or stable), the gap types in the latest run and findings present in every run. History loaded by hand with `load_run_history` still takes precedence.

### HTML trend report: `lacuna report`

```
lacuna report [DIR] [--output PATH]
```

Builds one standalone HTML file from `index.json` and the run files, by default `.lacuna/reports/trend.html` (the folder is created if needed). Open it in any browser; it has no scripts and loads nothing external, so it also works as a CI artifact.

It shows:

- **Summary**: number of runs, date range, latest finding count (blocking and advisory) and the trend (Improving, Worsening or Stable, comparing the first and latest run).
- **Findings over time**: an inline SVG line chart, red for blocking and blue for advisory, with labelled axes.
- **Runs**: one row per run with date, total, blocking, advisory, the change in total from the previous run (▲ up, ▼ down) and scan duration.
- **New and fixed since the first run** (two or more runs): findings matched by fingerprint.

The page follows the system light or dark theme and fits a phone screen. With an empty index it shows a "no scan runs yet" page instead of a chart.

Exit codes: `0` report written; `2` when `index.json` is missing or malformed (unlike `lacuna scan`, the report never guesses from bad data), or the directory does not exist.

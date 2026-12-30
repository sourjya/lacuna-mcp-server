# The `lacuna scan` CLI

[Back to the README](../../README.md) · [Guide index](README.md)

`lacuna scan` is the primary interface: a deterministic, model-free CLI for CI pipelines, git hooks and editors. It makes no model or network calls.

```
lacuna scan [DIR] [--changed REF] [--file PATH]
            [--format hints|json] [--max-hints N]
            [--baseline FILE] [--update-baseline]
```

| Flag | Default | What it does |
|------|---------|--------------|
| `DIR` | `.` | Repo root to scan |
| `--changed REF` | off | Keep only findings on files that differ from git `REF` (plus untracked files) |
| `--file PATH` | off | Keep only findings for one file. Does not rewrite `findings.json`, so a per-save hook keeps the full-repo results |
| `--format` | `hints` | `hints` prints 3-line hints; `json` prints the findings document |
| `--max-hints N` | `10` | Maximum hints printed (`0` prints none) |
| `--baseline FILE` | `.lacuna/baseline.json` | Baseline of accepted fingerprints |
| `--update-baseline` | off | Drop baseline fingerprints that no longer appear. Never adds one. Refused (exit `2`) with `--changed` or `--file` |

## Scan modes

| Mode | Command | Typical use |
|------|---------|-------------|
| Full repo | `lacuna scan` | CI job, first audit |
| Changed files | `lacuna scan --changed origin/main` | Pull-request gate, pre-push hook |
| Single file | `lacuna scan --file src/app/auth.py` | Editor or post-edit hook |

Every mode runs the same audit (stack detection, inventory, test mapping, gap detection, CI audit, local gate audit, scoring) and then filters findings to the scope. Deep checks (mutation, flakiness, fuzz) are interactive and run only through the MCP server (see [MCP tools](mcp-tools.md)).

## Exit codes

| Code | Meaning |
|------|---------|
| `0` | Clean: no new blocking finding, no stale baseline entry |
| `1` | Gate fails: a new blocking finding, or a baseline fingerprint that no longer appears |
| `2` | Usage or internal error |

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

Written on every scan, to `.lacuna/` in the scanned repo. It is deterministic: findings are sorted by fingerprint, keys are sorted and there are no timestamps, so two scans of the same tree are byte-identical. Add `.lacuna/` to your `.gitignore`; commit only the baseline if you use one (for example `!.lacuna/baseline.json`).

```json
{
  "schema_version": "1.0",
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
      "schema_version": "1.0"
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
{ "schema_version": "1.0", "fingerprints": ["85bd1469f609"] }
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

All output goes to `.lacuna/` in the scanned repo (gitignore it):

```
.lacuna/
  findings.json                       # lacuna scan, contract v1.0, deterministic
  baseline.json                       # accepted fingerprints (optional, commit this one)
  audit_report_<timestamp>.json/.md   # export_audit_report (full profile)
  findings_<timestamp>.json           # export_findings_json (full profile)
```

`compare_runs` diffs two runs by fingerprint (falling back to title for pre-v1.0 exports): new, resolved and persisting findings.

## Planned: history and trend reports

Not built yet, and no date is promised. The plan is for each `lacuna scan` run to save its findings under `.lacuna/runs/`, so a repo keeps a history of scans, and to generate a `trend.html` report from that history showing how findings rise and fall over time. Until then, `findings.json` holds only the latest scan.

"""Deterministic, model-free `lacuna scan` contract v1.0.

The scan wraps `_execute_full_audit` (stack detection, inventory, static
mapping, gap detection, CI audit, scoring), adds the CI findings to the
export, and writes `.lacuna/findings.json`. It calls no model and performs
no network access: every input is a file in the scanned tree.

Contract v1.0 has four parts:
- findings file: `schema_version` at the top, findings sorted by
  fingerprint, no timestamps, so two scans of one tree are byte-identical.
- hints: three lines per finding (rule/gap/location/fingerprint, why, fix).
- exit codes: 0 clean, 1 new blocking finding or stale baseline, 2 tool error.
- baseline: `.lacuna/baseline.json` lists accepted fingerprints and only
  shrinks; a listed fingerprint that disappeared fails the scan.

Architecture role: `cli.py` parses arguments and calls run_scan(). Keeping
the contract here makes it testable without a subprocess and lets the
Part B gate import the same gate evaluation.

See also: docs/architecture/master-spec.md section 9.3 (diffing between runs)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence

from lacuna_mcp_server.models.finding_models import Finding
from lacuna_mcp_server.utils.fingerprint import compute_fingerprint, normalize_repo_path

# 2.0 (LCN-10, ADR-001): findings carry `pillars` instead of the v1 `rqps` tags.
SCHEMA_VERSION = "2.0"
DEFAULT_MAX_HINTS = 10
_BASELINE_FILENAME = "baseline.json"
_FINDINGS_FILENAME = "findings.json"
# Results of a --file or --changed scan. Kept apart from findings.json so a
# per-save hook or a changed-files gate never replaces the full-repo results
# that reviews and trend reports read.
_SCOPED_FINDINGS_FILENAME = "findings.scoped.json"
# Run history: one timestamped copy of findings.json per full scan, plus an
# index with one summary row per run. Read by the get_trend_report tool.
RUNS_DIRNAME = "runs"
INDEX_FILENAME = "index.json"
# strftime pattern for run file names, e.g. 2026-12-30-211500.json.
_RUN_NAME_FORMAT = "%Y-%m-%d-%H%M%S"

# ──────────────────────────────────────────────
# State and collection
# ──────────────────────────────────────────────


def reset_scan_state() -> None:
    """Clear every store the audit pipeline writes to.

    The CLI normally runs in a fresh process, but tests and the Part B gate
    may call run_scan twice in one process. Without this reset the second
    scan would append duplicate findings and shift sequential IDs.

    Side effects: clears project context, inventory, coverage, gap, CI,
    and deep-check state.
    """
    from lacuna_mcp_server.tools.ci_auditor import _clear_ci_findings
    from lacuna_mcp_server.tools.coverage_analyzer import _clear_coverage_data
    from lacuna_mcp_server.tools.deep_checks import _clear_deep_checks
    from lacuna_mcp_server.tools.gap_detector import _clear_findings
    from lacuna_mcp_server.tools.local_gate_auditor import _clear_local_gate_findings
    from lacuna_mcp_server.tools.project_context import _clear_project_context
    from lacuna_mcp_server.tools.test_inventory import _clear_inventory

    _clear_project_context()
    _clear_inventory()
    _clear_coverage_data()
    _clear_findings()
    _clear_deep_checks()
    _clear_ci_findings()
    _clear_local_gate_findings()


def collect_findings() -> list[Finding]:
    """Return the findings produced by the scan pipeline.

    Gap findings (TG-), hosted CI findings (CI-) and local gate findings
    (LG-) are the stores the full audit populates. Deep checks (DC-) are a
    separate interactive phase and are deliberately not part of the
    deterministic scan.

    Returns:
        A new list; the stores themselves are left untouched.
    """
    from lacuna_mcp_server.tools.ci_auditor import _ci_findings
    from lacuna_mcp_server.tools.gap_detector import _findings
    from lacuna_mcp_server.tools.local_gate_auditor import _local_gate_findings

    return list(_findings.values()) + list(_ci_findings.values()) + list(_local_gate_findings.values())


# ──────────────────────────────────────────────
# Contract serialisation
# ──────────────────────────────────────────────


def _finding_path(finding: Finding) -> str:
    """Return the first evidence path, or the affected path, or "" ."""
    if finding.evidence.files:
        return finding.evidence.files[0]
    if finding.affected_paths:
        return finding.affected_paths[0]
    return ""


def _repo_relative(path: str, repo_root: Path) -> str:
    """Make a path repo-relative when it is absolute under repo_root."""
    if not path:
        return ""
    candidate = Path(path)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            return normalize_repo_path(path)
    return normalize_repo_path(path)


def _location(finding: Finding, repo_root: Path) -> str:
    """Return the contract location (repo-relative path[:line])."""
    if finding.location:
        path, sep, line = finding.location.rpartition(":")
        if sep and line.isdigit():
            return f"{_repo_relative(path, repo_root)}:{line}"
        return f"{_repo_relative(finding.location, repo_root)}:1"
    path = _repo_relative(_finding_path(finding), repo_root)
    return f"{path}:1" if path else ""


def validate_findings(findings: Sequence[Finding]) -> None:
    """Fail when a finding has no usable why or fix.

    The Finding model rejects an explicitly empty hint at construction.
    This second check covers mutation after construction and is what the
    exporter calls, so no findings file can carry an empty hint.

    Args:
        findings: Findings about to be exported.

    Raises:
        ValueError: naming the finding ID and the empty field.
    """
    for finding in findings:
        if not finding.why or not finding.why.strip():
            raise ValueError(f"finding {finding.id} has an empty why")
        if not finding.fix or not finding.fix.strip():
            raise ValueError(f"finding {finding.id} has an empty fix")


def _contract_entry(finding: Finding, repo_root: Path) -> dict[str, object]:
    """Build the contract dictionary (schema 2.0) for one finding.

    Existing Finding fields are kept (model_dump) and the contract fields
    are added or normalised. A model finding can never be blocking.
    """
    entry = finding.model_dump(mode="json")
    path = _repo_relative(_finding_path(finding), repo_root)
    fingerprint = finding.fingerprint or compute_fingerprint(finding.rule_id, path, "")
    entry.update(
        {
            "schema_version": SCHEMA_VERSION,
            "fingerprint": fingerprint,
            "rule_id": finding.rule_id,
            "why": finding.why,
            "fix": finding.fix,
            "location": _location(finding, repo_root),
            "blocking": bool(finding.blocking and finding.source == "tool"),
            "source": finding.source,
        }
    )
    return entry


def build_findings_document(findings: Sequence[Finding], repo_root: Path) -> dict[str, object]:
    """Build the deterministic findings document.

    Args:
        findings: Findings to export. They may be in any order.
        repo_root: Root the locations are made relative to.

    Returns:
        A dict with schema_version and findings sorted by fingerprint.

    Raises:
        ValueError: if any finding has an empty why or fix.
    """
    validate_findings(findings)
    entries = [_contract_entry(f, repo_root) for f in findings]
    entries.sort(
        key=lambda e: (
            str(e["fingerprint"]),
            str(e["rule_id"]),
            str(e["location"]),
            str(e.get("title", "")),
        )
    )
    return {"schema_version": SCHEMA_VERSION, "findings": entries}


def _atomic_write_text(path: Path, text: str) -> None:
    """Write text to path so readers see either the old file or the new one.

    Justification: a hook that is killed on timeout mid-write used to leave
    a truncated JSON file behind. Writing a sibling temp file and swapping
    it in with os.replace (atomic on POSIX and Windows for one volume)
    means a crash leaves the previous file untouched.

    Side effects: creates and removes a temp file next to path.
    Raises: OSError if the write or the rename fails; the temp file is
    removed first so no stray file is left in `.lacuna/`.
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        tmp_path.write_text(text)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_findings(
    directory: Path, findings: Sequence[Finding], scope: dict[str, str] | None = None
) -> Path:
    """Write the findings file and return its path.

    sort_keys=True removes any dependence on dict insertion order, and the
    single trailing newline keeps the file byte-identical across runs.

    Args:
        directory: Repo root; the file goes in `<directory>/.lacuna/`.
        findings: Findings to export.
        scope: None for a full scan, which writes `findings.json`. For a
            scoped scan, `{"changed": ref}` or `{"file": path}`; the result
            goes to `findings.scoped.json` with the scope recorded, so
            `findings.json` always holds full-repo results.

    Side effects: creates `.lacuna/` and writes one findings file.
    """
    lacuna_dir = directory / ".lacuna"
    lacuna_dir.mkdir(parents=True, exist_ok=True)
    document = build_findings_document(findings, directory)
    if scope:
        document["scope"] = scope
        path = lacuna_dir / _SCOPED_FINDINGS_FILENAME
    else:
        path = lacuna_dir / _FINDINGS_FILENAME
    _atomic_write_text(path, json.dumps(document, indent=2, sort_keys=True) + "\n")
    return path


# ──────────────────────────────────────────────
# Baseline ratchet
# ──────────────────────────────────────────────


def load_baseline(path: Path) -> set[str]:
    """Load accepted fingerprints from a baseline file.

    Accepts the contract object (`{"fingerprints": [...]}`) and a bare
    list, so a hand-written baseline works too. A missing file is an
    empty baseline, which is how a repo starts.
    """
    if not path.exists():
        return set()
    data = json.loads(path.read_text())
    if isinstance(data, dict):
        values = data.get("fingerprints", [])
    elif isinstance(data, list):
        values = data
    else:
        raise ValueError(f"baseline {path} must be a list or an object with fingerprints")
    return {str(value) for value in values}


def _fingerprint_of(finding: Finding) -> str:
    """Return a finding's fingerprint, computing it if it has none."""
    return finding.fingerprint or compute_fingerprint(
        finding.rule_id, _repo_relative(_finding_path(finding), Path(".")), ""
    )


def update_baseline(path: Path, findings: Iterable[Finding]) -> set[str]:
    """Shrink a baseline to the fingerprints that still appear.

    The baseline may only shrink. New fingerprints are never added, even
    when a scan finds them; accepting one is a person's edit. This is the
    same shrink-only ratchet a CI test-count baseline uses.

    Args:
        path: Baseline file to read and rewrite.
        findings: Current findings, used to drop vanished fingerprints.

    Returns:
        The new baseline set.

    Side effects: writes the baseline file, sorted, with no timestamp.
    """
    current = {_fingerprint_of(f) for f in findings}
    kept = load_baseline(path) & current
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"schema_version": SCHEMA_VERSION, "fingerprints": sorted(kept)}
    _atomic_write_text(path, json.dumps(document, indent=2, sort_keys=True) + "\n")
    return kept


def evaluate_gate(
    findings: Sequence[Finding], baseline: set[str]
) -> tuple[int, list[Finding], list[str]]:
    """Decide the scan exit code.

    Args:
        findings: Current findings.
        baseline: Accepted fingerprints.

    Returns:
        (exit_code, new_blocking_findings, stale_baseline_fingerprints).
        Exit code 0 means no new blocking finding and no stale baseline
        entry. Code 1 means the gate fails.
    """
    current = {_fingerprint_of(f) for f in findings}
    new_blocking = [
        f
        for f in findings
        if f.blocking and f.source == "tool" and _fingerprint_of(f) not in baseline
    ]
    stale = sorted(baseline - current)
    code = 1 if new_blocking or stale else 0
    return code, new_blocking, stale


# ──────────────────────────────────────────────
# Hints and scopes
# ──────────────────────────────────────────────


def _short(line: str, limit: int = 240) -> str:
    """Keep a hint line under the contract's 240-character limit."""
    return line if len(line) < limit else line[: limit - 1]


# ANSI colours for the hint's first line (LCN-13). Bold red marks a blocking
# finding, bold yellow any other; the reset code ends the span.
_RED = "\x1b[1;31m"
_YELLOW = "\x1b[1;33m"
_RESET = "\x1b[0m"
SEVERITY_CHOICES = ("NOW", "NEXT", "CHECK", "LATER")
OUTPUT_FORMATS = ("hints", "json", "sarif")


def use_color(stream=None) -> bool:
    """Return True when hints should be coloured.

    Justification: colour helps a person at a terminal but corrupts logs and
    pipes, so it is on only for a TTY and off whenever NO_COLOR is set to any
    value (https://no-color.org).

    Args:
        stream: Stream to test; defaults to sys.stdout.
    """
    if os.environ.get("NO_COLOR") is not None:
        return False
    stream = stream if stream is not None else sys.stdout
    return bool(getattr(stream, "isatty", lambda: False)())


def format_hint(finding: Finding, repo_root: Path, color: bool = False) -> str:
    """Render one finding as the three-line hint from contract v1.0.

    Args:
        finding: Finding to render.
        repo_root: Root the location is made relative to.
        color: Wrap the rule ID in an ANSI colour (see use_color). The
            240-character limit is checked before the codes are added.
    """
    location = _location(finding, repo_root)
    first = _short(f"{finding.rule_id} {finding.gap_type.value} {location} [{_fingerprint_of(finding)}]")
    if color:
        code = _RED if finding.blocking and finding.source == "tool" else _YELLOW
        first = f"{code}{finding.rule_id}{_RESET}{first[len(finding.rule_id):]}"
    return "\n".join((first, _short(f"why: {finding.why}"), _short(f"fix: {finding.fix}")))


def filter_findings(
    findings: Sequence[Finding], rules: Sequence[str] | None, severities: Sequence[str] | None
) -> list[Finding]:
    """Keep findings whose rule ID is in rules and whose tier is in severities.

    Justification (LCN-13): `--rule` and `--severity` narrow what a person or
    a gate looks at. They apply after ranking and scoping and change only the
    printed output and the gate, never the findings files.

    Args:
        findings: Ranked, scoped findings.
        rules: Rule IDs to keep, or None/empty for all.
        severities: Tiers (NOW, NEXT, CHECK, LATER) to keep, or None/empty for all.
    """
    rule_set = set(rules or ())
    tier_set = {s.upper() for s in severities or ()}
    return [
        f
        for f in findings
        if (not rule_set or f.rule_id in rule_set) and (not tier_set or (f.tier or "") in tier_set)
    ]


def _changed_paths(directory: Path, ref: str) -> set[str]:
    """Return tracked changes against ref plus untracked files."""
    try:
        diff = subprocess.run(
            ["git", "-C", str(directory), "diff", "--name-only", ref, "--"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        untracked = subprocess.run(
            ["git", "-C", str(directory), "ls-files", "--others", "--exclude-standard"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (subprocess.CalledProcessError, OSError) as exc:
        raise RuntimeError(f"could not list files changed from {ref}: {exc}") from exc
    return {normalize_repo_path(line) for line in (diff.stdout + "\n" + untracked.stdout).splitlines() if line}


def _scope_findings(
    findings: Sequence[Finding], directory: Path, changed: str | None, file_path: str | None
) -> list[Finding]:
    """Keep only findings whose evidence path is in the requested scope."""
    if not changed and not file_path:
        return list(findings)
    if changed:
        paths = _changed_paths(directory, changed)
    else:
        assert file_path is not None
        candidate = Path(file_path)
        if candidate.is_absolute():
            try:
                paths = {candidate.resolve().relative_to(directory.resolve()).as_posix()}
            except ValueError:
                paths = {normalize_repo_path(file_path)}
        else:
            paths = {normalize_repo_path(file_path)}
    return [
        f
        for f in findings
        if any(normalize_repo_path(p) in paths for p in f.evidence.files + f.affected_paths)
    ]


# ──────────────────────────────────────────────
# Run history and index
# ──────────────────────────────────────────────


def _scan_start_time() -> datetime:
    """Return the current local time, with its UTC offset.

    Justification: a separate function so tests can pin the clock; the
    run file name and index timestamp both come from this one call.
    """
    return datetime.now().astimezone()


def empty_index() -> dict[str, object]:
    """Return a fresh, empty run index document."""
    return {"schema_version": SCHEMA_VERSION, "runs": []}


def load_index(path: Path) -> dict[str, object]:
    """Load the run index, or return an empty one if it is missing or bad.

    A corrupt index must never break a scan: the index is a convenience
    for trend reports, while the run files it points at are the record.
    So an unreadable or wrongly shaped file is replaced, not raised.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return empty_index()
    if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
        return empty_index()
    data["schema_version"] = SCHEMA_VERSION
    return data


def _save_run(lacuna_dir: Path, findings_path: Path, started: datetime) -> str:
    """Copy findings.json to runs/<start time>.json and return its name.

    Two scans in the same second would share a name, so a numeric suffix
    is added (-1, -2, ...). The file is created with mode "x", so an
    existing run file is never overwritten.

    Side effects: creates `.lacuna/runs/` and one file in it.
    """
    runs_dir = lacuna_dir / RUNS_DIRNAME
    runs_dir.mkdir(parents=True, exist_ok=True)
    text = findings_path.read_text()
    stem = started.strftime(_RUN_NAME_FORMAT)
    attempt = 0
    while True:
        name = f"{stem}.json" if attempt == 0 else f"{stem}-{attempt}.json"
        try:
            with (runs_dir / name).open("x") as handle:
                handle.write(text)
            return name
        except FileExistsError:
            attempt += 1


def record_run(
    lacuna_dir: Path,
    findings_path: Path,
    findings: Sequence[Finding],
    started: datetime,
    duration_ms: int,
) -> dict[str, object]:
    """Save a run file and append its summary row to `.lacuna/index.json`.

    Called only for full scans: a --file or --changed result covers part
    of the repo and would make the trend jump for no real reason.

    Returns:
        The index entry that was appended.

    Side effects: writes one run file; rewrites the index atomically.
    """
    name = _save_run(lacuna_dir, findings_path, started)
    blocking = sum(1 for f in findings if f.blocking and f.source == "tool")
    entry: dict[str, object] = {
        "timestamp": started.isoformat(timespec="seconds"),
        "file": f"{RUNS_DIRNAME}/{name}",
        "total": len(findings),
        "blocking": blocking,
        "advisory": len(findings) - blocking,
        "duration_ms": duration_ms,
    }
    index_path = lacuna_dir / INDEX_FILENAME
    index = load_index(index_path)
    runs = index["runs"]
    if not isinstance(runs, list):  # load_index guarantees a list; narrows the type
        runs = []
        index["runs"] = runs
    runs.append(entry)
    _atomic_write_text(index_path, json.dumps(index, indent=2, sort_keys=True) + "\n")
    return entry


# ──────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────


def run_scan(
    directory: str = ".",
    changed: str | None = None,
    file_path: str | None = None,
    output_format: str = "hints",
    max_hints: int = DEFAULT_MAX_HINTS,
    baseline: str | None = None,
    update: bool = False,
    rules: Sequence[str] | None = None,
    severities: Sequence[str] | None = None,
    color: bool = False,
) -> int:
    """Run a deterministic scan and return the contract exit code.

    Args:
        directory: Repo root to scan.
        changed: Git ref; only findings on files differing from it count.
        file_path: Single file to scan, for an editor or post-edit hook.
        output_format: "hints" (default), "json" or "sarif".
        max_hints: Maximum hints printed in hints format.
        baseline: Baseline path; relative paths resolve under directory.
        update: Shrink the baseline to fingerprints still present.
        rules: Keep only these rule IDs in the output and the gate (LCN-13).
        severities: Keep only these tiers in the output and the gate (LCN-13).
        color: Colour the hint rule IDs (the CLI passes use_color()).

    Returns:
        0 clean, 1 new blocking finding or stale baseline, 2 tool error.

    Raises:
        FileNotFoundError: if directory does not exist.
        ValueError: if max_hints is negative, a hint is empty, or update
            is combined with changed or file_path.
        RuntimeError: if the scan checked no files at all, so an empty or
            fully skipped tree is a tool error (exit 2), never a pass.

    Side effects: a full scan writes `.lacuna/findings.json`, saves
    `.lacuna/runs/<start time>.json` and appends to `.lacuna/index.json`.
    A changed or file_path scan writes only `.lacuna/findings.scoped.json`
    (with its scope recorded), so it cannot replace the full-repo results.
    Optionally rewrites the baseline (full scans only).
    """
    from lacuna_mcp_server.tools.local_gate_auditor import files_checked
    from lacuna_mcp_server.tools.step_orchestrator import _execute_full_audit

    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"scan directory not found: {directory}")
    if max_hints < 0:
        raise ValueError("max-hints must be zero or greater")
    if output_format not in OUTPUT_FORMATS:
        raise ValueError(f"unknown format: {output_format}")
    bad_tiers = sorted({s.upper() for s in severities or ()} - set(SEVERITY_CHOICES))
    if bad_tiers:
        raise ValueError(f"unknown severity {', '.join(bad_tiers)}; use {', '.join(SEVERITY_CHOICES)}")
    if update and (changed or file_path):
        # A scoped run only sees part of the repo, so shrinking the baseline
        # to its findings would delete accepted fingerprints for every
        # out-of-scope file.
        raise ValueError("--update-baseline cannot be combined with --changed or --file")

    started = _scan_start_time()
    clock = time.monotonic()
    reset_scan_state()
    _execute_full_audit(str(root))
    # The local gate walk sees every non-skipped file in the tree. Zero means
    # the scan looked at nothing (empty tree, or everything skipped), and a
    # gate that checked nothing must not report a clean pass.
    if files_checked() == 0:
        raise RuntimeError(f"no files were checked under {root}; nothing to scan")
    # Say which coverage report was used, or that none was found (LCN-9
    # item 8). stderr keeps stdout's hints and JSON formats unchanged.
    from lacuna_mcp_server.tools.coverage_analyzer import _coverage_status

    for status in _coverage_status:
        print(status, file=sys.stderr)
    # R-QPS v2 (ADR-001 step 7): Quadrant and Pyramid once per repo.
    from lacuna_mcp_server.tools.suite_report import _suite_lines
    from lacuna_mcp_server.tools.test_inventory import _inventory_summary

    for line in _suite_lines(_inventory_summary):
        print(line, file=sys.stderr)
    # Impact upkeep (ADR-001 step 6): new high-impact areas and stale paths.
    from lacuna_mcp_server.impact.upkeep import upkeep_lines

    for line in upkeep_lines(root):
        print(line, file=sys.stderr)
    # changed-untested (ADR-001 step 8) needs the ref, so it runs here and not
    # in the audit pipeline. Its findings join the gap store before collection.
    if changed:
        from lacuna_mcp_server.tools.changed_untested import _check_changed_untested

        _check_changed_untested(root, changed, _changed_paths(root, changed))
    # The audit always runs on the whole repo. Keep the unscoped set: the
    # stale-baseline check must compare against every finding, or a scoped
    # run reports out-of-scope baseline entries as stale and fails.
    all_findings = collect_findings()
    # R-QPS v2 (ADR-001 step 4): rank every store before scoping, so a
    # scoped run ranks a finding exactly as the full run does.
    from lacuna_mcp_server.tools.ranking import rank_findings

    rank_findings(all_findings, root)
    findings = _scope_findings(all_findings, root, changed, file_path)

    baseline_path = Path(baseline) if baseline else root / ".lacuna" / _BASELINE_FILENAME
    if not baseline_path.is_absolute():
        baseline_path = root / baseline_path
    if update:
        update_baseline(baseline_path, findings)
    accepted = load_baseline(baseline_path)

    # Scoped results never replace findings.json: the per-save hook uses
    # --file and a changed-files gate uses --changed, and both would
    # otherwise make reviews read part of the repo as the whole.
    scope: dict[str, str] | None = None
    if changed:
        scope = {"changed": changed}
    elif file_path:
        scope = {"file": file_path}
    findings_path = write_findings(root, findings, scope).resolve()
    if scope is None:
        duration_ms = int((time.monotonic() - clock) * 1000)
        record_run(root / ".lacuna", findings_path, findings, started, duration_ms)
    # --rule / --severity (LCN-13) narrow the output and the new-blocking
    # gate only. The files above and the stale-baseline check stay unfiltered,
    # so a filtered run never hides a vanished baseline entry.
    findings = filter_findings(findings, rules, severities)
    _, new_blocking, _ = evaluate_gate(findings, accepted)
    _, _, stale = evaluate_gate(all_findings, accepted)
    code = 1 if new_blocking or stale else 0

    if output_format == "json":
        print(json.dumps(build_findings_document(findings, root), indent=2, sort_keys=True))
    elif output_format == "sarif":
        from lacuna_mcp_server.sarif import build_sarif

        sarif = build_sarif(findings, lambda f: _location(f, root), _fingerprint_of)
        print(json.dumps(sarif, indent=2, sort_keys=True))
    else:
        from lacuna_mcp_server.tools.ranking import TIER_ORDER

        # Blocking first, then by tier, then highest exposure (ADR-001).
        ordered = sorted(
            findings,
            key=lambda f: (
                not (f.blocking and f.source == "tool"),
                TIER_ORDER.get(f.tier or "LATER", len(TIER_ORDER)),
                -(f.exposure or 0),
                _fingerprint_of(f),
            ),
        )
        hints = [format_hint(f, root, color) for f in ordered[:max_hints]]
        if hints:
            print("\n".join(hints))
        if ordered and findings_path:
            print(findings_path)
        if stale:
            print(f"baseline: {len(stale)} fingerprint(s) no longer appear; remove them from {baseline_path}")
        if new_blocking:
            print(f"{len(new_blocking)} new blocking finding(s)")
    return code

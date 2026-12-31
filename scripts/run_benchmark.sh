#!/usr/bin/env bash
# run_benchmark.sh - run the impact scorer and rating gates on the pinned benchmark repos.
#
# Usage:
#   bash scripts/run_benchmark.sh [REPOS_JSON]
#
#   REPOS_JSON   repo list (default: tests/benchmark/repos.json). Each entry
#                has name, url and commit; url may be a local path.
#
# Environment:
#   PYTHON       interpreter with lacuna installed (default: .venv/bin/python)
#   BENCH_DIR    where to clone (default: a new temp folder, removed on exit)
#   WRITE_BASELINE=1  also write the baseline (spec 6.3)
#   BASELINE_OUT where to write it (default: tests/benchmark/baseline.json)
#
# What it does (spec docs/research/impact-rating-learning-loop-spec.md 6.2,
# LCN-18): for each repo, a blobless clone, a checkout of the pinned commit,
# then `lacuna impact score --json`. It prints each repo's result and the
# totals over all repos. It is not part of the unit run: it needs the network.
#
# Phase 1 gates (LCN-19, spec 6.2): per repo it also runs
# `lacuna impact draft --json` twice, from the clone with an empty
# LACUNA_HOME and from a second worktree of the same commit with a
# LACUNA_HOME that holds a database file, and checks:
#   A1  every source file is in one area and has a level 1-5
#   A4  the two outputs are identical bytes
#   A8  level 5 files are at most 15% of source files
# It then prints lift, catch and share for level 5 and level 4-5, per repo and
# as medians over usable repos, and the S1 stop rule (median level 5 lift < 1).
#
# Output: every step and its result on screen and in
# logs/run_benchmark-<UTC time>.log. Last line: RESULT: PASS|FAIL. PASS means
# the scorer ran on every repo and A1, A4 and A8 hold in every repo; a repo
# with too little history still passes (it is reported as not usable).

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPOS_JSON="${1:-$REPO_ROOT/tests/benchmark/repos.json}"
PYTHON="${PYTHON:-$REPO_ROOT/.venv/bin/python}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$REPO_ROOT/logs"
LOG="$REPO_ROOT/logs/run_benchmark-$STAMP.log"

OWN_DIR=0
if [[ -z "${BENCH_DIR:-}" ]]; then
  BENCH_DIR="$(mktemp -d -t lacuna-bench-XXXXXX)"
  OWN_DIR=1
fi
RESULTS="$BENCH_DIR/results.jsonl"
# A4: one LACUNA_HOME with nothing in it, one with a database file in it.
HOME_EMPTY="$BENCH_DIR/home-empty"
HOME_DB="$BENCH_DIR/home-db"

# Set to PASS only at the very end, so any early exit reports FAIL.
RESULT=FAIL

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" | tee -a "$LOG"; }

cleanup() {
  # Remove only the temp folder this run made; a caller's BENCH_DIR is kept.
  # The name check guards against ever removing anything but our mktemp folder.
  if [[ "$OWN_DIR" == 1 && -d "$BENCH_DIR" && "$(basename "$BENCH_DIR")" == lacuna-bench-* ]]; then
    rm -rf -- "$BENCH_DIR"
    log "cleanup: removed $BENCH_DIR"
  fi
  log "RESULT: $RESULT"
}
trap cleanup EXIT

log "repos file: $REPOS_JSON"
log "python: $PYTHON"
log "clone dir: $BENCH_DIR"
log "log file: $LOG"
: > "$RESULTS"
mkdir -p "$HOME_EMPTY" "$HOME_DB"
"$PYTHON" -c 'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute("create table if not exists rule (id text)"); c.commit()' "$HOME_DB/lacuna.db"
log "database file for A4: $HOME_DB/lacuna.db"

if [[ ! -f "$REPOS_JSON" ]]; then
  log "ERROR: repos file not found"
  exit 1
fi

# One "name<TAB>url<TAB>commit" line per repo.
mapfile -t ENTRIES < <("$PYTHON" -c '
import json, sys
for r in json.load(open(sys.argv[1]))["repos"]:
    print(r["name"], r["url"], r["commit"], sep="\t")
' "$REPOS_JSON")

FAILED=0
for entry in "${ENTRIES[@]}"; do
  IFS=$'\t' read -r name url commit <<< "$entry"
  dir="$BENCH_DIR/$name"
  log "== $name: $url @ $commit"

  if [[ ! -d "$dir/.git" ]]; then
    log "run: git clone --filter=blob:none --no-checkout -q $url $dir"
    out="$(git clone --filter=blob:none --no-checkout -q "$url" "$dir" 2>&1)"; rc=$?
    log "exit $rc ${out}"
    if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi
  fi

  log "run: git -C $dir checkout -q --detach $commit"
  out="$(git -C "$dir" checkout -q --detach "$commit" 2>&1)"; rc=$?
  log "exit $rc ${out}"
  if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi

  log "run: $PYTHON -m lacuna_mcp_server.cli impact score $dir --json"
  out="$("$PYTHON" -m lacuna_mcp_server.cli impact score "$dir" --json 2>&1)"; rc=$?
  log "exit $rc $(printf '%s' "$out" | head -c 400)"
  if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi
  score="$out"

  # A4: a second folder on the same commit (a worktree), with a database present.
  copy="$BENCH_DIR/$name-copy"
  if [[ ! -e "$copy" ]]; then
    log "run: git -C $dir worktree add -q --detach $copy $commit"
    out="$(git -C "$dir" worktree add -q --detach "$copy" "$commit" 2>&1)"; rc=$?
    log "exit $rc ${out}"
    if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi
  fi
  draft1="$BENCH_DIR/$name.draft1.json"
  draft2="$BENCH_DIR/$name.draft2.json"
  log "run: LACUNA_HOME=$HOME_EMPTY $PYTHON -m lacuna_mcp_server.cli impact draft $dir --json > $draft1"
  LACUNA_HOME="$HOME_EMPTY" "$PYTHON" -m lacuna_mcp_server.cli impact draft "$dir" --json > "$draft1" 2>>"$LOG"; rc=$?
  log "exit $rc bytes=$(wc -c < "$draft1")"
  if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi
  log "run: LACUNA_HOME=$HOME_DB $PYTHON -m lacuna_mcp_server.cli impact draft $copy --json > $draft2"
  LACUNA_HOME="$HOME_DB" "$PYTHON" -m lacuna_mcp_server.cli impact draft "$copy" --json > "$draft2" 2>>"$LOG"; rc=$?
  log "exit $rc bytes=$(wc -c < "$draft2")"
  if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi
  if cmp -s "$draft1" "$draft2"; then same=true; else same=false; fi
  log "A4 $name identical=$same"
  printf '{"name": "%s", "commit": "%s", "identical": %s, "draft": "%s", "score": %s}\n' \
    "$name" "$commit" "$same" "$draft1" "$score" >> "$RESULTS"
done

log "== totals"
GATES="$BENCH_DIR/gates.txt"
"$PYTHON" - "$RESULTS" "$GATES" "${WRITE_BASELINE:-0}" "${BASELINE_OUT:-$REPO_ROOT/tests/benchmark/baseline.json}" <<'PY' 2>&1 | tee -a "$LOG"
import json
import re
import statistics
import sys

# The reach setting the ratings were made with (spec 4.4, gate A5, LCN-20).
from lacuna_mcp_server.impact.rate import REACH_ENABLED

rows = [json.loads(line) for line in open(sys.argv[1]) if line.strip()]
gates_path, write_baseline, baseline_path = sys.argv[2], sys.argv[3] == "1", sys.argv[4]
A8_LIMIT = 0.15  # spec 6.2, provisional
usable = [r for r in rows if r["score"].get("usable")]
for r in rows:
    s = r["score"]
    if s.get("usable"):
        print(f"{r['name']:<15} files={s['files']:>5} touches={s['touches']:>6} fixes={s['fixes']:>5} rate={s['rate']:.4f}")
    else:
        print(f"{r['name']:<15} not enough history")
files = sum(r["score"]["files"] for r in usable)
touches = sum(r["score"]["touches"] for r in usable)
fixes = sum(r["score"]["fixes"] for r in usable)
rate = fixes / touches if touches else 0.0
print(f"TOTAL scored={len(rows)} usable={len(usable)} files={files} touches={touches} fixes={fixes} rate={rate:.4f}")

print("== gates A1, A4, A8 (spec 6.2)")
failed = []
baseline_repos = {}
for r in rows:
    draft = json.load(open(r["draft"]))
    entries = draft["files"]
    rated = int(re.match(r"Rated (\d+) of", draft["not_read"]).group(1))
    a1 = rated == len(entries) and all(f["area"] and 1 <= f["level"] <= 5 for f in entries)
    five = sum(1 for f in entries if f["level"] == 5)
    share5 = five / len(entries) if entries else 0.0
    a8 = share5 <= A8_LIMIT
    a4 = r["identical"]
    print(f"{r['name']:<15} files={len(entries):>5} A1={'pass' if a1 else 'FAIL'} "
          f"A4={'pass' if a4 else 'FAIL'} A8={'pass' if a8 else 'FAIL'} level5_share={share5:.4f} levels={draft['levels']}")
    for gate, ok in (("A1", a1), ("A4", a4), ("A8", a8)):
        if not ok:
            failed.append(f"{gate}:{r['name']}")
    entry = {"commit": r["commit"], "usable": bool(r["score"].get("usable")), "files": len(entries)}
    if entry["usable"]:
        for key in ("level5", "level45"):
            entry[key] = {m: round(r["score"][key][m], 4) for m in ("lift", "catch", "share")}
    else:
        entry["level5"] = {"share": round(share5, 4)}
    baseline_repos[r["name"]] = entry

print("== lift, catch, share (usable repos)")
medians = {}
for key in ("level5", "level45"):
    medians[key] = {}
    for m in ("lift", "catch", "share"):
        values = [baseline_repos[r["name"]][key][m] for r in usable]
        medians[key][m] = round(statistics.median(values), 4) if values else None
    for r in usable:
        v = baseline_repos[r["name"]][key]
        print(f"{key:<8} {r['name']:<15} lift={v['lift']:.4f} catch={v['catch']:.4f} share={v['share']:.4f}")
    print(f"{key:<8} MEDIAN          {medians[key]}")
s1_stop = medians["level5"]["lift"] is not None and medians["level5"]["lift"] < 1.0
print(f"S1 median level5 lift={medians['level5']['lift']} -> {'STOP' if s1_stop else 'continue'}")

if write_baseline:
    doc = {
        "schema_version": "1.0",
        "_comment": f"Baseline (spec 6.3): built-in rules, reach {'on' if REACH_ENABLED else 'off'}. Change only in a 'benchmark:' commit.",
        "reach_enabled": REACH_ENABLED,
        "repos": baseline_repos,
        "median": {"usable_repos": len(usable), **medians},
    }
    with open(baseline_path, "w") as handle:
        json.dump(doc, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(f"baseline written: {baseline_path}")

with open(gates_path, "w") as handle:
    handle.write("\n".join(failed))
print("gate failures: " + (", ".join(failed) if failed else "none"))
PY

if [[ -s "$GATES" ]]; then
  log "gates failed: $(cat "$GATES")"
  exit 1
fi
if [[ $FAILED -ne 0 ]]; then
  log "failed repos: $FAILED of ${#ENTRIES[@]}"
  exit 1
fi
RESULT=PASS

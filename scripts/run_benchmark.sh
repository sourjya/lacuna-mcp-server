#!/usr/bin/env bash
# run_benchmark.sh - run the impact history scorer on the pinned benchmark repos.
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
#
# What it does (spec docs/research/impact-rating-learning-loop-spec.md 6.2,
# LCN-18): for each repo, a blobless clone, a checkout of the pinned commit,
# then `lacuna impact score --json`. It prints each repo's result and the
# totals over all repos. It is not part of the unit run: it needs the network.
#
# Output: every step and its result on screen and in
# logs/run_benchmark-<UTC time>.log. Last line: RESULT: PASS|FAIL. PASS means
# the scorer ran on every repo; a repo with too little history still passes
# (it is reported as not usable).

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
  log "exit $rc $out"
  if [[ $rc -ne 0 ]]; then FAILED=$((FAILED + 1)); continue; fi
  printf '{"name": "%s", "score": %s}\n' "$name" "$out" >> "$RESULTS"
done

log "== totals"
"$PYTHON" - "$RESULTS" <<'PY' 2>&1 | tee -a "$LOG"
import json
import sys

rows = [json.loads(line) for line in open(sys.argv[1]) if line.strip()]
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
PY

if [[ $FAILED -ne 0 ]]; then
  log "failed repos: $FAILED of ${#ENTRIES[@]}"
  exit 1
fi
RESULT=PASS

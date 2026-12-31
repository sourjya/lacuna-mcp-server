"""Console entry point for the `lacuna` command.

The MCP server stays at `lacuna-mcp-server`; this second console script is
the model-free scan used by CI gates and hooks. It parses arguments only
and delegates to scan.py, init.py, report.py and watch.py, so each is
testable without a process.

Usage:
    lacuna init [DIR]
    lacuna report [DIR] [--output PATH]
    lacuna impact draft [DIR]
    lacuna impact init [DIR]
    lacuna impact review [DIR]
    lacuna impact score [DIR] [--json]
    lacuna explain RULE_ID
    lacuna scan [DIR] [--changed REF] [--file PATH] [--update-baseline] [OUTPUT FLAGS]
    lacuna diff REF [DIR] [OUTPUT FLAGS]
    lacuna watch [DIR] [--interval SECONDS] [OUTPUT FLAGS]

OUTPUT FLAGS (scan, diff, watch): --format hints|json|sarif, --max-hints N,
--rule IDS, --severity TIERS, --baseline FILE. Defaults for them can be set
in `<DIR>/.lacuna/config.toml` under `[scan]`; a flag on the command line
always wins (LCN-13).

Exit codes: 0 clean, 1 new blocking finding or stale baseline,
2 usage or internal error.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

from lacuna_mcp_server.init import run_init
from lacuna_mcp_server.report import run_report
from lacuna_mcp_server.scan import DEFAULT_MAX_HINTS, OUTPUT_FORMATS, run_scan, use_color

# Keys allowed under [scan] in .lacuna/config.toml, mapped to argparse dests.
# An unknown key is refused so a typo cannot silently do nothing.
_CONFIG_KEYS = {
    "format": "format",
    "max_hints": "max_hints",
    "rule": "rule",
    "severity": "severity",
    "baseline": "baseline",
}
_CONFIG_PATH = Path(".lacuna") / "config.toml"


def _comma_list(value: str) -> list[str]:
    """Split a comma-separated flag value into stripped, non-empty items."""
    return [item.strip() for item in value.split(",") if item.strip()]


def _output_parent() -> argparse.ArgumentParser:
    """Return the flags shared by scan, diff and watch.

    Defaults are None so main() can tell "not given" from "given", which is
    what lets config.toml fill only the flags the user left out.
    """
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--format", choices=OUTPUT_FORMATS, default=None, help="Output format (default hints).")
    parent.add_argument(
        "--max-hints",
        type=int,
        default=None,
        metavar="N",
        help=f"Maximum hints to print (default {DEFAULT_MAX_HINTS}).",
    )
    parent.add_argument(
        "--rule", type=_comma_list, default=None, metavar="IDS", help="Only these rule IDs (comma list)."
    )
    parent.add_argument(
        "--severity", type=_comma_list, default=None, metavar="TIERS", help="Only these tiers: NOW,NEXT,CHECK,LATER."
    )
    parent.add_argument(
        "--baseline", metavar="FILE", default=None, help="Baseline file (default .lacuna/baseline.json)."
    )
    return parent


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for `lacuna` and all its subcommands."""
    parser = argparse.ArgumentParser(prog="lacuna", description="Model-free test-gap scan.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    output = _output_parent()

    init = subparsers.add_parser("init", help="Set up .lacuna/ and .gitignore in a project.")
    init.add_argument("directory", nargs="?", default=".", help="Project root (default: .).")

    scan = subparsers.add_parser("scan", parents=[output], help="Scan a repo and write .lacuna/findings.json.")
    scan.add_argument("directory", nargs="?", default=".", help="Repo root to scan (default: .).")
    scan.add_argument("--changed", metavar="REF", help="Only findings on files differing from REF.")
    scan.add_argument("--file", dest="file_path", metavar="PATH", help="Only findings for one file.")
    scan.add_argument(
        "--update-baseline",
        action="store_true",
        help="Remove baseline fingerprints that no longer appear. Never adds one.",
    )

    # LCN-13: `lacuna diff REF` is shorthand for `lacuna scan --changed REF`.
    diff = subparsers.add_parser("diff", parents=[output], help="Scan only files changed from REF.")
    diff.add_argument("changed", metavar="REF", help="Git ref to compare against, e.g. origin/main.")
    diff.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")

    watch = subparsers.add_parser("watch", parents=[output], help="Re-scan whenever a file changes.")
    watch.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    watch.add_argument("--interval", type=float, default=1.0, metavar="SECONDS", help="Poll interval (default 1).")

    explain = subparsers.add_parser("explain", help="Explain a rule: why it matters and how to fix it.")
    explain.add_argument("rule_id", metavar="RULE_ID", help="Rule such as LG-02 or lacuna-no-assertion.")

    # LCN-14: opt-in only. It edits source files (and restores them), so it is
    # never part of `lacuna scan` and never runs unless typed.
    pseudo = subparsers.add_parser("pseudo-test", help="Opt-in: empty each covered function and see if any test fails.")
    pseudo.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    scope = pseudo.add_mutually_exclusive_group()
    scope.add_argument(
        "--changed", metavar="REF", default="HEAD~1", help="Only functions changed since REF (default HEAD~1)."
    )
    scope.add_argument("--all", action="store_true", help="Check every covered function.")
    pseudo.add_argument(
        "--coverage", metavar="FILE", default="coverage.json", help="coverage.py JSON with per-test contexts."
    )
    pseudo.add_argument("--timeout", type=float, default=60.0, metavar="SECONDS", help="Per test run (default 60).")
    pseudo.add_argument("--dry-run", action="store_true", help="List functions and their tests; edit nothing.")

    report = subparsers.add_parser("report", help="Write an HTML trend report from scan history.")
    report.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    report.add_argument("--output", metavar="PATH", help="Report file (default .lacuna/reports/trend.html).")

    # R-QPS v2 impact areas (LCN-10 steps 3 and 5, ADR-001 decision 3).
    impact = subparsers.add_parser("impact", help="Draft or confirm .lacuna/impact.json.")
    impact_sub = impact.add_subparsers(dest="impact_command", required=True)
    # LCN-19: rates every source file from AST facts and rules (spec 4.3). Writes nothing.
    impact_draft = impact_sub.add_parser("draft", help="Rate every source file's impact from the code.")
    impact_draft.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    impact_draft.add_argument("--json", action="store_true", help="Print the ratings as JSON.")
    impact_init = impact_sub.add_parser("init", help="Confirm impact levels by answering guided questions.")
    impact_init.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    # LCN-21: the review screen (spec 4.5). Needs a terminal; writes impact.json.
    impact_review = impact_sub.add_parser("review", help="Review and correct impact levels area by area.")
    impact_review.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    # LCN-18: the history scorer (spec 4.6). Measures only; writes nothing.
    impact_score = impact_sub.add_parser("score", help="Measure fix history per source file.")
    impact_score.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    impact_score.add_argument("--json", action="store_true", help="Print the result as JSON.")
    return parser


def apply_config(args: argparse.Namespace) -> None:
    """Fill output flags the user left out from `.lacuna/config.toml`, then defaults.

    Justification (LCN-13): a team sets its usual flags once instead of in
    every hook and CI step. tomllib is stdlib (3.11+), so no new dependency.
    A list value (`rule = ["LG-02"]`) and a comma string are both accepted.

    Raises:
        ValueError: on unreadable TOML or an unknown key, naming the file.
    """
    path = Path(args.directory) / _CONFIG_PATH
    table: dict = {}
    if path.is_file():
        try:
            table = tomllib.loads(path.read_text(encoding="utf-8")).get("scan", {})
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"{path} is not valid TOML: {exc}") from exc
        unknown = sorted(set(table) - set(_CONFIG_KEYS))
        if unknown:
            raise ValueError(f"{path}: unknown [scan] key(s) {', '.join(unknown)}; allowed: {', '.join(_CONFIG_KEYS)}")
    for key, dest in _CONFIG_KEYS.items():
        if getattr(args, dest) is None and key in table:
            value = table[key]
            if dest in {"rule", "severity"} and isinstance(value, str):
                value = _comma_list(value)
            setattr(args, dest, value)
    if args.format is None:
        args.format = "hints"
    if args.max_hints is None:
        args.max_hints = DEFAULT_MAX_HINTS


def _scan_kwargs(args: argparse.Namespace) -> dict:
    """Return the run_scan keyword arguments shared by scan, diff and watch."""
    return {
        "output_format": args.format,
        "max_hints": args.max_hints,
        "baseline": args.baseline,
        "rules": args.rule,
        "severities": args.severity,
        "color": args.format == "hints" and use_color(),
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return its exit code.

    Args:
        argv: Arguments without the program name, or None for sys.argv.

    Returns:
        0 clean, 1 gate failure, 2 usage or internal error.

    Side effects: writes the findings file and prints hints or an error.
    """
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse already printed the usage error; its code is 2.
        return int(exc.code or 0)

    if args.command == "init":
        try:
            return run_init(args.directory)
        except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
            print(f"lacuna init error: {exc}", file=sys.stderr)
            return 2

    if args.command == "report":
        try:
            return run_report(args.directory, args.output)
        except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
            print(f"lacuna report error: {exc}", file=sys.stderr)
            return 2

    if args.command == "explain":
        # Same text as the explain_rule MCP tool, from rules/registry.json.
        from lacuna_mcp_server.core_tools import _explain_rule

        text = _explain_rule(args.rule_id)
        if text.startswith("Error:"):
            print(f"lacuna explain error: unknown rule '{args.rule_id}'", file=sys.stderr)
            return 2
        print(text)
        return 0

    if args.command == "pseudo-test":
        from lacuna_mcp_server.pseudo_test import run_pseudo_test

        try:
            return run_pseudo_test(
                directory=args.directory,
                changed=None if args.all else args.changed,
                coverage_file=args.coverage,
                timeout=args.timeout,
                dry_run=args.dry_run,
            )
        except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
            print(f"lacuna pseudo-test error: {exc}", file=sys.stderr)
            return 2

    if args.command == "impact":
        try:
            if args.impact_command == "draft":
                from lacuna_mcp_server.impact.rate import run_impact_draft

                return run_impact_draft(args.directory, as_json=args.json)
            if args.impact_command == "score":
                from lacuna_mcp_server.impact.history import run_impact_score

                return run_impact_score(args.directory, as_json=args.json)
            if args.impact_command == "review":
                from lacuna_mcp_server.impact.review import run_impact_review

                return run_impact_review(args.directory)
            from lacuna_mcp_server.impact.guided import run_impact_init

            return run_impact_init(args.directory)
        except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
            print(f"lacuna impact {args.impact_command} error: {exc}", file=sys.stderr)
            return 2

    if args.command not in {"scan", "diff", "watch"}:
        parser.print_usage(sys.stderr)
        return 2

    try:
        apply_config(args)
        if args.command == "watch":
            from lacuna_mcp_server.watch import run_watch

            return run_watch(args.directory, _scan_kwargs(args), interval=args.interval)
        return run_scan(
            directory=args.directory,
            changed=args.changed,
            file_path=getattr(args, "file_path", None),
            update=getattr(args, "update_baseline", False),
            **_scan_kwargs(args),
        )
    except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
        print(f"lacuna {args.command} error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Console entry point for the `lacuna` command.

The MCP server stays at `lacuna-mcp-server`; this second console script is
the model-free scan used by CI gates and hooks. It parses arguments only
and delegates to scan.py, init.py and report.py, so each is testable
without a process.

Usage:
    lacuna init [DIR]
    lacuna report [DIR] [--output PATH]
    lacuna impact draft [DIR]
    lacuna impact init [DIR]
    lacuna scan [DIR] [--changed REF] [--file PATH]
                [--format hints|json] [--max-hints N]
                [--baseline FILE] [--update-baseline]

Exit codes: 0 clean, 1 new blocking finding or stale baseline,
2 usage or internal error.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from lacuna_mcp_server.init import run_init
from lacuna_mcp_server.report import run_report
from lacuna_mcp_server.scan import DEFAULT_MAX_HINTS, run_scan


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for `lacuna` and its `init`, `scan`, `report` and `impact` commands."""
    parser = argparse.ArgumentParser(prog="lacuna", description="Model-free test-gap scan.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="Set up .lacuna/ and .gitignore in a project.")
    init.add_argument("directory", nargs="?", default=".", help="Project root (default: .).")

    scan = subparsers.add_parser("scan", help="Scan a repo and write .lacuna/findings.json.")
    scan.add_argument("directory", nargs="?", default=".", help="Repo root to scan (default: .).")
    scan.add_argument("--changed", metavar="REF", help="Only findings on files differing from REF.")
    scan.add_argument("--file", dest="file_path", metavar="PATH", help="Only findings for one file.")
    scan.add_argument("--format", choices=("hints", "json"), default="hints", help="Output format.")
    scan.add_argument(
        "--max-hints",
        type=int,
        default=DEFAULT_MAX_HINTS,
        metavar="N",
        help=f"Maximum hints to print (default {DEFAULT_MAX_HINTS}).",
    )
    scan.add_argument("--baseline", metavar="FILE", help="Baseline file (default .lacuna/baseline.json).")
    scan.add_argument(
        "--update-baseline",
        action="store_true",
        help="Remove baseline fingerprints that no longer appear. Never adds one.",
    )

    report = subparsers.add_parser("report", help="Write an HTML trend report from scan history.")
    report.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    report.add_argument("--output", metavar="PATH", help="Report file (default .lacuna/reports/trend.html).")

    # R-QPS v2 impact areas (LCN-10 steps 3 and 5, ADR-001 decision 3).
    impact = subparsers.add_parser("impact", help="Draft or confirm .lacuna/impact.json.")
    impact_sub = impact.add_subparsers(dest="impact_command", required=True)
    impact_draft = impact_sub.add_parser("draft", help="Propose an impact level per area from the code.")
    impact_draft.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    impact_init = impact_sub.add_parser("init", help="Confirm impact levels by answering guided questions.")
    impact_init.add_argument("directory", nargs="?", default=".", help="Repo root (default: .).")
    return parser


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

    if args.command == "impact":
        try:
            if args.impact_command == "draft":
                from lacuna_mcp_server.impact.draft import run_impact_draft

                return run_impact_draft(args.directory)
            from lacuna_mcp_server.impact.guided import run_impact_init

            return run_impact_init(args.directory)
        except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
            print(f"lacuna impact {args.impact_command} error: {exc}", file=sys.stderr)
            return 2

    if args.command != "scan":
        parser.print_usage(sys.stderr)
        return 2

    try:
        return run_scan(
            directory=args.directory,
            changed=args.changed,
            file_path=args.file_path,
            output_format=args.format,
            max_hints=args.max_hints,
            baseline=args.baseline,
            update=args.update_baseline,
        )
    except Exception as exc:  # noqa: BLE001 - CLI boundary: any error is a tool error.
        print(f"lacuna scan error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""CLI entry point for the CL static checker."""

import argparse
import sys

from .checker import CLChecker, format_text, format_json, ALL_RULES


def main():
    parser = argparse.ArgumentParser(
        prog="cl_checker",
        description="PyMTL3 CL (cycle-level) static checker — detects violations of the CL 5-layer design pattern.",
    )
    parser.add_argument(
        "path",
        nargs="*",
        help="File or directory to check",
    )
    parser.add_argument(
        "--rule",
        default=None,
        help="Only run specified rules (comma-separated, e.g. R05,R15,R_VAR)",
    )
    parser.add_argument(
        "--exclude",
        default=None,
        help="Exclude specified rules (comma-separated)",
    )
    parser.add_argument(
        "--severity",
        default=None,
        choices=["error", "warning"],
        help="Only show violations of this severity",
    )
    parser.add_argument(
        "--format",
        default="text",
        choices=["text", "json"],
        help="Output format (default: text)",
    )
    parser.add_argument(
        "--no-suppress",
        action="store_true",
        help="Ignore # cl_check: allow suppression comments",
    )
    parser.add_argument(
        "--fv-strict",
        action="store_true",
        help="Enable FV-strict rules (R_FV01-R_FV08) for Z3 automation. "
             "These rules cannot be waived and force --no-suppress.",
    )
    parser.add_argument(
        "--list-rules",
        action="store_true",
        help="List all available rules and exit",
    )

    args = parser.parse_args()

    if args.list_rules:
        for name, cls in sorted(ALL_RULES.items()):
            print(f"  {name}: {cls.__name__}")
        return 0

    rule_names = args.rule.split(",") if args.rule else None
    exclude_names = args.exclude.split(",") if args.exclude else None

    checker = CLChecker(
        rule_names=rule_names,
        exclude_names=exclude_names,
        severity_filter=args.severity,
        no_suppress=args.no_suppress,
        fv_strict=args.fv_strict,
    )

    all_violations = []
    total_waivers = 0
    for path in args.path:
        all_violations.extend(checker.check_path(path))
        total_waivers += checker.total_waivers

    if args.format == "json":
        print(format_json(all_violations))
    else:
        print(format_text(all_violations, waiver_count=total_waivers))

    # Exit with non-zero if any errors found
    errors = sum(1 for v in all_violations if v.severity == "error")
    return 1 if errors > 0 else 0


if __name__ == "__main__":
    sys.exit(main())

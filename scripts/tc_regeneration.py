#!/usr/bin/env python3
"""CLI for test case regeneration checks.

Detects existing test cases and prepares for regeneration workflow.

Usage:
    # Check if regeneration is needed
    uv run python scripts/tc_regeneration.py check <feature_dir>
    # Outputs JSON: {"mode": "create|regenerate", "existing_count": N, "files": [...],
    #                "next": "proceed|prompt_user"}
    # `next` is "prompt_user" only in regenerate mode in an interactive session.
    # Exit code: 0 always (informational only)

Examples:
    uv run python scripts/tc_regeneration.py check ~/Code/opendatahub-test-plans/plans/ai-hub/mcp_catalog
"""

import argparse
import json
import sys
from pathlib import Path

from scripts.validate import check_interactive


def decide_regeneration_next(mode: str, *, interactive: bool) -> str:
    """Return the Step 2.5 action: prompt the user, or proceed without asking."""
    if mode == "regenerate" and interactive:
        return "prompt_user"
    return "proceed"


def cmd_check(args):
    """Check if test cases exist and return regeneration metadata."""
    feature_dir = Path(args.feature_dir)
    test_cases_dir = feature_dir / "test_cases"

    # Find existing TC files (none when the directory is missing)
    tc_files = sorted(test_cases_dir.glob("TC-*.md")) if test_cases_dir.exists() else []
    mode = "regenerate" if tc_files else "create"

    result = {
        "mode": mode,
        "existing_count": len(tc_files),
        "files": [str(f) for f in tc_files],
        "next": decide_regeneration_next(mode, interactive=check_interactive()["interactive"]),
    }
    print(json.dumps(result, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Test case regeneration utilities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # check command
    parser_check = subparsers.add_parser(
        "check", help="Check if test cases exist and determine create vs regenerate mode"
    )
    parser_check.add_argument("feature_dir", help="Feature directory containing test_cases/")
    parser_check.set_defaults(func=cmd_check)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

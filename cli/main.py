from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for the harness tool."""
    parser = argparse.ArgumentParser(prog="harness", description="ClawHarness CLI")
    subparsers = parser.add_subparsers(dest="command")

    # --- harness init ---
    init_parser = subparsers.add_parser("init", help="Initialise a project for ClawHarness")
    init_parser.add_argument("--repo", required=True, help="GitHub repository (owner/name)")
    init_parser.add_argument("--project-dir", type=Path, default=Path("."), help="Project root directory")

    # --- harness patrol ---
    patrol_parser = subparsers.add_parser("patrol", help="Run the patrol loop")
    patrol_parser.add_argument("--config", required=True, type=Path, help="Path to config YAML")

    # --- harness validate ---
    validate_parser = subparsers.add_parser("validate", help="Run rule validation")
    validate_parser.add_argument(
        "--rules-dirs", required=True, nargs="+", type=Path, help="Directories containing rules",
    )
    validate_parser.add_argument("--diff", default=None, help="Diff text to validate against")

    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    if args.command == "init":
        from cli.init_project import init_project

        init_project(project_dir=args.project_dir, repo=args.repo)

    elif args.command == "patrol":
        from cli.patrol import run_patrol

        run_patrol(config=args.config)

    elif args.command == "validate":
        from cli.validate import format_report_markdown, run_validation

        report = run_validation(rules_dirs=args.rules_dirs, diff=args.diff)
        print(format_report_markdown(report))


if __name__ == "__main__":
    main()

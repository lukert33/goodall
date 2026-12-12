"""`goodall report`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.analysis.report_command. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.analysis.report_command import ReportRequest, run_report
from goodall.command_line.command_context import CommandContext
from goodall.command_line.common_arguments import add_history_selection_arguments

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("report",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall report` to the parser."""
    report = commands.add_parser(
        "report",
        help=(
            "Show a preview report of the Claude Code, Codex and Antigravity history on this Mac, read in place, "
            "copying nothing."
        ),
        description=(
            "Show a preview report of the Claude Code, Codex and Antigravity history on this Mac: coverage, "
            "sessions, threads and days by repository, Antigravity's conversations in a group of their own, the "
            "person's actions by kind, and oversight moments with the file and line of each. Antigravity's steps "
            "are counted, not yet read for who sent them. It reads each application's own folder without changing "
            "it, copies no transcript, shows no prompt or reply, and needs no eval (docs/analysis/preview-report.md)."
        ),
    )
    add_history_selection_arguments(report)
    report.add_argument(
        "--include-unattributed",
        action="store_true",
        help=(
            "Also count sessions goodall could not place in a repository. Antigravity's conversations are counted "
            "either way."
        ),
    )
    report.add_argument("--json", action="store_true", help="Print the report as one JSON document.")
    report.set_defaults(command_name="report")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall report` (the only name in COMMAND_NAMES) and return its exit code."""
    report_request = ReportRequest(
        since=arguments.since,
        until=arguments.until,
        repos=tuple(arguments.repos),
        excludes=tuple(arguments.excludes),
        include_unattributed=arguments.include_unattributed,
        as_json=arguments.json,
    )
    return run_report(context.terminal, context.runner, context.clock, report_request)

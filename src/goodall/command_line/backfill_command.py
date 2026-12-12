"""`goodall backfill --dry-run`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.capture.backfill_command. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.capture.backfill_command import BackfillRequest, run_backfill
from goodall.command_line.command_context import CommandContext
from goodall.command_line.common_arguments import add_history_selection_arguments

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("backfill",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall backfill` to the parser."""
    backfill = commands.add_parser(
        "backfill",
        help=(
            "With --dry-run, list the agent history already on this Mac, by repository, copying nothing "
            "and writing nothing. Copying it into an eval is not built yet."
        ),
    )
    backfill.add_argument(
        "--dry-run",
        action="store_true",
        help="List what is here and change nothing. The only way to run this command today.",
    )
    add_history_selection_arguments(backfill)
    backfill.add_argument(
        "--include-unattributed",
        action="store_true",
        help=(
            "Also list, as one group with no folder named, the sessions and Codex threads whose repository goodall "
            "could not name. "
            "Without it they are only counted. Antigravity's conversations are listed either way."
        ),
    )
    backfill.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    backfill.set_defaults(command_name="backfill")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall backfill` (the only name in COMMAND_NAMES) and return its exit code."""
    backfill_request = BackfillRequest(
        dry_run=arguments.dry_run,
        since=arguments.since,
        until=arguments.until,
        repos=tuple(arguments.repos),
        excludes=tuple(arguments.excludes),
        include_unattributed=arguments.include_unattributed,
        as_json=arguments.json,
    )
    return run_backfill(context.terminal, context.runner, backfill_request)

"""`goodall logs`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The command lives in goodall.capture.logs_command. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.capture.logs_command import LogsRequest, run_logs
from goodall.command_line.command_context import CommandContext

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("logs",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall logs` to the parser."""
    # goodall logs (goodall.capture.logs_command): reads only, so it is never handed the runner.
    logs = commands.add_parser(
        "logs",
        help="List this eval's work blocks and what each recorded, show one, or print one raw record. Changes nothing.",
        description=(
            "With no id, list this eval's work blocks, newest first, with how many raw records each has. With a "
            "work block's id, show its record, fixes, notes and mistakes, and the path and line count of each of its "
            "raw records, never their contents. With --raw, print one file in the log directory byte for byte."
        ),
    )
    # Optional, so goodall reports a malformed id itself, without repeating it.
    logs.add_argument("work_block_id", nargs="?", metavar="<work block id>", help="The id of one work block to show.")
    logs.add_argument(
        "--raw",
        metavar="<path>",
        dest="raw_path",
        help="Print this one file in the log directory, byte for byte: its path relative to the log directory.",
    )
    logs.add_argument(
        "--json",
        action="store_true",
        help="Print the list, or the one work block, as one JSON document on standard output.",
    )
    logs.set_defaults(command_name="logs")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    clock = context.clock
    return run_logs(terminal, clock, LogsRequest(arguments.work_block_id, arguments.raw_path, arguments.json))

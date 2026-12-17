"""`goodall update`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the command to the parser, and `run` calls it. The command lives in goodall.setup.update_command. Help text,
defaults and `--json` shapes belong to this module and are held still by tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.command_line.command_context import CommandContext
from goodall.setup.update_command import run_update

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("update",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall update` to the parser."""
    update = commands.add_parser(
        "update",
        help="Move goodall to the newest tagged version and reinstall it.",
        description=(
            "Move the clone goodall was installed from to the newest tagged version and reinstall goodall from it "
            "with uv. It stops, and changes nothing, while a work block is open, when the clone has changes, "
            "commits or a branch of your own, or when this goodall is the one an administrator installed for "
            "every account; for that one it prints the command the administrator runs."
        ),
    )
    update.add_argument(
        "--check",
        action="store_true",
        help="Only say whether a newer tagged version exists, and keep the answer in a file. Installs nothing.",
    )
    update.add_argument(
        "--page",
        action="store_true",
        help=(
            "Open a page that says how an administrator installs the newest version found by --check. "
            "Used by the menu bar icon for goodall installed for every account. Installs nothing."
        ),
    )
    update.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    update.set_defaults(command_name="update")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    return run_update(context.terminal, context.runner, context.clock, arguments.json, arguments.check, arguments.page)

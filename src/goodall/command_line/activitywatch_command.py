"""`goodall activitywatch add` and `remove`: their arguments, and how they run.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The commands live in goodall.setup.activitywatch_command.
Help text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.command_line.command_context import CommandContext
from goodall.setup.activitywatch_command import run_activitywatch_add, run_activitywatch_remove

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("activitywatch add", "activitywatch remove")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall activitywatch` and its two subcommands to the parser."""
    # goodall activitywatch (goodall.setup.activitywatch_command): add ActivityWatch to this eval account, or remove it.
    activitywatch = commands.add_parser(
        "activitywatch",
        help="Add ActivityWatch to this eval after setup, or take it out again.",
        description=(
            "Change whether this eval includes ActivityWatch once it is set up. Both subcommands can be run "
            "again safely; remove keeps everything ActivityWatch recorded. In a separate account, add installs "
            "ActivityWatch if it is missing, gives it its port and starts it. In an account you also use for "
            "other things, add includes your own ActivityWatch as it is, which you keep open yourself, and "
            "goodall keeps only what it recorded inside work blocks."
        ),
    )
    activitywatch.set_defaults(group_parser=activitywatch)
    activitywatch_commands = activitywatch.add_subparsers(
        title="activitywatch commands", metavar="<activitywatch command>"
    )
    activitywatch_add = activitywatch_commands.add_parser(
        "add",
        help=(
            "Include ActivityWatch and record the choice. In a separate account, also install it if missing, "
            "give it its port and start it."
        ),
    )
    activitywatch_add.add_argument("--json", action="store_true", help="Print the result as one JSON document.")
    activitywatch_add.set_defaults(command_name="activitywatch add")
    activitywatch_remove = activitywatch_commands.add_parser(
        "remove",
        help=(
            "Leave ActivityWatch out and record the choice. In a separate account, also stop it and stop it "
            "starting at sign-in."
        ),
    )
    activitywatch_remove.add_argument("--json", action="store_true", help="Print the result as one JSON document.")
    activitywatch_remove.set_defaults(command_name="activitywatch remove")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    runner = context.runner
    clock = context.clock
    if command_name == "activitywatch add":
        return run_activitywatch_add(terminal, runner, clock, arguments.json)
    return run_activitywatch_remove(terminal, runner, clock, arguments.json)

"""`goodall activity`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.surfaces.activity_page. Help
text and defaults belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.command_line.command_context import CommandContext
from goodall.surfaces.activity_page import run_activity

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("activity",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall activity` to the parser."""
    activity = commands.add_parser(
        "activity",
        help="Open a page in your browser that sums up what this account recorded, and leads into an export.",
        description=(
            "Write the activity page and open it in your browser: for the days your record covers, time by "
            "application with idle time set apart, agent sessions by tool with who acted, and your work blocks "
            "with their workstreams, notes and marked mistakes. In mixed account mode it also shows what fell "
            "inside your work blocks beside everything else. Choose days, applications and workstreams there, "
            "then continue to an export. The page holds private words, so goodall keeps it where only your macOS "
            "user account can read it, and prints none of them here. The command then waits, up to an hour, for "
            "the export you ask for on the page, and makes it. From inside Claude Code it refuses "
            "(docs/surfaces/activity-page.md)."
        ),
    )
    activity.set_defaults(command_name="activity")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall activity` (the only name in COMMAND_NAMES) and return its exit code."""
    return run_activity(context.terminal, context.runner, context.clock)

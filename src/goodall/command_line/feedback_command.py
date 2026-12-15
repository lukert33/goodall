"""`goodall feedback`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls it. The
command itself lives in goodall.surfaces.feedback_command. Help text and the
`--json` shape belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.command_line.command_context import CommandContext
from goodall.command_line.common_arguments import add_json_argument
from goodall.surfaces.feedback_command import run_feedback

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("feedback",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall feedback` to the parser."""
    feedback = commands.add_parser(
        "feedback",
        help="Open GitHub's new-issue page for goodall in your browser.",
        description=(
            "Open the page where you can tell the goodall project about a problem or an idea, in your browser. "
            "Goodall attaches nothing from your record to the address it opens."
        ),
    )
    add_json_argument(feedback)
    feedback.set_defaults(command_name="feedback")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall feedback` (the only name in COMMAND_NAMES) and return its exit code."""
    return run_feedback(context.terminal, context.runner, arguments.json)

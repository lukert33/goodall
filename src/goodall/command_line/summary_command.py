"""`goodall summary`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.surfaces.work_block_page. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.capture import records
from goodall.command_line.command_context import CommandContext
from goodall.surfaces.work_block_page import run_summary

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("summary",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall summary` to the parser."""
    summary = commands.add_parser(
        "summary",
        help="Open a page in your browser that lists your work blocks and shows what was asked and done in each.",
        description=(
            "Write the work block page and open it in your browser: a list of your latest work blocks that have "
            "ended, and for the one you pick, in time order, what you asked, what your agents did, and the notes "
            "and mistakes you marked, with the words of each prompt and reply. The page holds private words, so "
            "goodall keeps it where only your macOS user account can read it, and prints none of them here. "
            "The command then waits, up to an hour, for the page's saved edits to your marked mistakes, and applies "
            "each one. From inside Claude Code it refuses. It is what the menu bar icon's Work blocks… runs "
            "(docs/surfaces/work-block-page.md)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  goodall summary                  (the page, with your latest work block open)\n"
            f"  goodall summary {records.EXAMPLE_RECORD_ID}   (the page, with that work block open)"
        ),
    )
    summary.add_argument(
        "work_block_id",
        nargs="?",
        metavar="<work block id>",
        help=(
            "The id of the work block to show first, as goodall stop shows it. Leave it out for the latest that ended."
        ),
    )
    summary.set_defaults(command_name="summary")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall summary` (the only name in COMMAND_NAMES) and return its exit code."""
    return run_summary(context.terminal, context.runner, context.clock, arguments.work_block_id)

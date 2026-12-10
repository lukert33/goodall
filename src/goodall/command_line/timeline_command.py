"""`goodall timeline`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.attribution.timeline_command. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.attribution.timeline_command import TimelineRequest, run_timeline
from goodall.command_line.command_context import CommandContext

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("timeline",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall timeline` to the parser."""
    timeline = commands.add_parser(
        "timeline",
        help=(
            "Show one work block in time order: who did what, when, with no private text. One still running is "
            "shown up to the moment you ask."
        ),
    )
    # Named as goodall fixblock names one: the id by itself, first.
    timeline.add_argument(
        "work_block_id",
        nargs="?",
        metavar="<work block id>",
        help=(
            "The id of the work block to show, as goodall stop and goodall timeline show it. Leave it out for the "
            "one running, or else the last one that ended."
        ),
    )
    timeline.add_argument(
        "--rebuild",
        action="store_true",
        help="Build the timeline again from the raw records before showing it. A running work block always is.",
    )
    timeline.add_argument("--all", dest="show_all", action="store_true", help="Show bookkeeping entries too.")
    timeline.add_argument(
        "--pointers", action="store_true", help="Show where each entry is in a raw record: the file and the line."
    )
    timeline.add_argument("--json", action="store_true", help="Print the entries as one JSON document.")
    timeline.set_defaults(command_name="timeline")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall timeline` (the only name in COMMAND_NAMES) and return its exit code."""
    timeline_request = TimelineRequest(
        work_block_id=arguments.work_block_id,
        rebuild=arguments.rebuild,
        show_all=arguments.show_all,
        show_pointers=arguments.pointers,
        as_json=arguments.json,
    )
    return run_timeline(context.terminal, context.runner, context.clock, timeline_request)

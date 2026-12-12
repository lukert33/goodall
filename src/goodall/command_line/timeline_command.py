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
from goodall.attribution.timeline_history import HistoryRequest, run_timeline_history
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
    timeline.add_argument(
        "--since",
        metavar="<YYYY-MM-DD>",
        help=(
            "List the Claude Code, Codex and Antigravity history on this Mac from the start of this day, read in "
            "place, instead of a work block. No eval is needed. With --json each entry has its event address, to "
            "mark it in an incident file."
        ),
    )
    timeline.add_argument(
        "--until",
        metavar="<YYYY-MM-DD>",
        help="List the history on this Mac up to the end of this day. With --since the same day, that day alone.",
    )
    timeline.add_argument(
        "--repo",
        metavar="<folder>",
        action="append",
        default=[],
        dest="repositories",
        help=(
            "List only the Claude Code sessions and Codex threads that worked in this git repository; give it "
            "more than once for more. Every Antigravity conversation is listed whatever this says."
        ),
    )
    timeline.set_defaults(command_name="timeline")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall timeline` (the only name in COMMAND_NAMES) and return its exit code."""
    if arguments.since is not None or arguments.until is not None or arguments.repositories:
        history_request = HistoryRequest(
            since=arguments.since,
            until=arguments.until,
            repositories=arguments.repositories,
            show_all=arguments.show_all,
            show_pointers=arguments.pointers,
            as_json=arguments.json,
            work_block_id=arguments.work_block_id,
            rebuild=arguments.rebuild,
        )
        return run_timeline_history(context.terminal, context.runner, context.clock(), history_request)
    timeline_request = TimelineRequest(
        work_block_id=arguments.work_block_id,
        rebuild=arguments.rebuild,
        show_all=arguments.show_all,
        show_pointers=arguments.pointers,
        as_json=arguments.json,
    )
    return run_timeline(context.terminal, context.runner, context.clock, timeline_request)

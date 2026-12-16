"""`goodall start`, `stop`, `pause`, `fixblock` and `delete`: their arguments, and how they run.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The commands live in goodall.capture.work_block_commands,
goodall.capture.fixblock and goodall.capture.delete_command. Help text, defaults and `--json` shapes belong to
this module and are held still by tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.attribution.timeline_command import build_timeline_after_work_block, build_timeline_without_gap_warnings
from goodall.capture import records
from goodall.capture.delete_command import run_delete
from goodall.capture.fixblock import run_fixblock
from goodall.capture.work_block_commands import run_pause, run_start, run_stop
from goodall.command_line.command_context import CommandContext
from goodall.surfaces import notifications

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("start", "stop", "pause", "fixblock", "delete")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add the work-block commands to the parser."""
    # The three work-block commands are top-level, not grouped, because a
    # contributor types them every day and the shortest names win.
    start = commands.add_parser(
        "start",
        help="Begin a work block, which opens the prompt gate.",
        description=(
            "Begin a work block, which opens the prompt gate. If the eval includes ActivityWatch, goodall first "
            "checks that this account's ActivityWatch answers on its port, and opens it if nothing does. A work "
            "block starts even when ActivityWatch cannot be started; a warning then says why."
        ),
    )
    start.add_argument(
        "--workstream",
        metavar="<name>",
        help="The workstream this work block is for. Defaults to your main workstream from local settings.",
    )
    start.add_argument(
        "--telemetry-port",
        metavar="<port>",
        type=int,
        help=(
            "The port goodall's telemetry receiver listens on, which Claude Code's OTEL_EXPORTER_OTLP_ENDPOINT "
            "must name. Defaults to a free port, which goodall shows."
        ),
    )
    add_background_argument(start, notifications.BACKGROUND_STARTS, "started")
    start.set_defaults(command_name="start")

    stop = commands.add_parser(
        "stop", help="End the current work block; your prompts then go through unrecorded until goodall start."
    )
    add_background_argument(stop, notifications.BACKGROUND_STOPS, "stopped")
    stop.set_defaults(command_name="stop")

    pause = commands.add_parser(
        "pause",
        help="End the current work block, meaning to continue: the next goodall start names it.",
        description=(
            "End the current work block and remember that recording is paused. While paused goodall is not "
            "recording, and the prompt gate lets your prompts through without recording them. goodall start then "
            "begins a new work block whose record names the paused one, on the same workstream unless --workstream "
            "names another. goodall stop clears the pause instead."
        ),
    )
    add_background_argument(pause, notifications.BACKGROUND_PAUSES, "paused")
    pause.set_defaults(command_name="pause")

    fixblock = commands.add_parser(
        "fixblock",
        help="Say which workstream a work block was really for.",
        description=(
            "Record which workstream one work block was for, in a work block fix kept beside its record. The "
            "record itself is never changed. Use it for a work block recorded with the workstream unknown (goodall "
            "status lists each one with the command to run), or one recorded on the wrong workstream. Fixing a "
            "work block again is allowed: the latest fix counts, and every fix is kept. Run it yourself in the "
            "Terminal app: it refuses to run from inside Claude Code, because which workstream your work was for "
            "is your own account."
        ),
        epilog=(
            "example:\n"
            f"  goodall fixblock {records.EXAMPLE_RECORD_ID} --workstream research\n"
            "\n"
            "goodall status shows each of your work blocks waiting for its workstream, with the command to copy."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Optional to argparse so goodall reports a missing id itself, with
    # whole commands to copy, rather than argparse's bare usage line.
    fixblock.add_argument(
        "work_block_id",
        nargs="?",
        metavar="<work block id>",
        help="The id of the work block, such as goodall status shows it.",
    )
    fixblock.add_argument(
        "--workstream",
        metavar="<name>",
        help="The workstream the work block was for: one of the workstreams in eval.toml, never unknown.",
    )
    fixblock.set_defaults(command_name="fixblock")

    # goodall delete (goodall.capture.delete_command): optional id, so goodall reports a missing one itself.
    delete = commands.add_parser(
        "delete",
        help="Delete what one work block recorded. Shows what it would delete unless --delete-captured-data is given.",
    )
    delete.add_argument("work_block_id", nargs="?", metavar="<work block id>", help="The id of the work block.")
    delete.add_argument("--delete-captured-data", action="store_true", help="Really delete; without it, nothing is.")
    delete.add_argument("--json", action="store_true", help="Print the result as one JSON document on standard output.")
    delete.set_defaults(command_name="delete")


def add_background_argument(parser: argparse.ArgumentParser, reasons: dict[str, str], done_word: str) -> None:
    """Add --background, which a LaunchAgent, script or schedule passes so that goodall shows a notification.

    A person never needs it: a command they type, or choose from the menu
    bar icon, shows no notification, because they already know what they
    did (ADR 0021, goodall.surfaces.notifications).
    """
    reason_names = sorted(reasons)
    parser.add_argument(
        "--background",
        choices=reason_names,
        metavar="<reason>",
        help=(
            f"Say that this work block is being {done_word} by something other than you, one of "
            f"{', '.join(reason_names)}, so goodall shows a notification saying so. Leave it out when you run the "
            "command yourself."
        ),
    )


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    runner = context.runner
    clock = context.clock
    if command_name == "start":
        return run_start(
            terminal,
            runner,
            clock,
            workstream=arguments.workstream,
            telemetry_port=arguments.telemetry_port,
            background=arguments.background,
            timeline_builder=build_timeline_after_work_block,
        )
    if command_name == "stop":
        # Signing out stops recording with output nobody reads, so it warns of
        # no gaps, as the project owner chose (goodall-ui7k).
        stop_builder = build_timeline_after_work_block
        if arguments.background == notifications.SIGN_OUT:
            stop_builder = build_timeline_without_gap_warnings
        return run_stop(terminal, runner, clock, background=arguments.background, timeline_builder=stop_builder)
    if command_name == "pause":
        return run_pause(
            terminal, runner, clock, background=arguments.background, timeline_builder=build_timeline_after_work_block
        )
    if command_name == "fixblock":
        return run_fixblock(terminal, runner, clock, arguments.work_block_id, arguments.workstream)
    return run_delete(terminal, runner, clock, arguments.work_block_id, arguments.delete_captured_data, arguments.json)

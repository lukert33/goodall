"""`goodall status`, `icon-state`, `check-time-limit`, `keep-recording`, `settings` and `annotate`: their
arguments, and how they run.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The commands live in goodall.capture,
goodall.surfaces.icon_state, goodall.surfaces.settings_command and goodall.surfaces.note_form. Help text,
defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse
from pathlib import Path

from goodall.attribution.timeline_command import build_timeline_after_work_block, build_timeline_without_gap_warnings
from goodall.capture.annotate_command import CORRECTING_THE_RECORD, NoteRequest, run_annotate
from goodall.capture.keep_recording_command import run_keep_recording
from goodall.capture.status import run_status
from goodall.capture.time_limit_check import run_check_time_limit
from goodall.command_line.command_context import CommandContext
from goodall.surfaces.icon_state import run_icon_state
from goodall.surfaces.note_form import run_note_form
from goodall.surfaces.settings_command import run_settings

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("status", "icon-state", "check-time-limit", "keep-recording", "settings", "annotate")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add the commands that report on or adjust a recording to the parser."""
    status = commands.add_parser("status", help="Show whether a work block is active.")
    status.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    status.set_defaults(command_name="status")

    # Named for its caller, as `hook` is: the menu bar icon asks this every
    # minute, so unlike `status` it only reads (goodall.surfaces.icon_state).
    icon_state = commands.add_parser(
        "icon-state",
        help="Show what the menu bar icon shows, changing nothing (called by the icon, every minute).",
        description=(
            "Print whether goodall is recording, paused or not recording, and what the menu bar icon's menu "
            "offers. Unlike goodall status it only reads: it never ends a work block, commits or copies "
            "anything. The menu bar icon runs it with --json."
        ),
    )
    icon_state.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, which is what the menu bar icon reads.",
    )
    icon_state.set_defaults(command_name="icon-state")

    # Named for its caller's question, as `icon-state` is: the menu bar icon
    # runs it every minute so a work block ends on time (goodall.capture.time_limit_check).
    check_time_limit = commands.add_parser(
        "check-time-limit",
        help="End a work block that reached its time limit or was left idle, or warn before its deadline "
        "(called by the menu bar icon, every minute).",
        description=(
            "End the active work block if it has reached its time limit or been idle longer than the idle limit, "
            "as goodall status would, and show a notification. A few minutes before a time limit, show a warning "
            "notification once. Otherwise do nothing."
        ),
    )
    check_time_limit.set_defaults(command_name="check-time-limit")

    # Named for the warning it answers: "Recording stops soon" (goodall.capture.keep_recording_command).
    keep_recording = commands.add_parser(
        "keep-recording",
        help="Add the time limit again to the work block that is recording, so it goes on past the time limit.",
        description=(
            "Add the work block's time limit again, counted from its current deadline, so goodall keeps "
            "recording past it. Run it as often as you like before the deadline; each time is kept in the work "
            "block's record. Once the deadline has passed the work block has stopped, and goodall start begins "
            "a new one. Run it yourself in the Terminal app: it is refused inside Claude Code."
        ),
    )
    keep_recording.add_argument(
        "--until-stopped",
        action="store_true",
        help=(
            "Remove the time limit for this work block instead of adding it again, so it records until you "
            "stop it. The idle limit still ends it."
        ),
    )
    keep_recording.add_argument(
        "--json", action="store_true", help="Print the result as one JSON document on standard output."
    )
    keep_recording.set_defaults(command_name="keep-recording")

    # The menu bar icon's "Settings…" item runs this (ADR 0024).
    settings = commands.add_parser(
        "settings",
        help="Open the setup page with your current answers, to change them or add a workstream.",
        description=(
            "Open the setup page in your browser with this macOS user account's current answers filled in, wait "
            "for the answers file its Save settings button saves, and apply what changed "
            "(docs/surfaces/setup-page.md). The one thing it can change in the eval config is its list of "
            "workstreams, by adding to it."
        ),
    )
    settings.add_argument(
        "--plan", action="store_true", help="Show every change the answers call for, and make none of them."
    )
    settings.set_defaults(command_name="settings")

    annotate = commands.add_parser(
        "annotate",
        help="Write a note for the record: your own account of a moment in the work.",
        description=(
            "Write a note: your own prose about the work, tied to one moment on the timeline. The moment is now, "
            "unless --at names an earlier one. Say what happened and who proposed or decided what: for example "
            "each time you step in for or over an agent, and at each decision. Run it yourself in the Terminal "
            "app: it refuses to run from inside Claude Code, because a note is your own account.\n\n"
            + CORRECTING_THE_RECORD
        ),
        epilog=(
            "examples:\n"
            '  goodall annotate "The agent proposed Postgres; I agreed after reading its comparison."\n'
            "  pbpaste | goodall annotate              (several lines, copied first)\n"
            "  goodall annotate --file ~/Desktop/note.txt\n"
            '  goodall annotate --at 14:05 "I stopped the agent deleting a failing test."\n'
            "  goodall annotate --page                 (a note form in your browser, as Add note… opens)"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    annotate.add_argument(
        "text", nargs="?", help="What happened, and who proposed or decided what. Leave it out to pipe the text in."
    )
    annotate.add_argument(
        "--file",
        metavar="<path>",
        type=Path,
        help="Read the text from this plain text file, for a note written in TextEdit or another editor.",
    )
    annotate.add_argument(
        "--at",
        metavar="<time>",
        help=(
            "The moment the note is about, if not just now, on this Mac's clock: a time such as 14:05 (the most "
            "recent 14:05), or a date and time such as '2026-11-16 14:05'. Never later than now."
        ),
    )
    annotate.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    annotate.add_argument(
        "--page",
        action="store_true",
        help=(
            "Write the note on a note form in your browser instead, as the menu bar icon's Add note… does: goodall "
            "waits for the form's Save note, then records the note (docs/surfaces/note-form.md). Takes no text."
        ),
    )
    annotate.set_defaults(command_name="annotate")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    runner = context.runner
    clock = context.clock
    if command_name == "settings":
        return run_settings(terminal, runner, clock, arguments.plan)
    if command_name == "status":
        return run_status(
            terminal, runner, clock, as_json=arguments.json, timeline_builder=build_timeline_after_work_block
        )
    if command_name == "keep-recording":
        return run_keep_recording(
            terminal,
            runner,
            clock,
            as_json=arguments.json,
            timeline_builder=build_timeline_without_gap_warnings,
            until_stopped=arguments.until_stopped,
        )
    if command_name == "check-time-limit":
        return run_check_time_limit(terminal, runner, clock, timeline_builder=build_timeline_without_gap_warnings)
    if command_name == "icon-state":
        return run_icon_state(terminal, clock, as_json=arguments.json)
    note_request = NoteRequest(text=arguments.text, as_json=arguments.json, text_file=arguments.file, at=arguments.at)
    if arguments.page:
        return run_note_form(terminal, runner, clock, note_request)
    return run_annotate(terminal, runner, clock, note_request)

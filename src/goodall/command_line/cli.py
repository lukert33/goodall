"""The `goodall` command line: parses arguments and runs one subcommand.

Called by the `goodall` console script (see pyproject.toml) and by
`python -m goodall`. Tests call `main(argv, terminal=..., runner=...)`
directly with a captured terminal and a fake runner, and check the returned
exit code, so `main` returns a number instead of calling `sys.exit` itself.

`goodall status` (goodall.capture.status), `goodall icon-state` (goodall.surfaces.icon_state),
`goodall doctor` (goodall.setup.doctor), `goodall dry-run` (goodall.setup.dry_run),
`goodall annotate` (goodall.capture.annotate_command, and goodall.surfaces.note_form for `--page`),
`goodall start`, `goodall pause` and `goodall stop` (goodall.capture.work_block_commands),
`goodall fixblock` (goodall.capture.fixblock),
`goodall mistake` (goodall.command_line.mistake_command),
`goodall briefing write` (goodall.command_line.briefing_command),
`goodall sign-in` (goodall.setup.sign_in), `goodall timeline`
(goodall.command_line.timeline_command), `goodall summary` (goodall.command_line.summary_command),
`goodall analyze` (goodall.command_line.analyze_command),
`goodall report` (goodall.command_line.report_command), `goodall export scout`
(goodall.export.scout_export), `goodall export metadata` (goodall.export.metadata_export),
`goodall teardown` (goodall.setup.teardown), `goodall backfill --dry-run`
(goodall.command_line.backfill_command), and `goodall hook` (goodall.capture.hook)
are built. The `goodall` command itself starts in goodall.command_line.entry_point, which sends `goodall hook`
to goodall.capture.hook without loading this module, for speed; `main` routes it there too, so both agree.
Every other subcommand is still a stub: it reports that it is not
built yet and returns `ERROR` (1), not `USAGE_ERROR` (2), because the
command line was valid and the feature is missing.

Design decisions a reader might otherwise reverse-engineer:

- The parser is built with plain `argparse` calls, one block per command, so
  the whole command surface can be read top to bottom in `build_parser`. There
  is deliberately no registry or plugin mechanism. A command group is moving
  out of this file into its own module (goodall-j8ip), starting with
  goodall.command_line.export_command and the other `*_command` modules beside it: such a module has
  `add_arguments`, `run` and `COMMAND_NAMES`, and this file names it explicitly, never finding it by search. The
  reason is that one file holding every command's arguments and a long chain
  of `if` branches was edited by nearly every pull request, and merges of it
  conflicted. `export_command` was the pilot; the other groups follow its pattern as they move.
- argparse normally calls `sys.exit` on a usage error (and after `--help`
  or `--version`). `main` catches that `SystemExit` and returns its code, so
  callers always get a number back.
- Everything goodall says goes through the `Terminal` passed to `main`
  (goodall.core.terminal). The one exception is argparse's own help, usage and
  `--version` messages, which argparse prints itself. `goodall --version`
  exists so that `goodall doctor` can check that the goodall a Claude Code
  hook names really starts, without it doing anything else.
- Every program goodall starts goes through the runner passed to `main`
  (goodall.core.runner, ADR 0011), which defaults to the real one. A test passes
  `goodall.core.fake_runner.FakeRunner` instead.
"""

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import NoReturn

from goodall import __version__
from goodall.attribution.timeline_command import build_timeline_after_work_block
from goodall.capture import records
from goodall.capture.annotate_command import CORRECTING_THE_RECORD, NoteRequest, run_annotate
from goodall.capture.delete_command import run_delete
from goodall.capture.fixblock import run_fixblock
from goodall.capture.hook import run_hook_words
from goodall.capture.keep_recording_command import run_keep_recording
from goodall.capture.logs_command import LogsRequest, run_logs
from goodall.capture.status import run_status
from goodall.capture.time_limit_check import run_check_time_limit
from goodall.capture.work_block_commands import Clock, run_pause, run_start, run_stop
from goodall.command_line import (
    analyze_command,
    backfill_command,
    briefing_command,
    export_command,
    mistake_command,
    report_command,
    summary_command,
    timeline_command,
)
from goodall.command_line.command_context import CommandContext
from goodall.core import exit_codes
from goodall.core.runner import RealRunner, Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup.activitywatch_command import run_activitywatch_add, run_activitywatch_remove
from goodall.setup.doctor import run_doctor
from goodall.setup.dry_run import run_dry_run
from goodall.setup.onboard import run_onboard
from goodall.setup.sign_in import run_sign_in
from goodall.setup.teardown import run_teardown
from goodall.surfaces import notifications
from goodall.surfaces.icon_state import run_icon_state
from goodall.surfaces.note_form import run_note_form
from goodall.surfaces.settings_command import run_settings
from goodall.surfaces.setup_page import run_setup_page_onboarding

UNRECOGNIZED_ARGUMENTS_PREFIX = "unrecognized arguments: "


class UsageProblem(Exception):
    """Raised by `GoodallArgumentParser.error` in place of argparse's print-and-exit.

    `message` is already safe to show: it never holds a value the person typed.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GoodallArgumentParser(argparse.ArgumentParser):
    """An argparse parser that reports a usage error through `main`, not straight to standard error.

    argparse writes its usage errors to standard error itself, which skips the one terminal module
    (invariant 9) and repeats the words the person typed. `goodall logs` promises never to repeat a typed
    path, and a path with a space in it arrives as several unrecognized arguments. Subcommand parsers
    are built from the same class, so this covers every command.
    Trap: other argparse messages (an invalid choice, a missing argument) still name what was typed;
    only the unrecognized-arguments message is counted instead, because that is where a path leaks.
    """

    def error(self, message: str) -> NoReturn:
        if message.startswith(UNRECOGNIZED_ARGUMENTS_PREFIX):
            typed_words = message[len(UNRECOGNIZED_ARGUMENTS_PREFIX) :].split()
            if len(typed_words) == 1:
                message = "1 argument was not recognized"
            else:
                message = f"{len(typed_words)} arguments were not recognized"
        raise UsageProblem(message)


def build_parser() -> argparse.ArgumentParser:
    """Build the parser for every planned goodall command.

    Each runnable command stores its full name (for example "export scout")
    as `command_name`, which `main` uses to report which stub ran. A command
    that only groups others (`export`) stores its own parser as
    `group_parser`, so `goodall export` on its own can print that group's
    help.
    """
    parser = GoodallArgumentParser(
        prog="goodall",
        description="Record what a human and their AI agents each did during an open-world eval.",
    )
    parser.add_argument("--version", action="version", version=f"goodall {__version__}")
    commands = parser.add_subparsers(title="commands", metavar="<command>")

    onboard = commands.add_parser(
        "onboard",
        help="Set up this macOS user account for an eval, on a setup page in your browser.",
        description=(
            "Set up this macOS user account for an eval: the record repo, the log directory, local settings, the "
            "env file and the Claude Code hooks. Goodall opens a setup page in your browser with the questions and "
            "waits here for the answers file its Finish setup button saves (docs/surfaces/setup-page.md); with "
            "--answers it sets up from an answers file you wrote instead (docs/setup/answers-file.md). Goodall shows "
            "every change before it makes any, and running it again with the same answers changes nothing."
        ),
    )
    onboard.add_argument(
        "--answers",
        metavar="<file>",
        type=Path,
        help=(
            "Set up from this answers file instead of the setup page. "
            "Supplying it is the go-ahead: goodall asks nothing."
        ),
    )
    onboard.add_argument(
        "--plan", action="store_true", help="Show every change the answers call for, and make none of them."
    )
    onboard.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    onboard.set_defaults(command_name="onboard")

    doctor = commands.add_parser("doctor", help="Check this account and eval setup without changing anything.")
    doctor.add_argument(
        "--json",
        action="store_true",
        help="Print the results as one JSON document on standard output, for agents and scripts.",
    )
    doctor.set_defaults(command_name="doctor")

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

    stop = commands.add_parser("stop", help="End the current work block, which closes the prompt gate.")
    add_background_argument(stop, notifications.BACKGROUND_STOPS, "stopped")
    stop.set_defaults(command_name="stop")

    pause = commands.add_parser(
        "pause",
        help="End the current work block, meaning to continue: the next goodall start names it.",
        description=(
            "End the current work block and remember that recording is paused. While paused goodall is not "
            "recording, and the prompt gate is closed (in mixed account mode it stays off). goodall start then "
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

    # goodall activitywatch (goodall.setup.activitywatch_command): add ActivityWatch to this eval account, or remove it.
    activitywatch = commands.add_parser(
        "activitywatch",
        help="Add ActivityWatch to this eval account after setup, or take it out again.",
        description=(
            "Change whether this eval includes ActivityWatch once it is set up. Both subcommands can be run "
            "again safely; remove keeps everything ActivityWatch recorded."
        ),
    )
    activitywatch.set_defaults(group_parser=activitywatch)
    activitywatch_commands = activitywatch.add_subparsers(
        title="activitywatch commands", metavar="<activitywatch command>"
    )
    activitywatch_add = activitywatch_commands.add_parser(
        "add", help="Include ActivityWatch: install it if missing, give it its port, start it, record the choice."
    )
    activitywatch_add.add_argument("--json", action="store_true", help="Print the result as one JSON document.")
    activitywatch_add.set_defaults(command_name="activitywatch add")
    activitywatch_remove = activitywatch_commands.add_parser(
        "remove", help="Leave ActivityWatch out: stop it, stop it starting at sign-in, record the choice."
    )
    activitywatch_remove.add_argument("--json", action="store_true", help="Print the result as one JSON document.")
    activitywatch_remove.set_defaults(command_name="activitywatch remove")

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

    mistake_command.add_arguments(commands)
    briefing_command.add_arguments(commands)

    timeline_command.add_arguments(commands)

    summary_command.add_arguments(commands)

    analyze_command.add_arguments(commands)

    report_command.add_arguments(commands)

    hook = commands.add_parser("hook", help="Handle a Claude Code hook event (called by Claude Code, not by people).")
    # Optional to argparse so a missing event name is reported by
    # goodall.capture.hook, which exits 1 rather than argparse's 2: Claude Code reads
    # 2 as "refuse the prompt" or "do not stop" (see goodall.capture.hook).
    hook.add_argument(
        "event_words",
        nargs="*",
        help="The Claude Code hook event, for example UserPromptSubmit, or antigravity and an Antigravity hook event.",
    )
    hook.set_defaults(command_name="hook")

    # Named for its caller, as `hook` is: the first-run script runs it at
    # every sign-in to every account (goodall.setup.sign_in, ADR 0022).
    sign_in = commands.add_parser(
        "sign-in",
        help="Set up the eval account at its first sign-in, then start recording (run at sign-in, not by people).",
        description=(
            "Run by the first-run script that the administrator install puts in place, at every sign-in to every "
            "account on this Mac. In any account but the eval account it does nothing. In the eval account it "
            "finishes setting the account up the first time, from the answers file the administrator install "
            "staged, and at every sign-in starts a work block on your main workstream, with a notification, unless "
            "one is active or local settings say start_at_sign_in = false."
        ),
    )
    sign_in.set_defaults(command_name="sign-in")

    sync = commands.add_parser(
        "sync",
        help=(
            "Not built yet. Copy what ended work blocks left in each application that is not yet in the log directory."
        ),
    )
    sync.set_defaults(command_name="sync")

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

    export_command.add_arguments(commands)

    # goodall backfill (goodall.capture.backfill_command): only --dry-run is built, and it needs no eval.
    backfill_command.add_arguments(commands)

    # goodall dry-run (goodall.setup.dry_run): a read-only check of the last finished work block.
    dry_run = commands.add_parser(
        "dry-run",
        help="Check that the last finished work block recorded everything it should have, changing nothing.",
        description=(
            "Check the last finished work block: its record is committed in the record repo, no copy of its agent "
            "sessions is waiting, each app family's agent sessions in it have copies, and any telemetry that "
            "arrived has a sound receipt log. Start and stop a short real work block first: this starts nothing "
            "and writes nothing. A note is not required. Exit 1 when a line fails."
        ),
    )
    dry_run.add_argument(
        "--json",
        action="store_true",
        help="Print the results as one JSON document on standard output, for agents and scripts.",
    )
    dry_run.set_defaults(command_name="dry-run")

    # goodall teardown (goodall.setup.teardown): shows its plan unless --remove-setup is given, as goodall delete does.
    teardown = commands.add_parser(
        "teardown",
        help="Remove what goodall installed or added, never the records. Only shows how without --remove-setup.",
        description=(
            "Remove what goodall installed or added for an eval: in this account, recording (ended as goodall stop "
            "ends it), the menu bar icon, goodall's Claude Code and Antigravity hooks, its local settings and env "
            "file; from an administrator account, also what the administrator install staged. The record repo, the "
            "log directory and ActivityWatch's data are never touched. Without --remove-setup it shows every step "
            "and command and changes nothing."
        ),
    )
    teardown.add_argument(
        "--remove-setup", action="store_true", help="Really remove what the plan shows; without it, nothing is."
    )
    teardown.add_argument(
        "--include-installed-goodall",
        action="store_true",
        help=(
            "From an administrator account, also remove goodall itself from /usr/local/goodall and the menu bar "
            "icon from /Applications, which every account on this Mac uses."
        ),
    )
    teardown.add_argument(
        "--account-steps",
        action="store_true",
        help=(
            "With --remove-setup, once everything is removed, open a page where you confirm or skip each step that "
            "is yours (revoking tokens and API keys, closing paid accounts, deleting the eval account), and record "
            "what you chose. The final export is not built yet and says so."
        ),
    )
    teardown.add_argument("--json", action="store_true", help="Print the result as one JSON document.")
    teardown.set_defaults(command_name="teardown")

    release = commands.add_parser("release", help="Not built yet. Prepare the record repo for publication.")
    release.set_defaults(command_name="release")

    return parser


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


# What a person does by hand while a stub is not built. Working rule in
# AGENTS.md (until goodall reaches version 0.9): a message may point at a
# command that is not built, provided its stub says how to do the same step by
# hand. So a command that a message points at needs a real entry here, and
# tests/command_line/test_cli.py fails when it has none.
BY_HAND_STEPS: dict[str, str] = {}
NOTHING_BY_HAND = "Nothing for now: this command will come in a later version of goodall."


def run_stub(command_name: str, terminal: Terminal) -> int:
    """Report that a planned command has no implementation yet, and what to do by hand.

    Returns ERROR rather than USAGE_ERROR because the user typed a valid
    command; it is goodall that cannot do it yet.

    The reader is a researcher, so the next step never mentions goodall's
    own development tools.
    """
    by_hand = BY_HAND_STEPS.get(command_name)
    if by_hand is None:
        by_hand = NOTHING_BY_HAND
    else:
        by_hand = by_hand[0].upper() + by_hand[1:]
    terminal.show_failure(
        Failure(
            kind="not_built",
            what_happened=f"goodall {command_name} is not built yet. Nothing was changed.",
            why="This command is planned for a later version of goodall.",
            what_to_do_next=f"By hand: {by_hand}",
        )
    )
    return exit_codes.ERROR


def main(
    argv: list[str] | None = None,
    terminal: Terminal | None = None,
    runner: Runner | None = None,
    clock: Clock | None = None,
) -> int:
    """Run goodall with the given arguments and return its exit code.

    `argv` defaults to the real command line. `terminal` defaults to one
    writing to the real standard output and standard error. `runner`
    defaults to the real runner, which starts real programs. `clock`
    defaults to the real time in UTC; the work-block commands ask it what
    time it is. Passing all four lets a test run any command without a
    subprocess, decide what every program it runs does, set the time, and
    read back what was printed.
    """
    if terminal is None:
        terminal = Terminal()
    if runner is None:
        runner = RealRunner()
    if clock is None:
        clock = real_clock
    parser = build_parser()
    context = CommandContext(terminal=terminal, runner=runner, clock=clock)

    try:
        arguments = parser.parse_args(argv)
    except SystemExit as parser_exit:
        # argparse exits with 2 on a usage error and 0 after printing --help.
        # Trap: the code can be None, which means success.
        if parser_exit.code is None:
            return exit_codes.SUCCESS
        return int(parser_exit.code)
    except UsageProblem as usage_problem:
        terminal.show_failure(
            Failure(
                kind="usage_error",
                what_happened=usage_problem.message,
                why="The command line did not match what goodall expects.",
                what_to_do_next="Check what you typed against the help. Quote any path that contains blanks.",
                commands_to_try=("goodall --help",),
            )
        )
        return exit_codes.USAGE_ERROR

    command_name = getattr(arguments, "command_name", None)
    if command_name is None:
        # No command, or a group like `export` without its subcommand:
        # show the most specific help available and treat it as a usage error.
        group_parser = getattr(arguments, "group_parser", parser)
        group_parser.print_help(terminal.standard_error)
        return exit_codes.USAGE_ERROR

    if command_name == "onboard" and arguments.answers is None:
        return run_setup_page_onboarding(terminal, runner, clock, arguments.plan, arguments.json)
    if command_name == "onboard":
        return run_onboard(terminal, runner, clock, arguments.answers, arguments.plan, arguments.json)
    if command_name == "settings":
        return run_settings(terminal, runner, clock, arguments.plan)
    if command_name == "status":
        return run_status(
            terminal, runner, clock, as_json=arguments.json, timeline_builder=build_timeline_after_work_block
        )
    if command_name == "keep-recording":
        return run_keep_recording(
            terminal, runner, clock, as_json=arguments.json, timeline_builder=build_timeline_after_work_block
        )
    if command_name == "check-time-limit":
        return run_check_time_limit(terminal, runner, clock, timeline_builder=build_timeline_after_work_block)
    if command_name == "icon-state":
        return run_icon_state(terminal, clock, as_json=arguments.json)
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
        return run_stop(
            terminal, runner, clock, background=arguments.background, timeline_builder=build_timeline_after_work_block
        )
    if command_name == "pause":
        return run_pause(
            terminal, runner, clock, background=arguments.background, timeline_builder=build_timeline_after_work_block
        )
    if command_name == "fixblock":
        return run_fixblock(terminal, runner, clock, arguments.work_block_id, arguments.workstream)
    if command_name == "delete":
        return run_delete(
            terminal, runner, clock, arguments.work_block_id, arguments.delete_captured_data, arguments.json
        )
    if command_name == "logs":
        return run_logs(terminal, clock, LogsRequest(arguments.work_block_id, arguments.raw_path, arguments.json))
    if command_name == "activitywatch add":
        return run_activitywatch_add(terminal, runner, clock, arguments.json)
    if command_name == "activitywatch remove":
        return run_activitywatch_remove(terminal, runner, clock, arguments.json)
    if command_name == "doctor":
        return run_doctor(terminal, runner, clock, as_json=arguments.json)

    if command_name == "dry-run":
        return run_dry_run(terminal, runner, clock, as_json=arguments.json)
    if command_name == "annotate":
        note_request = NoteRequest(
            text=arguments.text, as_json=arguments.json, text_file=arguments.file, at=arguments.at
        )
        if arguments.page:
            return run_note_form(terminal, runner, clock, note_request)
        return run_annotate(terminal, runner, clock, note_request)

    if command_name in mistake_command.COMMAND_NAMES:
        return mistake_command.run(command_name, arguments, context)
    if command_name in briefing_command.COMMAND_NAMES:
        return briefing_command.run(command_name, arguments, context)
    if command_name in export_command.COMMAND_NAMES:
        return export_command.run(command_name, arguments, context)

    if command_name in timeline_command.COMMAND_NAMES:
        return timeline_command.run(command_name, arguments, context)
    if command_name in summary_command.COMMAND_NAMES:
        return summary_command.run(command_name, arguments, context)
    if command_name in analyze_command.COMMAND_NAMES:
        return analyze_command.run(command_name, arguments, context)
    if command_name in report_command.COMMAND_NAMES:
        return report_command.run(command_name, arguments, context)
    if command_name in backfill_command.COMMAND_NAMES:
        return backfill_command.run(command_name, arguments, context)

    if command_name == "hook":
        return run_hook_words(arguments.event_words, terminal, clock)

    if command_name == "sign-in":
        return run_sign_in(terminal, runner, clock)

    if command_name == "teardown":
        return run_teardown(
            terminal,
            runner,
            clock,
            remove=arguments.remove_setup,
            include_installed_goodall=arguments.include_installed_goodall,
            as_json=arguments.json,
            account_steps=arguments.account_steps,
        )

    return run_stub(command_name, terminal)


def real_clock() -> datetime:
    """The time now, in UTC: the clock goodall uses outside tests."""
    return datetime.now(UTC)

"""The `goodall` command line: parses arguments and runs one subcommand.

Called by the `goodall` console script (see pyproject.toml) and by
`python -m goodall`. Tests call `main(argv, terminal=..., runner=...)`
directly with a captured terminal and a fake runner, and check the returned
exit code, so `main` returns a number instead of calling `sys.exit` itself.

Every command except the stubs lives in its own module beside this one, in goodall.command_line
(`setup_commands`, `work_block_command`, `recording_commands`, `timeline_command`, `export_command` and so on),
and the module's own docstring says which package holds the command itself. The `goodall` command starts in
goodall.command_line.entry_point, which sends `goodall hook` to goodall.capture.hook without loading this module,
for speed; `main` routes it there too (through `automatic_commands`), so both agree.
Every other subcommand is still a stub: it reports that it is not
built yet and returns `ERROR` (1), not `USAGE_ERROR` (2), because the
command line was valid and the feature is missing.

Design decisions a reader might otherwise reverse-engineer:

- The parser is built with plain `argparse` calls, and `build_parser` lists the command modules in the order
  their commands show in `goodall --help`, so the whole command surface can be read top to bottom. There is
  deliberately no registry or plugin mechanism: each module in goodall.command_line has `add_arguments`, `run`
  and `COMMAND_NAMES`, and this file names it explicitly, in `build_parser` and again in `main`, never finding
  it by search. The ordered list replaced one file holding every command's arguments and a long chain of `if`
  branches (goodall-j8ip): nearly every pull request edited that file, and the merges conflicted. Now a new
  command adds a module and one line in each place. What is left here is the stubs (`sync`, `release`), the
  usage-error handling, and `main`.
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
from typing import NoReturn

from goodall.capture.work_block_commands import Clock
from goodall.command_line import (
    activity_command,
    activitywatch_command,
    analyze_command,
    automatic_commands,
    backfill_command,
    briefing_command,
    end_of_eval_commands,
    export_command,
    feedback_command,
    insights_command,
    logs_command,
    mistake_command,
    recording_commands,
    report_command,
    setup_commands,
    summary_command,
    timeline_command,
    update_command,
    work_block_command,
)
from goodall.command_line.command_context import CommandContext
from goodall.core import exit_codes
from goodall.core.runner import RealRunner, Runner
from goodall.core.terminal import Failure, Terminal
from goodall.core.version_text import installed_at, version_text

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
    parser.add_argument("--version", action="version", version=version_text(installed_at()))
    commands = parser.add_subparsers(title="commands", metavar="<command>")

    setup_commands.add_arguments(commands)

    # The work-block commands are top-level, not grouped, because a contributor types them every day.
    work_block_command.add_arguments(commands)

    activitywatch_command.add_arguments(commands)

    update_command.add_arguments(commands)

    recording_commands.add_arguments(commands)

    mistake_command.add_arguments(commands)
    briefing_command.add_arguments(commands)
    feedback_command.add_arguments(commands)

    timeline_command.add_arguments(commands)

    summary_command.add_arguments(commands)

    activity_command.add_arguments(commands)

    analyze_command.add_arguments(commands)

    report_command.add_arguments(commands)

    insights_command.add_arguments(commands)

    automatic_commands.add_arguments(commands)

    sync = commands.add_parser(
        "sync",
        help=(
            "Not built yet. Copy what ended work blocks left in each application that is not yet in the log directory."
        ),
    )
    sync.set_defaults(command_name="sync")

    logs_command.add_arguments(commands)

    export_command.add_arguments(commands)

    # goodall backfill (goodall.capture.backfill_command): only --dry-run is built, and it needs no eval.
    backfill_command.add_arguments(commands)

    end_of_eval_commands.add_arguments(commands)

    release = commands.add_parser("release", help="Not built yet. Prepare the record repo for publication.")
    release.set_defaults(command_name="release")

    return parser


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

    if command_name in setup_commands.COMMAND_NAMES:
        return setup_commands.run(command_name, arguments, context)
    if command_name in work_block_command.COMMAND_NAMES:
        return work_block_command.run(command_name, arguments, context)
    if command_name in activitywatch_command.COMMAND_NAMES:
        return activitywatch_command.run(command_name, arguments, context)
    if command_name in update_command.COMMAND_NAMES:
        return update_command.run(command_name, arguments, context)
    if command_name in recording_commands.COMMAND_NAMES:
        return recording_commands.run(command_name, arguments, context)
    if command_name in logs_command.COMMAND_NAMES:
        return logs_command.run(command_name, arguments, context)
    if command_name in end_of_eval_commands.COMMAND_NAMES:
        return end_of_eval_commands.run(command_name, arguments, context)
    if command_name in automatic_commands.COMMAND_NAMES:
        return automatic_commands.run(command_name, arguments, context)

    if command_name in mistake_command.COMMAND_NAMES:
        return mistake_command.run(command_name, arguments, context)
    if command_name in briefing_command.COMMAND_NAMES:
        return briefing_command.run(command_name, arguments, context)
    if command_name in feedback_command.COMMAND_NAMES:
        return feedback_command.run(command_name, arguments, context)
    if command_name in export_command.COMMAND_NAMES:
        return export_command.run(command_name, arguments, context)

    if command_name in timeline_command.COMMAND_NAMES:
        return timeline_command.run(command_name, arguments, context)
    if command_name in summary_command.COMMAND_NAMES:
        return summary_command.run(command_name, arguments, context)
    if command_name in activity_command.COMMAND_NAMES:
        return activity_command.run(command_name, arguments, context)
    if command_name in analyze_command.COMMAND_NAMES:
        return analyze_command.run(command_name, arguments, context)
    if command_name in report_command.COMMAND_NAMES:
        return report_command.run(command_name, arguments, context)
    if command_name in insights_command.COMMAND_NAMES:
        return insights_command.run(command_name, arguments, context)
    if command_name in backfill_command.COMMAND_NAMES:
        return backfill_command.run(command_name, arguments, context)

    return run_stub(command_name, terminal)


def real_clock() -> datetime:
    """The time now, in UTC: the clock goodall uses outside tests."""
    return datetime.now(UTC)

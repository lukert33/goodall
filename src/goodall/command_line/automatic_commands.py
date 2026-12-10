"""`goodall hook` and `goodall sign-in`: the two commands something else calls, not a person.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The commands live in goodall.capture.hook and
goodall.setup.sign_in. Invariant 7: `goodall hook` must stay standard library only; this module imports
nothing third-party. Help text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.capture.hook import run_hook_words
from goodall.command_line.command_context import CommandContext
from goodall.setup.sign_in import run_sign_in

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("hook", "sign-in")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall hook` and `goodall sign-in` to the parser."""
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


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    runner = context.runner
    clock = context.clock
    if command_name == "hook":
        return run_hook_words(arguments.event_words, terminal, clock)
    return run_sign_in(terminal, runner, clock)

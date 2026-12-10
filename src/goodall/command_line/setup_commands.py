"""`goodall onboard` and `goodall doctor`: their arguments, and how they run.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The commands live in goodall.setup.onboard,
goodall.surfaces.setup_page and goodall.setup.doctor. Help text, defaults and `--json` shapes belong to this
module and are held still by tests/command_line/test_help_golden.py.
"""

import argparse
from pathlib import Path

from goodall.command_line.command_context import CommandContext
from goodall.setup.doctor import run_doctor
from goodall.setup.onboard import run_onboard
from goodall.surfaces.setup_page import run_setup_page_onboarding

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("onboard", "doctor")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall onboard` and `goodall doctor` to the parser."""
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


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    runner = context.runner
    clock = context.clock
    if command_name == "onboard" and arguments.answers is None:
        return run_setup_page_onboarding(terminal, runner, clock, arguments.plan, arguments.json)
    if command_name == "onboard":
        return run_onboard(terminal, runner, clock, arguments.answers, arguments.plan, arguments.json)
    return run_doctor(terminal, runner, clock, as_json=arguments.json)

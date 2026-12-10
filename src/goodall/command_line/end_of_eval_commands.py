"""`goodall dry-run` and `goodall teardown`: their arguments, and how they run.

Called by goodall.command_line.cli, which lists this module among the command modules: `add_arguments` adds
the commands to the parser, and `run` calls the command a person typed. It follows the pilot,
goodall.command_line.export_command (goodall-j8ip). The commands live in goodall.setup.dry_run and
goodall.setup.teardown. Help text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.command_line.command_context import CommandContext
from goodall.setup.dry_run import run_dry_run
from goodall.setup.teardown import run_teardown

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("dry-run", "teardown")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall dry-run` and `goodall teardown` to the parser."""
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


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the command a person typed (one of COMMAND_NAMES) and return its exit code."""
    terminal = context.terminal
    runner = context.runner
    clock = context.clock
    if command_name == "dry-run":
        return run_dry_run(terminal, runner, clock, as_json=arguments.json)
    return run_teardown(
        terminal,
        runner,
        clock,
        remove=arguments.remove_setup,
        include_installed_goodall=arguments.include_installed_goodall,
        as_json=arguments.json,
        account_steps=arguments.account_steps,
    )

"""`goodall insights`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the command to the parser, and `run` calls the
command. The command itself lives in goodall.analysis.insights_command (ADR
0048). Help text and defaults belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.analysis.insights_command import InsightsRequest, run_insights
from goodall.command_line.command_context import CommandContext
from goodall.command_line.common_arguments import add_history_selection_arguments

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("insights",)

# The longest the command waits for the page's answer, in minutes (goodall.surfaces.pages waits at most an hour).
LONGEST_WAIT_MINUTES = 60


def wait_minutes(text: str) -> int:
    """A whole number of minutes from 1 to LONGEST_WAIT_MINUTES, or argparse's usage error."""
    try:
        minutes = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("give a whole number of minutes") from None
    if minutes < 1 or minutes > LONGEST_WAIT_MINUTES:
        raise argparse.ArgumentTypeError(f"give a number of minutes from 1 to {LONGEST_WAIT_MINUTES}")
    return minutes


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall insights` to the parser."""
    insights = commands.add_parser(
        "insights",
        help=(
            "Provide the agent that runs it with your redacted transcripts for a range of days, after you approve on "
            "a goodall page."
        ),
        description=(
            "Provide the agent that runs this command with transcripts of your Claude Code, Codex and Antigravity "
            "sessions from --since to --until: your prompts and the agent's replies, each tool call named and its "
            "input and output left out, redacted by goodall's export redaction policy. Goodall first opens a page "
            "where you approve or cancel, and provides nothing without Approve. It keeps a list of which "
            "transcripts it provided in the log directory, and needs an eval set up "
            "(docs/analysis/insights-command.md)."
        ),
    )
    add_history_selection_arguments(insights)
    insights.add_argument(
        "--wait-minutes",
        type=wait_minutes,
        default=LONGEST_WAIT_MINUTES,
        metavar="<minutes>",
        help=f"How long to wait for an answer on the page, from 1 to {LONGEST_WAIT_MINUTES}. Default: %(default)s.",
    )
    insights.add_argument("--json", action="store_true", help="Print the words as one JSON document.")
    insights.set_defaults(command_name="insights")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall insights` (the only name in COMMAND_NAMES) and return its exit code."""
    request = InsightsRequest(
        since=arguments.since,
        until=arguments.until,
        repos=tuple(arguments.repos),
        excludes=tuple(arguments.excludes),
        wait_minutes=arguments.wait_minutes,
        as_json=arguments.json,
    )
    return run_insights(context.terminal, context.runner, context.clock, request)

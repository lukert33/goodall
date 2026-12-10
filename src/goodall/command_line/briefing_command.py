"""`goodall briefing write`: its arguments, and how it runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the `briefing` group to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The command itself lives in goodall.capture.briefing_command. Help
text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.capture import records
from goodall.capture.briefing_command import BriefingRequest, run_briefing_write
from goodall.command_line.command_context import CommandContext
from goodall.command_line.common_arguments import add_json_argument

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("briefing write",)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall briefing` and its one subcommand (goodall.capture.briefing_command)."""
    briefing = commands.add_parser(
        "briefing",
        help="Write your marked mistakes into a file for your agents, and record that you did.",
        description=(
            "An agent briefing is a file goodall writes where you choose, for you to give your agents. It quotes "
            "your marked mistakes word for word, as last saved, and goodall records each briefing it writes, with "
            "its exact text, in the record repo. Run it yourself in the Terminal app: it refuses to run from "
            "inside Claude Code."
        ),
    )
    briefing.set_defaults(group_parser=briefing)
    briefing_commands = briefing.add_subparsers(title="briefing commands", metavar="<briefing command>")

    write = briefing_commands.add_parser(
        "write",
        help="Write an agent briefing of the marked mistakes to a file.",
        epilog=(
            "examples:\n"
            "  goodall briefing write --to ~/Documents/agent-briefing.md\n"
            f"  goodall briefing write --to briefing.md --work-block {records.EXAMPLE_RECORD_ID}\n"
            "  goodall briefing write --to ~/Documents/agent-briefing.md --replace"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    write.add_argument(
        "--to",
        required=True,
        metavar="<file>",
        help="The file to write, outside the record repo. A file already there is refused, unless --replace.",
    )
    write.add_argument(
        "--work-block",
        action="append",
        default=[],
        metavar="<work block id>",
        help="Quote only the mistakes marked in this work block. Give it once for each; leave it out for all.",
    )
    write.add_argument("--replace", action="store_true", help="Write over the file if it is already there.")
    add_json_argument(write)
    write.set_defaults(command_name="briefing write")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run `goodall briefing write` (the only name in COMMAND_NAMES) and return its exit code."""
    briefing_request = BriefingRequest(
        destination=arguments.to,
        work_block_ids=tuple(arguments.work_block),
        replace=arguments.replace,
        as_json=arguments.json,
    )
    return run_briefing_write(context.terminal, context.runner, context.clock, briefing_request)

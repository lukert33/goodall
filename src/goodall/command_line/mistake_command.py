"""`goodall mistake mark|change|versions|restore|show|list`: their arguments, and how each one runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the `mistake` group to the parser, and `run` calls the
command a person typed. It follows the pilot, goodall.command_line.export_command
(goodall-j8ip). The commands themselves live in goodall.capture.mistake_command
(ADR 0039), and the form `mark --page` opens in goodall.surfaces.mistake_form.
Help text, defaults and `--json` shapes belong to this module and are held still by
tests/command_line/test_help_golden.py.
"""

import argparse

from goodall.capture import records
from goodall.capture.mistake_command import MistakeRequest, run_mistake
from goodall.command_line.command_context import CommandContext
from goodall.command_line.common_arguments import add_json_argument
from goodall.surfaces.mistake_form import run_mistake_form

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = (
    "mistake mark",
    "mistake change",
    "mistake versions",
    "mistake restore",
    "mistake show",
    "mistake list",
)


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall mistake` and its subcommands (goodall.capture.mistake_command, ADR 0039)."""
    mistake = commands.add_parser(
        "mistake",
        help="Mark a mistake for the record, and change it later as you learn more.",
        description=(
            "A marked mistake is your own account of something that went wrong: a file in the record repo you may "
            "change, each save a commit, the first version always kept. Mark one with a few words as it happens; "
            "set its impact, who made it, where it was caught, where it was made and why, later. Run it yourself "
            "in the Terminal app: marking and changing refuse to run from inside Claude Code."
        ),
    )
    mistake.set_defaults(group_parser=mistake)
    mistake_commands = mistake.add_subparsers(title="mistake commands", metavar="<mistake command>")

    mark = mistake_commands.add_parser(
        "mark",
        help="Mark a mistake with a few words about what went wrong.",
        epilog=(
            "examples:\n"
            '  goodall mistake mark "The agent pushed to main without asking."\n'
            "  pbpaste | goodall mistake mark\n"
            "  goodall mistake mark --page             (a mistake form in your browser, as Mark mistake… opens)"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mark.add_argument("text", nargs="?", help="What went wrong, in your words. Leave it out to pipe the text in.")
    add_json_argument(mark)
    mark.add_argument(
        "--page",
        action="store_true",
        help=(
            "Say what went wrong on a mistake form in your browser instead, as the menu bar icon's Mark mistake… "
            "does: the mistake is marked at the moment you ran this, once the form's Save mistake is pressed "
            "(docs/surfaces/mistake-form.md). Takes no text."
        ),
    )
    mark.set_defaults(command_name="mistake mark")

    change = mistake_commands.add_parser(
        "change",
        help="Change a marked mistake: its words, impact, who made it, where it was caught, origin or postmortem.",
        epilog=(
            "examples:\n"
            f"  goodall mistake change {records.EXAMPLE_RECORD_ID} --impact costly_fix --made-by hybrid\n"
            f'  goodall mistake change {records.EXAMPLE_RECORD_ID} --caught downstream --postmortem-summary "..."\n'
            f'  goodall mistake change {records.EXAMPLE_RECORD_ID} --origin \'{{"kept_in": "...", "path": "..."}}\''
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    change.add_argument(
        "mistake_id", metavar="<mistake id>", help="The id of the mistake, as goodall mistake list shows it."
    )
    change.add_argument("--text", help="New words for what went wrong, in place of the old.")
    change.add_argument(
        "--postmortem-summary",
        metavar="<text>",
        help='Why it happened, looking back, such as a five whys. "" removes it.',
    )
    change.add_argument("--impact", choices=records.IMPACTS, help="What the mistake cost, as you judge it.")
    change.add_argument("--made-by", choices=records.MADE_BY, help="Who made the mistake.")
    change.add_argument("--caught", choices=records.CAUGHT, help="Where the mistake was caught.")
    change.add_argument(
        "--origin",
        action="append",
        default=[],
        metavar="<event address>",
        help=(
            "An event the mistake was made at, as JSON with kept_in, path, position, content_block and kind, "
            "copied from goodall timeline --json. Give it once for each event; together they replace the origin."
        ),
    )
    change.add_argument("--untraced", action="store_true", help="Say where the mistake was made is not known.")
    add_json_argument(change)
    change.set_defaults(command_name="mistake change")

    versions = mistake_commands.add_parser("versions", help="List the saved versions of a marked mistake.")
    versions.add_argument("mistake_id", metavar="<mistake id>", help="The id of the mistake.")
    add_json_argument(versions)
    versions.set_defaults(command_name="mistake versions")

    restore = mistake_commands.add_parser(
        "restore", help="Put an earlier version of a marked mistake back, as a new version."
    )
    restore.add_argument("mistake_id", metavar="<mistake id>", help="The id of the mistake.")
    restore.add_argument("version", metavar="<version>", help="The version, as goodall mistake versions shows it.")
    add_json_argument(restore)
    restore.set_defaults(command_name="mistake restore")

    show = mistake_commands.add_parser("show", help="Show a marked mistake as it now stands.")
    show.add_argument("mistake_id", metavar="<mistake id>", help="The id of the mistake.")
    add_json_argument(show)
    show.set_defaults(command_name="mistake show")

    mistake_list = mistake_commands.add_parser("list", help="List the marked mistakes in the record repo.")
    add_json_argument(mistake_list)
    mistake_list.set_defaults(command_name="mistake list")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the mistake command named `command_name` (one of COMMAND_NAMES) and return its exit code."""
    request = mistake_request(command_name, arguments)
    if command_name == "mistake mark" and arguments.page:
        return run_mistake_form(context.terminal, context.runner, context.clock, request)
    return run_mistake(context.terminal, context.runner, context.clock, request)


def mistake_request(command_name: str, arguments: argparse.Namespace) -> MistakeRequest:
    """Gather a `goodall mistake` subcommand's arguments into one request."""
    return MistakeRequest(
        action=command_name.removeprefix("mistake "),
        as_json=arguments.json,
        mistake_id=getattr(arguments, "mistake_id", None),
        text=getattr(arguments, "text", None),
        version=getattr(arguments, "version", None),
        postmortem_summary=getattr(arguments, "postmortem_summary", None),
        impact=getattr(arguments, "impact", None),
        made_by=getattr(arguments, "made_by", None),
        caught=getattr(arguments, "caught", None),
        origins=tuple(getattr(arguments, "origin", [])),
        untraced=getattr(arguments, "untraced", False),
    )

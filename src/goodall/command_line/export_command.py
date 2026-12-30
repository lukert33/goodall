"""`goodall export scout` and `goodall export metadata`: their arguments, and how each one runs.

Called by goodall.command_line.cli, which lists this module among the command
modules: `add_arguments` adds the `export` group to the parser, and `run`
calls the command a person typed. This is the pilot of the one-module-per-group
layout (goodall-j8ip); each other group follows it.

The commands themselves live in goodall.export.scout_export and
goodall.export.metadata_export. Help text, defaults and `--json` shapes belong
to this module and are held still by tests/command_line/test_help_golden.py.
"""

import argparse
from datetime import date
from pathlib import Path

from goodall.command_line.command_context import CommandContext
from goodall.export.metadata_export import MetadataExportRequest, run_export_metadata
from goodall.export.scout_export import run_export_scout

# The full names this module runs, as `command_name` is stored in the parser's defaults.
COMMAND_NAMES = ("export scout", "export metadata")


def add_arguments(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Add `goodall export` and its two subcommands to the parser's list of commands."""
    export = commands.add_parser("export", help="Export the record for analysis.")
    export.set_defaults(group_parser=export)
    export_commands = export.add_subparsers(title="export commands", metavar="<export command>")

    export_scout = export_commands.add_parser(
        "scout",
        help="Build an Inspect Scout database from the raw record.",
        description=(
            "Build an Inspect Scout database of this eval: the Claude Code transcripts in the log directory, "
            "imported by Scout's own importer, with goodall's work blocks, notes, human actions and actor labels "
            "added. The database is derived data: each export rebuilds it. Needs "
            "goodall's optional scout extra (inspect-ai and inspect-scout)."
        ),
    )
    export_scout.add_argument(
        "--output",
        metavar="<folder>",
        type=Path,
        help=(
            "Where to put the database. Defaults to exports/scout in the log directory, or exports/scout-redacted "
            "with --redact."
        ),
    )
    export_scout.add_argument(
        "--redact",
        action="store_true",
        help=(
            "Build a separate database in which text matching redaction policy version 0 is replaced by "
            "placeholders: secrets, email addresses, phone numbers, card numbers, IP addresses, the path and "
            "query of URLs, the user name in home folder paths, and the terms in redaction-terms.txt in the "
            "record repo. It matches patterns only and misses names and context, so read the database before "
            "sharing it."
        ),
    )
    export_scout.add_argument(
        "--incident",
        metavar="<file>",
        type=Path,
        help=(
            "An incident file: what you say happened, what was harmed, and the moment it went wrong, by its event "
            "address. Its words, redacted, go in the evidence header at the top of the summary and in EVIDENCE.md."
        ),
    )
    export_scout.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    export_scout.set_defaults(command_name="export scout")

    # goodall export metadata (goodall.export.metadata_export).
    export_metadata = export_commands.add_parser(
        "metadata",
        help="Write a copy of a timeline to share, holding no text from your sessions.",
        description=(
            "Write a copy of a timeline that holds only times, durations and words from goodall's fixed lists: "
            "no prompt, reply, tool output, note, title, address or path. With --incident it opens with what you "
            "say happened, redacted, and with --notes-and-mistakes it also holds the annotations you "
            "recorded at the time, redacted; --highlighted-records adds the records of the steps you highlighted, "
            "redacted. With --since, --until or --repo it is a "
            "preview of the Claude Code, Codex and Antigravity history on this Mac, read in place; otherwise it is "
            "this eval's timeline. The folder's README.md says what is in it and what it can still reveal."
        ),
    )
    export_metadata.add_argument(
        "--since",
        metavar="<YYYY-MM-DD>",
        type=date_argument,
        help=(
            "Preview the Claude Code, Codex and Antigravity history from the start of this day, in this Mac's "
            "time zone."
        ),
    )
    export_metadata.add_argument(
        "--until",
        metavar="<YYYY-MM-DD>",
        type=date_argument,
        help=(
            "Preview the history up to the end of this day, in this Mac's time zone. With --since the same day, "
            "the preview holds that day alone."
        ),
    )
    export_metadata.add_argument(
        "--repo",
        metavar="<folder>",
        type=Path,
        action="append",
        default=[],
        dest="repositories",
        help=(
            "Preview only the Claude Code and Codex sessions that worked in this git repository. Give it more "
            "than once for more. Antigravity keeps no folder for a conversation, so every Antigravity "
            "conversation is in the preview whatever this says."
        ),
    )
    export_metadata.add_argument(
        "--output",
        metavar="<folder>",
        type=Path,
        help=(
            "Where to write the export: a new or empty folder, or one an earlier export made. Required for a "
            "preview; for an eval it defaults to exports/metadata in the log directory."
        ),
    )
    export_metadata.add_argument(
        "--incident",
        metavar="<file>",
        type=Path,
        help=(
            "An incident file: what you say happened, what was harmed, and the moment it went wrong, by its event "
            "address. Its words, redacted, go in the evidence header at the top of the summary and the README."
        ),
    )
    export_metadata.add_argument(
        "--notes-and-mistakes",
        action="store_true",
        help=(
            "Also export the annotations recorded in the range: the notes (goodall annotate) and the mistakes "
            "marked (goodall mistake mark), their words redacted and labeled as recorded at the time. When there "
            "are none, the export is the same as without this, and goodall says so."
        ),
    )
    export_metadata.add_argument(
        "--highlighted-records",
        action="store_true",
        help=(
            "Also export the records of the steps the incident file's highlights cover, from every application: "
            "each step's prompt, reply, reasoning, tool call or tool result, redacted, beside its entry. The "
            "annotations recorded in the range come with them, as with --notes-and-mistakes. Every other step "
            "stays metadata only. Needs --incident with at least one highlight."
        ),
    )
    export_metadata.add_argument(
        "--activity",
        action="store_true",
        help=(
            "In a preview, also export your own activity from ActivityWatch inside the work blocks in the days "
            "chosen: which application was in front and when you were away, never a window title, address or "
            "path. --repo does not choose it. When there is none, the export is the same as without this, and "
            "goodall says so."
        ),
    )
    export_metadata.add_argument(
        "--json",
        action="store_true",
        help="Print the result as one JSON document on standard output, for agents and scripts.",
    )
    export_metadata.set_defaults(command_name="export metadata")


def run(command_name: str, arguments: argparse.Namespace, context: CommandContext) -> int:
    """Run the export command named `command_name` (one of COMMAND_NAMES) and return its exit code."""
    if command_name == "export scout":
        return run_export_scout(
            context.terminal,
            arguments.output,
            as_json=arguments.json,
            redact=arguments.redact,
            incident=arguments.incident,
        )
    metadata_request = MetadataExportRequest(
        since=arguments.since,
        repositories=arguments.repositories,
        output=arguments.output,
        as_json=arguments.json,
        incident=arguments.incident,
        until=arguments.until,
        notes_and_mistakes=arguments.notes_and_mistakes,
        activity=arguments.activity,
        highlighted_records=arguments.highlighted_records,
    )
    return run_export_metadata(context.terminal, context.runner, context.clock, metadata_request)


def date_argument(text: str) -> date:
    """A day given as YYYY-MM-DD, for argparse: anything else is a usage error that says the shape wanted."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("give a day as YYYY-MM-DD, such as 2026-12-01") from None

"""`goodall timeline --since <day> --until <day>`: list the history on this Mac, with each entry's event address.

Called by goodall.attribution.timeline_command when `--since`, `--until`
or `--repo` is given (Beads issue goodall-02gh). A person with no eval,
only the history Claude Code, Codex and Antigravity keep on this Mac,
needs a way to point at one step of it: to mark the moment something
went wrong in an incident file (docs/export/evidence-header.md) without
counting the lines of a transcript. This lists the entries of the days
asked for, each with the event address (ADR 0026) an incident file's
`[[moment]]` takes, as `address` in `--json`.

In order:

1. Read the flags as `goodall report` and `goodall backfill` read them
   (goodall.capture.backfill_command.selection_from_flags): days in this
   Mac's time zone, `--until` taken whole.
2. Choose the sessions, threads and conversations as they do
   (goodall.capture.backfill_inventory.find_history), leaving out the
   sessions goodall started itself.
3. Build a preview timeline of them in a temporary folder, read in place
   (goodall.attribution.timeline_preview), and read back every entry in the range.
4. Show them, as text rows or as one JSON document with the keys
   `range`, `entries`, `entries_not_shown`, `rule_versions`, `warnings`
   and `failures`. Each entry has the same keys as in the work block
   listing, `address` among them (goodall.attribution.timeline_command.entry_as_json).

Decisions a reader would otherwise reverse-engineer:

- Nothing is kept. The preview timeline is built in a temporary folder
  and deleted before the command returns, and no eval is needed or read.
  The addresses point into the applications' own folders (`kept_in`
  `claude_projects`, `codex_home`, `gemini_folder`), which is what
  `goodall export metadata --since` reads, so a moment marked here is
  found by that export.
- Each Codex folder that holds a chosen thread is built on its own,
  because build_preview_timeline reads one Codex folder; the Claude
  sessions and Antigravity conversations are read with the first. This is
  the loop goodall.analysis.preview_report.preview_entries runs; the
  attribution directory cannot import the analysis one (ADR 0033), so it
  is repeated here.
- A Claude session or Codex thread goodall could not place in a
  repository is listed too, unlike `goodall report`'s default: a person
  looking for one step should not have to know where it was placed.
- Like the work block listing, it prints no prompt, reply or path inside
  a transcript beyond the record's own path, which `--pointers` and
  `address` show so the person can open it.
"""

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from goodall.attribution import timeline, timeline_command, timeline_preview
from goodall.attribution.timeline_entries import TimelineEntry
from goodall.capture import backfill_inventory, claude_family
from goodall.capture.backfill_command import goodall_started_from_settings, selection_from_flags
from goodall.capture.backfill_inventory import Inventory, Selection
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# The earliest moment a range with no --since starts from, and the latest one with no --until reads to.
EARLIEST = datetime(1970, 1, 1).astimezone()
LATEST = datetime(9000, 1, 1).astimezone()

# How a person marks a listed entry, after the rows.
MARKING_AN_ENTRY = (
    "To mark an entry as the moment something went wrong, run this again with --json, find the entry, and copy "
    "the keys of its `address` under [[moment]] in an incident file (docs/export/evidence-header.md); then give "
    "that file to goodall export metadata --incident."
)


@dataclass(frozen=True)
class HistoryRequest:
    """What the person asked for: the days as typed, the folders given with --repo, and how to show it.

    `work_block_id` and `rebuild` are kept only to refuse them: they are
    about an eval's timeline, which this does not read.
    """

    since: str | None
    until: str | None
    repositories: list[str]
    show_all: bool
    show_pointers: bool
    as_json: bool
    work_block_id: str | None = None
    rebuild: bool = False


@dataclass
class HistoryRead:
    """The entries read for a request, what kept some from being read, and the rules they were built by."""

    entries: list[TimelineEntry]
    problems: list[str]
    metadata: dict[str, str]
    built: bool = True


def run_timeline_history(terminal: Terminal, runner: Runner, now: datetime, request: HistoryRequest) -> int:
    """List the history the flags ask for, with each entry's event address, and return the exit code."""
    if request.work_block_id is not None or request.rebuild:
        return show_failure(terminal, request, work_block_with_history_failure(), exit_codes.USAGE_ERROR)
    selection = selection_from_flags(request.since, request.until, request.repositories, [])
    if isinstance(selection, Failure):
        return show_failure(terminal, request, selection, exit_codes.USAGE_ERROR)
    goodall_started, settings_problems = goodall_started_from_settings()
    read = read_history(runner, selection, now, goodall_started)
    problems = [*settings_problems, *read.problems]
    if not read.built:
        return show_failure(terminal, request, history_not_read_failure(len(problems)), exit_codes.ERROR)
    if not read.entries:
        return show_failure(terminal, request, nothing_in_range_failure(request), exit_codes.ERROR)
    warnings = []
    if problems:
        warnings.append(records_not_read_warning(len(problems)))

    shown = []
    for entry in read.entries:
        if request.show_all or entry.kind not in timeline_command.BOOKKEEPING_KINDS:
            shown.append(entry)
    not_shown_count = len(read.entries) - len(shown)
    rule_versions = {}
    for name in timeline.VERSIONS:
        rule_versions[name] = read.metadata.get(name, "")
    if request.as_json:
        entries_json = []
        for entry in shown:
            entries_json.append(timeline_command.entry_as_json(entry))
        terminal.write_json(
            {
                "range": {"since": request.since, "until": request.until},
                "entries": entries_json,
                "entries_not_shown": not_shown_count,
                "rule_versions": rule_versions,
                "warnings": [warning.as_json() for warning in warnings],
                "failures": [],
            }
        )
        return exit_codes.SUCCESS

    terminal.show_facts(
        [
            ("History", f"{request.since or 'the first record'} to {request.until or 'now'}, this Mac's local time"),
            ("Entries", str(len(shown))),
            ("Rules", f"timeline {rule_versions['timeline_rules_version']}"),
        ]
    )
    column_names = ["Day", "Time", "Who", "What", "From"]
    if request.show_pointers:
        column_names.append("Raw record")
    rows = []
    for entry in shown:
        local = entry.started_at.astimezone()
        row = [
            local.strftime("%Y-%m-%d"),
            local.strftime("%H:%M:%S"),
            entry.actor or timeline_command.UNKNOWN_ACTOR,
            timeline_command.describe_what(entry),
            entry.source_application or entry.source,
        ]
        if request.show_pointers:
            row.append(timeline_command.describe_pointer(entry))
        rows.append(row)
    terminal.show_rows(column_names, rows)
    closing = []
    if not_shown_count == 1:
        closing.append("1 bookkeeping entry is not shown; add --all to see it.")
    elif not_shown_count > 1:
        closing.append(f"{not_shown_count} bookkeeping entries are not shown; add --all to see them.")
    closing.append(
        "Read in place from the history Claude Code, Codex and Antigravity keep on this Mac; nothing was copied or "
        "kept. No prompt, reply, window title or page address is shown."
    )
    if not request.show_pointers:
        closing.append("Add --pointers to see where each entry is in a raw record.")
    terminal.show_paragraph(" ".join(closing))
    terminal.show_paragraph(MARKING_AN_ENTRY)
    terminal.show_warnings(warnings)
    return exit_codes.SUCCESS


def read_history(
    runner: Runner, selection: Selection, now: datetime, goodall_started: set[tuple[str, str]]
) -> HistoryRead:
    """The preview timeline's entries for what `selection` chooses, in time order. Never raises for the disk."""
    inventory = backfill_inventory.find_history(
        selection,
        runner,
        claude_family.claude_projects_folder(),
        backfill_inventory.desktop_sessions_folder(),
        goodall_started,
    )
    return read_history_of(inventory, selection, now)


def read_history_of(
    inventory: Inventory,
    selection: Selection,
    now: datetime,
    on_progress: Callable[[int, int], None] | None = None,
) -> HistoryRead:
    """The preview timeline's entries for what an inventory already made for `selection` holds, in time order.

    A caller that needs the inventory too, such as the setup page's history
    path (goodall.surfaces.history_share), finds it once and reads the
    entries here, so the sessions it counts are the ones the entries came from.

    `on_progress`, when given, is called with (Claude transcripts looked at,
    transcripts to read) as they are read, so the setup page can show a
    progress bar (goodall-kei4).
    """
    projects_folder = claude_family.claude_projects_folder()
    read = HistoryRead(entries=[], problems=list(inventory.problems), metadata={})
    session_files = []
    for history in inventory.listed_histories(include_unattributed=True):
        for found_session in history.sessions:
            session_files.extend(found_session.transcripts)
    threads_by_folder: dict[Path, list[str]] = {}
    for thread_history in inventory.listed_thread_histories(include_unattributed=True):
        for thread in thread_history.threads:
            if thread.folder is not None:
                threads_by_folder.setdefault(thread.folder, []).append(thread.id)
    gemini_folder = None
    conversations = []
    for conversation in inventory.antigravity.conversations:
        gemini_folder = conversation.application_folder.parent
        conversations.append((conversation.application_folder_name, conversation.id))
    if not session_files and not threads_by_folder and not conversations:
        return read

    range_start = selection.started_at or EARLIEST
    range_end = LATEST
    if selection.ended_before is not None:
        # The timeline keeps the whole of its last second; the range ends just before `ended_before`.
        range_end = selection.ended_before - timedelta(seconds=1)
    codex_folders: list[Path | None] = [*threads_by_folder]
    if not codex_folders:
        codex_folders.append(None)
    with tempfile.TemporaryDirectory(prefix="goodall-timeline-history-") as temporary_folder:
        for place, codex_folder in enumerate(codex_folders):
            output_folder = Path(temporary_folder) / str(place)
            output_folder.mkdir()
            build = timeline_preview.build_preview_timeline(
                projects_folder,
                session_files if place == 0 else [],
                range_start,
                range_end,
                output_folder,
                now,
                codex_folder=codex_folder,
                codex_threads=threads_by_folder[codex_folder] if codex_folder is not None else None,
                gemini_folder=gemini_folder if place == 0 and conversations else None,
                antigravity_conversations=conversations if place == 0 else None,
                on_progress=on_progress if place == 0 else None,
            )
            for problem in build.problems:
                if problem not in read.problems:
                    read.problems.append(problem)
            if not build.built:
                read.built = False
                return read
            read.entries.extend(timeline.read_entries_overlapping(build.timeline_file, range_start, range_end))
            if not read.metadata:
                read.metadata = timeline.read_metadata(build.timeline_file)
    read.entries.sort(key=lambda entry: entry.started_at)
    return read


def show_failure(terminal: Terminal, request: HistoryRequest, failure: Failure, exit_code: int) -> int:
    """Show why nothing is listed, as text or as the JSON document, and return `exit_code`."""
    if request.as_json:
        terminal.write_json(
            {
                "range": {"since": request.since, "until": request.until},
                "entries": [],
                "entries_not_shown": 0,
                "rule_versions": {},
                "warnings": [],
                "failures": [failure.as_json()],
            }
        )
    else:
        terminal.show_failure(failure)
    return exit_code


def work_block_with_history_failure() -> Failure:
    """The usage failure for a work block id or --rebuild given with --since, --until or --repo."""
    return Failure(
        kind="timeline_history_with_work_block",
        what_happened=(
            "Nothing was listed, because a work block id or --rebuild was given with --since, --until or --repo."
        ),
        why=(
            "A work block id and --rebuild are about this eval's timeline; --since, --until and --repo list the "
            "history on this Mac instead, read in place."
        ),
        what_to_do_next="Give either a work block id or --since, --until and --repo, and run the command again.",
        commands_to_try=("goodall timeline --since 2026-12-01 --until 2026-12-01",),
    )


def nothing_in_range_failure(request: HistoryRequest) -> Failure:
    """The failure for days, and folders, that hold no history on this Mac."""
    return Failure(
        kind="timeline_history_empty",
        what_happened="No Claude Code, Codex or Antigravity history on this Mac is in what was asked for.",
        why=(
            "Only what happened from the start of the --since day to the end of the --until day is listed, and "
            "with --repo only the Claude Code sessions and Codex threads that worked in a repository given."
        ),
        what_to_do_next="Give a wider range with --since and --until, or leave out --repo.",
        commands_to_try=("goodall report",),
    )


def history_not_read_failure(problem_count: int) -> Failure:
    """The failure for a preview timeline that could not be built. Its sentences name files, so they are counted."""
    return Failure(
        kind="timeline_history_not_read",
        what_happened="The history on this Mac could not be read into a timeline, so nothing is listed.",
        why=f"Reading it met {problem_count} problem{'s' if problem_count != 1 else ''}.",
        what_to_do_next="Run goodall report with the same --since and --until: it lists each problem.",
        commands_to_try=("goodall report",),
    )


def records_not_read_warning(problem_count: int) -> Failure:
    """The warning for records that could not be read: the rest are listed."""
    return Failure(
        kind="timeline_history_records_not_read",
        what_happened=(
            f"{problem_count} record{'s' if problem_count != 1 else ''} or folder{'s' if problem_count != 1 else ''} "
            "could not be read, and their entries are not listed."
        ),
        why="A file was unreadable, or in a shape goodall does not read.",
        what_to_do_next="Run goodall report with the same --since and --until: it names each one.",
    )

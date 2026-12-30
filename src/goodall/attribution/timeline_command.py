"""`goodall timeline`: read one work block from the timeline, in time order.

Called by `cli.main`. It shows what happened in one work block, the one
running now or else the last one that ended, unless a work block's id is
given: what the person did in each
application, what they asked the agent, which tools the agent used and how
they ended, and the notes written, each on one line at its time of day.
Below the rows it says how to correct the record: a note is never edited,
and a correction is a new note (ADR 0029).

What it shows is only what the timeline holds (goodall.attribution.timeline_entries):
times, durations and words from fixed lists. No prompt, reply, window
title, page address or file path is printed, because none is in the
timeline; `--pointers` adds where each entry is in a raw record, for a
person who wants to open it and read the rest.

In order:

1. Find this account's eval, as `goodall status` does.
2. When a work block is running and no id was given, or its id was, show
   it as it stood when the command started, built apart from the eval's
   timeline (goodall.attribution.timeline_active), and changing nothing
   about the work block. Steps 3 and 4 are then skipped.
3. Build the timeline if `--rebuild` was given, if there is none yet, or if
   the one there was built by other versions of goodall's rules
   (goodall.attribution.timeline.is_current). Otherwise it is read as it is: `goodall
   stop` builds it when a work block ends.
4. Pick the work block and read every entry that overlaps it.
5. Show them as text, or as one JSON document with `--json`. The document
   always has the keys `work_block`, `entries`, `entries_not_shown`,
   `rule_versions`, `warnings` and `failures`. The work block says whether
   it is `active`, and `shown_until_at`, the moment its entries go up to:
   when it ended, or, for one still running, when the command started.
   Its warnings include each application the person used whose work is
   not in the entries (goodall.attribution.timeline_gaps).

Bookkeeping lines of a transcript (kind `entry`) are left out unless
`--all` is given: there are many, and they say little about the work.

Exit codes, as `goodall fixblock` uses them: 0 when a work block was shown;
1 when there is nothing to show, the timeline could not be read, or the id
given is neither the running work block nor an ended one in the timeline,
or names a work block nobody stopped that has not been closed yet (it is
shown once goodall status closes it); 2 when what was given is not shaped
like a work block id at all.

The id of a deleted work block (`goodall delete`, ADR 0021) is answered
from the record repo before the timeline is read: what it captured was
deleted, exit 1, because the work block asked for was not shown and never
can be. `goodall delete` deletes the timeline, so a timeline built since
does not hold the work block; asking the record repo first means that even
a timeline that somehow still does is never shown for it.

An id the timeline does not hold, whose record file is there but cannot be
read (goodall.capture.work_block_records.Unreadable), names that file,
exit 1, rather than saying the id is unknown. Unlike a deletion, this is
asked only once the id is not found: the timeline reads a record more
leniently (one with no end state is shown, with its end state "not
recorded"), and a timeline built before the file was damaged still holds
the work block, so both are shown.

How this sits beside the planned `logs` command (Beads issue goodall-acp.5,
still a stub here): that command is to say what was recorded and whether
it is intact, reading only. This one says what happened, in order, and may
write the derived timeline file to do so. A work block is named the same
way in both, by its id.
"""

import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from goodall.attribution import timeline, timeline_active, timeline_gaps
from goodall.attribution.timeline_entries import (
    IN_LOG_DIRECTORY,
    KIND_ENTRY,
    KIND_UNFAMILIAR_ENTRY,
    SOURCE_ANTIGRAVITY,
    RawRecordPointer,
    TimelineEntry,
    TimelineWorkBlock,
    positions_are_lines,
)
from goodall.capture import records, work_blocks
from goodall.capture.annotate_command import CORRECTING_THE_RECORD
from goodall.capture.work_block_commands import (
    Clock,
    TimelineOutcome,
    describe_duration,
    describe_moment,
    find_eval_for_work_blocks,
)
from goodall.capture.work_block_records import Deleted, Unreadable, WorkBlockState, work_block_state
from goodall.core import exit_codes
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# The kinds left out unless --all is given.
BOOKKEEPING_KINDS = (KIND_ENTRY, KIND_UNFAMILIAR_ENTRY)


def is_a_listed_step(entry: TimelineEntry) -> bool:
    """True for an entry the setup page lists as a step, and a history export made from it keeps.

    Bookkeeping entries are left out, as `goodall timeline` leaves them out
    without `--all`, except Antigravity's: every step of an Antigravity
    conversation is one today, because goodall has no finer rule for them
    yet, and a person must be able to see that application's part of the day.
    """
    if entry.kind not in BOOKKEEPING_KINDS:
        return True
    return entry.source == SOURCE_ANTIGRAVITY


# What is shown for an entry no rule could give an actor.
UNKNOWN_ACTOR = "unknown"

# How many work block ids a failure lists when the one asked for is not there.
LISTED_WORK_BLOCKS_LIMIT = 5


def build_timeline(eval_reading: EvalForThisAccount, now: datetime) -> timeline.BuildResult:
    """Build this eval's timeline again, from its log directory and record repo (goodall.attribution.timeline).

    Called by `goodall timeline` and `goodall analyze`, and, through
    `build_timeline_and_gap_warnings`, once a work block has ended and its
    copies are made. Never raises for anything on the disk.
    """
    return timeline.build_timeline(
        eval_reading.local_settings.log_directory.path,
        eval_reading.local_settings.record_repo.path,
        now,
    )


def build_timeline_and_gap_warnings(
    eval_reading: EvalForThisAccount, now: datetime, ended_work_block_ids: Collection[str]
) -> TimelineOutcome:
    """The timeline builder the command line hands to goodall start, stop, pause, status and check-time-limit.

    Capture may not import this directory (AGENTS.md invariant 8), so it
    calls this through `TimelineBuilder`. A problem is a warning, never a
    failure: the timeline is derived, the raw records it is built from are
    untouched, and `goodall timeline --rebuild` builds it again.

    For each work block in `ended_work_block_ids`, the one the person has
    just ended or one goodall has just closed itself, it also gives the
    warnings goodall timeline would show of work its entries leave out
    (goodall.attribution.timeline_gaps), so a person hears of them at the
    end of a work block, not only when they read it later (goodall-ui7k,
    the project owner's choice of 2026-12-16). They are worked out by
    `gaps_in`, as goodall timeline does, so the two cannot disagree. A work
    block is found by its id in the timeline just built, never taken to be
    the newest: when the build failed, the timeline is the last good one,
    and no gap warning is given.
    """
    outcome = build_timeline_after_work_block(eval_reading, now, ended_work_block_ids)
    if not outcome.built:
        return outcome
    log_directory = eval_reading.local_settings.log_directory.path
    timeline_file = timeline.timeline_file_in(log_directory)
    try:
        ended_work_blocks = timeline.read_work_blocks(timeline_file)
        for work_block_id in ended_work_block_ids:
            work_block = find_work_block(ended_work_blocks, work_block_id)
            if work_block is None:
                continue
            entries = timeline.read_entries_overlapping(timeline_file, work_block.started_at, work_block.ended_at)
            outcome.warnings.extend(gaps_in(ended_work_block_shown(work_block), entries, log_directory))
    except sqlite3.Error:
        # The timeline was just built, so this is unlikely; goodall timeline reports it when the person reads it.
        return outcome
    return outcome


def build_timeline_after_work_block(
    eval_reading: EvalForThisAccount, now: datetime, ended_work_block_ids: Collection[str]
) -> TimelineOutcome:
    """The timeline builder for a command that ends a work block but does not tell a person of its gaps.

    Handed to goodall keep-recording, whose output nobody reads, and to
    teardown and sign-in, which the project owner chose to show none
    (goodall-ui7k). `ended_work_block_ids` is not used. goodall
    check-time-limit is handed `build_timeline_and_gap_warnings` instead:
    its warnings are held for the next command a person reads
    (goodall.capture.held_closings, goodall-bb6o).
    """
    build = build_timeline(eval_reading, now)
    warnings = []
    if build.problems:
        warnings.append(timeline.build_problems_failure(build))
    return TimelineOutcome(built=build.built, warnings=warnings)


@dataclass(frozen=True)
class ShownWorkBlock:
    """The work block being shown: an ended one from the timeline, or the one running now.

    `ended_at` and `end_state` are None while it runs. `shown_until_at` is
    the moment its entries go up to: when it ended, or, while it runs, when
    the command started. `raw_record` points at its record, or, while it
    runs, at its marker (goodall.capture.work_blocks).
    """

    id: str
    started_at: datetime
    ended_at: datetime | None
    end_state: str | None
    shown_until_at: datetime
    raw_record: RawRecordPointer

    @property
    def active(self) -> bool:
        return self.ended_at is None


def ended_work_block_shown(work_block: TimelineWorkBlock) -> ShownWorkBlock:
    """An ended work block from the timeline, as it is shown."""
    return ShownWorkBlock(
        id=work_block_id_of(work_block),
        started_at=work_block.started_at,
        ended_at=work_block.ended_at,
        end_state=work_block.end_state,
        shown_until_at=work_block.ended_at,
        raw_record=work_block.raw_record,
    )


def running_work_block_shown(
    running: work_blocks.RunningWorkBlock, log_directory: Path, now: datetime
) -> ShownWorkBlock:
    """The work block running now, as it is shown up to `now`."""
    marker = work_blocks.WorkBlockFiles(log_directory).marker
    return ShownWorkBlock(
        id=running.id,
        started_at=running.record.started_at,
        ended_at=None,
        end_state=None,
        shown_until_at=now,
        raw_record=RawRecordPointer(IN_LOG_DIRECTORY, PurePosixPath(marker.relative_to(log_directory).as_posix())),
    )


@dataclass(frozen=True)
class TimelineRequest:
    """What the person asked `goodall timeline` for."""

    work_block_id: str | None
    rebuild: bool
    show_all: bool
    show_pointers: bool
    as_json: bool


def run_timeline(terminal: Terminal, runner: Runner, clock: Clock, request: TimelineRequest) -> int:
    """Show one work block's entries in time order, and return the exit code."""
    # Read once: a work block still running is shown as it stood at this moment.
    now = clock()
    if request.work_block_id is not None and not records.RECORD_ID_PATTERN.fullmatch(request.work_block_id):
        return show_failures(terminal, request, [work_block_id_invalid_failure()], exit_codes.USAGE_ERROR)
    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        return show_failures(terminal, request, eval_reading, exit_codes.ERROR)
    log_directory = eval_reading.local_settings.log_directory.path
    running = work_blocks.active_work_block(log_directory, now)
    if running is not None and request.work_block_id in (None, running.id):
        return show_running_work_block(terminal, runner, request, eval_reading, running, now)
    forgotten = work_block_not_closed(log_directory, now)
    if forgotten is not None and request.work_block_id in (None, forgotten.id):
        return show_failures(terminal, request, [work_block_not_closed_failure(forgotten, now)], exit_codes.ERROR)
    timeline_file = timeline.timeline_file_in(log_directory)
    deleted = None
    state: WorkBlockState | None = None
    if request.work_block_id is not None:
        state = work_block_state(eval_reading.local_settings.record_repo.path, log_directory, request.work_block_id)
        if isinstance(state, Deleted):
            deleted = state.deleted
    warnings = []
    if request.rebuild or not timeline.is_current(timeline_file):
        build = build_timeline(eval_reading, now)
        if not build.built:
            return show_failures(terminal, request, [timeline.build_problems_failure(build)], exit_codes.ERROR)
        if build.problems:
            warnings.append(timeline.build_problems_failure(build))
    try:
        ended_work_blocks = timeline.read_work_blocks(timeline_file)
        if deleted is not None:
            failure = work_block_deleted_failure(deleted, work_blocks_not_deleted(ended_work_blocks, deleted.id))
            return show_failures(terminal, request, [failure], exit_codes.ERROR)
        # Asked only once the timeline does not hold the id, not up front as for a deleted work
        # block: the timeline reads a record more leniently than work_block_state does, and one
        # built before the file was damaged still holds the work block. Both of those are shown.
        # It comes before "no work block has ended", which is all an eval whose only record
        # cannot be read would otherwise be told.
        chosen = None
        if request.work_block_id is not None:
            chosen = find_work_block(ended_work_blocks, request.work_block_id)
            if chosen is None and isinstance(state, Unreadable):
                return show_failures(terminal, request, [work_block_unreadable_failure(state.path)], exit_codes.ERROR)
        if not ended_work_blocks:
            return show_failures(terminal, request, [no_work_block_failure()], exit_codes.ERROR)
        work_block = ended_work_blocks[-1]
        if request.work_block_id is not None:
            if chosen is None:
                return show_failures(
                    terminal, request, [work_block_unknown_failure(ended_work_blocks)], exit_codes.ERROR
                )
            work_block = chosen
        entries = timeline.read_entries_overlapping(timeline_file, work_block.started_at, work_block.ended_at)
        metadata = timeline.read_metadata(timeline_file)
    except sqlite3.Error:
        return show_failures(terminal, request, [timeline_unreadable_failure(timeline_file)], exit_codes.ERROR)
    shown_work_block = ended_work_block_shown(work_block)
    warnings.extend(gaps_in(shown_work_block, entries, log_directory))
    return show_entries(terminal, request, shown_work_block, entries, metadata, warnings)


def show_running_work_block(
    terminal: Terminal,
    runner: Runner,
    request: TimelineRequest,
    eval_reading: EvalForThisAccount,
    running: work_blocks.RunningWorkBlock,
    now: datetime,
) -> int:
    """Show the work block running now, as it stood at `now`, and return the exit code.

    `--rebuild` changes nothing here: this timeline is always built afresh.
    """
    built = timeline_active.build_active_timeline(runner, eval_reading, running, now)
    if isinstance(built, Failure):
        return show_failures(terminal, request, [built], exit_codes.ERROR)
    log_directory = eval_reading.local_settings.log_directory.path
    work_block = running_work_block_shown(running, log_directory, now)
    warnings = [*built.warnings, *gaps_in(work_block, built.entries, log_directory)]
    return show_entries(terminal, request, work_block, built.entries, built.metadata, warnings)


def gaps_in(work_block: ShownWorkBlock, entries: list[TimelineEntry], log_directory: Path) -> list[Failure]:
    """The warnings for work in the work block that its entries leave out (goodall.attribution.timeline_gaps)."""
    antigravity_conversations = work_blocks.read_antigravity_conversations(log_directory, work_block.id)
    return timeline_gaps.gap_warnings(
        entries, work_block.started_at, work_block.shown_until_at, len(antigravity_conversations)
    )


def show_entries(
    terminal: Terminal,
    request: TimelineRequest,
    work_block: ShownWorkBlock,
    entries: list[TimelineEntry],
    metadata: dict[str, str],
    warnings: list[Failure],
) -> int:
    """Show a work block and its entries, as text or as the JSON document, and return the exit code."""
    shown = []
    for entry in entries:
        if request.show_all or entry.kind not in BOOKKEEPING_KINDS:
            shown.append(entry)
    not_shown_count = len(entries) - len(shown)
    rule_versions = {}
    for name in timeline.VERSIONS:
        rule_versions[name] = metadata.get(name, "")
    if request.as_json:
        terminal.write_json(
            {
                "work_block": work_block_as_json(work_block),
                "entries": [entry_as_json(entry) for entry in shown],
                "entries_not_shown": not_shown_count,
                "rule_versions": rule_versions,
                "warnings": [warning.as_json() for warning in warnings],
                "failures": [],
            }
        )
        return exit_codes.SUCCESS
    show_work_block(terminal, request, work_block, shown, not_shown_count, rule_versions)
    terminal.show_warnings(warnings)
    return exit_codes.SUCCESS


def show_failures(terminal: Terminal, request: TimelineRequest, failures: list[Failure], exit_code: int) -> int:
    """Show why nothing can be shown, as text or as the JSON document, and return `exit_code`."""
    if request.as_json:
        terminal.write_json(
            {
                "work_block": None,
                "entries": [],
                "entries_not_shown": 0,
                "rule_versions": {},
                "warnings": [],
                "failures": [failure.as_json() for failure in failures],
            }
        )
    else:
        terminal.show_failures(failures)
    return exit_code


def work_block_id_of(work_block: TimelineWorkBlock) -> str:
    """A work block's id: the name of its record's file, which is all the timeline keeps of it."""
    return work_block.raw_record.path.stem


def find_work_block(work_blocks: list[TimelineWorkBlock], work_block_id: str) -> TimelineWorkBlock | None:
    """The work block with this id, or None when the timeline has none."""
    for work_block in work_blocks:
        if work_block_id_of(work_block) == work_block_id:
            return work_block
    return None


def show_work_block(
    terminal: Terminal,
    request: TimelineRequest,
    work_block: ShownWorkBlock,
    shown: list[TimelineEntry],
    not_shown_count: int,
    rule_versions: dict[str, str],
) -> None:
    """Write the work block's facts, then one row for each entry, then what the rows leave out."""
    started = describe_moment(work_block.started_at)
    until = describe_moment(work_block.shown_until_at)
    duration = describe_duration(work_block.shown_until_at - work_block.started_at)
    if work_block.active:
        ran = f"{started}, and still running; shown up to {until} ({duration} so far)"
        end_state = "still running"
    else:
        ran = f"{started} to {until} ({duration})"
        end_state = work_block.end_state or "not recorded"
    terminal.show_facts(
        [
            ("Work block", work_block.id),
            ("Ran", ran),
            ("End state", end_state),
            ("Entries", str(len(shown))),
            (
                "Rules",
                f"timeline {rule_versions['timeline_rules_version']}, actor labels "
                f"{rule_versions['actor_label_rules_version']}, human actions "
                f"{rule_versions['human_action_rules_version']}, ActivityWatch "
                f"{rule_versions['activitywatch_rules_version']}",
            ),
        ]
    )
    column_names = ["Time", "Who", "What", "From"]
    if request.show_pointers:
        column_names.append("Raw record")
    rows = []
    for entry in shown:
        row = [
            entry.started_at.astimezone().strftime("%H:%M:%S"),
            entry.actor or UNKNOWN_ACTOR,
            describe_what(entry),
            entry.source_application or entry.source,
        ]
        if request.show_pointers:
            row.append(describe_pointer(entry))
        rows.append(row)
    if rows:
        terminal.show_rows(column_names, rows)
    closing = []
    if work_block.active:
        closing.append(
            f"This work block is still running, so this is how it stood at {until}, when you asked. Nothing about "
            "it was changed; run goodall timeline again to see it as it stands then."
        )
    if not_shown_count == 1:
        closing.append("1 bookkeeping entry is not shown; add --all to see it.")
    elif not_shown_count > 1:
        closing.append(f"{not_shown_count} bookkeeping entries are not shown; add --all to see them.")
    closing.append(
        "Times are this Mac's local time. The timeline holds no prompts, replies, window titles or page "
        "addresses: those stay in the raw records."
    )
    if not request.show_pointers:
        closing.append("Add --pointers to see where each entry is in a raw record.")
    elif work_block.active:
        closing.append(
            "While a work block runs, its copies are not made yet: an agent session's entry will be at the place "
            "shown once the work block ends, and an ActivityWatch entry's place will change then."
        )
    terminal.show_paragraph(" ".join(closing))
    terminal.show_paragraph(CORRECTING_THE_RECORD)


def describe_what(entry: TimelineEntry) -> str:
    """What an entry was, in the timeline's own words: its kind, then whatever the kind adds, then how long."""
    words = [entry.kind]
    if entry.kind in BOOKKEEPING_KINDS and entry.line_type is not None:
        words.append(entry.line_type)
    for value in [entry.tool, entry.application, entry.outcome, entry.purpose]:
        if value is not None:
            words.append(value)
    if entry.memory_access is not None:
        # `memory_read` rather than `read`, which beside a tool's name would not say what was read.
        words.append(f"memory_{entry.memory_access}")
    if entry.in_subagent:
        words.append("in_subagent")
    if entry.duration_seconds is not None:
        words.append(f"({describe_seconds(entry.duration_seconds)})")
    return " ".join(words)


def describe_seconds(seconds: float) -> str:
    """A length of time to the second, for a person: `2 min 5 s`, `1 h 0 min 30 s`, `30 s`."""
    whole_seconds = round(seconds)
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, seconds_left = divmod(remainder, 60)
    parts = []
    if hours > 0:
        parts.append(f"{hours} h")
    if minutes > 0 or (hours > 0 and seconds_left > 0):
        parts.append(f"{minutes} min")
    if seconds_left > 0 or not parts:
        parts.append(f"{seconds_left} s")
    return " ".join(parts)


def describe_pointer(entry: TimelineEntry) -> str:
    """Where an entry is in a raw record: which folder, the path inside it, the line or the event, and the block."""
    pointer = f"{entry.raw_record.kept_in}: {entry.raw_record.path}"
    if entry.position is None:
        return pointer
    if positions_are_lines(entry.raw_record.path):
        pointer = f"{pointer}, line {entry.position}"
    else:
        pointer = f"{pointer}, event {entry.position}"
    if entry.content_block is not None:
        pointer = f"{pointer}, content block {entry.content_block}"
    if entry.memory_before is not None:
        pointer = f"{pointer}; memory before it: {entry.memory_before.kept_in}: {entry.memory_before.path}"
    return pointer


def work_block_as_json(work_block: ShownWorkBlock) -> dict[str, object]:
    """One work block for the JSON document. `ended_at` and `end_state` are None while it runs."""
    ended_at = None
    if work_block.ended_at is not None:
        ended_at = timeline.format_time(work_block.ended_at)
    return {
        "id": work_block.id,
        "active": work_block.active,
        "started_at": timeline.format_time(work_block.started_at),
        "ended_at": ended_at,
        "end_state": work_block.end_state,
        "shown_until_at": timeline.format_time(work_block.shown_until_at),
        "raw_record": {"kept_in": work_block.raw_record.kept_in, "path": str(work_block.raw_record.path)},
    }


def entry_as_json(entry: TimelineEntry) -> dict[str, object]:
    """One entry for the JSON document, with every column the timeline holds for it.

    `raw_record` and `kind` together are the entry's event address
    (ADR 0026), the one way to point at it that lasts from build to build.
    `address` repeats them as one object with exactly the keys
    `goodall mistake change --origin` takes, so a person can paste it there
    as it is instead of putting the address together by hand.
    `work_block_id` is the id of the work block a session goodall started
    is about, the name of that work block's record, and None for every
    other entry. `briefed_work_block_ids` and `quoted_mistakes` are what an
    agent briefing quoted, each named by its record's id, and empty for
    every other entry. `memory_before` is, for a tool call that changed the
    agent's memory, where Claude Code's backup of the memory file from just
    before is kept (`kept_in` and `path`, which `goodall logs --raw` takes),
    and None for every other entry and when no backup was copied.
    """
    about_work_block_id = None
    if entry.work_block is not None:
        about_work_block_id = entry.work_block.path.stem
    briefed_work_block_ids = []
    for briefed_work_block in entry.briefed_work_blocks:
        briefed_work_block_ids.append(briefed_work_block.path.stem)
    quoted_mistakes = []
    for quoted in entry.quoted_mistakes:
        quoted_mistakes.append({"mistake_id": quoted.mistake.path.stem, "version": quoted.version})
    memory_before = None
    if entry.memory_before is not None:
        memory_before = {"kept_in": entry.memory_before.kept_in, "path": str(entry.memory_before.path)}
    raw_record = {
        "kept_in": entry.raw_record.kept_in,
        "path": str(entry.raw_record.path),
        "position": entry.position,
        "content_block": entry.content_block,
    }
    return {
        "started_at": timeline.format_time(entry.started_at),
        "duration_seconds": entry.duration_seconds,
        "source": entry.source,
        "source_application": entry.source_application,
        "actor": entry.actor,
        "kind": entry.kind,
        "line_type": entry.line_type,
        "label_rule": entry.label_rule,
        "tool": entry.tool,
        "application": entry.application,
        "category": entry.category,
        "outcome": entry.outcome,
        "memory_access": entry.memory_access,
        "in_subagent": entry.in_subagent,
        "purpose": entry.purpose,
        "model": entry.model,
        "work_block_id": about_work_block_id,
        "briefed_work_block_ids": briefed_work_block_ids,
        "quoted_mistakes": quoted_mistakes,
        "memory_before": memory_before,
        "raw_record": raw_record,
        "address": {**raw_record, "kind": entry.kind},
    }


def work_block_not_closed(log_directory: Path, now: datetime) -> work_blocks.RunningWorkBlock | None:
    """The work block nobody stopped, whose marker is still in place, or None when there is none.

    Such a work block is no longer running (work_blocks.IDLE_LIMIT), and has
    not ended either: only goodall start, stop or status close it, and only
    then are its copies made and its timeline built. Showing the last ended
    work block in its place, or calling its id unknown, would mislead.
    """
    marker = work_blocks.read_marker(log_directory)
    if isinstance(marker, work_blocks.RunningWorkBlock) and marker.is_over(now):
        return marker
    return None


def work_block_not_closed_failure(forgotten: work_blocks.RunningWorkBlock, now: datetime) -> Failure:
    """The failure for a work block nobody stopped, which goodall status closes before it can be shown.

    It was left idle, or it has reached its time limit (goodall-fs9.30); the
    two are said differently, because only the first means nobody worked.
    """
    what_happened = (
        f"Work block {forgotten.id} was left running: nobody has worked in it since "
        f"{describe_moment(forgotten.last_heartbeat_at)}, and it has not been closed yet, so it is not shown."
    )
    why = (
        "A work block with no activity for longer than "
        f"{describe_idle_limit()} stops recording, and is closed at its last activity by the next goodall "
        "status, start or stop. Its copies are made and its timeline built then."
    )
    self_ending = forgotten.self_ending(now)
    if self_ending is not None and self_ending.end_state == records.TIMED_OUT_END_STATE:
        what_happened = (
            f"Work block {forgotten.id} reached its time limit at {describe_moment(self_ending.ended_at)}, and has "
            "not been "
            "ended yet, so it is not shown."
        )
        why = (
            "A work block stops recording at its time limit, and is ended at its deadline by the next goodall "
            "status, start or stop. Its copies are made and its timeline built then."
        )
    return Failure(
        kind="timeline_work_block_not_closed",
        what_happened=what_happened,
        why=why,
        what_to_do_next="Run goodall status, which closes it, then goodall timeline.",
        commands_to_try=("goodall status", "goodall timeline"),
    )


def describe_idle_limit() -> str:
    """work_blocks.IDLE_LIMIT in words, such as "3 hours"."""
    hours = int(work_blocks.IDLE_LIMIT.total_seconds() // 3600)
    if hours == 1:
        return "1 hour"
    return f"{hours} hours"


def no_work_block_failure() -> Failure:
    """The failure for a timeline with no ended work block in it."""
    return Failure(
        kind="timeline_has_no_work_block",
        what_happened="No work block is running or has ended yet, so there is nothing to show.",
        why="goodall timeline shows one work block at a time: the one running, or one that has ended.",
        what_to_do_next="To begin a work block, run goodall start.",
        commands_to_try=("goodall start",),
    )


def work_block_unknown_failure(work_blocks: list[TimelineWorkBlock]) -> Failure:
    """The failure for an id that is not an ended work block in the timeline. The id given is not repeated back."""
    latest_ids = []
    for work_block in work_blocks[-LISTED_WORK_BLOCKS_LIMIT:]:
        latest_ids.append(work_block_id_of(work_block))
    return Failure(
        kind="work_block_not_in_timeline",
        what_happened="The id given is not the id of the running work block or of an ended one in the timeline.",
        why=(
            "A work block's id is shown by goodall stop and goodall timeline, and is the name of its file in the "
            "record repo's work-blocks folder."
        ),
        what_to_do_next=(
            f"Use one of the latest: {', '.join(latest_ids)}; or leave the id out to see the last one. If the "
            "work block ended a moment ago, run goodall timeline --rebuild first."
        ),
        commands_to_try=(f"goodall timeline {latest_ids[-1]}",),
    )


def work_block_unreadable_failure(record_file: Path) -> Failure:
    """The failure for an id not in the timeline whose record file is there but cannot be read as a record.

    `record_file` may be in the record repo or still waiting in the log
    directory, so what to do next says what to do in either place.
    """
    return Failure(
        kind="timeline_work_block_unreadable",
        what_happened=f"Goodall could not read the work block record {record_file}, so there is nothing to show.",
        why="The timeline is built from the work blocks' records, and a record goodall cannot read is left out.",
        what_to_do_next=(
            "Look at the file. If it is in the record repo, git log -p shows how it changed, and git restore can "
            "put back the last committed version. Then build the timeline again with goodall timeline --rebuild."
        ),
        commands_to_try=(f"goodall timeline --rebuild {record_file.stem}",),
    )


def work_blocks_not_deleted(work_blocks: list[TimelineWorkBlock], deleted_id: str) -> list[TimelineWorkBlock]:
    """The timeline's work blocks without the deleted one, which only a timeline from before the deletion holds."""
    kept = []
    for work_block in work_blocks:
        if work_block_id_of(work_block) != deleted_id:
            kept.append(work_block)
    return kept


def work_block_deleted_failure(deleted: records.DeletedWorkBlock, work_blocks: list[TimelineWorkBlock]) -> Failure:
    """The failure for the id of a deleted work block. The id is repeated back: it is a file's name in the record repo.

    `work_blocks` are the ended work blocks the timeline does hold; the
    last one is offered as the command to try, when there is one.
    """
    what_to_do_next = "Nothing needs doing. No other work block has ended yet, so there is none to show."
    commands_to_try: tuple[str, ...] = ()
    if work_blocks:
        what_to_do_next = (
            "Nothing needs doing. To see another work block, give its id, or leave the id out to see the last one "
            "that ended."
        )
        commands_to_try = (f"goodall timeline {work_block_id_of(work_blocks[-1])}",)
    return Failure(
        kind="timeline_work_block_deleted",
        what_happened=(
            f"What work block {deleted.id} recorded was deleted, on {describe_moment(deleted.deleted_at)}, so "
            "there is nothing of it to show."
        ),
        why=(
            "goodall delete deleted its transcripts and telemetry, and its record in the record repo now says "
            "only that a work block was deleted, and when. The timeline is built from those, so it no longer "
            "holds the work block."
        ),
        what_to_do_next=what_to_do_next,
        commands_to_try=commands_to_try,
    )


def work_block_id_invalid_failure() -> Failure:
    """The failure for something given as a work block id that is not shaped like one. It is not repeated back."""
    return Failure(
        kind="timeline_work_block_invalid",
        what_happened="The id given is not a work block id, so nothing was shown.",
        why=(
            f"A work block id looks like {records.EXAMPLE_RECORD_ID}: the UTC time it started, the contributor id "
            "and eight random characters. It is the name of the work block's record file, without .json."
        ),
        what_to_do_next=(
            "Copy the id from what goodall stop showed, or leave it out: goodall timeline then shows the last "
            "work block that ended."
        ),
        commands_to_try=("goodall timeline",),
    )


def timeline_unreadable_failure(timeline_file: Path) -> Failure:
    """The failure for a timeline file SQLite cannot read."""
    return Failure(
        kind="timeline_unreadable",
        what_happened=f"The timeline, {timeline_file}, could not be read.",
        why="It is worked out from the raw records, which are untouched, so it can be built again at any time.",
        what_to_do_next="Run goodall timeline --rebuild.",
        commands_to_try=("goodall timeline --rebuild",),
    )

"""Working out what one work block captured, and deleting it: the engine behind `goodall delete`.

A person may delete what one work block captured (ADR 0021). goodall.capture.delete_command
reads what was typed, says what would happen and what did; this module
decides which files are that work block's (`plan_deletion`) and deletes
them (`carry_out`). Nothing here prints.

Deleting removes whole files and folders and never edits one, so the raw
records that remain are still verbatim (ADR 0003). Per kind of record,
what belongs to the work block, and how goodall can tell:

- Agent sessions. Their copies are tied to no work block on disk: an
  agent session belongs to a work block when one of its records carries a
  time inside it (ADR 0019). So goodall reads the copies in the log
  directory the way it read the originals, and takes each one with a record
  inside the work block, together with every Claude session the work
  block's own record lists and, when its copy is still waiting, every agent
  session in the application with a record inside it. Each is deleted whole
  (its transcript, its folder, its file-edit backups, earlier copies kept
  aside), even when it also has records inside other work blocks: those are
  named, because a transcript is never cut. Each is also put on the list of
  agent sessions never to be copied again (goodall.capture.agent_session_copies),
  because the application still holds it and goodall never touches the
  application's own files. A session goodall started itself is never one
  of them: it is found as the next point says.
- Sessions goodall started (goodall.capture.goodall_started_sessions),
  such as a summary of a work block. Two reasons make one this work
  block's. It is about the work block: goodall's record of each names the
  work block it is about, so every record is read. Or the person went on
  to work in it during the work block, which the work block's record says
  by listing it among its Claude sessions: goodall's own run leaves no
  heartbeat, so only a person's work there puts it on that list, and the
  work block's copying copied it for the same reason
  (goodall.capture.agent_session_copies). One that only ran inside the work
  block, as goodall's own run about another work block or about none, is
  left: it is not the person's work. Like any agent session, one taken is
  deleted whole, and every other work block whose record lists it, because
  the person worked in it there too, is named as having lost a transcript.
  Each loses every copy in `goodall-started-session-copies/`, earlier
  copies kept aside included, and its note that it is still to be copied,
  and is put on the never-copy list like the agent sessions above, so a
  note the hook puts back while it still runs is used up without copying
  anything, and a later work block the person resumes it in does not copy
  it back. Its
  record stays (the owner may reverse this): without it a session still
  running would no longer be known as goodall's, so its next prompt would
  be refused, or leave heartbeats and be taken for the person's work, and
  a work block's copying, which reads the records to leave goodall's
  sessions out, would copy it into `transcripts/`.
- Telemetry: the whole folder `telemetry/<work block id>/`, which only that
  work block's receiver wrote to, its receipt log included.
- Heartbeats, and goodall's own bookkeeping about the work block: its file
  in `work-blocks/heartbeats/`, `receivers/`, `receiver-down/`, and its
  note in `transcript-sync/work-blocks-to-copy/`. All are named after its id.
  So is the pause (`work-blocks/pause.json`, `goodall pause`), but only
  when it names this work block: it says which work block was paused, on
  which workstream and when, and would otherwise make the next work block
  say it continues one the person asked to have forgotten. A pause that
  names another work block is left. The pause also told the prompt gate
  that the person chose to stop recording (goodall-t2b1), so a stop file,
  which names no work block, is left in its place and prompts still go
  through.
- The Scout export in the log directory, which is derived from every
  transcript, so it is deleted whole (only when goodall made it), to be
  rebuilt with `goodall export scout`. The redacted Scout export beside it
  (`goodall export scout --redact`) holds the same transcripts with some
  text replaced, so it goes the same way.
- The timeline in the log directory (`timeline/`, goodall.core.derived_folders), which
  is derived from every transcript too: it holds the work block's row, its
  entries, and a pointer naming each transcript. It is deleted whole, to be
  built again without the work block by `goodall timeline` or the next
  `goodall stop`. The work block page (`goodall summary`) is kept inside it
  (goodall.core.derived_folders), so the prompts and replies it holds go too.
- Each factual analysis layer's database (ADR 0026): the file
  `analyses/<name>/<name>.sqlite3` in the log directory, and any
  temporary file an interrupted build left beside it (its name starts with
  `.<name>.sqlite3.`). A factual layer is derived from every transcript
  and rebuilt whole on every run, so it is deleted whole, to be built again
  with `goodall analyze <name>`; deleting the database removes every row
  in it that pointed into the deleted records. Capture may not import
  goodall.analysis (AGENTS.md invariant 8), so the layers are found by
  walking `analyses/` (the name is in goodall.core.derived_folders), not by
  reading the list of layers: a `<name>.sqlite3` directly in its layer's
  folder is factual output.
- Each run of a judgmental analysis layer that is about this work block: a
  folder inside `analyses/<name>/` whose database, `<name>.sqlite3`, has
  this work block's id under the key `work_block_id` in its `metadata`
  table. The model-written work block summary
  (goodall.analysis.model_written_summary) keeps its runs this way, each
  about exactly one work block, holding what a model wrote about it. A run
  is kept because it cannot be built again (ADR 0026), but ADR 0021 has
  `goodall delete` remove what is derived from a deleted work block whole
  and never edit it, and ADR 0026 has it remove kept runs' rows that point
  into deleted records: a run about only this work block is all such rows,
  so the whole run folder goes, an interrupted one (its name starts with a
  dot) too, and nothing about it can be built again.
- In the record repo: the work block's record is replaced by a deleted work
  block (goodall.capture.records), and its work block fixes are removed in the
  same commit (goodall.capture.record_repo). Notes that name it (and journal
  entries and interventions written before notes existed) are the person's
  own writing, not captured data, and are left. So are the marked mistakes
  that name it, and every agent briefing record that quotes them (its
  `work_block_ids` names this work block), since a briefing records what an
  agent was told (ADR 0039); each kind is named with a next step.
  So is the record of a work block that names this one in
  `continues_work_block_id`: records are never rewritten, and the deleted work
  block keeps the id, so that pointer still names a file. The deleted work
  block itself carries neither `account_mode` nor `continues_work_block_id`.

None of this depends on the account mode (ADR 0021): a work block's files
are found the same way in dedicated and in mixed account mode. Only
ActivityWatch's copies differ, as said next.

What is left in place, and said so with a next step, because goodall
cannot tell which part of it is this work block's without cutting a raw
record: copies of Claude Code's prompt history and of project memory that
goodall made before 2026-12-04, when it stopped copying what several agent
sessions share (ADR 0034), and ActivityWatch's copies an older goodall made
in dedicated account mode before 2026-12-15, each of which covers the
stretch between two copies whatever work blocks fell in it; only those
taken after this work block began are named. Every copy since is of one
work block's time and nothing else, in either account mode (goodall-g2g;
ADR 0016 amended 2026-12-15, ADR 0021 amended 2026-12-12), so this work
block's own copy, and its note, are deleted with it
(goodall.capture.activitywatch_copies.work_block_copy_places).
Every other run of a judgmental analysis layer, one about no one work
block or about another, is left in place too, and said so: it may hold rows
about this work block among others, and taking those out of a kept run is
not built yet (Beads issue goodall-acp.10.3, "goodall delete removes
analysis layer rows that point into deleted raw records").

Decisions a reader would otherwise reverse-engineer:

- Planning only reads. Anything it cannot read becomes a problem, and then
  nothing is deleted: a deletion that guessed could miss a transcript.
- The raw records go first and the record repo last, because the replaced
  record no longer says when the work block ran. A deletion stopped
  half-way is finished by running the same command again, which can still
  read the times; once the replacement is written there is nothing left.
- The copying lock is held while agent sessions are deleted, so a `goodall
  status` in another terminal can never copy one back in the middle.
- A run's database that cannot be read is a problem, like any other
  record, though it may well be about another work block: goodall cannot
  tell, and a summary of this work block left behind is what the person
  asked to have forgotten. A run folder with no database (one interrupted
  before its database was made) holds nothing about any work block, and is
  left. The database is opened read-only.
- The timeline is deleted, not built again here. Deleting is what this
  module does to every other kind, it cannot fail half-way through reading
  every transcript, and it needs nothing `goodall delete` does not already
  have. Goodall builds a missing timeline by itself the next time it is
  asked for one (goodall.attribution.timeline.is_current, which capture does not import), so nothing is lost. A
  timeline built again while the deletion was under way could still hold
  the work block; the commands that take a work block's id ask
  goodall.capture.work_block_records.work_block_state first, so they never
  show it.
"""

import dataclasses
import os
import shutil
import sqlite3
import stat
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture import (
    activitywatch_copies,
    agent_session_copies,
    goodall_started_sessions,
    records,
    telemetry_capture,
    work_blocks,
)
from goodall.capture.activitywatch_copies import COPIES_FOLDER_NAME as ACTIVITYWATCH_COPIES_FOLDER_NAME
from goodall.capture.claude_family import APP_FAMILY as CLAUDE_APP_FAMILY
from goodall.capture.claude_family import copied_places, earlier_shared_copies
from goodall.capture.record_repo import RecordWriteOutcome, replace_with_deleted_work_block
from goodall.capture.source_applications import AgentSession, AppFamily
from goodall.capture.verbatim_copies import LinkedFolder, describe_error, held_lock, linked_folder_above
from goodall.capture.work_block_records import Recorded, Waiting
from goodall.core.derived_folders import (
    ANALYSES_FOLDER_NAME,
    DEFAULT_EXPORT_FOLDER,
    DEFAULT_REDACTED_EXPORT_FOLDER,
    EXPORT_MARKER_FILE_NAME,
    TIMELINE_FOLDER_NAME,
)
from goodall.core.runner import Runner
from goodall.core.terminal import Failure

# The kinds of thing deleted, each a fixed word for `--json`, with how a
# person reads it.
AGENT_SESSION_COPIES = "agent_session_copies"
GOODALL_STARTED_SESSION_COPIES = "goodall_started_session_copies"
TELEMETRY = "telemetry"
HEARTBEATS = "heartbeats"
BOOKKEEPING = "bookkeeping"
SCOUT_EXPORT = "scout_export"
REDACTED_SCOUT_EXPORT = "redacted_scout_export"
TIMELINE = "timeline"
ANALYSIS_LAYERS = "analysis_layers"
JUDGMENTAL_ANALYSIS_RUNS = "judgmental_analysis_runs"
WORK_BLOCK_FIXES = "work_block_fixes"
ACTIVITYWATCH_WORK_BLOCK_COPY = "activitywatch_work_block_copy"
KIND_LABELS = {
    AGENT_SESSION_COPIES: "Agent sessions",
    GOODALL_STARTED_SESSION_COPIES: "Sessions goodall started",
    TELEMETRY: "Telemetry",
    ACTIVITYWATCH_WORK_BLOCK_COPY: "ActivityWatch copy",
    HEARTBEATS: "Heartbeats",
    BOOKKEEPING: "Bookkeeping",
    SCOUT_EXPORT: "Scout export",
    REDACTED_SCOUT_EXPORT: "Redacted Scout export",
    TIMELINE: "Timeline",
    ANALYSIS_LAYERS: "Analysis layers",
    JUDGMENTAL_ANALYSIS_RUNS: "Judgmental analysis runs",
    WORK_BLOCK_FIXES: "Work block fixes",
}

# The kinds that are derived from every raw record, so are deleted whole,
# each with the command that builds it again from the raw records left.
# The analysis layers' command takes each layer's name, which the text
# output fills in (DeletionPlan.analysis_layer_names).
REBUILD_COMMANDS = {
    SCOUT_EXPORT: "goodall export scout",
    REDACTED_SCOUT_EXPORT: "goodall export scout --redact",
    TIMELINE: "goodall timeline",
    ANALYSIS_LAYERS: "goodall analyze <name>",
}


@dataclass(frozen=True)
class WorkBlockToDelete:
    """The work block being deleted, as its record gives it.

    `record_file` is its record in the record repo, or None when the record
    is still waiting in the log directory, in `waiting_file`.
    """

    record: records.WorkBlockRecord
    record_file: Path | None
    waiting_file: Path | None

    @property
    def id(self) -> str:
        return self.record.id


@dataclass(frozen=True)
class AgentSessionToDelete:
    """One agent session of the work block: its family, its id, and its copies in the log directory (maybe none)."""

    app_family: AppFamily
    id: str
    places: list[Path]


@dataclass(frozen=True)
class KindToDelete:
    """The files and folders of one kind to delete, and how many files they hold."""

    kind: str
    places: list[Path]
    file_count: int


@dataclass
class DeletionPlan:
    """Everything `goodall delete` would delete for one work block, and what it would leave and why.

    `problems` holds a plain sentence for each thing goodall could not
    read while planning; while there is one, nothing is deleted.

    `analysis_layer_names` names the factual analysis layers whose files
    are in the `analysis_layers` kind, so a person is told which to build
    again; `judgmental_runs_left` counts the runs of each judgmental layer
    that are left in place, those not about this work block alone.
    """

    work_block: WorkBlockToDelete
    agent_sessions: list[AgentSessionToDelete] = field(default_factory=list)
    goodall_started_sessions: list[AgentSessionToDelete] = field(default_factory=list)
    kinds: list[KindToDelete] = field(default_factory=list)
    fix_files: list[Path] = field(default_factory=list)
    other_work_block_ids_that_lost_transcripts: list[str] = field(default_factory=list)
    analysis_layer_names: list[str] = field(default_factory=list)
    judgmental_runs_left: dict[str, int] = field(default_factory=dict)
    left_in_place: list[Failure] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Finding the work block


def work_block_to_delete(state: Recorded | Waiting) -> WorkBlockToDelete:
    """The work block to delete, from its record in the record repo or the one still waiting in the log directory.

    Which of the two it is comes from goodall.capture.work_block_records.work_block_state,
    the one rule every command that takes a work block's id follows.
    """
    if isinstance(state, Recorded):
        return WorkBlockToDelete(state.record, state.path, None)
    return WorkBlockToDelete(state.record, None, state.path)


def is_active(log_directory: Path, work_block_id: str) -> bool:
    """True while the marker names this work block, even one nobody has stopped: it may still be recording."""
    marker = work_blocks.read_marker(log_directory)
    if isinstance(marker, work_blocks.RunningWorkBlock):
        return marker.id == work_block_id
    if isinstance(marker, work_blocks.DamagedMarker):
        return marker.values.get("id") == work_block_id
    return False


# ---------------------------------------------------------------------------
# Planning: what belongs to the work block


def plan_deletion(record_repo: Path, log_directory: Path, work_block: WorkBlockToDelete, now: datetime) -> DeletionPlan:
    """Work out, reading only, every file of the work block's to delete and what is left in place."""
    plan = DeletionPlan(work_block=work_block)
    other_work_blocks = other_ended_work_blocks(record_repo, log_directory, work_block.id, now)
    plan_agent_sessions(plan, log_directory, other_work_blocks)
    session_places = []
    for agent_session in plan.agent_sessions:
        session_places.extend(agent_session.places)
    add_kind(plan, AGENT_SESSION_COPIES, session_places)
    plan_goodall_started_sessions(plan, log_directory, other_work_blocks)
    goodall_started_places = []
    for agent_session in plan.goodall_started_sessions:
        goodall_started_places.extend(agent_session.places)
    add_kind(plan, GOODALL_STARTED_SESSION_COPIES, goodall_started_places)

    telemetry_files = telemetry_capture.TelemetryFiles(log_directory, work_block.id)
    add_kind(plan, TELEMETRY, [telemetry_files.telemetry_directory])
    add_kind(
        plan, ACTIVITYWATCH_WORK_BLOCK_COPY, activitywatch_copies.work_block_copy_places(log_directory, work_block.id)
    )
    work_block_files = work_blocks.WorkBlockFiles(log_directory)
    add_kind(
        plan,
        HEARTBEATS,
        [work_block_files.heartbeat_file(work_block.id), work_block_files.time_limit_extensions_file(work_block.id)],
    )
    bookkeeping = [
        telemetry_files.receiver_record,
        telemetry_files.receiver_down_notes,
        agent_session_copies.note_file(log_directory, work_block.id),
    ]
    for agent_session in plan.goodall_started_sessions:
        bookkeeping.append(goodall_started_sessions.to_copy_note(log_directory, agent_session.id))
    pause = work_blocks.read_pause(log_directory)
    if pause is not None and pause.work_block_id == work_block.id:
        # The pause names this work block. A pause for another work block,
        # or one goodall cannot read, is not this work block's and stays.
        bookkeeping.append(work_blocks.WorkBlockFiles(log_directory).pause)
    add_kind(plan, BOOKKEEPING, bookkeeping)
    scout_export = log_directory / DEFAULT_EXPORT_FOLDER
    if (scout_export / EXPORT_MARKER_FILE_NAME).is_file():
        add_kind(plan, SCOUT_EXPORT, [scout_export])
    redacted_scout_export = log_directory / DEFAULT_REDACTED_EXPORT_FOLDER
    if (redacted_scout_export / EXPORT_MARKER_FILE_NAME).is_file():
        add_kind(plan, REDACTED_SCOUT_EXPORT, [redacted_scout_export])
    # The folder is goodall's own, so it goes whole: the timeline file and
    # anything a build that was interrupted left beside it.
    add_kind(plan, TIMELINE, [log_directory / TIMELINE_FOLDER_NAME])
    analysis_layer_files = find_analysis_layer_files(log_directory, work_block.id)
    plan.problems.extend(analysis_layer_files.problems)
    add_kind(plan, ANALYSIS_LAYERS, analysis_layer_files.places)
    add_kind(plan, JUDGMENTAL_ANALYSIS_RUNS, analysis_layer_files.judgmental_runs_to_delete)
    plan.analysis_layer_names = analysis_layer_files.layer_names
    plan.judgmental_runs_left = analysis_layer_files.judgmental_runs

    plan.fix_files = fix_files_of(record_repo, work_block.id)
    if plan.fix_files:
        plan.kinds.append(KindToDelete(WORK_BLOCK_FIXES, plan.fix_files, len(plan.fix_files)))

    plan.problems.extend(linked_folder_problems(plan, log_directory))
    plan.left_in_place.extend(what_is_left_in_place(plan, record_repo, log_directory))
    return plan


def linked_folder_problems(plan: DeletionPlan, log_directory: Path) -> list[str]:
    """A problem for each folder in the log directory that is a symbolic link where deleting would look or go.

    Deleting through a link would remove files wherever it leads, so the
    whole deletion stops instead (goodall.capture.verbatim_copies.LinkedFolder).
    An app family's copies folder is checked even when nothing below it is
    to be deleted, because its copies are never listed through a link: the
    agent sessions there would be left behind without a word. Each link is
    named once, however many places lie below it.
    """
    linked_folders: list[Path] = []
    for app_family in agent_session_copies.APP_FAMILIES:
        for copies_folder_name in app_family.copies_folder_names:
            copies_folder = log_directory / copies_folder_name
            if copies_folder.is_symlink():
                linked_folders.append(copies_folder)
    for kind in plan.kinds:
        for place in kind.places:
            linked_folder = linked_folder_above(log_directory, place)
            if linked_folder is not None and linked_folder not in linked_folders:
                linked_folders.append(linked_folder)
    problems = []
    for linked_folder in linked_folders:
        problems.append(f"{describe_error(LinkedFolder(linked_folder))}.")
    return problems


def plan_agent_sessions(
    plan: DeletionPlan, log_directory: Path, other_work_blocks: list[records.WorkBlockRecord]
) -> None:
    """Find the work block's agent sessions, their copies, and the other work blocks that share them.

    A fork a person made of a session goodall started has no record of
    goodall's, so it is found here as the person's, but copying kept it
    apart with goodall's sessions (agent_session_copies.is_fork_of_goodall_started_session).
    So the copies kept apart are searched too, for any session no record
    names, and its places there are deleted with the rest.
    """
    record = plan.work_block.record
    assert record.ended_at is not None
    copy_still_waiting = agent_session_copies.note_file(log_directory, record.id).exists()
    # Goodall's own sessions are never found here, whenever they ran: a
    # summary of another work block may have run inside this one, and their
    # copies are not where the others' are. Those about this work block,
    # and those the person worked in during it, which its record lists
    # like any other, are found by plan_goodall_started_sessions.
    goodall_started: set[str] = set()
    try:
        for session in goodall_started_sessions.read_goodall_started_sessions(log_directory):
            goodall_started.add(session.agent_session_id)
    except OSError:
        # Not named here: plan_goodall_started_sessions lists the same folder
        # and names it as a problem, so the person reads it once. Nothing is
        # deleted while that problem stands, so a session of goodall's that
        # this set misses is never deleted as the person's.
        pass
    apart_root = log_directory / goodall_started_sessions.COPIES_FOLDER_NAME
    found_by_family: dict[str, dict[str, AgentSession | None]] = {}
    for app_family in agent_session_copies.APP_FAMILIES:
        found: dict[str, AgentSession | None] = {}
        copied = app_family.find_copied_agent_sessions(log_directory)
        plan.problems.extend(copied.problems)
        add_sessions_inside(plan, app_family, copied.agent_sessions, record, found)
        copied_apart = app_family.find_copied_agent_sessions(apart_root)
        plan.problems.extend(copied_apart.problems)
        forks = []
        for copied_session in copied_apart.agent_sessions:
            if copied_session.id not in goodall_started:
                forks.append(copied_session)
        add_sessions_inside(plan, app_family, forks, record, found)
        if copy_still_waiting:
            originals = app_family.find_agent_sessions(log_directory)
            plan.problems.extend(originals.problems)
            not_goodalls = []
            for original in originals.agent_sessions:
                if original.id not in goodall_started:
                    not_goodalls.append(original)
            add_sessions_inside(plan, app_family, not_goodalls, record, found)
        # The agent sessions the work block's heartbeats named, whose copies
        # may not hold a record inside it (a copy that failed).
        for agent_session_id in app_family.ids_named_in_record(record):
            if agent_session_id in goodall_started:
                continue
            if agent_session_id not in found:
                found[agent_session_id] = copied_session_named(copied.agent_sessions, agent_session_id)
        found_by_family[app_family.name] = found

    lost: set[str] = set()
    for app_family in agent_session_copies.APP_FAMILIES:
        for agent_session_id, agent_session in sorted(found_by_family[app_family.name].items()):
            try:
                places = app_family.copied_places(log_directory, agent_session_id)
                # A fork's copy kept apart; nothing else of the person's is there.
                places += app_family.copied_places(apart_root, agent_session_id)
            except OSError as error:
                plan.problems.append(
                    f"The copies of {app_family.name} agent session {agent_session_id}: {describe_error(error)}."
                )
                places = []
            plan.agent_sessions.append(AgentSessionToDelete(app_family, agent_session_id, places))
            for other in other_work_blocks:
                if shares_agent_session(plan, app_family, agent_session_id, agent_session, other):
                    lost.add(other.id)
    plan.other_work_block_ids_that_lost_transcripts = sorted(lost)


def plan_goodall_started_sessions(
    plan: DeletionPlan, log_directory: Path, other_work_blocks: list[records.WorkBlockRecord]
) -> None:
    """Find the sessions goodall started that are the work block's, their copies, and the work blocks that share them.

    One is the work block's when goodall's record of it names this work
    block, or when this work block's record lists it among its Claude
    sessions, which says a person worked in it during the work block. One
    about none or about another work block that only ran inside this one
    is left. Every record is read, and one that cannot be read is a
    problem, since it may be about this work block.

    Another work block shares one when its record lists it too. Where the
    session's records fall is not asked, as it is for an ordinary agent
    session, because goodall's own run inside a work block is not that
    work block's.
    """
    folder = log_directory / goodall_started_sessions.FOLDER_NAME
    try:
        paths = sorted(folder.iterdir())
    except FileNotFoundError:
        return
    except OSError as error:
        plan.problems.append(f"The records of the sessions goodall started, in {folder}: {describe_error(error)}.")
        return
    copies_root = log_directory / goodall_started_sessions.COPIES_FOLDER_NAME
    # Added to those plan_agent_sessions found.
    lost = set(plan.other_work_block_ids_that_lost_transcripts)
    for path in paths:
        if path.suffix != ".json":
            continue
        session = goodall_started_sessions.read_record(path)
        if session is None or path.stem != session.agent_session_id:
            plan.problems.append(
                f"The record of a session goodall started, {path}, cannot be read, so goodall cannot tell which "
                "work block it is about."
            )
            continue
        about_this_work_block = session.work_block_id == plan.work_block.id
        resumed_by_the_person = session.agent_session_id in plan.work_block.record.claude_session_ids
        if not about_this_work_block and not resumed_by_the_person:
            continue
        try:
            places = copied_places(copies_root, session.agent_session_id)
        except OSError as error:
            plan.problems.append(
                f"The copies of the session goodall started, {session.agent_session_id}: {describe_error(error)}."
            )
            places = []
        plan.goodall_started_sessions.append(AgentSessionToDelete(CLAUDE_APP_FAMILY, session.agent_session_id, places))
        for other in other_work_blocks:
            if session.agent_session_id in other.claude_session_ids:
                lost.add(other.id)
    plan.other_work_block_ids_that_lost_transcripts = sorted(lost)


def add_sessions_inside(
    plan: DeletionPlan,
    app_family: AppFamily,
    candidates: list[AgentSession],
    record: records.WorkBlockRecord,
    found: dict[str, AgentSession | None],
) -> None:
    """Add to `found` each candidate with a record inside the work block; one that cannot be read is a problem."""
    assert record.ended_at is not None
    for candidate in candidates:
        if candidate.id in found:
            continue
        try:
            if app_family.has_record_inside(candidate, record.started_at, record.ended_at):
                found[candidate.id] = candidate
        except OSError as error:
            plan.problems.append(f"{app_family.name} agent session {candidate.id}: {describe_error(error)}.")


def copied_session_named(copied: list[AgentSession], agent_session_id: str) -> AgentSession | None:
    """The copied agent session with this id, or None when it has no copy."""
    for agent_session in copied:
        if agent_session.id == agent_session_id:
            return agent_session
    return None


def shares_agent_session(
    plan: DeletionPlan,
    app_family: AppFamily,
    agent_session_id: str,
    agent_session: AgentSession | None,
    other: records.WorkBlockRecord,
) -> bool:
    """True when another work block also holds this agent session: its record lists it, or a record is inside it."""
    if agent_session_id in app_family.ids_named_in_record(other):
        return True
    if agent_session is None or other.ended_at is None:
        return False
    try:
        return app_family.has_record_inside(agent_session, other.started_at, other.ended_at)
    except OSError as error:
        plan.problems.append(f"{app_family.name} agent session {agent_session_id}: {describe_error(error)}.")
        return False


def other_ended_work_blocks(
    record_repo: Path, log_directory: Path, work_block_id: str, now: datetime
) -> list[records.WorkBlockRecord]:
    """Every other work block goodall knows of, with an end: the active one counts as ending now.

    Read from the record repo, from the records still waiting in the log
    directory, and from the marker. A file that is not a work block record
    (a deleted work block, say) is passed over.
    """
    candidates = sorted((record_repo / records.WORK_BLOCKS_FOLDER).glob("*.json"))
    candidates.extend(work_blocks.unrecorded_files(log_directory))
    found = []
    for candidate in candidates:
        try:
            record = records.parse_work_block_record(candidate.read_text(encoding="utf-8")).record
        except (OSError, UnicodeDecodeError):
            continue
        if record is not None and record.id != work_block_id and record.ended_at is not None:
            found.append(record)
    marker = work_blocks.read_marker(log_directory)
    if isinstance(marker, work_blocks.RunningWorkBlock) and marker.id != work_block_id:
        found.append(dataclasses.replace(marker.record, ended_at=now))
    return found


@dataclass
class AnalysisLayerFiles:
    """What `analyses/` in the log directory holds, as `goodall delete` sorts it.

    `places` are the factual layers' databases and what interrupted builds
    left beside them, all to delete; `layer_names` the layers they belong
    to; `judgmental_runs_to_delete` the run folders about the work block
    being deleted; `judgmental_runs` how many other runs each judgmental
    layer has, all left in place; `problems` a sentence for each folder or
    run database that could not be read.
    """

    places: list[Path] = field(default_factory=list)
    layer_names: list[str] = field(default_factory=list)
    judgmental_runs_to_delete: list[Path] = field(default_factory=list)
    judgmental_runs: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def find_analysis_layer_files(log_directory: Path, work_block_id: str) -> AnalysisLayerFiles:
    """Sort what is in `analyses/` into what to delete for this work block and the judgmental runs to leave.

    Read from the disk, not from the list of layers, which capture may not
    import (see the module docstring). In each folder of `analyses/`:
    `<name>.sqlite3` is a factual layer's database, a file whose name
    starts with `.<name>.sqlite3.` is what an interrupted build of it left,
    and a folder is a judgmental layer's run (one whose name starts with a
    dot is a run that was interrupted). A run is this work block's when its
    own `<name>.sqlite3` names the work block (`work_block_id_of_run`).
    Anything else is not goodall's, and is left without a word. A link is
    never followed.
    """
    found = AnalysisLayerFiles()
    for layer_folder in entries_in(log_directory / ANALYSES_FOLDER_NAME, found.problems):
        if not is_folder(layer_folder):
            continue
        name = layer_folder.name
        database_name = f"{name}.sqlite3"
        run_count = 0
        found_database = False
        for entry in entries_in(layer_folder, found.problems):
            if is_folder(entry):
                if work_block_id_of_run(entry / database_name, found.problems) == work_block_id:
                    found.judgmental_runs_to_delete.append(entry)
                else:
                    run_count += 1
            elif entry.name == database_name or entry.name.startswith(f".{database_name}."):
                found.places.append(entry)
                found_database = True
        if found_database:
            found.layer_names.append(name)
        if run_count > 0:
            found.judgmental_runs[name] = run_count
    return found


def work_block_id_of_run(database_file: Path, problems: list[str]) -> str | None:
    """The work block a judgmental run is about, from its database's `metadata`; None when it is about no one block.

    None too when the run has no database, or it is a link, which is never
    followed. A database that is there but cannot be read adds a problem,
    since the run may be about the work block being deleted. It is opened
    read-only, so planning changes nothing.
    """
    database_status = status_or_none(database_file)
    if database_status is None or not stat.S_ISREG(database_status.st_mode):
        return None
    try:
        connection = sqlite3.connect(f"{database_file.as_uri()}?mode=ro", uri=True)
        try:
            row = connection.execute("SELECT value FROM metadata WHERE key = 'work_block_id'").fetchone()
        finally:
            connection.close()
    except sqlite3.Error as error:
        problems.append(
            f"The judgmental analysis run {database_file.parent} cannot be read ({error}), so goodall cannot tell "
            "which work block it is about."
        )
        return None
    if row is None:
        return None
    return str(row[0])


def entries_in(folder: Path, problems: list[str]) -> list[Path]:
    """Everything directly inside `folder`, by name: none when it is not there, and a problem when it is unreadable."""
    try:
        return sorted(folder.iterdir())
    except FileNotFoundError:
        return []
    except OSError as error:
        problems.append(f"The folder {folder}: {describe_error(error)}.")
        return []


def is_folder(path: Path) -> bool:
    """True for a folder itself; False for a file, a link (never followed), or nothing there."""
    path_status = status_or_none(path)
    return path_status is not None and stat.S_ISDIR(path_status.st_mode)


def add_kind(plan: DeletionPlan, kind: str, places: list[Path]) -> None:
    """Add the places of one kind that are there, with how many files they hold; nothing when none is there."""
    present = []
    file_count = 0
    for place in places:
        place_status = status_or_none(place)
        if place_status is None:
            continue
        present.append(place)
        if stat.S_ISDIR(place_status.st_mode):
            file_count += count_files(place)
        else:
            file_count += 1
    if present:
        plan.kinds.append(KindToDelete(kind, present, file_count))


def count_files(folder: Path) -> int:
    """How many files, of any sort, are under `folder` at any depth, without following links."""
    file_count = 0
    for _, _, file_names in os.walk(folder):
        file_count += len(file_names)
    return file_count


def status_or_none(path: Path) -> os.stat_result | None:
    """The path's own status (a link is not followed), or None when nothing is there."""
    try:
        return os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return None


def fix_files_of(record_repo: Path, work_block_id: str) -> list[Path]:
    """The work block fixes in the record repo that name this work block, oldest first."""
    fix_files = []
    for fix_file in sorted((record_repo / records.WORK_BLOCK_FIXES_FOLDER).glob("*.json")):
        try:
            fix = records.parse_work_block_fix(fix_file.read_text(encoding="utf-8")).record
        except (OSError, UnicodeDecodeError):
            continue
        if fix is not None and fix.work_block_id == work_block_id:
            fix_files.append(fix_file)
    return fix_files


def notes_naming(record_repo: Path, work_block_id: str) -> int:
    """How many notes in the record repo name this work block, counting journal entries and interventions too."""
    count = 0
    for folder_name in records.NOTE_FOLDERS:
        for note_file in sorted((record_repo / folder_name).glob("*.md")):
            try:
                note = records.parse_note(note_file.read_text(encoding="utf-8")).record
            except (OSError, UnicodeDecodeError):
                continue
            if note is not None and note.work_block_id == work_block_id:
                count += 1
    return count


def mistakes_naming(record_repo: Path, work_block_id: str) -> int:
    """How many marked mistakes in the record repo name this work block."""
    count = 0
    for mistake_file in sorted((record_repo / records.MISTAKES_FOLDER).glob("*.md")):
        try:
            mistake = records.parse_mistake(mistake_file.read_text(encoding="utf-8")).record
        except (OSError, UnicodeDecodeError):
            continue
        if mistake is not None and mistake.work_block_id == work_block_id:
            count += 1
    return count


def agent_briefings_quoting(record_repo: Path, work_block_id: str) -> int:
    """How many agent briefing records in the record repo quote this work block's marked mistakes.

    A briefing's header lists, in `work_block_ids`, every work block whose
    mistakes it quotes. A record that cannot be read is passed over, as an
    unreadable note or mistake is: it is only counted for a warning, and
    goodall delete never touches it either way.
    """
    count = 0
    for briefing_file in sorted((record_repo / records.AGENT_BRIEFINGS_FOLDER).glob("*.md")):
        try:
            briefing = records.parse_agent_briefing(briefing_file.read_text(encoding="utf-8")).record
        except (OSError, UnicodeDecodeError):
            continue
        if briefing is not None and work_block_id in briefing.work_block_ids:
            count += 1
    return count


# ---------------------------------------------------------------------------
# What is left in place, said so with a next step


def what_is_left_in_place(plan: DeletionPlan, record_repo: Path, log_directory: Path) -> list[Failure]:
    """A warning for each thing of the work block's that `goodall delete` leaves, saying why and what to do."""
    left = []
    # The sessions goodall started are held by their application too.
    every_session = plan.agent_sessions + plan.goodall_started_sessions
    families_with_sessions: list[AppFamily] = []
    for agent_session in every_session:
        if agent_session.app_family not in families_with_sessions:
            families_with_sessions.append(agent_session.app_family)
    for app_family in families_with_sessions:
        session_ids = set()
        for agent_session in every_session:
            if agent_session.app_family is app_family:
                session_ids.add(agent_session.id)
        session_count = len(session_ids)
        left.append(application_keeps_its_own_failure(app_family, session_count))
    try:
        earlier_copies = earlier_shared_copies(log_directory)
    except OSError:
        # They cannot be listed, so they cannot be named. Deleting did not touch them either way.
        earlier_copies = []
    if earlier_copies:
        left.append(earlier_shared_copies_left_failure(len(earlier_copies)))
    if whole_account_activitywatch_copies_may_hold(log_directory, plan.work_block.record.started_at):
        left.append(activitywatch_left_failure())
    if plan.judgmental_runs_left:
        left.append(judgmental_runs_left_failure(plan.judgmental_runs_left))
    note_count = notes_naming(record_repo, plan.work_block.id)
    if note_count > 0:
        left.append(notes_left_failure(note_count))
    mistake_count = mistakes_naming(record_repo, plan.work_block.id)
    if mistake_count > 0:
        left.append(mistakes_left_failure(mistake_count))
    briefing_count = agent_briefings_quoting(record_repo, plan.work_block.id)
    if briefing_count > 0:
        left.append(agent_briefings_left_failure(briefing_count))
    if plan.agent_sessions:
        left.append(exports_elsewhere_failure())
    return left


def application_keeps_its_own_failure(app_family: AppFamily, session_count: int) -> Failure:
    """Said for every app family that had agent sessions deleted: its applications still hold their own files."""
    return Failure(
        kind="source_application_keeps_its_own_files",
        what_happened=(
            f"The {app_family.name} family's applications still keep their own files for these {session_count} "
            "agent session(s). Only goodall's copies in the log directory are deleted."
        ),
        why=(
            "Goodall does not delete another application's own records. It lists the agent sessions as deleted, so it "
            "never copies them again, even when one is used in a later work block."
        ),
        what_to_do_next=(
            "To remove them from this Mac altogether, delete them in the application itself. goodall delete --json "
            "lists their ids."
        ),
    )


def earlier_shared_copies_left_failure(copy_count: int) -> Failure:
    """Said when the log directory still holds the shared copies goodall made before 2026-12-04 (ADR 0034)."""
    return Failure(
        kind="earlier_shared_copies_left",
        what_happened=(
            "Left in place: copies of Claude Code's prompt history (history.jsonl, in claude-config/ in the log "
            "directory) and of projects' memory (MEMORY.md and memory/, in transcripts/), which an earlier version "
            f"of goodall made. Files and folders found: {copy_count}."
        ),
        why=(
            "Every work block recorded before that change shares them, so deleting them would delete other work "
            "blocks' records too, and a raw record is deleted whole or not at all. They may hold what was typed in "
            "the deleted agent sessions. Now goodall no longer copies either, and nothing in goodall reads them."
        ),
        what_to_do_next=(
            "To remove them, delete those files and folders yourself, in claude-config/, transcripts/ and the two "
            "folders whose names begin with superseded-. Claude Code keeps its own, which goodall never changes."
        ),
    )


def whole_account_activitywatch_copies_may_hold(log_directory: Path, started_at: datetime) -> bool:
    """True when `activitywatch/` may hold a copy, not of one work block, with time from on or after `started_at`.

    Those are the copies an older goodall made in dedicated account mode,
    before 2026-12-15 (goodall-g2g), each covering the stretch since the
    copy before. A copy of one work block is either this work block's, and
    deleted, or another's, and holds none of this one's time. A
    whole-account copy runs up to the moment it was taken, which is its
    folder's name (goodall.capture.verbatim_copies.format_moment), so one
    taken before the work block began holds none of it. A folder whose
    name is not such a moment, or a folder that cannot be listed, counts as
    one that may, so the person is told.
    """
    copies_folder = log_directory / ACTIVITYWATCH_COPIES_FOLDER_NAME
    if status_or_none(copies_folder) is None:
        return False
    work_block_copy_names = activitywatch_copies.work_block_copy_names(log_directory)
    try:
        for entry in copies_folder.iterdir():
            if entry.name in work_block_copy_names:
                continue
            try:
                copied_at = datetime.strptime(entry.name, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=UTC)
            except ValueError:
                return True
            if copied_at >= started_at:
                return True
    except OSError:
        return True
    return False


def activitywatch_left_failure() -> Failure:
    """Said when the log directory holds ActivityWatch copies that are not of one work block."""
    return Failure(
        kind="activitywatch_copies_left",
        what_happened="ActivityWatch's copies in activitywatch/ in the log directory are left in place.",
        why=(
            "Some of these copies were taken by an older goodall and hold everything ActivityWatch recorded between "
            "two copies, whatever work blocks fell in it, so goodall cannot take out this work block's part without "
            "cutting a raw record, and it does not guess."
        ),
        what_to_do_next=(
            "If you need that time gone, delete the folders under activitywatch/ whose dates cover this work block "
            "yourself, knowing they hold other times too. ActivityWatch keeps its own record in its own data "
            "folder, which goodall never changes."
        ),
    )


def judgmental_runs_left_failure(run_counts: dict[str, int]) -> Failure:
    """Said when the log directory holds runs of judgmental analysis layers that are not about this work block alone.

    Those about this work block alone are deleted (see the module
    docstring). Taking this work block's rows out of the others is Beads
    issue goodall-acp.10.3; until it is built, this says so and how to
    remove them by hand.
    """
    run_count = sum(run_counts.values())
    layer_names = ", ".join(sorted(run_counts))
    return Failure(
        kind="judgmental_analysis_runs_left",
        what_happened=(
            f"Left in place: {run_count} run(s) of judgmental analysis layers, in analyses/ in the log directory "
            f"({layer_names})."
        ),
        why=(
            "Every run of a judgmental layer is kept, because it cannot be built again the same way. Goodall deletes "
            "the runs about this work block alone; these are about no one work block or about another, and may "
            "still hold rows about this one among the rest."
        ),
        what_to_do_next=(
            "To remove them, delete the run folders under analyses/<layer>/ in the log directory yourself, knowing "
            "a run may hold other work blocks too."
        ),
    )


def notes_left_failure(note_count: int) -> Failure:
    """Said when notes name the work block: they are the person's own writing, and stay.

    Journal entries and interventions written before notes existed are
    counted with them, since goodall reads them as notes.
    """
    return Failure(
        kind="notes_left",
        what_happened=f"{note_count} note file(s) in the record repo name this work block.",
        why="They are what you wrote on purpose, not what goodall recorded, so goodall leaves them as they are.",
        what_to_do_next=(
            "A note is never edited: to correct the record, add a new note with goodall annotate. If you want a "
            "note gone, delete its file from the record repo yourself and commit."
        ),
    )


def mistakes_left_failure(mistake_count: int) -> Failure:
    """Said when marked mistakes name the work block: they are the person's own account, and stay."""
    return Failure(
        kind="mistakes_left",
        what_happened=f"{mistake_count} marked mistake(s) in the record repo name this work block.",
        why=(
            "They are your own account of what went wrong, not what goodall recorded, so goodall leaves them as "
            "they are."
        ),
        what_to_do_next=(
            "Change one with goodall mistake change, which keeps every version. If you want one gone, delete its "
            "file from the record repo yourself and commit."
        ),
    )


def agent_briefings_left_failure(briefing_count: int) -> Failure:
    """Said when agent briefing records quote the work block's marked mistakes: they record what an agent was told.

    Kept for the same reason the mistakes they quote are kept (ADR 0039):
    deleting one would lose the record of a steer, and would not take the
    mistakes' text out of the record repo, since the mistakes stay too.
    """
    return Failure(
        kind="agent_briefings_left",
        what_happened=(
            f"{briefing_count} agent briefing record(s) in agent-briefings/ in the record repo quote this work "
            "block's marked mistakes."
        ),
        why=(
            "Each records what your agents were told, so goodall leaves it as it is. The file each briefing was "
            "written to, outside the record repo (its written_to), and whatever your agents did with it are left "
            "as they are too."
        ),
        what_to_do_next=(
            "If you want one gone, delete its file from the record repo yourself and commit; its text stays in the "
            "record repo's git history. Delete the file named in its written_to yourself too."
        ),
    )


def exports_elsewhere_failure() -> Failure:
    """Said when transcripts are deleted: an export made somewhere else was built from them."""
    return Failure(
        kind="exports_elsewhere",
        what_happened="An export you made into another folder with --output was built from these transcripts too.",
        why="Goodall does not keep a list of where exports were made, so it cannot delete them.",
        what_to_do_next="Delete any such export yourself, or run goodall export scout again to rebuild it.",
    )


def record_unreadable_failure(record_file: Path) -> Failure:
    """The failure for a work block record goodall cannot read, so cannot tell when the work block ran."""
    return Failure(
        kind="delete_record_unreadable",
        what_happened=f"Goodall could not read the work block record {record_file}. Nothing was deleted.",
        why=(
            "Which agent sessions belong to a work block is worked out from when it started and ended, so goodall "
            "deletes nothing it cannot read the times of, rather than guess."
        ),
        # No goodall doctor check reads work block records, so the step is
        # the one fixblock gives for the same file (goodall-9ufz).
        what_to_do_next=(
            "Look at the file. If it is in the record repo, git log -p shows how it changed, and git restore can "
            "put back the last committed version. Then run this command again."
        ),
    )


# ---------------------------------------------------------------------------
# Carrying the plan out


@dataclass(frozen=True)
class DeletionOutcome:
    """What carrying out a plan did: the replaced record's outcome, or a failure that stopped it first."""

    record: RecordWriteOutcome | None
    failure: Failure | None = None


def carry_out(
    runner: Runner, record_repo: Path, log_directory: Path, plan: DeletionPlan, now: datetime, contributor: str
) -> DeletionOutcome:
    """Delete everything in the plan, then replace the work block's record in the record repo.

    The raw records and bookkeeping go first, under the copying lock, after
    the agent sessions are listed as never to be copied again; the record
    repo goes last (see the module docstring for why). The waiting record,
    if any, is removed only once its replacement is written, so a stopped
    deletion can always be run again.
    """
    try:
        with held_lock(
            log_directory, agent_session_copies.COPYING_LOCK_NAME, "another goodall command copying agent sessions"
        ):
            deleted_sessions = []
            for agent_session in plan.agent_sessions + plan.goodall_started_sessions:
                deleted_sessions.append((agent_session.app_family.name, agent_session.id))
            if deleted_sessions:
                agent_session_copies.note_agent_sessions_deleted(log_directory, deleted_sessions)
            if plan_removes_the_pause(log_directory, plan):
                # Written before the pause goes, so the gate never sees neither.
                work_blocks.write_stopped(log_directory, now)
            for kind in plan.kinds:
                if kind.kind == WORK_BLOCK_FIXES:
                    continue
                for place in kind.places:
                    remove_place(place)
    except (OSError, TimeoutError) as error:
        return DeletionOutcome(None, deletion_stopped_failure(error))

    deleted = records.build_deleted_work_block(
        work_block_id=plan.work_block.id,
        contributor_id=contributor,
        deleted_at=now,
        other_work_block_ids_that_lost_transcripts=plan.other_work_block_ids_that_lost_transcripts,
    )
    outcome = replace_with_deleted_work_block(runner, record_repo, deleted, plan.fix_files)
    if outcome.written and plan.work_block.waiting_file is not None:
        plan.work_block.waiting_file.unlink(missing_ok=True)
    return DeletionOutcome(outcome)


def plan_removes_the_pause(log_directory: Path, plan: DeletionPlan) -> bool:
    """True when the plan deletes the pause, because it names the work block being deleted."""
    pause_file = work_blocks.WorkBlockFiles(log_directory).pause
    for kind in plan.kinds:
        if pause_file in kind.places:
            return True
    return False


def remove_place(place: Path) -> None:
    """Delete a file, or a folder with everything in it; a link is removed itself, never followed."""
    place_status = status_or_none(place)
    if place_status is None:
        return
    if stat.S_ISDIR(place_status.st_mode):
        shutil.rmtree(place)
    else:
        place.unlink(missing_ok=True)


def deletion_stopped_failure(error: OSError | TimeoutError) -> Failure:
    """The failure for a deletion that stopped part-way, which running the command again finishes."""
    problem = str(error)
    if isinstance(error, OSError):
        problem = describe_error(error)
    return Failure(
        kind="delete_stopped",
        what_happened=f"Goodall stopped deleting part-way: {problem}. What was deleted stays deleted.",
        why="Goodall deletes raw records before it replaces the work block's record, so nothing is half-written.",
        what_to_do_next="Fix what is named above if it is yours to fix, then run the same command again to finish.",
    )

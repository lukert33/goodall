"""The timeline of the work block still running, as it stood at the moment a person asked.

`goodall timeline` shows a work block that is still recording, so a person
need not pause to see what has happened so far (Beads issue goodall-k8h.1,
"Build the timeline for the active work block, up to the moment asked").
The eval's own timeline cannot
answer that: it is built from the copies made when a work block ends, and
a running work block has none yet.

Who calls it: goodall.attribution.timeline_command.

How it works, all inside one scratch folder,
`<log directory>/timeline/active-work-block/`:

1. Every agent session with a record between the work block's start and
   now is copied into the scratch folder, in the same layout the log
   directory's copies have (goodall.capture.agent_session_copies does the
   same when a work block ends, into the log directory itself). An agent
   session a person deleted (`goodall delete`) is never copied. A
   session goodall started itself is passed over, and its record is
   copied instead (see below).
2. For an eval that includes ActivityWatch, its events since its last copy
   taken before the work block started are copied into the scratch folder
   too (goodall.capture.activitywatch_copies.take_copy). In mixed account
   mode, where goodall keeps only what ActivityWatch recorded inside work
   blocks (ADR 0021, amended 2026-12-12), the copy is of this work block
   alone, from its start to the moment asked.
3. A timeline is built from the scratch folder and the record repo, into
   the scratch folder (goodall.attribution.timeline), and the entries that
   overlap the work block up to now are read from it. One that began after
   now is left out, though it is in the copy: see below.
4. The scratch folder is deleted, whatever happened. One that cannot be
   deleted is a warning that names it, because it holds copies of agent
   sessions.

Decisions a reader would otherwise reverse-engineer:

- Nothing about the work block changes, and nor does anything capture
  keeps: not its marker or heartbeats, not the copies in the log
  directory, not the notes that say a copy is wanted, and not the eval's
  timeline. The copies made here are thrown away. Copying into the log
  directory itself would have made a work block's copies depend on whether
  someone looked at it while it ran.
- The scratch folder is in the timeline's folder, which holds only what
  goodall derives and can rebuild, and which `goodall delete` removes
  whole. A lock (verbatim_copies.held_lock) keeps two `goodall timeline`
  commands from sharing it, and a folder left by one that was killed is
  removed by the next.
- An agent session's entries have the event addresses they will have once
  the work block ends: the scratch folder's layout is the log directory's,
  and a transcript only grows, so a line keeps its number. An
  ActivityWatch entry's address names the copy it came from, so it will
  change: the copy made when the work block ends has another name. An
  analysis layer must not keep an address read from a running work block.
- ActivityWatch's copy starts from its last copy taken before the work
  block started, less the usual overlap, rather than the very last one: a
  copy taken during the work block (one that failed at the last `goodall
  stop` and was taken by a `goodall status` later) would otherwise leave
  the work block's beginning out. With no earlier copy it holds
  everything ActivityWatch has, as a first copy does, which can take a
  while.
- The moment asked is exact. An ended work block's entries include the
  whole of its last second, as the rule for which records belong to a
  work block does (goodall.capture.source_applications), but here the
  agent's files are copied a moment after `now`, so a line written in
  that second would show something that happened after the moment asked.
- A session goodall started itself (goodall.capture.goodall_started_sessions)
  is shown as it will be once the work block ends: its record in
  `goodall-started-sessions/` is copied into the scratch folder, so it is
  one `goodall_started_session` entry, and its transcript is not copied,
  because what goodall gave the model is not the person's work. As
  capture does when the work block ends, and with the same function
  (agent_session_copies.how_to_copy_goodall_started), a session is
  goodall's only when its transcript opens as goodall's own run does; one
  that does not is copied as the person's, and noted as not matching in
  the scratch folder only, so its record makes no entry. Writing that note in the log directory is
  capture's, when the work block ends. Capture's own notes of records not
  borne out are copied too. One a person went on to work in during the
  work block is still passed over: once the work block ends it is copied
  apart from `transcripts/`, which the timeline does not read.
- While the work block runs, a `goodall_started_session` entry's work
  block is none, even when its record names the running one: the timeline
  points only at ended work blocks.
- A problem with ActivityWatch or with one agent session is a warning,
  and the rest is still shown, as when a work block ends.
"""

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from goodall.attribution import timeline
from goodall.attribution.timeline_entries import TimelineEntry
from goodall.capture import (
    activitywatch_copies,
    agent_session_copies,
    goodall_started_sessions,
    work_blocks,
)
from goodall.capture.verbatim_copies import (
    SYNC_FOLDER_NAME,
    describe_error,
    describe_skipped,
    held_lock,
    make_folders,
)
from goodall.core.derived_folders import TIMELINE_FOLDER_NAME
from goodall.core.eval_config import EvalForThisAccount, activitywatch_is_kept_to_work_blocks, activitywatch_is_used
from goodall.core.runner import Runner
from goodall.core.terminal import Failure

# The scratch folder's name, inside the timeline's folder in the log directory.
SCRATCH_FOLDER_NAME = "active-work-block"

# The lock held while the scratch folder is in use.
LOCK_NAME = "building-active-timeline"


@dataclass
class ActiveTimeline:
    """What building the running work block's timeline gave.

    `entries` overlap the work block from its start to the moment asked,
    in time order. `metadata` is the built file's, so the rule versions
    can be shown. `warnings` say what was left out and why.
    """

    entries: list[TimelineEntry] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    warnings: list[Failure] = field(default_factory=list)


def scratch_folder_in(log_directory: Path) -> Path:
    """Where the running work block's timeline is built, and deleted again."""
    return log_directory / TIMELINE_FOLDER_NAME / SCRATCH_FOLDER_NAME


def build_active_timeline(
    runner: Runner, eval_reading: EvalForThisAccount, running: work_blocks.RunningWorkBlock, now: datetime
) -> ActiveTimeline | Failure:
    """Build the running work block's timeline up to `now`, and return its entries, or the failure.

    Never raises for anything on the disk: a scratch folder that cannot
    be made or a timeline that cannot be built is the failure returned.
    """
    log_directory = eval_reading.local_settings.log_directory.path
    scratch_folder = scratch_folder_in(log_directory)
    try:
        with held_lock(log_directory, LOCK_NAME, "another goodall timeline showing the running work block"):
            try:
                built = build_in_scratch_folder(runner, eval_reading, running, now, scratch_folder)
            except BaseException:
                remove_scratch_folder(scratch_folder)
                raise
            removal_problem = remove_scratch_folder(scratch_folder)
            if removal_problem is not None and isinstance(built, ActiveTimeline):
                built.warnings.append(scratch_folder_left_failure(scratch_folder, removal_problem))
            return built
    except TimeoutError:
        return another_timeline_running_failure()
    except OSError as error:
        return scratch_folder_failure(scratch_folder, describe_error(error))


def build_in_scratch_folder(
    runner: Runner,
    eval_reading: EvalForThisAccount,
    running: work_blocks.RunningWorkBlock,
    now: datetime,
    scratch_folder: Path,
) -> ActiveTimeline | Failure:
    """Steps 1 to 3 of the module docstring. Raises OSError when the scratch folder cannot be made."""
    log_directory = eval_reading.local_settings.log_directory.path
    # One left by a goodall that was killed mid-way goes first. Building on
    # top of what it holds would show what it held, so a folder that cannot
    # be removed is the failure.
    removal_problem = remove_scratch_folder(scratch_folder)
    if removal_problem is not None:
        return scratch_folder_failure(scratch_folder, removal_problem)
    make_folders(log_directory, [TIMELINE_FOLDER_NAME, SCRATCH_FOLDER_NAME])
    result = ActiveTimeline()
    started_at = running.record.started_at

    copy_problems = copy_agent_sessions(log_directory, scratch_folder, started_at, now)
    copy_problems.extend(copy_goodall_started_records(log_directory, scratch_folder))
    if copy_problems:
        result.warnings.append(agent_sessions_left_out_failure(copy_problems))
    activitywatch_problem = copy_activitywatch(runner, eval_reading, scratch_folder, running.record.id, started_at, now)
    if activitywatch_problem is not None:
        result.warnings.append(activitywatch_problem)

    build = timeline.build_timeline(scratch_folder, eval_reading.local_settings.record_repo.path, now)
    if not build.built:
        return timeline.build_problems_failure(build)
    if build.problems:
        result.warnings.append(timeline.build_problems_failure(build))
    timeline_file = timeline.timeline_file_in(scratch_folder)
    # read_entries_overlapping counts the whole of now's last second; the
    # moment asked here is exact (module docstring).
    for entry in timeline.read_entries_overlapping(timeline_file, started_at, now):
        if entry.started_at <= now:
            result.entries.append(entry)
    result.metadata = timeline.read_metadata(timeline_file)
    return result


def remove_scratch_folder(scratch_folder: Path) -> str | None:
    """Delete the scratch folder and everything in it, and return None, or a plain reason it could not be.

    A folder that is not there is already gone.
    """
    try:
        shutil.rmtree(scratch_folder)
    except FileNotFoundError:
        return None
    except OSError as error:
        return describe_error(error)
    return None


def copy_agent_sessions(log_directory: Path, scratch_folder: Path, started_at: datetime, now: datetime) -> list[str]:
    """Copy every agent session with a record inside the work block so far into the scratch folder (step 1).

    Agent sessions are found as goodall.capture.agent_session_copies finds
    them, which reads what hooks remembered in the log directory; only the
    copies go to the scratch folder. A session goodall started itself is
    passed over when its transcript bears its record out, and otherwise
    copied as the person's and noted as not matching in the scratch folder
    (module docstring). Returns a plain sentence for each one
    that could not be copied, or not whole. When the list of deleted agent
    sessions cannot be read, nothing is copied, because showing what a
    person deleted is worse than showing nothing.
    """
    problems: list[str] = []
    deleted = agent_session_copies.read_deleted_agent_sessions(log_directory)
    if deleted is None:
        problems.append(
            "The list of agent sessions a person deleted cannot be read, so no agent session is shown, rather "
            "than show one that was deleted."
        )
        return problems
    goodall_started = set()
    for session in goodall_started_sessions.read_goodall_started_sessions(log_directory):
        goodall_started.add((session.app_family, session.agent_session_id))
    for app_family in agent_session_copies.APP_FAMILIES:
        found = app_family.find_agent_sessions(log_directory)
        problems.extend(found.problems)
        for agent_session in found.agent_sessions:
            if (app_family.name, agent_session.id) in deleted:
                continue
            described = f"{app_family.name} agent session {agent_session.id}"
            # No session is resumed here: goodall's own is shown from its record (copy_goodall_started_records).
            how_to_copy = agent_session_copies.how_to_copy_goodall_started(
                app_family, agent_session, goodall_started, set()
            )
            if how_to_copy is agent_session_copies.GoodallStartedCopy.PASS_OVER:
                continue
            try:
                if not app_family.has_record_inside(agent_session, started_at, now):
                    continue
                if how_to_copy is agent_session_copies.GoodallStartedCopy.AS_THE_PERSONS_AND_NOTED:
                    goodall_started_sessions.note_not_matching(scratch_folder, agent_session.id, now)
                copying = app_family.copy_agent_session(agent_session, scratch_folder, now)
            except OSError as error:
                problems.append(f"{described}: {describe_error(error)}.")
                continue
            if copying.skipped:
                problems.append(f"{described}: {describe_skipped(copying.skipped)}.")
    return problems


def copy_goodall_started_records(log_directory: Path, scratch_folder: Path) -> list[str]:
    """Copy the records of sessions goodall started, and capture's notes of those not borne out, to the scratch folder.

    The timeline makes one entry from each record
    (goodall.attribution.timeline_records) and none from a record with a
    note. Every record is copied, not only the running work block's: they
    are small, and only the entries inside the work block are read.
    Returns a plain sentence for a folder that could not be copied. When
    the notes cannot be copied, no record is either, so that a record
    capture found not borne out is never shown as goodall's.
    """
    problems: list[str] = []
    try:
        copy_json_files(
            log_directory, scratch_folder, [SYNC_FOLDER_NAME, goodall_started_sessions.NOT_MATCHING_FOLDER_NAME]
        )
    except OSError as error:
        problems.append(
            f"The notes of sessions goodall started whose records were not borne out: {describe_error(error)}, so "
            "no session goodall started is shown."
        )
        return problems
    try:
        copy_json_files(log_directory, scratch_folder, [goodall_started_sessions.FOLDER_NAME])
    except OSError as error:
        problems.append(f"The records of sessions goodall started: {describe_error(error)}.")
    return problems


def copy_json_files(log_directory: Path, scratch_folder: Path, folder_names: list[str]) -> None:
    """Copy the `.json` files of one folder of the log directory to the same place in the scratch folder.

    A folder that is not there has nothing to copy. A file already in the
    scratch folder (a note copy_agent_sessions wrote) is kept. Raises
    OSError.
    """
    folder = log_directory.joinpath(*folder_names)
    if not folder.is_dir():
        return
    scratch_copy_folder = make_folders(scratch_folder, folder_names)
    for path in sorted(folder.iterdir()):
        if path.suffix != ".json" or not path.is_file() or path.is_symlink():
            continue
        destination = scratch_copy_folder / path.name
        if destination.exists():
            continue
        shutil.copyfile(path, destination)


def copy_activitywatch(
    runner: Runner,
    eval_reading: EvalForThisAccount,
    scratch_folder: Path,
    work_block_id: str,
    started_at: datetime,
    now: datetime,
) -> Failure | None:
    """Copy ActivityWatch's events since before the work block began into the scratch folder (step 2).

    Nothing is asked for an account whose record ActivityWatch is not part
    of (eval_config.activitywatch_is_used). In mixed account mode only the
    events from the work block's start to `now` are asked for, as for the
    copy made when it ends. Returns the warning when the copy could not be
    taken; the rest of the timeline is shown without window activity.
    """
    local_settings = eval_reading.local_settings
    if not activitywatch_is_used(local_settings, eval_reading.eval_config):
        return None
    port = local_settings.activitywatch_port
    device_id = local_settings.activitywatch_device_id
    if port is None or device_id is None:
        return activitywatch_left_out_failure(
            "Local settings do not record ActivityWatch's port and identifier, so goodall cannot tell its own "
            "ActivityWatch from another account's."
        )
    log_directory = local_settings.log_directory.path
    try:
        if activitywatch_is_kept_to_work_blocks(local_settings):
            so_far = activitywatch_copies.WorkBlockTime(work_block_id, started_at, now)
            activitywatch_copies.take_copy(
                runner, scratch_folder, port, device_id, local_settings.settings_file, now, so_far
            )
            return None
        copy_notes_from_before(log_directory, scratch_folder, started_at)
        activitywatch_copies.take_copy(runner, scratch_folder, port, device_id, local_settings.settings_file, now)
    except activitywatch_copies.CopyStopped as stopped:
        return activitywatch_left_out_failure(stopped.failure.what_happened)
    except OSError as error:
        return activitywatch_left_out_failure(f"The copy could not be written: {describe_error(error)}.")
    return None


def copy_notes_from_before(log_directory: Path, scratch_folder: Path, started_at: datetime) -> None:
    """Put the notes of the ActivityWatch copies taken before the work block began into the scratch folder.

    take_copy reads them to know where each bucket's last copy ended, so
    the copy it takes starts there rather than holding everything. A note
    that cannot be read is left out, which at worst makes the copy longer.
    Raises OSError when the scratch folder cannot be written.
    """
    notes_folder = log_directory / activitywatch_copies.SYNC_FOLDER_NAME / activitywatch_copies.NOTES_FOLDER_NAME
    if not notes_folder.is_dir():
        return
    scratch_notes_folder = make_folders(
        scratch_folder, [activitywatch_copies.SYNC_FOLDER_NAME, activitywatch_copies.NOTES_FOLDER_NAME]
    )
    for note_file in sorted(notes_folder.iterdir()):
        if not note_file.name.endswith(".json"):
            continue
        try:
            note = activitywatch_copies.upgrade_note(json.loads(note_file.read_text(encoding="utf-8")))
            if note is None:
                continue
            copied_at = datetime.fromisoformat(note["copied_at"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if copied_at.tzinfo is None or copied_at > started_at:
            continue
        shutil.copyfile(note_file, scratch_notes_folder / note_file.name)


def agent_sessions_left_out_failure(problems: list[str]) -> Failure:
    """The warning for agent sessions of the running work block that could not be copied to be shown."""
    return Failure(
        kind="timeline_agent_sessions_left_out",
        what_happened="Some of the running work block's agent sessions are not shown, or not whole. "
        + " ".join(problems),
        why=(
            "To show a work block that is still running, goodall copies its agent sessions for a moment and "
            "reads the copies. The agent sessions themselves are untouched, and are copied as usual when the "
            "work block ends."
        ),
        what_to_do_next=(
            "Check that this account can read the agent's files and that the log directory has free space, then "
            "run goodall timeline again. If it keeps happening, run goodall status, which names what it cannot read."
        ),
        commands_to_try=("goodall status",),
    )


def activitywatch_left_out_failure(reason: str) -> Failure:
    """The warning for a running work block shown without ActivityWatch's window activity."""
    return Failure(
        kind="timeline_activitywatch_left_out",
        what_happened="The running work block is shown without window activity from ActivityWatch. " + reason,
        why=(
            "To show a work block that is still running, goodall asks ActivityWatch for what it has recorded since "
            "before the work block began. Nothing was lost: ActivityWatch keeps its own history, and its data is "
            "copied as usual when the work block ends."
        ),
        what_to_do_next="Run goodall status, which checks ActivityWatch and says how to fix it, then goodall timeline.",
        commands_to_try=("goodall status",),
    )


def another_timeline_running_failure() -> Failure:
    """The failure when another goodall timeline is showing the running work block."""
    return Failure(
        kind="timeline_busy",
        what_happened="Another goodall timeline is already showing the running work block, so this one stopped.",
        why="Both would build it in the same scratch folder.",
        what_to_do_next="Wait for the other one to finish, then run goodall timeline again.",
        commands_to_try=("goodall timeline",),
    )


def scratch_folder_left_failure(scratch_folder: Path, reason: str) -> Failure:
    """The warning for a scratch folder that could not be deleted after the running work block was shown."""
    return Failure(
        kind="timeline_scratch_folder_left",
        what_happened=(
            f"The running work block was shown, but the folder it was built in, {scratch_folder}, could not be "
            f"deleted ({reason}). It holds copies of the work block's agent sessions."
        ),
        why=(
            "Goodall copies a running work block's agent sessions into that folder for a moment, to read them, and "
            "deletes it again. The copies are in the log directory, which only this account can read, and the next "
            "goodall timeline or goodall delete removes them."
        ),
        what_to_do_next=(
            f"Check that this account can write to {scratch_folder} and everything in it, then delete the folder, "
            "or run goodall timeline again, which deletes it first."
        ),
        commands_to_try=("goodall timeline",),
    )


def scratch_folder_failure(scratch_folder: Path, reason: str) -> Failure:
    """The failure when the folder the running work block's timeline is built in cannot be used."""
    return Failure(
        kind="timeline_not_built",
        what_happened=f"The running work block could not be shown: {scratch_folder} could not be used ({reason}).",
        why=(
            "Goodall builds the running work block's timeline in that folder and deletes it again. Nothing about "
            "the work block was changed."
        ),
        what_to_do_next=(
            "Check that the log directory has free space and that this account can write to it, then run goodall "
            "timeline again."
        ),
        commands_to_try=("goodall timeline",),
    )

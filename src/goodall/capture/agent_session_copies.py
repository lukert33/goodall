"""The baseline: when a work block ends, copy every agent session that has a record inside it.

This is the one way agent sessions reach the log directory, for every
agent app (ADR 0019). It needs nothing from the application but
the files it already writes, which is why it carries to the next one.

How it works:

1. When a work block ends, whether by `goodall stop` or because goodall
   closed one nobody stopped, goodall.capture.work_block_commands leaves a note
   here saying the work block's agent sessions are still to be copied
   (note_work_block_to_copy): `transcript-sync/work-blocks-to-copy/<work
   block id>.json`, holding when it started and ended.
2. `goodall start`, `stop` and `status` then copy for every note
   (copy_ended_work_blocks). For each app family in APP_FAMILIES, every
   agent session in the eval account is looked at, whatever folder it ran
   in, because the eval account is the boundary of the eval; those with a
   record inside the work block are copied, byte for byte, in the
   application's own layout (goodall.capture.verbatim_copies). An agent session
   with no record inside the work block is not copied.
3. A note is removed once everything was copied. If something went wrong
   (the log directory is full, a file cannot be read), the note stays and
   the next goodall start, stop or status tries again, so a failed copy is
   never forgotten.

Who calls it: goodall.capture.work_block_commands. Not on the hook path: hooks
copy nothing.

Decisions a reader would otherwise reverse-engineer:

- The note is written before the work block's record is saved and its
  marker removed, so a goodall killed at any moment in between still
  copies later. A note for a work block that then ends again, at another
  moment, is simply replaced.
- An agent session is copied whole, including records from before or
  after the work block: a raw record is never cut (ADR 0003). Which
  records fall inside which work block is worked out later, from the
  copies.
- Copying happens once, when the work block ends. An agent still writing
  after `goodall stop` leaves records the copy does not hold; they are
  copied when a later work block that the agent session also belongs to
  ends, and not otherwise (docs/capture/source-applications.md).
- A file goodall had to skip among an agent session's files (one it
  cannot read, a symbolic link, a special file) is a problem like any
  other: the rest is copied, the note stays, and every goodall start,
  stop and status says so until someone has looked. In an eval, a record
  with a hole nobody noticed is the worse failure.
- An agent session whose copies a person deleted (`goodall delete`,
  goodall.capture.work_block_deletion) is never copied again, even when it has
  records inside a later work block: the application still holds it, and
  without a list of them the next work block's end would copy it back,
  whole. The list is `transcript-sync/deleted-agent-sessions.json`. When
  it cannot be read, nothing is copied at all and the note stays, because
  copying back what a person deleted is worse than copying late. A
  deleted agent session that has a record inside the work block being
  copied is counted, so `goodall stop` can say that work block's capture
  is missing one on purpose; nothing about it is a problem.
- A session goodall started itself is copied apart from `transcripts/`
  (goodall.capture.goodall_started_sessions), but only when its own
  transcript bears out the record saying so
  (claude_family.opens_as_goodall_run). The record could have been written
  by hand, and keeping a person's session apart would take their work out
  of the timeline and the Scout export. A session whose transcript does
  not bear its record out is copied as the person's, and noted, and goodall
  warns of it; that is a warning, not a problem, so it never keeps a work
  block's note.
- A fork a person made of such a session (`claude --resume <id>
  --fork-session`) has an id no record names, but its transcript copies
  goodall's opening, a note's prose included, so it is copied apart too
  (is_fork_of_goodall_started_session). Being a fork is checked only for a
  session with a record inside the work block, after the cheaper checks,
  because it reads the transcript and copying looks at every session in
  the account.
"""

import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path

from goodall.capture import (
    antigravity_family,
    claude_family,
    codex_family,
    goodall_started_sessions,
    records,
    work_blocks,
)
from goodall.capture.source_applications import AgentSession, AppFamily
from goodall.capture.verbatim_copies import (
    FILE_PERMISSIONS,
    SYNC_FOLDER_NAME,
    TEMPORARY_SUFFIX,
    describe_error,
    describe_skipped,
    held_lock,
    make_folders,
    remove_stale_temporary_files,
)

# Every app family goodall captures. To add one, write its module as
# goodall.capture.claude_family is written and add its APP_FAMILY here; nothing
# else in goodall needs to change for its agent sessions to be copied.
APP_FAMILIES: list[AppFamily] = [claude_family.APP_FAMILY, antigravity_family.APP_FAMILY, codex_family.APP_FAMILY]

# The folder, inside `transcript-sync/` in the log directory, holding one
# note for each ended work block whose agent sessions are still to be
# copied. The notes end in `.json`, never `.jsonl` (the trap is described
# at SYNC_FOLDER_NAME).
TO_COPY_FOLDER_NAME = "work-blocks-to-copy"

# The lock held while copying, so two goodall commands run at the same
# moment (a `goodall status` in one terminal, a `goodall stop` in another)
# never copy the same files at once.
COPYING_LOCK_NAME = "copying-agent-sessions"

# The file, inside `transcript-sync/`, listing the agent sessions a person
# deleted, which are never copied again, as JSON:
# {"deleted_agent_sessions": [{"app_family": "Claude", "id": "..."}, ...]}.
DELETED_FILE_NAME = "deleted-agent-sessions.json"
DELETED_LOCK_NAME = "deleted-agent-sessions"

# How long goodall keeps looking for a session it started that has written
# nothing it can find. Such a session most likely never ran (the program
# was missing, or stopped before its first record), so there is nothing to
# copy; after this long its note is dropped rather than warned about for
# ever. Its record stays.
GOODALL_STARTED_SESSION_SEARCH_LIMIT = timedelta(days=1)


@dataclass
class CopyResult:
    """What copying for one or more ended work blocks did.

    `agent_sessions_copied` counts the agent sessions that had a record
    inside a work block and whose files are now in the log directory,
    whether or not they had changed since an earlier copy.
    `deleted_agent_sessions_left_out` counts those that had a record
    inside a work block and were not copied because a person deleted
    their copies earlier. `problems` holds a plain sentence for each thing
    that went wrong; while there is one, the work block's note stays and
    copying is tried again. `goodall_started_not_matching` holds the id of
    each session a record says goodall started whose transcript did not
    bear that out, noticed for the first time by this copying: it was
    treated as the person's, and noted
    (goodall_started_sessions.note_not_matching). That is a warning, never
    a problem: nothing is left to copy again.
    """

    agent_sessions_copied: int = 0
    earlier_copies_kept: int = 0
    deleted_agent_sessions_left_out: int = 0
    problems: list[str] = field(default_factory=list)
    goodall_started_not_matching: list[str] = field(default_factory=list)
    # Set only by copy_goodall_started_session: the session was in no
    # Claude config folder goodall looked in.
    not_found: bool = False

    def add(self, other: "CopyResult") -> None:
        """Take in what copying for another work block did."""
        self.agent_sessions_copied += other.agent_sessions_copied
        self.earlier_copies_kept += other.earlier_copies_kept
        self.deleted_agent_sessions_left_out += other.deleted_agent_sessions_left_out
        self.problems.extend(other.problems)
        self.goodall_started_not_matching.extend(other.goodall_started_not_matching)


def note_file(log_directory: Path, work_block_id: str) -> Path:
    """Where the note for one ended work block is kept."""
    return log_directory / SYNC_FOLDER_NAME / TO_COPY_FOLDER_NAME / f"{work_block_id}.json"


def note_work_block_to_copy(log_directory: Path, work_block_id: str, started_at: datetime, ended_at: datetime) -> None:
    """Leave a note that an ended work block's agent sessions are still to be copied.

    Written whole and then renamed into place, so a reader never sees half
    a note, and a note already there for the same work block is replaced.
    Raises OSError when the log directory cannot be written.
    """
    note_folder = make_folders(log_directory, [SYNC_FOLDER_NAME, TO_COPY_FOLDER_NAME])
    note = {
        "work_block_id": work_block_id,
        "started_at": work_blocks.format_timestamp(started_at),
        "ended_at": work_blocks.format_timestamp(ended_at),
    }
    temporary_file = note_folder / f".{work_block_id}.{secrets.token_hex(4)}{TEMPORARY_SUFFIX}"
    try:
        descriptor = os.open(temporary_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_PERMISSIONS)
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
            json.dump(note, temporary, indent=2)
            temporary.write("\n")
        os.replace(temporary_file, note_file(log_directory, work_block_id))
    finally:
        temporary_file.unlink(missing_ok=True)


def work_blocks_to_copy(log_directory: Path) -> list[str]:
    """The ids of the ended work blocks whose agent sessions are still to be copied, oldest first.

    A work block's id begins with the moment it started, so sorting the
    ids puts the oldest first. None when the folder is missing.
    """
    work_block_ids = []
    try:
        with os.scandir(log_directory / SYNC_FOLDER_NAME / TO_COPY_FOLDER_NAME) as entries:
            for entry in entries:
                if entry.name.endswith(".json") and entry.is_file(follow_symlinks=False):
                    work_block_ids.append(entry.name.removesuffix(".json"))
    except FileNotFoundError:
        return []
    return sorted(work_block_ids)


def read_note(log_directory: Path, work_block_id: str) -> tuple[datetime, datetime] | None:
    """When the work block of one note started and ended; None when the note cannot be read as one.

    Raises FileNotFoundError when there is no note.
    """
    note_text = note_file(log_directory, work_block_id).read_text(encoding="utf-8")
    try:
        note = json.loads(note_text)
        started_at = datetime.fromisoformat(note["started_at"])
        ended_at = datetime.fromisoformat(note["ended_at"])
    except (ValueError, KeyError, TypeError):
        return None
    if started_at.tzinfo is None or ended_at.tzinfo is None:
        return None
    return started_at, ended_at


def note_agent_sessions_deleted(log_directory: Path, agent_sessions: list[tuple[str, str]]) -> None:
    """Add agent sessions, as (app family name, id), to the list of those never to be copied again.

    Under its own lock the list is read, the new ones are added after it,
    and the whole file is replaced by renaming a temporary file over it, so
    a reader never sees half of it. A list goodall cannot read is not
    replaced, because that would forget what it held: this raises OSError
    instead, and the caller deletes nothing.
    """
    with held_lock(log_directory, DELETED_LOCK_NAME, "another goodall command noting deleted agent sessions"):
        deleted = read_deleted_agent_sessions(log_directory)
        if deleted is None:
            raise OSError(f"the list of deleted agent sessions, {deleted_file(log_directory)}, cannot be read")
        entries = []
        for app_family_name, agent_session_id in sorted(deleted):
            entries.append({"app_family": app_family_name, "id": agent_session_id})
        for app_family_name, agent_session_id in agent_sessions:
            if (app_family_name, agent_session_id) not in deleted:
                deleted.add((app_family_name, agent_session_id))
                entries.append({"app_family": app_family_name, "id": agent_session_id})
        sync_folder = make_folders(log_directory, [SYNC_FOLDER_NAME])
        temporary_file = sync_folder / f".{DELETED_FILE_NAME}.{secrets.token_hex(4)}{TEMPORARY_SUFFIX}"
        try:
            descriptor = os.open(temporary_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_PERMISSIONS)
            with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
                json.dump({"deleted_agent_sessions": entries}, temporary, indent=2)
                temporary.write("\n")
            os.replace(temporary_file, deleted_file(log_directory))
        finally:
            temporary_file.unlink(missing_ok=True)


def deleted_file(log_directory: Path) -> Path:
    """Where the list of deleted agent sessions is kept."""
    return log_directory / SYNC_FOLDER_NAME / DELETED_FILE_NAME


def read_deleted_agent_sessions(log_directory: Path) -> set[tuple[str, str]] | None:
    """The agent sessions a person deleted, as (app family name, id); None when the list cannot be read.

    No file means none was ever deleted. A file that cannot be read, or is
    not the JSON goodall writes, is None, never an empty list: the caller
    must not take it to mean that nothing was deleted.
    """
    try:
        text = deleted_file(log_directory).read_text(encoding="utf-8")
    except FileNotFoundError:
        return set()
    except (OSError, UnicodeDecodeError):
        return None
    try:
        values = json.loads(text)
    except ValueError:
        return None
    if not isinstance(values, dict) or not isinstance(values.get("deleted_agent_sessions"), list):
        return None
    deleted = set()
    for entry in values["deleted_agent_sessions"]:
        if not isinstance(entry, dict):
            return None
        app_family_name = entry.get("app_family")
        agent_session_id = entry.get("id")
        if not isinstance(app_family_name, str) or not isinstance(agent_session_id, str):
            return None
        deleted.add((app_family_name, agent_session_id))
    return deleted


def copy_ended_work_blocks(log_directory: Path, now: datetime) -> CopyResult:
    """Copy the agent sessions of every ended work block that still has a note, and say what happened.

    Never raises for anything on the disk: whatever cannot be read or
    written becomes one of the result's problems, and the rest is still
    copied. With no note there is nothing to look at, so a `goodall status`
    run while nothing is waiting costs one folder listing.
    """
    result = CopyResult()
    try:
        work_block_ids = work_blocks_to_copy(log_directory)
    except OSError as error:
        result.problems.append(f"The work blocks still to copy, in the log directory: {describe_error(error)}.")
        return result
    for work_block_id in work_block_ids:
        result.add(copy_work_block(log_directory, work_block_id, now))
    result.add(copy_finished_goodall_started_sessions(log_directory, now))
    return result


# ---------------------------------------------------------------------------
# Sessions goodall started itself (goodall.capture.goodall_started_sessions)


def goodall_started_sessions_to_copy(log_directory: Path) -> list[str]:
    """The ids of the sessions goodall started and has not copied yet, in name order."""
    folder = log_directory / SYNC_FOLDER_NAME / goodall_started_sessions.TO_COPY_FOLDER_NAME
    if not folder.is_dir():
        return []
    agent_session_ids = []
    for path in sorted(folder.iterdir()):
        if path.suffix == ".json" and records.CLAUDE_SESSION_ID_PATTERN.fullmatch(path.stem):
            agent_session_ids.append(path.stem)
    return agent_session_ids


def copy_finished_goodall_started_sessions(log_directory: Path, now: datetime) -> CopyResult:
    """Copy each session goodall started that is still to be copied and has surely finished.

    What starts a session copies it as soon as it ends; this catches one
    left behind when goodall was stopped first. One started less than
    goodall_started_sessions.RUNNING_LIMIT ago is left for later, since it
    may still be running. One still not found after
    GOODALL_STARTED_SESSION_SEARCH_LIMIT is no longer looked for.

    What is copied here is not counted in `agent_sessions_copied`, which
    `goodall status` reports as the agent sessions of ended work blocks;
    only problems are reported. Never raises for anything on the disk.
    """
    result = CopyResult()
    try:
        agent_session_ids = goodall_started_sessions_to_copy(log_directory)
    except OSError as error:
        result.problems.append(
            f"The sessions goodall started that are still to copy, in the log directory: {describe_error(error)}."
        )
        return result
    for agent_session_id in agent_session_ids:
        note_path = goodall_started_sessions.to_copy_note(log_directory, agent_session_id)
        note = goodall_started_sessions.read_record(note_path)
        if note is None:
            # When the session started is unknown, so it may still be running.
            result.problems.append(
                f"The note that the Claude agent session goodall started, {agent_session_id}, is still to be "
                f"copied, {note_path}, cannot be read; check the session has ended, then delete the note and run "
                "goodall status to copy it."
            )
            continue
        if now < note.started_at + goodall_started_sessions.RUNNING_LIMIT:
            continue
        # Nothing ended this run, or it would have been copied then. Its
        # note no longer opens the gate, and is cleared away here.
        goodall_started_sessions.remove_run_notes(log_directory, agent_session_id)
        copied = copy_goodall_started_session(log_directory, agent_session_id, now)
        if copied.not_found and now >= note.started_at + GOODALL_STARTED_SESSION_SEARCH_LIMIT:
            note_path.unlink(missing_ok=True)
            continue
        result.problems.extend(copied.problems)
        result.deleted_agent_sessions_left_out += copied.deleted_agent_sessions_left_out
        result.goodall_started_not_matching.extend(copied.goodall_started_not_matching)
    return result


def copy_goodall_started_session(log_directory: Path, agent_session_id: str, now: datetime) -> CopyResult:
    """Copy one session goodall started, whole and byte for byte, and remove its note if all went well.

    Called by whatever started the session, once the program has ended,
    whether or not a work block was active: the session is goodall's
    work, so it is copied on its own and nothing else is (no other agent
    session running at the same moment). The copy goes in
    goodall_started_sessions.COPIES_FOLDER_NAME, laid out inside as the log
    directory's own copies are, and never in `transcripts/`. Only the Claude family is
    started today. A session a person deleted the copies of is not copied
    again.

    A session whose transcript does not open as goodall's own run does
    (claude_family.opens_as_goodall_run) is not goodall's, whatever its
    record says: it is not copied here, it is noted, and its note to copy
    is removed. If it has records inside a work block, that work block's
    copying puts it in `transcripts/` as the person's. Never raises for
    anything on the disk.
    """
    result = CopyResult()
    described = f"The Claude agent session goodall started, {agent_session_id},"
    try:
        with held_lock(log_directory, COPYING_LOCK_NAME, "another goodall command copying agent sessions"):
            deleted = read_deleted_agent_sessions(log_directory)
            if deleted is None:
                result.problems.append(
                    f"The list of agent sessions a person deleted, {deleted_file(log_directory)}, cannot be read, "
                    "so goodall copies nothing until it can, rather than copy back what was deleted."
                )
                return result
            if (claude_family.APP_FAMILY.name, agent_session_id) in deleted:
                result.deleted_agent_sessions_left_out += 1
            else:
                found = claude_family.APP_FAMILY.find_agent_sessions(log_directory)
                matching = []
                for agent_session in found.agent_sessions:
                    if agent_session.id == agent_session_id:
                        matching.append(agent_session)
                if not matching:
                    result.not_found = True
                    result.problems.extend(found.problems)
                    result.problems.append(
                        f"{described} was not found in any Claude config folder, so it is not copied yet."
                    )
                copies_root = log_directory / goodall_started_sessions.COPIES_FOLDER_NAME
                for agent_session in matching:
                    if not claude_family.opens_as_goodall_run(agent_session):
                        note_goodall_started_not_matching(log_directory, agent_session.id, now, result)
                        continue
                    make_folders(log_directory, [goodall_started_sessions.COPIES_FOLDER_NAME])
                    copying = claude_family.APP_FAMILY.copy_agent_session(agent_session, copies_root, now)
                    if copying.skipped:
                        result.problems.append(f"{described}: {describe_skipped(copying.skipped)}.")
                    result.agent_sessions_copied += 1
                    result.earlier_copies_kept += copying.earlier_copies_kept()
            if not result.problems:
                goodall_started_sessions.to_copy_note(log_directory, agent_session_id).unlink(missing_ok=True)
    except TimeoutError as error:
        result.problems.append(f"Copying agent sessions did not start: {error}.")
    except OSError as error:
        result.problems.append(f"{described} {describe_error(error)}.")
    return result


def copy_work_block(log_directory: Path, work_block_id: str, now: datetime) -> CopyResult:
    """Copy the agent sessions of one ended work block, from every app family, and remove its note if all went well.

    With no note for the work block, nothing is done: another goodall has
    already copied for it. Never raises for anything on the disk.
    """
    result = CopyResult()
    try:
        times = read_note(log_directory, work_block_id)
    except FileNotFoundError:
        return result
    except (OSError, UnicodeDecodeError) as error:
        result.problems.append(f"The note for work block {work_block_id}: {describe_note_error(error)}.")
        return result
    if times is None:
        result.problems.append(
            f"The note for work block {work_block_id}, {note_file(log_directory, work_block_id)}, does not say when "
            "the work block started and ended, so goodall cannot tell which agent sessions belong to it."
        )
        return result
    started_at, ended_at = times
    try:
        with held_lock(log_directory, COPYING_LOCK_NAME, "another goodall command copying agent sessions"):
            deleted = read_deleted_agent_sessions(log_directory)
            if deleted is None:
                result.problems.append(
                    f"The list of agent sessions a person deleted, {deleted_file(log_directory)}, cannot be read, "
                    "so goodall copies nothing until it can, rather than copy back what was deleted."
                )
                return result
            # Goodall's own sessions are copied on their own, never with a
            # work block's (goodall.capture.goodall_started_sessions). The
            # exception is one a person went on to work in during this
            # work block, which only a heartbeat can say: goodall's own run
            # leaves none.
            goodall_started: set[tuple[str, str]] = set()
            for session in goodall_started_sessions.read_goodall_started_sessions(log_directory):
                goodall_started.add((session.app_family, session.agent_session_id))
            resumed_by_the_person: set[tuple[str, str]] = set()
            for claude_session in work_blocks.read_claude_sessions(log_directory, work_block_id):
                if (claude_family.APP_FAMILY.name, claude_session) in goodall_started:
                    resumed_by_the_person.add((claude_family.APP_FAMILY.name, claude_session))
            for app_family in APP_FAMILIES:
                copy_agent_sessions_inside(
                    app_family,
                    log_directory,
                    started_at,
                    ended_at,
                    now,
                    result,
                    deleted,
                    goodall_started,
                    resumed_by_the_person,
                )
                for copies_folder_name in app_family.copies_folder_names:
                    remove_stale_temporary_files(log_directory / copies_folder_name, now)
            if not result.problems:
                note_file(log_directory, work_block_id).unlink(missing_ok=True)
    except TimeoutError as error:
        result.problems.append(f"Copying agent sessions did not start: {error}.")
    except OSError as error:
        result.problems.append(f"The log directory: {describe_error(error)}.")
    return result


def describe_note_error(error: OSError | UnicodeDecodeError) -> str:
    """What went wrong reading a note, in a few words."""
    if isinstance(error, OSError):
        return describe_error(error)
    return "it is not text goodall can read"


class GoodallStartedCopy(Enum):
    """How an agent session is copied, given whether a record says goodall started it (how_to_copy_goodall_started)."""

    # No record says goodall started it: the person's, into the log directory's own copies.
    AS_THE_PERSONS = "as the person's"
    # A record says so, and its transcript bears that out: copy_goodall_started_session copies it.
    PASS_OVER = "pass over"
    # As PASS_OVER, but a person worked in it afterwards, so it is copied, into
    # goodall_started_sessions.COPIES_FOLDER_NAME and never `transcripts/`.
    APART = "apart"
    # A record says so, and its transcript does not bear that out: the
    # person's, copied as AS_THE_PERSONS is, and the record is noted.
    AS_THE_PERSONS_AND_NOTED = "as the person's, and noted"


def how_to_copy_goodall_started(
    app_family: AppFamily,
    agent_session: AgentSession,
    goodall_started: set[tuple[str, str]],
    resumed_by_the_person: set[tuple[str, str]],
) -> GoodallStartedCopy:
    """Say how to copy one agent session, by whether a record says goodall started it and whether that is borne out.

    Both a work block's copying (copy_agent_sessions_inside) and the
    running work block's timeline (goodall.attribution.timeline_active)
    ask this, so the two cannot drift apart. `goodall_started` and
    `resumed_by_the_person` hold (app family name, agent session id)
    pairs. The timeline passes an empty `resumed_by_the_person`: it shows
    goodall's session from its record instead, whoever worked in it.

    A record could have been written by hand, and trusting it would take
    the person's work out of `transcripts/`, and so out of the timeline
    and the Scout export. So a record counts only when the family's
    opens_as_goodall_run bears it out; goodall starts only Claude Code, so
    for every other family it never is. Reads the transcript only when a
    record names the session, and never raises.
    """
    key = (app_family.name, agent_session.id)
    if key not in goodall_started:
        return GoodallStartedCopy.AS_THE_PERSONS
    if not app_family.opens_as_goodall_run(agent_session):
        return GoodallStartedCopy.AS_THE_PERSONS_AND_NOTED
    if key in resumed_by_the_person:
        return GoodallStartedCopy.APART
    return GoodallStartedCopy.PASS_OVER


def copy_agent_sessions_inside(
    app_family: AppFamily,
    log_directory: Path,
    started_at: datetime,
    ended_at: datetime,
    now: datetime,
    result: CopyResult,
    deleted: set[tuple[str, str]],
    goodall_started: set[tuple[str, str]],
    resumed_by_the_person: set[tuple[str, str]],
) -> None:
    """Copy each of one app family's agent sessions that has a record inside the work block, adding to `result`.

    One agent session that cannot be read or copied becomes a problem, and
    the others are still copied. So does one with files that had to be
    skipped, though it counts as copied: the rest of it is. One in
    `deleted`, which a person deleted, is never copied; it is counted as
    left out when it has a record inside the work block. One in
    `goodall_started`, which goodall started itself, is passed over without
    a word: copy_goodall_started_session copies it. Unless it is also in
    `resumed_by_the_person`: a person worked in it during this work block,
    after goodall's run, so it is copied as the others are, but into
    goodall_started_sessions.COPIES_FOLDER_NAME. It still opens with what
    goodall gave the model, which may hold a note's prose, so it never
    goes in `transcripts/` (ADR 0031).

    Being in `goodall_started` counts only for a session whose own
    records bear it out (how_to_copy_goodall_started). Any other session
    a record names is copied as the person's, and noted. A session a
    person forked from one in `goodall_started` is copied apart as well
    (is_fork_of_goodall_started_session), for the same reason.
    """
    found = app_family.find_agent_sessions(log_directory)
    result.problems.extend(found.problems)
    for agent_session in found.agent_sessions:
        described = f"{app_family.name} agent session {agent_session.id}"
        how_to_copy = how_to_copy_goodall_started(app_family, agent_session, goodall_started, resumed_by_the_person)
        if how_to_copy is GoodallStartedCopy.PASS_OVER:
            continue
        copies_root = log_directory
        if how_to_copy is GoodallStartedCopy.APART:
            copies_root = log_directory / goodall_started_sessions.COPIES_FOLDER_NAME
        was_deleted = (app_family.name, agent_session.id) in deleted
        try:
            if not app_family.has_record_inside(agent_session, started_at, ended_at):
                continue
            if was_deleted:
                result.deleted_agent_sessions_left_out += 1
                continue
            if how_to_copy is GoodallStartedCopy.AS_THE_PERSONS_AND_NOTED:
                note_goodall_started_not_matching(log_directory, agent_session.id, now, result)
            if how_to_copy is GoodallStartedCopy.AS_THE_PERSONS and is_fork_of_goodall_started_session(
                app_family, agent_session, goodall_started
            ):
                copies_root = log_directory / goodall_started_sessions.COPIES_FOLDER_NAME
            if copies_root != log_directory:
                make_folders(log_directory, [goodall_started_sessions.COPIES_FOLDER_NAME])
            copying = app_family.copy_agent_session(agent_session, copies_root, now)
        except OSError as error:
            if was_deleted:
                # It would not have been copied anyway, so not being able
                # to read it is no problem and leaves nothing to try again.
                continue
            result.problems.append(f"{described}: {describe_error(error)}.")
            continue
        if copying.skipped:
            result.problems.append(f"{described}: {describe_skipped(copying.skipped)}.")
        result.agent_sessions_copied += 1
        result.earlier_copies_kept += copying.earlier_copies_kept()


def is_fork_of_goodall_started_session(
    app_family: AppFamily, agent_session: AgentSession, goodall_started: set[tuple[str, str]]
) -> bool:
    """True when the agent session is a fork of one goodall started, borne out by its own opening.

    A fork (claude_family.forked_from) has an id of its own, which no
    record names, but it begins with a copy of goodall's run: what goodall
    gave the model, which may hold a note's prose (ADR 0031). It counts
    only when it names a session in `goodall_started` and also opens as
    goodall's run does, the same check that bears out a record, so that a
    session that merely names goodall's is still the person's. Reads the
    transcript's opening, so callers ask it only of a session with a record
    inside the work block. Never raises.
    """
    if not goodall_started:
        return False
    forked_from = app_family.forked_from(agent_session)
    if forked_from is None or (app_family.name, forked_from) not in goodall_started:
        return False
    return app_family.opens_as_goodall_run(agent_session)


def codex_threads_to_copy(log_directory: Path, started_at: datetime, ended_at: datetime) -> tuple[str, ...]:
    """The ids of the Codex threads the copy of this work block takes, sorted, for its record to name.

    Codex tells goodall nothing while a work block runs, so goodall.capture.
    work_block_commands asks this as the work block ends, before its record
    is saved, and writes the answer into the record's `codex_thread_ids`.
    The copy itself comes later, so this chooses exactly as
    copy_agent_sessions_inside does: a thread with a record inside the work
    block, read with the very same test, less any a person deleted. Being a
    session goodall started never leaves a Codex thread out there (only a
    Claude session's transcript can bear that out), so it does not here.

    Never raises, and never stops a work block from ending: a thread that
    cannot be read is left out, as the copy leaves it out, and the copy
    reports it to the person. Trap: when the list of deleted agent sessions
    cannot be read, no thread is left out for being deleted, because the
    copy waits until it can read the list and a record is written only
    once; a thread deleted earlier may then be named with no copy of it.
    """
    deleted = read_deleted_agent_sessions(log_directory)
    if deleted is None:
        deleted = set()
    found = codex_family.APP_FAMILY.find_agent_sessions(log_directory)
    thread_ids = []
    for agent_session in found.agent_sessions:
        if (codex_family.APP_FAMILY.name, agent_session.id) in deleted:
            continue
        try:
            if not codex_family.APP_FAMILY.has_record_inside(agent_session, started_at, ended_at):
                continue
        except OSError:
            continue
        thread_ids.append(agent_session.id)
    return tuple(sorted(thread_ids))


def note_goodall_started_not_matching(
    log_directory: Path, agent_session_id: str, now: datetime, result: CopyResult
) -> None:
    """Note that a record says goodall started a session its transcript says it did not, adding to `result`.

    Added to `result` only the first time, so `goodall stop` warns of it
    once, and `goodall status` from the note after. A note that cannot be
    written is not a copy problem, which would keep a work block's note
    and copy it again for nothing: it is added all the same, so this
    command still warns.
    """
    try:
        if not goodall_started_sessions.note_not_matching(log_directory, agent_session_id, now):
            return
    except OSError:
        pass
    result.goodall_started_not_matching.append(agent_session_id)

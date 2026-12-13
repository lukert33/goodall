"""Agent sessions goodall starts itself, such as a headless Claude Code asked to summarize a work block (ADR 0038).

When a person asks for something a model writes, goodall starts the
person's own agent program through the runner. That session must pass the
prompt gate whether or not a work block is active, must not be taken for
the person's work, and must still be copied verbatim and marked as
goodall's. This module is the mark: before starting the program, the caller
asks start_goodall_session for an id, which writes a record of it in the
log directory, and passes the program the arguments and environment that
come back. It also leaves a note that the session is still to be copied,
and a note that the run is under way. When the program has exited, the
caller says so with end_goodall_session. The record stays, so anything
computed later can tell the session was goodall's.

Who calls it: whatever starts such a session (the model-written part of a
work block summary first), and goodall.capture.hook, which asks let_through
on a prompt and is_goodall_started_session on every other event. goodall.capture.agent_session_copies
copies the session once it has finished.

The record is `goodall-started-sessions/<agent session id>.json` in the log
directory, written once and never changed:

    {"schema_version": 1, "app_family": "Claude",
     "agent_session_id": "<lowercase UUID>",
     "started_at": "2026-12-07T18:00:00Z", "purpose": "work_block_summary",
     "work_block_id": "20261207T175000Z-ada-lovelace-0a1b2c3d"}

`work_block_id` names the work block the session is about, or is null
when it is about none. It is there so that deleting a work block can
find what goodall fed a model about it. Deleting a work block also takes
a session a person went on to work in during it, whatever it is about
(goodall.capture.work_block_deletion).

The copy of the session goes in `goodall-started-session-copies/` in the
log directory, laid out inside as the log directory's own copies are
(`transcripts/`, `claude-config/`). It is never in `transcripts/`: what
goodall gives the model may hold a note's prose, and the Scout export
reads `transcripts/` whole (ADR 0031). A work block's copying leaves such
a session out for the same reason, even when it ran inside the block,
unless a person went on to work in it during the block: then it is copied
with the block, into this same folder. All of this holds only for a
session whose transcript bears out its record (below).

Decisions a reader would otherwise reverse-engineer:

- Goodall chooses the session's id and passes it with `--session-id`, so it
  is known before the program starts and the hook can match it exactly.
- How the hook knows: the environment variable GOODALL_STARTED_SESSION
  names the session, a record of that session exists, and the run goodall
  made is under way (next point). Claude Code passes its own environment
  to its hooks. The variable alone opens nothing, and the record alone
  opens nothing: an ordinary session has no variable, and a `claude`
  started by a tool inside goodall's session inherits the variable but has
  an id of its own, so it meets the gate as every session does. This is
  honest, not a lock: anything in the eval account that can write the log
  directory could forge all three, as it could forge a heartbeat.
- The record alone is not trusted when copying. A record written by hand
  naming a person's own session would otherwise have that session copied
  here instead of into `transcripts/`, taking the person's work out of the
  timeline and the Scout export. So goodall.capture.agent_session_copies
  treats a session as goodall's only when its transcript opens as a run
  goodall starts does (goodall.capture.claude_family.opens_as_goodall_run:
  one headless prompt, tools off). One that does not is copied as the
  person's, and noted in `transcript-sync/goodall-started-sessions-not-matching/`
  (note_not_matching), which goodall start, stop and status warn of until
  a person deletes the note. The trap: a person's own headless run of one
  prompt with tools off opens the same way, and still passes, with
  anything done in it after resuming it.
- The mark is good for the one run goodall made, and no longer. A note in
  `transcript-sync/goodall-started-session-runs/<agent session id>.json`
  says the run is under way and names the goodall process that started
  the program. The session is goodall's only while that note is there and
  that process is alive and this account's: end_goodall_session removes the note when the
  program has exited, and a goodall that was stopped first takes the mark
  with it. The process named is goodall's own, not the program's, because
  the note is written before the program starts and goodall waits for
  the program to exit. So a person who resumes goodall's session
  afterwards meets the gate as usual, and their work there is recorded as
  theirs.
- The run sends one prompt, and the gate lets one through. Passing it
  leaves `<agent session id>.prompt` beside the run's note, made in one
  step that fails when the file is there, so a second prompt under the
  same id, even while the run is under way, is not goodall's: it meets
  the gate as any session's does. The run's other events are still
  goodall's until the run ends. A caller that needs a second prompt starts
  a second session.
- A session goodall started leaves no heartbeat, even inside a work block:
  its prompts are goodall's, so it is not listed among the work block's
  agent sessions and does not keep an idle work block alive. It is copied
  on its own, by id, and by a work block's copying only when that work
  block's heartbeats name it, which says a person resumed it there.
- The note that a session is still to be copied is put back by the hook
  whenever the session passes the gate without one, so every prompt let
  through as goodall's is copied later, even one whose record was written
  by hand, or that ran on after what started it copied it.
- RUNNING_LIMIT after it started the mark ends whatever else is true, so
  a note left behind by a stopped goodall cannot come back to life when
  the system gives its process number to another process.
- A program started with Claude Code's `--bare` runs no hooks at all, so
  it needs none of this, but its config folder is then not remembered
  either; start it without `--bare`.
- In mixed account mode the gate refuses nothing anyway, but the session
  is still recorded and copied outside a work block: it is goodall's own
  work, done because the person asked for it, not the person's other use
  of the account (ADR 0021 is about that).
- It is recognized only after local settings and the log directory are
  found, since its record lives there; goodall not set up lets it through
  with a notice, as it does any prompt (goodall-kbl1).
- Standard library only: the hook imports this module (AGENTS.md
  invariant 7). Asked when the variable is not set, the check reads
  nothing, so the prompt gate stays as fast as before.
"""

import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.capture import records
from goodall.capture.verbatim_copies import SYNC_FOLDER_NAME, make_folders

# The environment variable naming the session goodall started; the hooks of
# that session see it because Claude Code passes its environment on.
ENVIRONMENT_VARIABLE = "GOODALL_STARTED_SESSION"

# The folder, directly inside the log directory, holding one record for
# each agent session goodall started.
FOLDER_NAME = "goodall-started-sessions"

# The folder, directly inside the log directory, holding the copies of the
# sessions goodall started, laid out inside as the log directory's own
# copies are. Kept apart from `transcripts/`, which the Scout export reads.
COPIES_FOLDER_NAME = "goodall-started-session-copies"

# The folder, inside `transcript-sync/`, holding a note for each run goodall
# has under way (`<agent session id>.json`) and, once that run's one prompt
# has passed the gate, an empty `<agent session id>.prompt` beside it.
# end_goodall_session removes both.
RUNS_FOLDER_NAME = "goodall-started-session-runs"

RUN_SCHEMA_VERSION = 1

# The folder, inside `transcript-sync/`, holding a note for each session
# goodall started and has not copied yet. goodall.capture.agent_session_copies
# removes a note once its session is copied. The note is written with the
# record, before the program starts, so a goodall stopped mid-run still
# copies the session later.
TO_COPY_FOLDER_NAME = "goodall-started-sessions-to-copy"

SCHEMA_VERSION = 1

# The folder, inside `transcript-sync/`, holding a note for each session a
# record here names whose transcript does not open as goodall's own run
# does (claude_family.opens_as_goodall_run), so it was copied as the
# person's. Each note is written once, and stays until a person deletes it
# after looking; while one is there, goodall start, stop and status warn.
NOT_MATCHING_FOLDER_NAME = "goodall-started-sessions-not-matching"

NOT_MATCHING_SCHEMA_VERSION = 1

# The one app family goodall starts today (ADR 0038: Claude Code first).
CLAUDE_APP_FAMILY = "Claude"

# What a purpose may be: one plain lowercase word, underscores allowed, so a
# record never carries what the person asked for.
PURPOSE_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")

FILE_PERMISSIONS = 0o600

# How long after it starts a session goodall started may run. The mark
# ends then even if the run's note is still there and names a live process
# (see the top of this file), and goodall's own commands copy a session
# left uncopied only once this long has passed, since before then it may
# still be running. A summary takes minutes.
RUNNING_LIMIT = timedelta(hours=1)


@dataclass(frozen=True)
class GoodallStartedSession:
    """The record of one agent session goodall started: which, when, and for what."""

    app_family: str
    agent_session_id: str
    started_at: datetime
    purpose: str
    work_block_id: str | None

    def claude_arguments(self) -> list[str]:
        """What to add to `claude`'s arguments so the session gets the id recorded for it."""
        return ["--session-id", self.agent_session_id]

    def environment(self) -> dict[str, str]:
        """The environment variable to give the program (the runner's `extra_environment`), so its hooks know it."""
        return {ENVIRONMENT_VARIABLE: self.agent_session_id}


def record_file(log_directory: Path, agent_session_id: str) -> Path:
    """Where the record of one session goodall started is kept."""
    return log_directory / FOLDER_NAME / f"{agent_session_id}.json"


def start_goodall_session(
    log_directory: Path, now: datetime, purpose: str, work_block_id: str | None = None
) -> GoodallStartedSession:
    """Choose an id for a Claude Code session goodall is about to start, and record that goodall starts it.

    Call it just before starting the program, then pass the program
    claude_arguments() and environment(), wait for it to exit, and call
    end_goodall_session, whether or not the program ran (a `finally`).
    The process that calls this must be the one that waits: the session
    passes the gate only while this process is alive. `work_block_id` is
    the work block the session is about, if any. Raises ValueError for a purpose
    that is not one plain word or a work block id that is not one, and
    OSError when the log directory cannot be written: a session goodall
    could not mark must not be started.
    """
    if not PURPOSE_PATTERN.fullmatch(purpose):
        raise ValueError(f"A purpose is one lowercase word, such as work_block_summary, not {purpose!r}.")
    if work_block_id is not None and not records.RECORD_ID_PATTERN.fullmatch(work_block_id):
        raise ValueError(f"{work_block_id!r} is not a work block id.")
    session = GoodallStartedSession(
        app_family=CLAUDE_APP_FAMILY,
        agent_session_id=str(uuid.uuid4()),
        started_at=now.astimezone(UTC),
        purpose=purpose,
        work_block_id=work_block_id,
    )
    make_folders(log_directory, [FOLDER_NAME])
    values = {
        "schema_version": SCHEMA_VERSION,
        "app_family": session.app_family,
        "agent_session_id": session.agent_session_id,
        "started_at": format_time(session.started_at),
        "purpose": session.purpose,
        "work_block_id": session.work_block_id,
    }
    text = json.dumps(values) + "\n"
    write_new_file(record_file(log_directory, session.agent_session_id), text)
    make_folders(log_directory, [SYNC_FOLDER_NAME, TO_COPY_FOLDER_NAME])
    write_new_file(to_copy_note(log_directory, session.agent_session_id), text)
    run_values = {
        "schema_version": RUN_SCHEMA_VERSION,
        "agent_session_id": session.agent_session_id,
        "started_at": format_time(session.started_at),
        "process_id": os.getpid(),
    }
    make_folders(log_directory, [SYNC_FOLDER_NAME, RUNS_FOLDER_NAME])
    write_new_file(run_note(log_directory, session.agent_session_id), json.dumps(run_values) + "\n")
    return session


def end_goodall_session(log_directory: Path, session: GoodallStartedSession) -> None:
    """Say that the run goodall started has ended: from now on the session is gated as any other is.

    Call it once the program has exited, before copying the session.
    Calling it twice does nothing more. Never raises: a note that cannot
    be removed stops counting when this goodall exits.
    """
    remove_run_notes(log_directory, session.agent_session_id)


def remove_run_notes(log_directory: Path, agent_session_id: str) -> None:
    """Remove the note that a run is under way, and the one that its prompt has passed. Never raises."""
    # The run's note goes first, and the prompt's only once it is gone:
    # the prompt's note alone opens nothing, while the run's note alone
    # would let one more prompt through.
    try:
        run_note(log_directory, agent_session_id).unlink(missing_ok=True)
        prompt_passed_note(log_directory, agent_session_id).unlink(missing_ok=True)
    except OSError:
        pass


def run_note(log_directory: Path, agent_session_id: str) -> Path:
    """Where the note saying the run goodall started is under way is kept."""
    return log_directory / SYNC_FOLDER_NAME / RUNS_FOLDER_NAME / f"{agent_session_id}.json"


def prompt_passed_note(log_directory: Path, agent_session_id: str) -> Path:
    """Where the note saying the run's one prompt has passed the gate is kept."""
    return log_directory / SYNC_FOLDER_NAME / RUNS_FOLDER_NAME / f"{agent_session_id}.prompt"


def to_copy_note(log_directory: Path, agent_session_id: str) -> Path:
    """Where the note saying one session goodall started is still to be copied is kept."""
    return log_directory / SYNC_FOLDER_NAME / TO_COPY_FOLDER_NAME / f"{agent_session_id}.json"


def write_new_file(path: Path, text: str) -> None:
    """Write `text` to a file that must not exist yet; raises FileExistsError when it does."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_PERMISSIONS)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def format_time(moment: datetime) -> str:
    """A moment in UTC to the second, as goodall's records write it: `2026-12-07T18:00:00Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_goodall_started_session(log_directory: Path, claude_session: str | None, now: datetime) -> bool:
    """True when the hook firing now belongs to the run goodall started: the variable names the session, it was
    recorded, and the run is under way.

    Never raises. With the variable unset, nothing is read.
    """
    named = os.environ.get(ENVIRONMENT_VARIABLE, "")
    if named == "" or claude_session is None or named != claude_session:
        return False
    if not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(claude_session):
        return False
    session = read_record(record_file(log_directory, claude_session))
    if session is None or session.agent_session_id != claude_session:
        return False
    return run_is_under_way(log_directory, claude_session, now)


def run_is_under_way(log_directory: Path, agent_session_id: str, now: datetime) -> bool:
    """True when the run's note is there, the goodall process it names is alive, and RUNNING_LIMIT has not passed.

    Never raises. A note that cannot be read, or that names no process,
    says no run is under way.
    """
    try:
        values = json.loads(run_note(log_directory, agent_session_id).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(values, dict) or values.get("schema_version") != RUN_SCHEMA_VERSION:
        return False
    if values.get("agent_session_id") != agent_session_id:
        return False
    started_at_text = values.get("started_at")
    if not isinstance(started_at_text, str):
        return False
    try:
        started_at = datetime.strptime(started_at_text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return False
    if not started_at <= now < started_at + RUNNING_LIMIT:
        return False
    process_id = values.get("process_id")
    # True is an int to Python; 0 and negative numbers name groups of
    # processes to os.kill, never one process.
    if not isinstance(process_id, int) or isinstance(process_id, bool) or process_id <= 0:
        return False
    return process_is_alive(process_id)


def process_is_alive(process_id: int) -> bool:
    """True when a process with this number exists and is this account's. Sends nothing: signal 0 only asks.

    The process asked about is goodall's own, which always runs as this
    account. One that exists but belongs to another account (pid 1, say,
    written into a run's note by hand) is refused the signal with
    PermissionError, and is not goodall's, so it does not count.
    """
    try:
        os.kill(process_id, 0)
    except (OSError, OverflowError):
        return False
    return True


def let_through(log_directory: Path, claude_session: str | None, now: datetime) -> bool:
    """For the prompt gate: True for the one prompt of the run goodall started, and never again for that run.

    The prompt is let through as goodall's only when
    is_goodall_started_session says so and no prompt of this run has
    passed before. Passing is noted in one step that fails when the note
    is already there, so of two prompts arriving together one passes. When
    the note cannot be written the prompt is not goodall's, since nothing
    could then stop the next one.

    The note that the session is still to be copied is put back when it is
    missing, so a session that passes the gate as goodall's is always
    copied later, whoever wrote its record. That note failing to be
    written does not refuse the prompt. Never raises.
    """
    if not is_goodall_started_session(log_directory, claude_session, now) or claude_session is None:
        return False
    try:
        write_new_file(prompt_passed_note(log_directory, claude_session), "")
    except OSError:
        return False
    note = to_copy_note(log_directory, claude_session)
    if not note.exists():
        try:
            text = record_file(log_directory, claude_session).read_text(encoding="utf-8")
            make_folders(log_directory, [SYNC_FOLDER_NAME, TO_COPY_FOLDER_NAME])
            write_new_file(note, text)
        except (OSError, UnicodeDecodeError):
            pass
    return True


@dataclass(frozen=True)
class NotMatching:
    """A record of a session goodall started that the session's own transcript did not bear out.

    `noticed_at` is None when the note cannot be read; it is listed all the
    same, so the warning still names it.
    """

    agent_session_id: str
    record_file: Path
    noticed_at: datetime | None
    note_file: Path


def not_matching_note(log_directory: Path, agent_session_id: str) -> Path:
    """Where the note that one record did not match its session is kept."""
    return log_directory / SYNC_FOLDER_NAME / NOT_MATCHING_FOLDER_NAME / f"{agent_session_id}.json"


def note_not_matching(log_directory: Path, agent_session_id: str, now: datetime) -> bool:
    """Note that the record of `agent_session_id` did not match its transcript; True when the note is new.

    Written once: a note already there is kept as it is, so it says when
    goodall first noticed. Raises OSError when the log directory cannot be
    written.
    """
    values = {
        "schema_version": NOT_MATCHING_SCHEMA_VERSION,
        "agent_session_id": agent_session_id,
        "record_file": str(record_file(log_directory, agent_session_id)),
        "noticed_at": format_time(now),
    }
    make_folders(log_directory, [SYNC_FOLDER_NAME, NOT_MATCHING_FOLDER_NAME])
    try:
        write_new_file(not_matching_note(log_directory, agent_session_id), json.dumps(values) + "\n")
    except FileExistsError:
        return False
    return True


def read_not_matching(log_directory: Path) -> list[NotMatching]:
    """Every note that a record did not match its session, in name order. Never raises.

    Only a file named after a Claude session id counts, and the record it
    names is worked out from that id, never read from the note, so a note
    cannot point the warning at another file.
    """
    folder = log_directory / SYNC_FOLDER_NAME / NOT_MATCHING_FOLDER_NAME
    try:
        paths = sorted(folder.iterdir())
    except OSError:
        return []
    found = []
    for path in paths:
        if path.suffix != ".json" or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(path.stem):
            continue
        noticed_at = None
        try:
            values = json.loads(path.read_text(encoding="utf-8"))
            noticed_at = datetime.strptime(values["noticed_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError):
            pass
        found.append(NotMatching(path.stem, record_file(log_directory, path.stem), noticed_at, path))
    return found


def read_record(path: Path) -> GoodallStartedSession | None:
    """The record in `path`, or None when it cannot be read or is not one this goodall knows. Never raises."""
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(values, dict) or values.get("schema_version") != SCHEMA_VERSION:
        return None
    app_family = values.get("app_family")
    agent_session_id = values.get("agent_session_id")
    started_at_text = values.get("started_at")
    purpose = values.get("purpose")
    work_block_id = values.get("work_block_id")
    if not isinstance(app_family, str) or not isinstance(purpose, str) or not isinstance(started_at_text, str):
        return None
    if not isinstance(agent_session_id, str) or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(agent_session_id):
        return None
    if work_block_id is not None and (
        not isinstance(work_block_id, str) or not records.RECORD_ID_PATTERN.fullmatch(work_block_id)
    ):
        return None
    try:
        started_at = datetime.strptime(started_at_text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None
    return GoodallStartedSession(app_family, agent_session_id, started_at, purpose, work_block_id)


def read_goodall_started_sessions(log_directory: Path) -> list[GoodallStartedSession]:
    """Every session goodall started that this log directory records, oldest first.

    For anything computed from the records, such as the timeline, that must
    tell goodall's sessions from the person's. A file that is not a record
    this goodall can read is left out. Raises OSError only when the folder
    exists and cannot be listed.
    """
    folder = log_directory / FOLDER_NAME
    if not folder.is_dir():
        return []
    sessions = []
    for path in sorted(folder.iterdir()):
        if path.suffix != ".json":
            continue
        session = read_record(path)
        if session is not None and path.stem == session.agent_session_id:
            sessions.append(session)
    sessions.sort(key=lambda session: session.started_at)
    return sessions

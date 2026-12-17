"""The live state of a work block, kept as files in the log directory.

`goodall start`, `goodall stop` and `goodall status` (goodall.capture.work_block_commands
and goodall.capture.status) use this module, and so will the Claude Code hook: the
prompt gate asks `active_work_block` whether a work block is active, and
leaves a heartbeat with `record_heartbeat` each time it fires. That is why
this module imports only the standard library and goodall.capture.records, which
does too (ADR 0005), and why its two hook functions read a file or two and
never run a program.

Where the state lives, and why there (ADR 0008's reasoning): every file is
inside the log directory, under `work-blocks/`. When the log directory
cannot be reached, goodall cannot record, so there must be no way to look
"recording" without it; a marker kept anywhere else could say a work block
is active while nothing can be written.

    <log directory>/work-blocks/
        active-work-block.json      the marker: present exactly while a work block runs
        pause.json                  the pause: present while recording is paused, naming the paused work block
        stopped.json                the stop: present after the person chose goodall stop, until recording starts
        heartbeats/<id>.jsonl       one line per heartbeat of that work block
        time-limit-extensions/<id>.jsonl   one line each time the person kept recording past the time limit
        unrecorded/<id>.json        an ended work block's record, until it is in the record repo
        time-limit-warning.json     which work block's deadline goodall check-time-limit last warned of
        damaged-markers/...         markers goodall could not read, moved aside and kept

Decisions a reader would otherwise reverse-engineer (all PROVISIONAL):

- The marker holds the work block record as it stands while running (the
  same JSON as the record repo's `work-blocks/` files, with `ended_at` and
  `end_state` null), so goodall.capture.records reads and checks it, and the record
  written at the end is the marker plus how it ended.
- The marker is never rewritten after it is created. Heartbeats go to a
  file of their own, appended one line at a time, so a hook firing while a
  person runs `goodall stop` can never leave a half-written marker.
- Creating the marker is atomic, so two `goodall start` commands racing
  cannot both win: the record is written in full to a temporary file, then
  hard-linked to the marker's name. A link fails if the name is taken, and
  the marker appears whole or not at all. Trap: some disks (exFAT, used for
  drives shared with Windows) cannot make hard links; there goodall falls
  back to creating the marker with O_EXCL, which is just as exclusive, but a
  reader can, for an instant, see it empty.
- Files are created readable by this macOS user account only (0600, and
  0700 for folders), because they name the contributor and the machine.
  Disks that do not keep permissions (exFAT again) ignore this.
- A work block whose last heartbeat is more than IDLE_LIMIT ago is overdue:
  nobody stopped it, so it is no longer treated as active. The next
  `goodall start`, `stop` or `status` closes it at its last heartbeat with
  the end state `inferred` (goodall.capture.work_block_commands). A heartbeat never
  extends an overdue work block, so a hook firing the next morning cannot
  stretch a forgotten work block over the night.
- A work block may have a time limit (ADR 0021, goodall-fs9.30), written
  into the marker as `time_limit_minutes` when it starts. Its deadline is
  its start plus the limit, and each time the person chose to keep
  recording adds the limit again. Those choices go to a file of their own,
  one line each, because the marker is never rewritten. At its deadline a
  work block is no longer active, exactly as an overdue one is not, and
  the next settling ends it at the deadline with the end state
  `timed_out`. When it was also left idle before its deadline, the earlier
  end wins: it is closed at its last heartbeat as `inferred`
  (`RunningWorkBlock.self_ending`). Which of the two a block left idle gets
  can depend on when settling runs: idle limit and time limit are counted
  from different moments. The person may also choose to keep recording
  until they stop (`goodall keep-recording --until-stopped`): one line
  with `until_stopped` in the same file, which removes the deadline for
  this work block (`time_limit_lifted_at`). The idle limit still ends it.
- An ended work block's record is first saved in `unrecorded/`, and only
  then is the marker removed, so the work is never lost if the record repo
  cannot take it yet. A marker whose work block already has an unrecorded
  record has ended: it is not active.
- A pause is not a state of a work block (ADR 0021). `goodall pause` ends
  the work block like `goodall stop` does, then writes `pause.json`, which
  only remembers which work block was paused, on which workstream and
  when. While it is there goodall is simply not recording. The next
  `goodall start` reads it to name the work block the new one continues,
  and removes it; `goodall stop` removes it too. It never expires by
  itself. Unlike the marker it may be replaced, so it is written to a
  temporary file and renamed into place, and is seen whole or not at all.
  A pause file goodall cannot read counts as no pause: the only thing lost
  is the link from the next work block to the paused one.
- The stop (goodall-t2b1) is the pause's twin for `goodall stop`: it says
  only that the person chose to stop, and when. It exists so the prompt
  gate can tell a recording the person ended from one that ended without
  their choosing it (the time limit, the idle limit, signing out), and let
  prompts through after the first in dedicated account mode. Both are
  removed when recording starts again, with the pause and in the same
  places. The gate asks only whether either file is there, never what it
  says: one goodall cannot read still means the person chose, because
  where goodall cannot tell how recording ended it lets the prompt through
  (ADR 0046's spirit).
"""

import errno
import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.capture import records

# How long a work block may go without a heartbeat before goodall treats it
# as forgotten and closes it at its last heartbeat. PROVISIONAL, and the
# project owner's to set: longer than a lunch break or a long meeting spent
# away from Claude Code, shorter than a night, so a forgotten `goodall stop`
# does not count the night as work.
IDLE_LIMIT = timedelta(hours=3)

# The folder inside the log directory that holds everything in this module.
WORK_BLOCKS_FOLDER_NAME = "work-blocks"
MARKER_FILE_NAME = "active-work-block.json"
PAUSE_FILE_NAME = "pause.json"
# The version of the pause file's shape, written into it as `schema_version`.
# Version 2 renamed `work_block` to `work_block_id`; `read_pause` still reads
# a version 1 pause, which an older goodall may have left (ADR 0028).
PAUSE_SCHEMA_VERSION = 2
STOPPED_FILE_NAME = "stopped.json"
# The version of the stop file's shape, written into it as `schema_version`.
STOPPED_SCHEMA_VERSION = 1
HEARTBEATS_FOLDER_NAME = "heartbeats"
TIME_LIMIT_EXTENSIONS_FOLDER_NAME = "time-limit-extensions"
TIME_LIMIT_WARNING_FILE_NAME = "time-limit-warning.json"
UNRECORDED_FOLDER_NAME = "unrecorded"
DAMAGED_MARKERS_FOLDER_NAME = "damaged-markers"

# Readable and writable by this macOS user account only.
FILE_PERMISSIONS = 0o600
FOLDER_PERMISSIONS = 0o700

# How much of the end of a heartbeat file is read to find the last
# heartbeat. A heartbeat line is under 100 bytes, so this holds dozens of
# them, and the hook never reads the whole file however long the day was.
HEARTBEAT_TAIL_BYTES = 4096

# The errors `os.link` gives on a disk that cannot make hard links.
LINK_NOT_SUPPORTED_ERRORS = {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV}


@dataclass(frozen=True)
class WorkBlockFiles:
    """Where each file about work blocks lives, inside one log directory."""

    log_directory: Path

    @property
    def folder(self) -> Path:
        return self.log_directory / WORK_BLOCKS_FOLDER_NAME

    @property
    def marker(self) -> Path:
        return self.folder / MARKER_FILE_NAME

    @property
    def pause(self) -> Path:
        return self.folder / PAUSE_FILE_NAME

    @property
    def stopped(self) -> Path:
        return self.folder / STOPPED_FILE_NAME

    @property
    def heartbeats_folder(self) -> Path:
        return self.folder / HEARTBEATS_FOLDER_NAME

    @property
    def unrecorded_folder(self) -> Path:
        return self.folder / UNRECORDED_FOLDER_NAME

    @property
    def damaged_markers_folder(self) -> Path:
        return self.folder / DAMAGED_MARKERS_FOLDER_NAME

    def heartbeat_file(self, work_block_id: str) -> Path:
        return self.heartbeats_folder / f"{work_block_id}.jsonl"

    def time_limit_extensions_file(self, work_block_id: str) -> Path:
        return self.folder / TIME_LIMIT_EXTENSIONS_FOLDER_NAME / f"{work_block_id}.jsonl"

    def unrecorded_file(self, work_block_id: str) -> Path:
        return self.unrecorded_folder / f"{work_block_id}.json"

    @property
    def time_limit_warning(self) -> Path:
        # Which deadline `goodall check-time-limit` last warned of
        # (goodall.capture.time_limit_check). `.json`, never `.jsonl`.
        return self.folder / TIME_LIMIT_WARNING_FILE_NAME


@dataclass(frozen=True)
class SelfEnding:
    """How goodall ends a work block nobody stopped: when, and with which end state."""

    ended_at: datetime
    end_state: str


@dataclass(frozen=True)
class RunningWorkBlock:
    """A work block whose marker is in place, as read from the marker and its heartbeats.

    `record` is the work block record as it stands while running (no end
    yet). `last_heartbeat_at` is the latest moment there is evidence it was
    active: its last heartbeat, or its start when it has none.
    `time_limit_extended_at` holds each moment the person chose to keep
    recording past the time limit, oldest first; empty when there were none.
    `time_limit_lifted_at` is the moment the person chose to keep recording
    until they stop it, which removes the deadline for this work block only;
    None when they did not. The idle limit still applies.
    """

    record: records.WorkBlockRecord
    last_heartbeat_at: datetime
    time_limit_extended_at: tuple[datetime, ...] = ()
    time_limit_lifted_at: datetime | None = None

    @property
    def id(self) -> str:
        return self.record.id

    @property
    def deadline(self) -> datetime | None:
        """When its time limit ends it: the start plus the limit once, and once more per extension.

        None without a time limit, and None once the person chose to keep
        recording until they stop it (`time_limit_lifted_at`).
        """
        if self.record.time_limit_minutes is None or self.time_limit_lifted_at is not None:
            return None
        periods = 1 + len(self.time_limit_extended_at)
        return self.record.started_at + timedelta(minutes=self.record.time_limit_minutes * periods)

    def is_overdue(self, now: datetime) -> bool:
        """True when nobody has been seen working in it for longer than IDLE_LIMIT."""
        return now - self.last_heartbeat_at > IDLE_LIMIT

    def is_past_deadline(self, now: datetime) -> bool:
        """True when it has a time limit and its deadline has come."""
        deadline = self.deadline
        return deadline is not None and now >= deadline

    def is_over(self, now: datetime) -> bool:
        """True when it is no longer active, though its marker is still in place: overdue, or past its deadline."""
        return self.self_ending(now) is not None

    def self_ending(self, now: datetime) -> SelfEnding | None:
        """How the next settling will end it, or None while it is still active.

        Overdue before its deadline (or with no time limit), it ends at its
        last heartbeat as `inferred`; past its deadline otherwise, it ends at
        the deadline as `timed_out`. Of the two, the earlier end wins, so
        idle time is never counted as work.
        """
        deadline = self.deadline
        if self.is_overdue(now) and (deadline is None or self.last_heartbeat_at < deadline):
            return SelfEnding(ended_at=self.last_heartbeat_at, end_state="inferred")
        if deadline is not None and now >= deadline:
            return SelfEnding(ended_at=deadline, end_state=records.TIMED_OUT_END_STATE)
        return None


@dataclass(frozen=True)
class DamagedMarker:
    """A marker goodall could not read as a running work block.

    `values` holds whatever the file did contain as a JSON object (empty
    when it held none), so goodall can recover what is left. `modified_at`
    is when the file last changed, or None when that cannot be read; a
    marker is never rewritten by goodall, so normally that is when the work
    block started.
    """

    values: dict[str, object]
    modified_at: datetime | None


def read_marker(log_directory: Path) -> RunningWorkBlock | DamagedMarker | None:
    """Read the marker: the running work block, a damaged marker, or None when no work block is running.

    A marker whose work block already has an unrecorded record is None: that
    work block has ended, and only the marker's removal was interrupted.
    Never raises for anything on the disk.
    """
    files = WorkBlockFiles(log_directory)
    try:
        marker_text = files.marker.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        return damaged_marker(files.marker, "")

    parse_result = records.parse_work_block_record(marker_text)
    running_record = parse_result.record
    if running_record is None or parse_result.problems or records.validate_record(running_record):
        return damaged_marker(files.marker, marker_text)
    if running_record.ended_at is not None or running_record.end_state is not None:
        return damaged_marker(files.marker, marker_text)

    # Trap: Path.exists() raises PermissionError (Python 3.12) when the
    # unrecorded folder cannot be searched. The marker is what says the work
    # block is running; an unrecorded record only shows that the marker's
    # removal was interrupted. So when that cannot be checked, the marker
    # stands, and whatever reads the folder next reports the problem.
    try:
        already_ended = files.unrecorded_file(running_record.id).exists()
    except OSError:
        already_ended = False
    if already_ended:
        return None
    last_heartbeat_at = read_last_heartbeat_at(files.heartbeat_file(running_record.id), running_record.started_at)
    time_limit_extended_at: tuple[datetime, ...] = ()
    time_limit_lifted_at = None
    if running_record.time_limit_minutes is not None:
        extensions_file = files.time_limit_extensions_file(running_record.id)
        time_limit_extended_at = read_time_limit_extensions(extensions_file, running_record.started_at)
        time_limit_lifted_at = read_time_limit_lifted_at(extensions_file, running_record.started_at)
    return RunningWorkBlock(
        record=running_record,
        last_heartbeat_at=last_heartbeat_at,
        time_limit_extended_at=time_limit_extended_at,
        time_limit_lifted_at=time_limit_lifted_at,
    )


def read_time_limit_extensions(extensions_file: Path, started_at: datetime) -> tuple[datetime, ...]:
    """Each moment the person kept recording past the time limit, oldest first; empty when there is no file.

    A line goodall cannot read, or one before the work block started, is
    skipped rather than counted: an extension keeps recording going, so
    counting one that is not really there would record work without the
    person's renewed consent. The file holds a line per extension, so it
    stays small and is read whole, even on the hook path.
    """
    try:
        text = extensions_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ()
    moments = []
    for line in text.splitlines():
        moment, _ = parse_heartbeat_line(line)
        if moment is not None and moment >= started_at and not is_until_stopped_line(line):
            moments.append(moment)
    return tuple(sorted(moments))


def is_until_stopped_line(line: str) -> bool:
    """True for the line that says "keep recording until I stop", not one more extension."""
    try:
        values = json.loads(line)
    except json.JSONDecodeError:
        return False
    return isinstance(values, dict) and values.get("until_stopped") is True


def read_time_limit_lifted_at(extensions_file: Path, started_at: datetime) -> datetime | None:
    """The moment the person chose to keep recording until they stop, from the extensions file; None when they did not.

    The same trust as `read_time_limit_extensions`: a line goodall cannot
    read, or one before the work block started, does not count, because
    lifting the deadline keeps recording going without the person's consent
    if it is not really there. The earliest such line wins.
    """
    try:
        text = extensions_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    moments = []
    for line in text.splitlines():
        moment, _ = parse_heartbeat_line(line)
        if moment is not None and moment >= started_at and is_until_stopped_line(line):
            moments.append(moment)
    if not moments:
        return None
    return min(moments)


def record_time_limit_extension(
    log_directory: Path, work_block_id: str, now: datetime, until_stopped: bool = False
) -> bool:
    """Note that the person chose, at `now`, to keep recording past the time limit; False when it could not be written.

    With `until_stopped`, the line says the person chose to keep recording
    until they stop it: it adds no period, it removes the deadline
    (`RunningWorkBlock.time_limit_lifted_at`).

    `goodall keep-recording` (goodall.capture.keep_recording_command) calls
    this. One short line, appended in a single write as a heartbeat is, so
    the marker is never rewritten and two writers never interleave. The
    caller reads the work block back to learn its new deadline, which counts
    only the lines that parse (`read_time_limit_extensions`).

    The trap: a file whose last line was cut short (a full disk, a crash)
    has no newline at its end, and a line appended straight after it would
    join the torn one and never count. So a newline goes first in that case.
    """
    files = WorkBlockFiles(log_directory)
    values: dict[str, object] = {"at": format_timestamp(now)}
    if until_stopped:
        values["until_stopped"] = True
    line = json.dumps(values) + "\n"
    extensions_file = files.time_limit_extensions_file(work_block_id)
    try:
        files.folder.mkdir(mode=FOLDER_PERMISSIONS, exist_ok=True)
        extensions_file.parent.mkdir(mode=FOLDER_PERMISSIONS, exist_ok=True)
        descriptor = os.open(extensions_file, os.O_RDWR | os.O_APPEND | os.O_CREAT, FILE_PERMISSIONS)
    except OSError:
        return False
    try:
        size = os.fstat(descriptor).st_size
        if size > 0 and os.pread(descriptor, 1, size - 1) != b"\n":
            line = "\n" + line
        encoded = line.encode("utf-8")
        written = os.write(descriptor, encoded)
    except OSError:
        return False
    finally:
        os.close(descriptor)
    return written == len(encoded)


def damaged_marker(marker: Path, marker_text: str) -> DamagedMarker:
    """Describe a marker that is not a running work block, keeping whatever it held."""
    values: dict[str, object] = {}
    try:
        parsed = json.loads(marker_text)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        values = parsed
    modified_at = None
    try:
        modified_at = datetime.fromtimestamp(marker.stat().st_mtime, UTC).replace(microsecond=0)
    except OSError:
        pass
    return DamagedMarker(values=values, modified_at=modified_at)


def move_damaged_marker_aside(log_directory: Path, now: datetime) -> Path | None:
    """Move a damaged marker out of the way, keeping it, and return where it now is.

    A damaged marker is evidence, so it is never deleted: it goes into
    `damaged-markers/` under a name that starts with when it was found.
    Renaming is atomic, so of two goodall commands doing this at once,
    exactly one moves it; the other gets None.
    """
    files = WorkBlockFiles(log_directory)
    files.damaged_markers_folder.mkdir(mode=FOLDER_PERMISSIONS, parents=True, exist_ok=True)
    found_at = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    kept_marker = files.damaged_markers_folder / f"{found_at}-{secrets.token_hex(4)}-{MARKER_FILE_NAME}"
    try:
        os.rename(files.marker, kept_marker)
    except FileNotFoundError:
        return None
    return kept_marker


def active_work_block(log_directory: Path, now: datetime) -> RunningWorkBlock | None:
    """The work block active now, or None: what the prompt gate asks before every prompt.

    None when there is no marker, when the marker is damaged, when the log
    directory cannot be reached, when the work block is overdue (no
    heartbeat for longer than IDLE_LIMIT), and when it has reached its time
    limit's deadline. Cheap: it reads the marker, the end of one heartbeat
    file and, for a work block with a time limit, its short extensions
    file, and never runs a program.
    """
    marker = read_marker(log_directory)
    if not isinstance(marker, RunningWorkBlock):
        return None
    if marker.is_over(now):
        return None
    return marker


def record_heartbeat(
    log_directory: Path,
    now: datetime,
    claude_session: str | None = None,
    antigravity_conversation: str | None = None,
    codex_thread: str | None = None,
) -> RunningWorkBlock | None:
    """Leave evidence that the active work block is still active now, and return it; None when none is.

    The hook calls this each time it fires, with the Claude Code session id
    it was given (goodall.capture.hook), the Antigravity conversation id
    (goodall.capture.antigravity_hook) or the Codex thread id
    (goodall.capture.codex_hook), so the work block's record can list the
    agent sessions that fell inside it. An id that is not one (a lowercase
    UUID) is left out rather than stored, because it would make the record
    invalid. `antigravity_conversation_id` and `codex_thread_id` are written
    only when there is one, so a Claude Code heartbeat line is exactly as it
    was before Antigravity and Codex had hooks.
    Nothing is recorded when no work block is active, including an overdue
    one: a heartbeat must never revive a forgotten work block.

    Safe to call very often and from several processes at once: each call
    appends one short line in a single write, and never touches the marker.
    """
    work_block = active_work_block(log_directory, now)
    if work_block is None:
        return None
    heartbeat: dict[str, str | None] = {"at": format_timestamp(now), "claude_session_id": None}
    if claude_session is not None and records.CLAUDE_SESSION_ID_PATTERN.fullmatch(claude_session):
        heartbeat["claude_session_id"] = claude_session
    if antigravity_conversation is not None and records.CLAUDE_SESSION_ID_PATTERN.fullmatch(antigravity_conversation):
        heartbeat["antigravity_conversation_id"] = antigravity_conversation
    if codex_thread is not None and records.CLAUDE_SESSION_ID_PATTERN.fullmatch(codex_thread):
        heartbeat["codex_thread_id"] = codex_thread
    line = json.dumps(heartbeat) + "\n"
    heartbeat_file = WorkBlockFiles(log_directory).heartbeat_file(work_block.id)
    try:
        descriptor = os.open(heartbeat_file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, FILE_PERMISSIONS)
    except OSError:
        return None
    try:
        os.write(descriptor, line.encode("utf-8"))
    finally:
        os.close(descriptor)
    return RunningWorkBlock(record=work_block.record, last_heartbeat_at=max(now, work_block.last_heartbeat_at))


def read_last_heartbeat_at(heartbeat_file: Path, started_at: datetime) -> datetime:
    """The latest heartbeat in `heartbeat_file`, or `started_at` when there is none later.

    Reads only the end of the file. A line cut short by a crash, or
    otherwise unreadable, is skipped.
    """
    try:
        with heartbeat_file.open("rb") as opened_file:
            size = opened_file.seek(0, os.SEEK_END)
            opened_file.seek(max(0, size - HEARTBEAT_TAIL_BYTES))
            tail = opened_file.read()
    except OSError:
        return started_at
    latest = started_at
    for line in tail.decode("utf-8", errors="replace").splitlines():
        heartbeat_at = parse_heartbeat_line(line)[0]
        if heartbeat_at is not None and heartbeat_at > latest:
            latest = heartbeat_at
    return latest


def read_claude_sessions(log_directory: Path, work_block_id: str) -> tuple[str, ...]:
    """Every Claude session id the heartbeats of one work block carried, in the order first seen."""
    heartbeat_file = WorkBlockFiles(log_directory).heartbeat_file(work_block_id)
    try:
        text = heartbeat_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    claude_sessions: list[str] = []
    for line in text.splitlines():
        claude_session = parse_heartbeat_line(line)[1]
        if claude_session is not None and claude_session not in claude_sessions:
            claude_sessions.append(claude_session)
    return tuple(claude_sessions)


def read_antigravity_conversations(log_directory: Path, work_block_id: str) -> tuple[str, ...]:
    """Every Antigravity conversation id the heartbeats of one work block carried, in the order first seen."""
    heartbeat_file = WorkBlockFiles(log_directory).heartbeat_file(work_block_id)
    try:
        text = heartbeat_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    conversations: list[str] = []
    for line in text.splitlines():
        try:
            values = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(values, dict):
            continue
        conversation = values.get("antigravity_conversation_id")
        if not isinstance(conversation, str) or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(conversation):
            continue
        if conversation not in conversations:
            conversations.append(conversation)
    return tuple(conversations)


def parse_heartbeat_line(line: str) -> tuple[datetime | None, str | None]:
    """The moment and Claude session id in one heartbeat line; None for any part that is not readable."""
    try:
        values = json.loads(line)
    except json.JSONDecodeError:
        return None, None
    if not isinstance(values, dict):
        return None, None
    heartbeat_at = None
    at_text = values.get("at")
    if isinstance(at_text, str) and records.TIMESTAMP_PATTERN.fullmatch(at_text):
        heartbeat_at = datetime.fromisoformat(at_text)
    # An older goodall named the session `claude_session`; a work block it
    # started may still be running after an upgrade, so that name is read too.
    claude_session = values.get("claude_session_id", values.get("claude_session"))
    if not isinstance(claude_session, str) or not records.CLAUDE_SESSION_ID_PATTERN.fullmatch(claude_session):
        claude_session = None
    return heartbeat_at, claude_session


def create_marker(log_directory: Path, running_record: records.WorkBlockRecord) -> bool:
    """Create the marker for a work block that is starting; False when another marker is already there.

    Atomic: of two goodall commands creating a marker at the same moment,
    exactly one gets True. Raises OSError only for a disk that cannot be
    written, which the caller reports.
    """
    files = WorkBlockFiles(log_directory)
    make_folders(files)
    return create_whole_file(files.marker, records.render_record(running_record))


def create_whole_file(path: Path, text: str) -> bool:
    """Create `path` holding `text`, appearing whole or not at all; False when something is already there.

    The text is written in full to a temporary file beside it, which is then
    hard-linked to `path`: a link fails if the name is taken, so exactly one
    of two racing creators wins, and nobody can see the file half written.
    On a disk that cannot make hard links, it falls back to creating `path`
    with O_EXCL, which is as exclusive but can, for an instant, be seen empty.
    """
    temporary_file = path.parent / f".{path.name}.{secrets.token_hex(4)}.tmp"
    write_new_file(temporary_file, text)
    try:
        os.link(temporary_file, path)
        return True
    except FileExistsError:
        return False
    except OSError as link_error:
        if link_error.errno not in LINK_NOT_SUPPORTED_ERRORS:
            raise
    finally:
        temporary_file.unlink(missing_ok=True)
    try:
        write_new_file(path, text)
    except FileExistsError:
        return False
    return True


def write_new_file(path: Path, text: str) -> None:
    """Create `path`, owner-only, holding `text`; raises FileExistsError when something is already there.

    The permissions are set as the file is created, so it is never readable
    by others even for an instant.
    """
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_PERMISSIONS)
    with os.fdopen(descriptor, "w", encoding="utf-8") as opened_file:
        opened_file.write(text)
        opened_file.flush()
        os.fsync(opened_file.fileno())


def make_folders(files: WorkBlockFiles) -> None:
    """Create the work-blocks folders in the log directory, owner-only, where they are missing."""
    for folder in [files.folder, files.heartbeats_folder, files.unrecorded_folder]:
        folder.mkdir(mode=FOLDER_PERMISSIONS, exist_ok=True)


def format_timestamp(moment: datetime) -> str:
    """Write a moment in UTC as records do: `2026-11-16T09:30:00Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_unrecorded(log_directory: Path, ended_record: records.WorkBlockRecord) -> bool:
    """Keep an ended work block's record in the log directory until it is in the record repo.

    Done before the marker is removed, so the work block is never lost
    between the two. Returns False when a record for this work block is
    already waiting, which means another goodall ended it first.
    """
    files = WorkBlockFiles(log_directory)
    make_folders(files)
    return create_whole_file(files.unrecorded_file(ended_record.id), records.render_record(ended_record))


def remove_marker(log_directory: Path, work_block_id: str) -> None:
    """Remove the marker of a work block that has ended and whose record is saved.

    Trap: the marker is read again first, so a marker some other goodall
    created for a new work block in the meantime is never removed by
    mistake. A marker that is already gone is fine.
    """
    files = WorkBlockFiles(log_directory)
    try:
        marker_text = files.marker.read_text(encoding="utf-8")
    except OSError:
        return
    marker_record = records.parse_work_block_record(marker_text).record
    if marker_record is None or marker_record.id != work_block_id:
        return
    files.marker.unlink(missing_ok=True)


@dataclass(frozen=True)
class Pause:
    """What goodall remembers while recording is paused: which work block was paused, and when.

    `work_block_id` is the work block `goodall pause` ended, `workstream`
    the workstream it was on, and `paused_at` when it was paused.
    """

    work_block_id: str
    workstream: str
    paused_at: datetime


def write_pause(log_directory: Path, work_block_id: str, workstream: str, paused_at: datetime) -> None:
    """Remember that recording is paused, replacing any earlier pause.

    Written in full to a temporary file, owner-only, then renamed over
    `pause.json`: a rename is atomic, so the prompt gate reading at the same
    moment sees the old pause, the new one, or none, never half of one.
    """
    files = WorkBlockFiles(log_directory)
    make_folders(files)
    values = {
        "schema_version": PAUSE_SCHEMA_VERSION,
        "work_block_id": work_block_id,
        "workstream": workstream,
        "paused_at": format_timestamp(paused_at),
    }
    temporary_file = files.folder / f".{PAUSE_FILE_NAME}.{secrets.token_hex(4)}.tmp"
    write_new_file(temporary_file, json.dumps(values, indent=2) + "\n")
    os.replace(temporary_file, files.pause)


def read_pause(log_directory: Path) -> Pause | None:
    """The pause in force, or None when recording is not paused.

    `goodall start`, `stop`, `pause` and `status` and the menu bar icon read
    it; the prompt gate asks only whether the file is there
    (`recording_was_ended_by_choice`). None too for a pause file that cannot
    be read as one. Never raises for anything on the disk.
    """
    try:
        values = json.loads(WorkBlockFiles(log_directory).pause.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(values, dict):
        return None
    # A version 1 pause, written by an older goodall, names the paused work
    # block `work_block`; it is read as it is, never rewritten (ADR 0028).
    work_block_id = values.get("work_block_id", values.get("work_block"))
    workstream = values.get("workstream")
    paused_at = values.get("paused_at")
    if not isinstance(work_block_id, str) or not records.RECORD_ID_PATTERN.fullmatch(work_block_id):
        return None
    if not isinstance(workstream, str) or not records.IDENTIFIER_PATTERN.fullmatch(workstream):
        return None
    if not isinstance(paused_at, str) or not records.TIMESTAMP_PATTERN.fullmatch(paused_at):
        return None
    return Pause(work_block_id=work_block_id, workstream=workstream, paused_at=datetime.fromisoformat(paused_at))


def clear_pause(log_directory: Path) -> None:
    """Forget the pause: remove `pause.json`. Fine when there is none, or the log directory cannot be reached."""
    try:
        WorkBlockFiles(log_directory).pause.unlink(missing_ok=True)
    except OSError:
        pass


def write_stopped(log_directory: Path, stopped_at: datetime) -> None:
    """Remember that the person chose to stop recording, replacing any earlier stop.

    Written to a temporary file and renamed into place, as the pause is, so
    the prompt gate sees it whole or not at all.
    """
    files = WorkBlockFiles(log_directory)
    make_folders(files)
    values = {"schema_version": STOPPED_SCHEMA_VERSION, "stopped_at": format_timestamp(stopped_at)}
    temporary_file = files.folder / f".{STOPPED_FILE_NAME}.{secrets.token_hex(4)}.tmp"
    write_new_file(temporary_file, json.dumps(values, indent=2) + "\n")
    os.replace(temporary_file, files.stopped)


def clear_stopped(log_directory: Path) -> None:
    """Forget the stop: remove `stopped.json`. Fine when there is none, or the log directory cannot be reached."""
    try:
        WorkBlockFiles(log_directory).stopped.unlink(missing_ok=True)
    except OSError:
        pass


def recording_was_ended_by_choice(log_directory: Path) -> bool:
    """True when the person chose to pause or stop and has not recorded since; the prompt gate asks it.

    Called by the prompt gate only once it has found no active work block,
    so a prompt that goes through during one reads nothing more. A marker
    still in place means a work block ended by itself (the time limit or
    the idle limit) and nobody has settled it yet: whatever the person
    chose before it began, recording has since ended without their choice.
    At most three files are looked at, none read, so a pause or stop file
    goodall cannot read still counts as the person's choice. Never raises.
    """
    files = WorkBlockFiles(log_directory)
    try:
        if files.marker.exists():
            return False
        return files.pause.exists() or files.stopped.exists()
    except OSError:
        return False


def unrecorded_files(log_directory: Path) -> list[Path]:
    """The ended work blocks' records waiting in the log directory, oldest first."""
    folder = WorkBlockFiles(log_directory).unrecorded_folder
    try:
        return sorted(folder.glob("*.json"))
    except OSError:
        return []

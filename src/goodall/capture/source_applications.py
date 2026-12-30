"""What goodall needs to know about an agent app: the seam between the baseline and each app family.

An agent app is a desktop or command-line program whose agent
sessions goodall captures (GLOSSARY.md). Applications that write the same files form an app
family, and goodall handles a family once. For every family the baseline is
the same (ADR 0019): when a work block ends, goodall copies, byte for byte,
each agent session that has a record inside the work block.

This module holds the words the two sides share and nothing else:

- the baseline (goodall.capture.agent_session_copies) decides when to copy, applies
  the rule below, reports problems, and tries again later;
- each app family (goodall.capture.claude_family, goodall.capture.antigravity_family,
  goodall.capture.codex_family) knows where its application keeps agent sessions, how to read a record's time, and where
  its copies go, in the application's own layout.

To add an app family: write a module that builds one AppFamily, as
goodall.capture.claude_family and goodall.capture.antigravity_family do at their ends, and add it to APP_FAMILIES in
goodall.capture.agent_session_copies. For its agent sessions to be in the timeline
too, write a module that turns its copies into entries, as
goodall.attribution.timeline_claude does, and call it from goodall.attribution.timeline.

Nothing here assumes one file per agent session, because applications
differ: the Claude family keeps a transcript with a folder beside it,
another keeps a database and a transcript for each conversation. An
AgentSession only names the session and the folder it is kept in; the
family's own functions know the rest.

Every family so far keeps its records as JSON lines, each carrying its time
under a key of its own, so reading a file of them for a time inside the
work block is here (file_has_record_inside), with the key passed in. A
family whose files are compressed passes the way to open one as well
(goodall.capture.codex_family).

An app family may keep one record in several files cut at a fixed size,
so a line may begin in one file and end in the next (Antigravity's chunks).
joined_files_have_record_inside reads such files as one stream.

A command that asks about many work blocks at once (`goodall logs`,
`goodall delete`) wraps its matching in reading_each_record_file_once, so
each record file is read once for the whole run rather than once per work
block. A hook never does: its process asks about one work block and must
hold no state between questions.

Standard library only: goodall.capture.claude_family imports this module and is on
the hook path (ADR 0005).
"""

import bisect
import contextlib
import contextvars
import json
import os
import stat
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from goodall.capture import records
from goodall.capture.verbatim_copies import Copying, status_or_none


@dataclass(frozen=True)
class AgentSession:
    """One agent session as its agent app keeps it.

    `id` is the application's own id for it. `folder` is the folder the
    application keeps it in; what that folder is, and which files in it
    belong to this session, is for the app family to say. `is_copy` is True
    when `folder` is goodall's copy in the log directory, not the
    application's own folder: an app family's find_copied_agent_sessions
    sets it. A family reads a copy as it reads the original, and needs to
    know which it has only where the two differ (goodall.capture.codex_family).
    `files` are the session's files an app family already found when it
    listed its folder, so looking at every session lists the folder once,
    not once per session. None means the family has not listed them, and
    lists them itself when asked. Trap: the list is as old as the finding,
    so a file the application moves afterward is still named in it. Not part
    of equality: two values for one session are the same session.
    """

    id: str
    folder: Path
    is_copy: bool = False
    files: tuple[Path, ...] | None = field(default=None, compare=False)


@dataclass(frozen=True)
class FoundAgentSessions:
    """The agent sessions an app family found, and a plain sentence for each place it could not look."""

    agent_sessions: list[AgentSession]
    problems: list[str]


@dataclass(frozen=True)
class AppFamily:
    """One app family, as the baseline sees it: a name, where its copies go, and the functions below.

    - `name` is how goodall names the family to a person: `Claude`.
    - `copies_folder_names` are the folders, directly inside the log
      directory, that hold this family's copies in its own layout. No two
      families share one.
    - `find_agent_sessions(log_directory)` returns every agent session of
      the family in this macOS user account, whatever folder it ran in. The
      log directory is passed because a family may keep notes there about
      where its application's files are.
    - `has_record_inside(agent_session, started_at, ended_at)` says whether
      any of the session's records carries a time inside the work block,
      using is_inside_work_block. It may raise OSError.
    - `copy_agent_session(agent_session, log_directory, now)` copies the
      session's files into the log directory, byte for byte, and returns
      what it did. It may raise OSError.

    For `goodall delete` (goodall.capture.work_block_deletion), which deletes what
    one work block captured:

    - `find_copied_agent_sessions(log_directory)` returns the agent sessions
      whose copies are in the log directory, each with its `folder` in the
      copies, laid out as the application's own, and `is_copy` set, so
      `has_record_inside` reads a copy as it reads the original.
    - `copied_places(log_directory, agent_session_id)` lists every file and
      folder in the log directory that holds a copy of that one agent
      session and of nothing else, earlier copies kept aside included.
      Deleting them deletes the agent session's copies whole. No family
      copies anything that several agent sessions share (ADR 0015).

    For `goodall delete` and `goodall logs`, which match copies to a work block:

    - `ids_named_in_record(record)` returns the ids of this family's agent
      sessions that a work block's record lists, so a session whose copy
      holds no record inside the work block (a copy that failed) still
      belongs to it. For a family with hooks they are the ones its hooks
      named while it ran; for Codex, which tells goodall nothing then, the
      ones goodall found with a record inside the work block as it ended.
      A record that lists none leaves the family's sessions matched by
      their records' times alone.

    For copying, which must tell goodall's own runs from a person's work
    (goodall.capture.goodall_started_sessions):

    - `opens_as_goodall_run(agent_session)` says whether the session's own
      records bear out a record that goodall started it. Goodall starts
      only Claude Code today, so every other family answers False, and a
      record naming one of its sessions is noted as not borne out. Never
      raises.
    - `forked_from(agent_session)` gives the id of the session this one was
      forked from, when its own records say so, so that a fork of
      goodall's session is kept apart as that session is. Only the Claude
      family forks a session goodall started; every other family leaves
      the default, which answers None.
    """

    name: str
    copies_folder_names: tuple[str, ...]
    find_agent_sessions: Callable[[Path], FoundAgentSessions]
    has_record_inside: Callable[[AgentSession, datetime, datetime], bool]
    copy_agent_session: Callable[[AgentSession, Path, datetime], Copying]
    find_copied_agent_sessions: Callable[[Path], FoundAgentSessions]
    copied_places: Callable[[Path, str], list[Path]]
    ids_named_in_record: Callable[[records.WorkBlockRecord], tuple[str, ...]]
    opens_as_goodall_run: Callable[[AgentSession], bool]
    forked_from: Callable[[AgentSession], str | None] = lambda agent_session: None


def is_inside_work_block(moment: datetime, started_at: datetime, ended_at: datetime) -> bool:
    """True when `moment` is inside the work block that ran from `started_at` to `ended_at`.

    This is the one rule that says which records belong to a work block,
    for every app family. Both ends count. A work block's times are kept in
    whole seconds, with the end rounded down, so the whole of its last
    second counts: a record written half a second before `goodall stop`
    belongs to the work block.
    """
    return started_at <= moment < ended_at + timedelta(seconds=1)


@dataclass(frozen=True)
class RecordTimes:
    """Every time one record file's lines carry, sorted, and the error that stopped reading it, if one did.

    Only the times are kept, never the lines, so a run that reads every
    agent session in a long eval holds a few numbers per record.
    """

    times: list[datetime]
    error: OSError | None

    def has_time_inside(self, started_at: datetime, ended_at: datetime) -> bool:
        """The answer reading the file line by line would give: True at a time inside, else the error, else False.

        Reading line by line stops at the first time inside, so it never
        reaches an error further on; a time inside read before the error
        answers True here too.
        """
        first_not_before_start = bisect.bisect_left(self.times, started_at)
        if first_not_before_start < len(self.times):
            if is_inside_work_block(self.times[first_not_before_start], started_at, ended_at):
                return True
        if self.error is not None:
            raise self.error
        return False


# How a record file is opened to be read a line at a time: given its path,
# something to use in a `with` that gives its lines as bytes. Every family
# uses open_record_lines below, except where a file is compressed.
OpenLines = Callable[[Path], contextlib.AbstractContextManager[Iterable[bytes]]]

# A record file is the same file for as long as these say it is: its device,
# its inode, its modification time in nanoseconds and its size. The app
# family's rule for reading a time is part of it too, and so is the way the
# file is opened.
RecordFileKey = tuple[Path, int, int, int, int, Callable[[bytes], datetime | None], OpenLines]

# Files read as one stream (joined_files_have_record_inside) are the same
# stream for as long as each file is the same file, in the same order.
JoinedRecordFilesKey = tuple[tuple[tuple[Path, int, int, int, int], ...], Callable[[bytes], datetime | None]]

# The record times read so far in this run, or None outside
# reading_each_record_file_once, where every question reads the file again.
RECORD_TIMES_READ: contextvars.ContextVar[dict[RecordFileKey | JoinedRecordFilesKey, RecordTimes] | None] = (
    contextvars.ContextVar("record_times_read", default=None)
)


@contextlib.contextmanager
def reading_each_record_file_once() -> Iterator[None]:
    """Inside this, file_has_record_inside reads each record file once and answers later questions from its times.

    For a command that matches agent sessions to many work blocks: without
    it, every newer session's files are read again for each work block.
    The times are forgotten when the block ends, so nothing outlives the
    command, and a file that changes in the meantime (another size or
    modification time) is read again.
    """
    token = RECORD_TIMES_READ.set({})
    try:
        yield
    finally:
        RECORD_TIMES_READ.reset(token)


def open_record_lines(record_file: Path) -> contextlib.AbstractContextManager[Iterable[bytes]]:
    """A plain record file, opened to be read a line at a time as bytes. May raise OSError."""
    return os.fdopen(open_record_file(record_file), "rb")


def file_has_record_inside(
    record_file: Path,
    started_at: datetime,
    ended_at: datetime,
    record_time: Callable[[bytes], datetime | None],
    open_lines: OpenLines = open_record_lines,
) -> bool:
    """True when one file of records, a JSON object on each line, has a record whose time is inside the work block.

    `record_time` is the app family's own rule for the time one line
    carries, or None when it carries none. `open_lines` opens the file to
    be read; it differs from open_record_lines only for a compressed file,
    and must raise an OSError for one that cannot be decompressed. A file
    that is missing, is not a regular file, or was last changed before the
    work block began is not opened: a record from inside the work block was written inside it or
    later, so the file's modification time would say so. This keeps `goodall
    stop` from reading every record file in the account each time. Trap: a
    file copied from another Mac by a tool that kept an old modification
    time would be missed. The file is read as bytes, a line at a time,
    because a record may hold bytes that are not valid text. Outside
    reading_each_record_file_once, stops at the first such record. Raises OSError when the file is there but cannot be
    read.

    Inside reading_each_record_file_once, the file is read whole the first
    time and its times kept; later questions are answered from them. The
    modification-time check above is still made for each work block first.
    Trap: do not merge a session's files into one list of times, since a
    file can hold records later than its own modification time, and that
    check must stay per file.
    """
    file_status = status_or_none(record_file)
    if file_status is None or not stat.S_ISREG(file_status.st_mode):
        return False
    if file_status.st_mtime < started_at.timestamp():
        return False
    record_times_read = RECORD_TIMES_READ.get()
    if record_times_read is None:
        return any_record_inside(record_file, started_at, ended_at, record_time, open_lines)
    key = (
        record_file,
        file_status.st_dev,
        file_status.st_ino,
        file_status.st_mtime_ns,
        file_status.st_size,
        record_time,
        open_lines,
    )
    record_times = record_times_read.get(key)
    if record_times is None:
        record_times = read_record_times(record_file, record_time, open_lines)
        record_times_read[key] = record_times
    return record_times.has_time_inside(started_at, ended_at)


def joined_files_have_record_inside(
    record_files: list[Path],
    started_at: datetime,
    ended_at: datetime,
    record_time: Callable[[bytes], datetime | None],
) -> bool:
    """As file_has_record_inside, for files that hold one record cut into pieces, read in the order given.

    An application that cuts its record at a fixed size can end a file in
    the middle of a line, or of a character, so the files are joined into
    one stream of bytes and only then split into lines (read_joined_lines).
    A file that is missing or not a regular file is left out of the stream.

    The modification-time check is made for the files together: when any
    one was changed at or after the start of the work block, all are read,
    since a record inside the work block may begin in an earlier piece.
    When none was, none is opened. Inside reading_each_record_file_once
    the joined stream's times are kept, under the identity of every file
    in it, and read again when any one changes. Raises OSError when a file
    is there but cannot be read.
    """
    present_files: list[Path] = []
    file_keys: list[tuple[Path, int, int, int, int]] = []
    any_changed_since_start = False
    for record_file in record_files:
        file_status = status_or_none(record_file)
        if file_status is None or not stat.S_ISREG(file_status.st_mode):
            continue
        present_files.append(record_file)
        file_keys.append(
            (record_file, file_status.st_dev, file_status.st_ino, file_status.st_mtime_ns, file_status.st_size)
        )
        if file_status.st_mtime >= started_at.timestamp():
            any_changed_since_start = True
    if not any_changed_since_start:
        return False
    record_times_read = RECORD_TIMES_READ.get()
    if record_times_read is None:
        for line in read_joined_lines(present_files):
            moment = record_time(line)
            if moment is not None and is_inside_work_block(moment, started_at, ended_at):
                return True
        return False
    key = (tuple(file_keys), record_time)
    record_times = record_times_read.get(key)
    if record_times is None:
        times: list[datetime] = []
        error: OSError | None = None
        try:
            for line in read_joined_lines(present_files):
                moment = record_time(line)
                if moment is not None:
                    times.append(moment)
        except OSError as reading_error:
            error = reading_error
        times.sort()
        record_times = RecordTimes(times, error)
        record_times_read[key] = record_times
    return record_times.has_time_inside(started_at, ended_at)


def read_joined_lines(record_files: list[Path]) -> Iterator[bytes]:
    """The whole lines of files joined end to end in the order given, as bytes, each ending in a newline.

    The bytes are joined before they are split, so a line cut across two
    files, even inside a character, comes out whole. What follows the last
    newline is left out: a stream that does not end in a newline was taken
    while the application was still writing it, and its tail is not a
    whole record. Each file is read whole, which suits pieces of a fixed,
    small size. Raises OSError when a file cannot be read.
    """
    carried = b""
    for record_file in record_files:
        with os.fdopen(open_record_file(record_file), "rb") as piece_file:
            stream = carried + piece_file.read()
        last_newline = stream.rfind(b"\n")
        if last_newline == -1:
            carried = stream
            continue
        # Split at newlines alone, as reading a file line by line does;
        # splitlines would cut at a carriage return too.
        for line in stream[:last_newline].split(b"\n"):
            yield line + b"\n"
        carried = stream[last_newline + 1 :]


def open_record_file(record_file: Path) -> int:
    """Open a record file to read, refusing a symbolic link or a named pipe put in its place since it was checked."""
    # O_NOFOLLOW refuses a symbolic link; O_NONBLOCK keeps a named pipe from waiting.
    return os.open(record_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)


def any_record_inside(
    record_file: Path,
    started_at: datetime,
    ended_at: datetime,
    record_time: Callable[[bytes], datetime | None],
    open_lines: OpenLines = open_record_lines,
) -> bool:
    """Read a record file a line at a time, and stop at the first record inside the work block. May raise OSError."""
    with open_lines(record_file) as lines:
        for line in lines:
            moment = record_time(line)
            if moment is not None and is_inside_work_block(moment, started_at, ended_at):
                return True
    return False


def read_record_times(
    record_file: Path, record_time: Callable[[bytes], datetime | None], open_lines: OpenLines = open_record_lines
) -> RecordTimes:
    """Every time a record file's lines carry, sorted, keeping the error that stopped the reading instead of raising."""
    times: list[datetime] = []
    error: OSError | None = None
    try:
        with open_lines(record_file) as lines:
            for line in lines:
                moment = record_time(line)
                if moment is not None:
                    times.append(moment)
    except OSError as reading_error:
        error = reading_error
    times.sort()
    return RecordTimes(times, error)


def time_under_key(line: bytes, key: str) -> datetime | None:
    """The time one line of records carries under `key`, as ISO 8601 with a zone; None when it carries none.

    None, too, for a line that is not a JSON object, or whose value is not
    a time with a zone: goodall guesses no zone for a record. A line nested
    so deep that Python gives up reading it (RecursionError) is not a
    record either; left uncaught, one such line would stop every copy.
    """
    try:
        record = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return zoned_time(record, key)


def zoned_time(record: object, key: str) -> datetime | None:
    """The time a record, already read from its line, carries under `key`; None when it carries none."""
    if not isinstance(record, dict):
        return None
    value = record.get(key)
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment

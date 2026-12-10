"""The Codex family: where Codex's threads are kept, which belong to a work block, and how they are copied.

The Codex family is OpenAI's agent in two source applications that keep
agent sessions the same way: the ChatGPT desktop app, which carries Codex,
and the command-line tool `codex`. Codex calls an agent session a thread.
It is the third app family behind the baseline
(goodall.capture.agent_session_copies, ADR 0019), which calls the functions
gathered in APP_FAMILY at the bottom of this file. What the record is known
to lack is in docs/capture/source-applications.md. The copies become
timeline entries in goodall.attribution.timeline_codex.

What is copied, in the family's own layout, for each thread that has a
record inside the work block:

    In Codex's folder (~/.codex, or CODEX_HOME):
    sessions/<yyyy>/<mm>/<dd>/rollout-<moment>-<thread id>.jsonl   one record per line
    archived_sessions/rollout-<moment>-<thread id>.jsonl           the same file, after the thread is archived
      and, for either, the two other forms a rollout file's name takes:
        rollout-<moment>-<thread id>_<rollout id>.jsonl   a later file of a thread Codex reverted
        ... .jsonl.zst                                    a file Codex compressed
      are copied to
    <log directory>/codex/...   at the same paths

    and, beside them, earlier copies that were replaced (goodall.capture.verbatim_copies):
    <log directory>/superseded-codex/<moment>/...

Who else calls it: `goodall delete` (goodall.capture.work_block_deletion) asks
find_copied_agent_sessions and copied_places which copies are one thread's
alone, and `goodall backfill --dry-run` (goodall.capture.backfill_inventory)
lists the threads with find_threads. Standard library only, like every app family, and it starts no
program.

Decisions a reader would otherwise reverse-engineer:

- A work block's record names its threads (`codex_thread_ids`), though
  Codex tells goodall nothing while a work block runs: goodall looks for
  them as the work block ends, before its record is saved, choosing what
  the copy will take (agent_session_copies.codex_threads_to_copy), since
  the copy itself comes later.
- A record's time is its top-level `timestamp`, which Codex writes on
  every record, in UTC to the millisecond (`2026-11-16T09:35:00.123Z`).
  Nothing else is read from a record, and nothing read from one is ever
  printed or stored.
- A thread is every rollout file that carries its id, wherever it is.
  Usually that is one file. Archiving a thread moves its file to
  `archived_sessions/`, and reverting one starts a second file, named with
  the thread's id and a rollout id of its own. A rollout file is known by
  its name alone (ROLLOUT_NAME_PATTERN): the folders also hold Codex's
  temporary files.
- Codex compresses a rollout file that nothing has written to for seven
  days, to `.jsonl.zst` (zstd), and makes it plain again before it
  appends to it (checked on 2026-12-03). Python reads zstd with the
  standard library only from 3.14 (`compression.zstd`), and goodall
  requires 3.12 and adds no package for it. So goodall reads a compressed
  file when the Python it runs on has that module, and only then
  (goodall-fs9.44, a default the owner may reverse; standard_library_zstd).
  - Read, a compressed file is dated by its records exactly as a plain
    one is, a line at a time, its modification time first ruling it out
    as for a plain file. Only the decompressed lines are looked at, in
    memory: the copy is still the compressed file, byte for byte, and no
    decompressed copy is ever written.
  - Unread (an older Python, or a file that cannot be decompressed), a
    compressed file is never evidence that a thread belongs to a work
    block. Its modification time can rule it out: last changed before the
    work block began, it holds nothing from inside it. Last changed since,
    goodall cannot tell. A time inside the work block is not taken as
    proof, because a file that was restored from a backup or touched has
    such a time and nothing from the work block, and copying it would
    record work done outside one. In Codex's folder, a thread with such a
    file and no record inside the work block in another file is not
    copied, and goodall says it cannot tell (CannotDateRollout), each time
    it tries. That takes a work block whose copy has waited more than a
    week, or a file something touched.
  - A thread that has a record inside the work block in any file it can
    read is copied whole, its compressed files included, as they are.
  - Among the copies in the log directory, a compressed file goodall
    cannot read is passed over without a word (AgentSession.is_copy). A
    copy never changes, so "cannot tell" there would stop `goodall
    delete` for good. Trap, on an older Python only: when a work block's
    copy waited more than a week and its thread was copied for another
    work block, `goodall delete` of the first leaves the compressed copy
    in place. Where the module is there, the copy is read and the thread
    is deleted with the first work block too.
- Goodall copies rollout files and opens no other file in Codex's folder: never
  `auth.json` (the sign-in), `config.toml`, the SQLite databases Codex
  keeps for every thread at once (`state_*.sqlite`, `thread_history_*.sqlite`,
  `logs_*.sqlite`, `memories_*.sqlite`), `history.jsonl`, or the rest. Codex
  can build its databases again from the rollout files. Add to what is
  copied only by a decision.
- Codex's folder is `~/.codex` unless the environment variable CODEX_HOME
  names another. CODEX_HOME is Codex's own setting, not goodall's; goodall
  honors it so it looks where Codex writes, and looks in `~/.codex` as
  well, because the terminal goodall runs in may not have the variable the
  application had. Both are found from the environment each time, so tests
  that point HOME at tmp_path keep the real folder, which holds a person's
  private prompts, out of reach. Copies from both go to the one `codex/`:
  a thread id names one thread wherever it is kept. A thread kept in both
  (a person moved Codex's folder and went on in the new one) is taken from
  the folder where it was changed last, and only from there: copying both
  would replace each version with the other on every run.
  Trap: when the application ran with CODEX_HOME set and goodall runs
  without it (from the menu bar icon, say), that folder is not searched
  and nothing says so. Codex has no hook of goodall's that could remember
  the folder, as Claude Code's do (goodall-fs9.46).
- A rollout file with more than one name (a hard link) is not copied, and
  is noted: the other name could be any file in the account, Codex's
  sign-in included.
- A `sessions` or `archived_sessions` that is a symbolic link is not
  followed, and is reported, as the Claude family does for its projects
  folder.
- Finding the threads walks each folder once, and each thread carries the
  files found for it (AgentSession.files), so looking at every thread costs
  one walk, not one per thread (goodall-fs9.42). A thread's files are as old
  as that walk; a file moved after it is noted when the copy cannot find it.
"""

import contextlib
import importlib
import os
import re
import stat
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from types import ModuleType

from goodall.capture import records
from goodall.capture.source_applications import (
    AgentSession,
    AppFamily,
    FoundAgentSessions,
    file_has_record_inside,
    open_record_file,
    time_under_key,
)
from goodall.capture.verbatim_copies import (
    SYMBOLIC_LINK_LOOP,
    Copying,
    Mirror,
    copy_files,
    describe_error,
    list_files_at,
    list_folders,
    status_or_none,
)

# The folder in the log directory that mirrors Codex's folder, holding only
# rollout files, and its place for earlier copies.
COPIES_FOLDER_NAME = "codex"
SUPERSEDED_FOLDER_NAME = "superseded-codex"

# The folders inside Codex's folder that hold rollout files: by the day a
# thread began, and flat once a thread is archived.
ROLLOUT_FOLDER_NAMES = ("sessions", "archived_sessions")

# How Codex ends the name of a rollout file it has compressed.
COMPRESSED_SUFFIX = ".zst"

# A thread id and a rollout id have the same form as a Claude session id: a lowercase UUID.
THREAD_ID_PATTERN = records.CLAUDE_SESSION_ID_PATTERN

# The name of a rollout file: when it began, the thread's id, the rollout's
# own id when the thread was reverted, and `.zst` when Codex compressed it.
ROLLOUT_NAME_PATTERN = re.compile(
    r"rollout-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-"
    rf"(?P<thread_id>{THREAD_ID_PATTERN.pattern})"
    rf"(?:_{THREAD_ID_PATTERN.pattern})?"
    r"\.jsonl(?:\.zst)?"
)


class CannotDateRollout(OSError):
    """A thread whose only possible record inside the work block is in a compressed file goodall cannot read."""


class CannotDecompressRollout(OSError):
    """A compressed rollout file that is not whole zstd data: cut short, or not compressed by zstd at all.

    An OSError, as a plain file that cannot be read raises, so
    goodall.capture.source_applications keeps it when it reads a file
    once for many work blocks.
    """


def standard_library_zstd() -> ModuleType | None:
    """The standard library's `compression.zstd`, or None on a Python before 3.14, which does not have it.

    Imported by name at run time, not with an `import` statement, so the
    module loads on 3.12 and mypy, checking for 3.12, does not look for a
    module that version lacks. Tests replace this function to play a
    Python with the module, or without it, on any Python.
    """
    try:
        return importlib.import_module("compression.zstd")
    except ImportError:
        return None


@contextlib.contextmanager
def compressed_rollout_lines(rollout_file: Path) -> Iterator[Iterable[bytes]]:
    """A compressed rollout file, opened to be read a line at a time, decompressed as it is read.

    Only to be called when standard_library_zstd gives the module. The
    file is opened as a plain one is (refusing a symbolic link put in its
    place), and the lines are decompressed in memory: nothing is written.
    zstd's own errors, and the end of a file cut short, become
    CannotDecompressRollout, even when they come while the caller reads.
    """
    zstd = standard_library_zstd()
    if zstd is None:
        raise CannotDecompressRollout(f"{rollout_file.name}: this Python cannot read zstd")
    with os.fdopen(open_record_file(rollout_file), "rb") as compressed:
        try:
            with zstd.ZstdFile(compressed) as lines:
                yield lines
        except (zstd.ZstdError, EOFError) as error:
            raise CannotDecompressRollout(f"{rollout_file.name}: {error}") from error


def codex_home() -> Path:
    """Codex's own folder: the one CODEX_HOME names, or `~/.codex`.

    Read from the environment each time, so a test can change it. An empty
    value counts as unset, as goodall treats its own GOODALL_CONFIG_DIR.
    """
    named_folder = os.environ.get("CODEX_HOME", "")
    if named_folder == "":
        return default_codex_home()
    try:
        return Path(named_folder).expanduser()
    except RuntimeError:
        # `~someone` naming a user this Mac does not have. Left as written,
        # it names a folder that is not there, which is passed over.
        return Path(named_folder)


def default_codex_home() -> Path:
    """Codex's own folder when CODEX_HOME is not set: `~/.codex`."""
    return Path.home() / ".codex"


def codex_homes_to_search() -> tuple[list[Path], list[str]]:
    """Every Codex folder goodall looks in, each once, by its real path, with problems found on the way.

    The folders are the one this process's environment names and the
    default `~/.codex`. Two names for one folder count once, so no thread is
    found twice. A folder that does not exist is passed over without a
    word.
    """
    problems = []
    real_folders: list[Path] = []
    for candidate in [codex_home(), default_codex_home()]:
        try:
            real_folder = candidate.resolve(strict=True)
        except FileNotFoundError:
            continue
        except OSError as error:
            problems.append(f"The Codex folder {candidate}: {describe_error(error)}.")
            continue
        except RuntimeError:
            # How Python before 3.13 reports symbolic links that lead back to themselves.
            problems.append(f"The Codex folder {candidate}: {SYMBOLIC_LINK_LOOP}.")
            continue
        if real_folder not in real_folders:
            real_folders.append(real_folder)
    return real_folders, problems


def thread_of_rollout(rollout_file: Path) -> str | None:
    """The id of the thread a rollout file belongs to, from its name; None when the name is not a rollout file's."""
    matched = ROLLOUT_NAME_PATTERN.fullmatch(rollout_file.name)
    if matched is None:
        return None
    return matched.group("thread_id")


def list_rollouts(folder: Path) -> tuple[dict[str, list[Path]], list[str]]:
    """Every rollout file in a Codex folder, or a copy of one, by thread id, with a note for each place passed over.

    Each file is given by its path inside `folder`, and each thread's files
    are sorted. A `sessions` or `archived_sessions` that is a symbolic link
    is not followed and is noted. Raises OSError when one of them is there
    but its status cannot be read.
    """
    rollouts: dict[str, list[Path]] = {}
    notes = []
    for rollout_folder_name in ROLLOUT_FOLDER_NAMES:
        folder_status = status_or_none(folder / rollout_folder_name)
        if folder_status is not None and stat.S_ISLNK(folder_status.st_mode):
            notes.append(f"{rollout_folder_name}: a symbolic link, which goodall does not follow")
            continue
        files, skipped = list_files_at(folder, Path(rollout_folder_name))
        notes.extend(skipped)
        for file in files:
            thread = thread_of_rollout(file)
            if thread is not None:
                rollouts.setdefault(thread, []).append(file)
    return rollouts, notes


def find_agent_sessions(log_directory: Path) -> FoundAgentSessions:
    """Every Codex thread in this macOS user account, as the baseline asks for them: see find_threads.

    The log directory is not used: Codex has no hooks of goodall's that
    could remember another folder there.
    """
    return find_threads()


def find_threads() -> FoundAgentSessions:
    """Every Codex thread in this macOS user account, whatever folder it ran in, with problems found on the way.

    Each agent session's `folder` is the Codex folder it is kept in, by its
    real path, which is how the functions below find its files. A thread
    kept in more than one Codex folder is found once, in the folder where
    it was changed last (see the top of this file). Never raises for
    anything on the disk: what cannot be read becomes one of the problems,
    and the rest is still found. Also called by `goodall backfill --dry-run`
    (goodall.capture.backfill_inventory), which needs no log directory.
    """
    homes, problems = codex_homes_to_search()
    home_of_thread: dict[str, Path] = {}
    rollouts_in_home: dict[Path, dict[str, list[Path]]] = {}
    for home in homes:
        try:
            rollouts, notes = list_rollouts(home)
        except OSError as error:
            problems.append(f"The Codex folder {home}: {describe_error(error)}.")
            continue
        for note in notes:
            problems.append(f"In the Codex folder {home}, {note}.")
        rollouts_in_home[home] = rollouts
        for thread in rollouts:
            earlier_home = home_of_thread.get(thread)
            if earlier_home is None:
                home_of_thread[thread] = home
            elif last_changed(home, rollouts[thread]) > last_changed(
                earlier_home, rollouts_in_home[earlier_home][thread]
            ):
                home_of_thread[thread] = home
    agent_sessions = []
    for home in homes:
        for thread in sorted(rollouts_in_home.get(home, {})):
            if home_of_thread[thread] == home:
                agent_sessions.append(AgentSession(id=thread, folder=home, files=tuple(rollouts_in_home[home][thread])))
    return FoundAgentSessions(agent_sessions, problems)


def last_changed(folder: Path, rollouts: list[Path]) -> int:
    """The latest modification time among some rollout files in `folder`, in nanoseconds; 0 when none can be read."""
    latest = 0
    for rollout in rollouts:
        try:
            file_status = status_or_none(folder / rollout)
        except OSError:
            continue
        if file_status is not None and file_status.st_mtime_ns > latest:
            latest = file_status.st_mtime_ns
    return latest


def rollouts_of(agent_session: AgentSession) -> list[Path]:
    """The rollout files of one thread, by their paths inside its Codex folder. May raise OSError.

    Uses the files found along with the thread when there are any, and
    lists the folder only for a thread made by hand.
    """
    if agent_session.files is not None:
        return list(agent_session.files)
    rollouts, _ = list_rollouts(agent_session.folder)
    return rollouts.get(agent_session.id, [])


def has_record_inside(agent_session: AgentSession, started_at: datetime, ended_at: datetime) -> bool:
    """True when the thread has a record inside the work block, in any of its rollout files goodall can read.

    A compressed file is read when this Python has `compression.zstd`
    (standard_library_zstd), and is otherwise never the reason for True
    (see the top of this file). When no file read settles it and a
    compressed one goodall could not read was last changed since the work
    block began, this raises CannotDateRollout for a thread in Codex's
    folder, so the baseline reports it, and returns False for a copy in the
    log directory. Raises OSError, too, when a rollout file is there but
    cannot be read.
    """
    zstd = standard_library_zstd()
    unreadable_rollout: Path | None = None
    for rollout in rollouts_of(agent_session):
        rollout_file = agent_session.folder / rollout
        if not rollout.name.endswith(COMPRESSED_SUFFIX):
            if file_has_record_inside(rollout_file, started_at, ended_at, record_time):
                return True
        elif zstd is None:
            if unreadable_rollout is None and was_changed_since(rollout_file, started_at):
                unreadable_rollout = rollout_file
        else:
            try:
                if file_has_record_inside(rollout_file, started_at, ended_at, record_time, compressed_rollout_lines):
                    return True
            except CannotDecompressRollout:
                # Only a file last changed since the work block began is
                # opened, so this one is such a file.
                if unreadable_rollout is None:
                    unreadable_rollout = rollout_file
    if unreadable_rollout is None or agent_session.is_copy:
        return False
    if zstd is None:
        why = "and goodall cannot read a compressed file on this version of Python"
    else:
        why = "and goodall could not read it: the file is cut short or damaged"
    # The baseline puts the agent session's id before this and a full stop after it.
    raise CannotDateRollout(
        f"Codex has compressed its file {unreadable_rollout.name}, {why}. So goodall cannot tell whether this "
        "agent session has anything from inside the work block, and has not copied it. Nothing is lost: Codex "
        "still holds the file. There is nothing to fix on this Mac; tell the researcher who runs the eval"
    )


def was_changed_since(rollout_file: Path, started_at: datetime) -> bool:
    """True when a rollout file is a regular file last changed at or after `started_at`.

    The same test goodall.capture.source_applications.file_has_record_inside
    makes before it opens a plain file: a file last changed before the work
    block began holds nothing from inside it.
    """
    file_status = status_or_none(rollout_file)
    if file_status is None or not stat.S_ISREG(file_status.st_mode):
        return False
    return file_status.st_mtime >= started_at.timestamp()


def record_time(line: bytes) -> datetime | None:
    """The time one rollout record carries, from its top-level `timestamp`; None when it carries none."""
    return time_under_key(line, "timestamp")


def copies_mirror(source_codex_home: Path) -> Mirror:
    """A Codex folder, its rollout files copied into `codex/` in the log directory."""
    return Mirror(source_codex_home, (COPIES_FOLDER_NAME,), SUPERSEDED_FOLDER_NAME)


def copy_agent_session(agent_session: AgentSession, log_directory: Path, now: datetime) -> Copying:
    """Copy every rollout file of one thread into the log directory, at the same paths.

    A compressed file is copied as it is, like any other. Two things are
    noted in the result, so the baseline reports them and tries again:

    - a file with more than one name (a hard link), which is not copied;
    - a file that was there when the thread's files were listed and gone
      when they were copied. Codex moves a file when a thread is archived
      and renames it when it compresses it, and without the note the
      thread would count as copied with that file missing.

    Raises OSError when the thread's files cannot be listed or the log
    directory cannot be written.
    """
    rollouts_to_copy = []
    skipped = []
    for rollout in rollouts_of(agent_session):
        file_status = status_or_none(agent_session.folder / rollout)
        if file_status is not None and file_status.st_nlink > 1:
            skipped.append(f"{rollout}: a file with more than one name (a hard link), which goodall does not copy")
        else:
            rollouts_to_copy.append(rollout)
    copying = copy_files(copies_mirror(agent_session.folder), log_directory, rollouts_to_copy, now)
    files_gone = len(rollouts_to_copy) - len(copying.outcomes) - len(copying.skipped)
    if files_gone > 0:
        skipped.append(f"{files_gone} file(s) of this thread: Codex moved them while goodall was copying")
    copying.skipped = skipped + copying.skipped
    return copying


# ---------------------------------------------------------------------------
# The copies, for `goodall delete` (goodall.capture.work_block_deletion)


def find_copied_agent_sessions(log_directory: Path) -> FoundAgentSessions:
    """Every thread with a copy in `codex/`, with that folder as its own, and problems found on the way.

    The copies keep Codex's layout and each file's modification time, so
    has_record_inside reads a copy as it reads the original, except for a
    compressed one it cannot read (see the top of this file), which is why
    each is marked as a copy. Earlier copies kept aside are not listed: a thread's current
    copy is always there beside them.
    """
    copies_folder = log_directory / COPIES_FOLDER_NAME
    try:
        rollouts, notes = list_rollouts(copies_folder)
    except OSError as error:
        return FoundAgentSessions([], [f"The copied Codex threads, {copies_folder}: {describe_error(error)}."])
    agent_sessions = []
    for thread in sorted(rollouts):
        agent_sessions.append(
            AgentSession(id=thread, folder=copies_folder, is_copy=True, files=tuple(rollouts[thread]))
        )
    problems = []
    for note in notes:
        problems.append(f"In the copied Codex threads, {copies_folder}, {note}.")
    return FoundAgentSessions(agent_sessions, problems)


def copied_places(log_directory: Path, thread: str) -> list[Path]:
    """Every file in the log directory that holds a copy of this one thread, earlier copies kept aside included.

    An id that is not a thread id has none, so it can never name a path
    outside these folders. Raises OSError when a folder cannot be listed.
    """
    if not THREAD_ID_PATTERN.fullmatch(thread):
        return []
    copies_roots = [log_directory / COPIES_FOLDER_NAME]
    for moment_folder_name in list_folders(log_directory / SUPERSEDED_FOLDER_NAME):
        copies_roots.append(log_directory / SUPERSEDED_FOLDER_NAME / moment_folder_name)
    places = []
    for copies_root in copies_roots:
        rollouts, _ = list_rollouts(copies_root)
        for rollout in rollouts.get(thread, []):
            places.append(copies_root / rollout)
    return places


# What the baseline needs to know about the Codex family (goodall.capture.agent_session_copies).
def ids_named_in_record(record: records.WorkBlockRecord) -> tuple[str, ...]:
    """The ids of the Codex threads that had a record inside the work block when it ended, as its record lists them.

    Codex tells goodall nothing while a work block runs, until goodall uses
    Codex's hooks (goodall-fs9.46, "Codex family: a prompt gate and
    heartbeats through Codex's hooks"). So goodall looks for the threads as
    the work block ends, choosing those its copy takes
    (goodall.capture.agent_session_copies.codex_threads_to_copy), and writes
    them into the record. A record written before that names none, and its
    threads are matched by their records' times alone.
    """
    return record.codex_thread_ids


def opens_as_goodall_run(agent_session: AgentSession) -> bool:
    """Always False: goodall never starts a Codex thread, so no record that it did can be borne out."""
    return False


APP_FAMILY = AppFamily(
    name="Codex",
    copies_folder_names=(COPIES_FOLDER_NAME,),
    find_agent_sessions=find_agent_sessions,
    has_record_inside=has_record_inside,
    copy_agent_session=copy_agent_session,
    find_copied_agent_sessions=find_copied_agent_sessions,
    copied_places=copied_places,
    ids_named_in_record=ids_named_in_record,
    opens_as_goodall_run=opens_as_goodall_run,
)

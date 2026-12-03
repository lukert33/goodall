"""The Codex family: where Codex's threads are kept, which belong to a work block, and how they are copied.

The Codex family is OpenAI's agent in two source applications that keep
agent sessions the same way: the ChatGPT desktop app, which carries Codex,
and the command-line tool `codex`. Codex calls an agent session a thread.
It is the third app family behind the baseline
(goodall.capture.agent_session_copies, ADR 0019), which calls the functions
gathered in APP_FAMILY at the bottom of this file. What the record is known
to lack is in docs/capture/source-applications.md. Turning the copies into
timeline entries is not built yet (goodall-fs9.41).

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
alone. Standard library only, like every app family, and it starts no
program.

Decisions a reader would otherwise reverse-engineer:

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
  days, to `.jsonl.zst`, keeping its modification time, and makes it plain
  again before it appends to it (checked on 2026-12-03, and in Codex's
  source). Python before 3.14 cannot read that form with the standard
  library, and goodall adds no package for it. So a compressed file is
  dated by its modification time alone, which is when its last record was
  written: before the work block began, it holds nothing from inside it;
  inside the work block, it does. Last changed after the work block ended
  it may or may not, and goodall says it cannot tell (CannotDateRollout)
  rather than guess. That takes a work block whose copy has been waiting
  for more than a week.
- Goodall copies rollout files and nothing else in Codex's folder: never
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
  a thread id names one thread wherever it is kept.
- A `sessions` or `archived_sessions` that is a symbolic link is not
  followed, and is reported, as the Claude family does for its projects
  folder.
- Finding one thread's files walks both folders, so looking at every
  thread costs a walk each. An eval account holds few enough threads for
  that; goodall-fs9.42 is the issue for when it does not.
"""

import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture import records
from goodall.capture.source_applications import (
    AgentSession,
    AppFamily,
    FoundAgentSessions,
    file_has_record_inside,
    is_inside_work_block,
    time_under_key,
)
from goodall.capture.verbatim_copies import (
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
    """A compressed rollout file, last changed after the work block ended, so goodall cannot tell if it belongs."""


def codex_home() -> Path:
    """Codex's own folder: the one CODEX_HOME names, or `~/.codex`.

    Read from the environment each time, so a test can change it. An empty
    value counts as unset, as goodall treats its own GOODALL_CONFIG_DIR.
    """
    named_folder = os.environ.get("CODEX_HOME", "")
    if named_folder == "":
        return default_codex_home()
    return Path(named_folder).expanduser()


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
    """Every Codex thread in this macOS user account, whatever folder it ran in, with problems found on the way.

    Each agent session's `folder` is the Codex folder it is kept in, by its
    real path, which is how the functions below find its files. The log
    directory is not used: Codex has no hooks of goodall's that could
    remember another folder there. Never raises for anything on the disk:
    what cannot be read becomes one of the problems, and the rest is still
    found.
    """
    agent_sessions = []
    homes, problems = codex_homes_to_search()
    for home in homes:
        try:
            rollouts, notes = list_rollouts(home)
        except OSError as error:
            problems.append(f"The Codex folder {home}: {describe_error(error)}.")
            continue
        for note in notes:
            problems.append(f"In the Codex folder {home}, {note}.")
        for thread in sorted(rollouts):
            agent_sessions.append(AgentSession(id=thread, folder=home))
    return FoundAgentSessions(agent_sessions, problems)


def rollouts_of(agent_session: AgentSession) -> list[Path]:
    """The rollout files of one thread, by their paths inside its Codex folder. May raise OSError."""
    rollouts, _ = list_rollouts(agent_session.folder)
    return rollouts.get(agent_session.id, [])


def has_record_inside(agent_session: AgentSession, started_at: datetime, ended_at: datetime) -> bool:
    """True when the thread has a record inside the work block, in any of its rollout files.

    Raises OSError when a rollout file is there but cannot be read, so the
    baseline reports it rather than quietly leaving the thread out;
    CannotDateRollout is one such.
    """
    for rollout in rollouts_of(agent_session):
        rollout_file = agent_session.folder / rollout
        if rollout.name.endswith(COMPRESSED_SUFFIX):
            if compressed_rollout_is_inside(rollout_file, started_at, ended_at):
                return True
        elif file_has_record_inside(rollout_file, started_at, ended_at, record_time):
            return True
    return False


def compressed_rollout_is_inside(rollout_file: Path, started_at: datetime, ended_at: datetime) -> bool:
    """Whether a compressed rollout file holds a record from inside the work block, from its modification time alone.

    Codex keeps a file's modification time when it compresses it, so that
    time is when the last record was written (see the top of this file).
    Raises CannotDateRollout when the file was last changed after the work
    block ended: its earlier records may be from inside it or not.
    """
    file_status = status_or_none(rollout_file)
    if file_status is None or not stat.S_ISREG(file_status.st_mode):
        return False
    if file_status.st_mtime < started_at.timestamp():
        return False
    last_changed_at = datetime.fromtimestamp(file_status.st_mtime, UTC)
    if is_inside_work_block(last_changed_at, started_at, ended_at):
        return True
    raise CannotDateRollout(
        f"Codex has compressed its file {rollout_file.name}, which goodall cannot read, so goodall cannot tell "
        "whether it has a record inside the work block. Codex makes the file plain again when the thread is "
        "continued"
    )


def record_time(line: bytes) -> datetime | None:
    """The time one rollout record carries, from its top-level `timestamp`; None when it carries none."""
    return time_under_key(line, "timestamp")


def copies_mirror(source_codex_home: Path) -> Mirror:
    """A Codex folder, its rollout files copied into `codex/` in the log directory."""
    return Mirror(source_codex_home, (COPIES_FOLDER_NAME,), SUPERSEDED_FOLDER_NAME)


def copy_agent_session(agent_session: AgentSession, log_directory: Path, now: datetime) -> Copying:
    """Copy every rollout file of one thread into the log directory, at the same paths.

    A compressed file is copied as it is, like any other. Raises OSError
    when the thread's files cannot be listed or the log directory cannot be
    written.
    """
    return copy_files(copies_mirror(agent_session.folder), log_directory, rollouts_of(agent_session), now)


# ---------------------------------------------------------------------------
# The copies, for `goodall delete` (goodall.capture.work_block_deletion)


def find_copied_agent_sessions(log_directory: Path) -> FoundAgentSessions:
    """Every thread with a copy in `codex/`, with that folder as its own, and problems found on the way.

    The copies keep Codex's layout and each file's modification time, so
    has_record_inside reads a copy as it reads the original. Earlier copies
    kept aside are not listed: a thread's current copy is always there
    beside them.
    """
    copies_folder = log_directory / COPIES_FOLDER_NAME
    try:
        rollouts, notes = list_rollouts(copies_folder)
    except OSError as error:
        return FoundAgentSessions([], [f"The copied Codex threads, {copies_folder}: {describe_error(error)}."])
    agent_sessions = []
    for thread in sorted(rollouts):
        agent_sessions.append(AgentSession(id=thread, folder=copies_folder))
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
APP_FAMILY = AppFamily(
    name="Codex",
    copies_folder_names=(COPIES_FOLDER_NAME,),
    find_agent_sessions=find_agent_sessions,
    has_record_inside=has_record_inside,
    copy_agent_session=copy_agent_session,
    find_copied_agent_sessions=find_copied_agent_sessions,
    copied_places=copied_places,
    shared_copies_left="",
)

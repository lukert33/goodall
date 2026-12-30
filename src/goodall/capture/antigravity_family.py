"""The Antigravity family: where Gemini's conversations are kept, which belong to a work block, and how they are copied.

The Antigravity family is Google's agent for Gemini models in three agent
apps that keep conversations the same way: the Antigravity desktop
app, its command-line tool `agy` (which replaced Gemini CLI in 2026), and
the Antigravity IDE. Each keeps its own folder inside `~/.gemini`. It is
the second app family behind the baseline (goodall.capture.agent_session_copies,
ADR 0019), which calls the functions gathered in APP_FAMILY at the bottom
of this file. What the record is known to lack is in
docs/capture/source-applications.md. Turning the copies into timeline entries is
not built yet (goodall-fs9.36).

What is copied, in the family's own layout, for each conversation that has
a step inside the work block:

    In ~/.gemini, for each of antigravity/, antigravity-cli/, antigravity-ide/:
    <application folder>/brain/<conversation id>/...   everything, at any depth:
        .system_generated/logs/transcript_full.jsonl   one step per line: the record goodall reads
        .system_generated/logs/transcript.jsonl         a shortened form of it
        .system_generated/logs/chunks/...               the same transcripts, in numbered pieces
        .system_generated/steps/<n>/output.txt          what a step's tool returned
        .system_generated/messages/, .user_uploaded/, scratch/, ...
    <application folder>/conversations/<conversation id>.db   the conversation's SQLite database
    <application folder>/annotations/<conversation id>.pbtxt  its title
      are copied to
    <log directory>/gemini/...   at the same paths

    and, beside them, earlier copies that were replaced (goodall.capture.verbatim_copies):
    <log directory>/superseded-gemini/<moment>/...

Who else calls it: `goodall delete` (goodall.capture.work_block_deletion) asks
find_copied_agent_sessions and copied_places which copies are one
conversation's alone. Standard library only, like every app family, and
it starts no program.

Decisions a reader would otherwise reverse-engineer:

- A step's time is its `created_at`, which Antigravity writes in UTC to
  the whole second (`2026-11-16T16:31:46Z`). Nothing else is read from a
  step, and nothing read from one is ever printed or stored.
- The steps that count are those in `transcript_full.jsonl` and in its
  chunks (`chunks/transcript_full/*.jsonl`). `agy` writes the whole
  transcript only after a turn ends, so a conversation stopped mid-turn
  may have its steps in chunks alone. `transcript.jsonl` and its chunks
  are a shortened form of the same steps and are not read.
- The chunks are one stream cut into pieces of a fixed size (102400 bytes,
  names of eight digits; joined in name order they equal
  `transcript_full.jsonl` byte for byte, seen 2026-12-17). A cut can fall
  in the middle of a step, or of a character, so the chunks are read as
  one stream, joined before it is split into lines
  (goodall.capture.source_applications.read_joined_lines). A last chunk
  that does not end in a newline was taken mid-write: its tail is not a
  step. The copies are the files as they are, never joined.
- A conversation is found by its folder in `brain/` or its database in
  `conversations/`; either is enough, so a conversation is not missed
  because one of them has not been written yet. Only names that are a
  conversation id (a UUID) count: `brain/` also holds folders such as
  `tempmediaStorage` that belong to no conversation.
- Goodall copies from a fixed list of places and nothing else in
  `~/.gemini`: never `config/` (settings and plugin credentials),
  `installation_id`, `daemon/`, `bin/`, or the files Antigravity keeps for
  every conversation at once (`conversation_summaries.db`,
  `antigravity_state.pbtxt`). Add to the list only by a decision.
- An application folder that is a symbolic link is not followed, and is
  reported, as the Claude family does for its projects folder.
- The database is copied byte for byte while Antigravity may be writing
  it, since goodall opens nothing with SQLite (and SQLite would need
  `mode=ro&immutable=1` to open it at all). A database copied mid-write may
  not open; the transcript, which is appended to, is the record goodall
  relies on. Antigravity rewrites the database in place, so each later
  copy usually keeps the earlier one aside in `superseded-gemini/`.
- The folder `~/.gemini` is found from the home folder each time, so tests
  that point HOME at tmp_path keep the real one, which holds a person's
  private prompts, out of reach. No variable that moves it is known.
"""

import stat
from datetime import datetime
from pathlib import Path

from goodall.capture import records
from goodall.capture.source_applications import (
    AgentSession,
    AppFamily,
    FoundAgentSessions,
    file_has_record_inside,
    joined_files_have_record_inside,
    time_under_key,
)
from goodall.capture.verbatim_copies import (
    Copying,
    Mirror,
    copy_places,
    describe_error,
    list_files_at,
    list_folders,
    status_or_none,
)

# The folders inside `~/.gemini` that Antigravity's agent apps
# keep conversations in: the desktop app, `agy`, and the IDE.
APPLICATION_FOLDER_NAMES = ("antigravity", "antigravity-cli", "antigravity-ide")

# The folder in the log directory that mirrors `~/.gemini`, holding only
# the places listed in conversation_places, and its place for earlier copies.
COPIES_FOLDER_NAME = "gemini"
SUPERSEDED_FOLDER_NAME = "superseded-gemini"

# Where a conversation's steps are, inside its folder in `brain/`.
LOGS_PATH = Path(".system_generated") / "logs"
WHOLE_TRANSCRIPT_NAME = "transcript_full.jsonl"
TRANSCRIPT_CHUNKS_PATH = Path("chunks") / "transcript_full"

# A conversation id has the same form as a Claude session id: a lowercase UUID.
CONVERSATION_ID_PATTERN = records.CLAUDE_SESSION_ID_PATTERN


def gemini_folder() -> Path:
    """The folder Antigravity keeps everything in: `~/.gemini`, read from the home folder each time."""
    return Path.home() / ".gemini"


def conversation_places(application_folder_name: str, conversation: str) -> list[Path]:
    """Every place, inside `~/.gemini` or a copy of it, that holds one conversation and nothing shared."""
    application_folder = Path(application_folder_name)
    return [
        application_folder / "annotations" / f"{conversation}.pbtxt",
        application_folder / "brain" / conversation,
        application_folder / "conversations" / f"{conversation}.db",
    ]


def list_conversations(application_folder: Path) -> list[str]:
    """The conversation ids in one application folder, from `brain/<id>/` and `conversations/<id>.db`, sorted."""
    conversations = set()
    for folder_name in list_folders(application_folder / "brain"):
        if CONVERSATION_ID_PATTERN.fullmatch(folder_name):
            conversations.add(folder_name)
    database_files, _ = list_files_at(application_folder, Path("conversations"))
    for database_file in database_files:
        if database_file.parent == Path("conversations") and database_file.suffix == ".db":
            if CONVERSATION_ID_PATTERN.fullmatch(database_file.stem):
                conversations.add(database_file.stem)
    return sorted(conversations)


def find_agent_sessions(log_directory: Path) -> FoundAgentSessions:
    """Every Antigravity conversation in this macOS user account, with problems found on the way.

    Each agent session's `folder` is its application folder,
    `~/.gemini/<application folder>`, which is how the functions below
    find the rest. The log directory is not used: unlike Claude Code,
    Antigravity has no setting that moves its folder. Never raises for
    anything on the disk: what cannot be read becomes one of the problems,
    and the rest is still found.
    """
    return find_conversations()


def find_conversations() -> FoundAgentSessions:
    """As find_agent_sessions, for a caller with no log directory: `goodall backfill --dry-run` and `goodall report`."""
    agent_sessions = []
    problems = []
    for application_folder_name in APPLICATION_FOLDER_NAMES:
        application_folder = gemini_folder() / application_folder_name
        try:
            folder_status = status_or_none(application_folder)
            if folder_status is None:
                continue
            if stat.S_ISLNK(folder_status.st_mode):
                problems.append(
                    f"The Antigravity folder {application_folder} is a symbolic link, which goodall does not follow."
                )
                continue
            conversations = list_conversations(application_folder)
        except OSError as error:
            problems.append(f"The Antigravity folder {application_folder}: {describe_error(error)}.")
            continue
        for conversation in conversations:
            agent_sessions.append(AgentSession(id=conversation, folder=application_folder))
    return FoundAgentSessions(agent_sessions, problems)


def has_record_inside(agent_session: AgentSession, started_at: datetime, ended_at: datetime) -> bool:
    """True when the conversation has a step inside the work block, in its whole transcript or its chunks.

    Raises OSError when a transcript is there but cannot be read, so the
    baseline reports it rather than quietly leaving the conversation out.
    """
    application_folder = agent_session.folder
    whole_transcript = application_folder / whole_transcript_of(agent_session.id)
    if file_has_record_inside(whole_transcript, started_at, ended_at, record_time):
        return True
    chunk_files = []
    for chunk_file in chunk_files_of(application_folder, agent_session.id):
        chunk_files.append(application_folder / chunk_file)
    return joined_files_have_record_inside(chunk_files, started_at, ended_at, record_time)


def whole_transcript_of(conversation: str) -> Path:
    """Where one conversation's whole transcript is, inside its application folder, whether or not it is there yet."""
    return Path("brain") / conversation / LOGS_PATH / WHOLE_TRANSCRIPT_NAME


def chunk_files_of(application_folder: Path, conversation: str) -> list[Path]:
    """One conversation's chunks of its whole transcript, inside its application folder, in the order they join.

    Sorted by name, which is their order: Antigravity names them with
    eight digits. Raises OSError when the chunks' folder is there but
    cannot be listed.
    """
    chunks_folder = Path("brain") / conversation / LOGS_PATH / TRANSCRIPT_CHUNKS_PATH
    chunk_files, _ = list_files_at(application_folder, chunks_folder)
    joined_in_order = []
    for chunk_file in sorted(chunk_files):
        if chunk_file.suffix == ".jsonl":
            joined_in_order.append(chunk_file)
    return joined_in_order


def record_files_of(application_folder: Path, conversation: str) -> list[Path]:
    """The files that hold one conversation's steps, inside its application folder: whole transcript, then chunks.

    The whole transcript is named whether or not it is there yet; the
    chunks are those found, sorted. Raises OSError when the chunks' folder
    is there but cannot be listed. Trap: a step may be cut across two
    chunks, so a caller that reads each chunk by itself misses it; read
    them with read_joined_lines (goodall-p3kk moves the preview timeline,
    this function's last caller, to that).
    """
    return [whole_transcript_of(conversation), *chunk_files_of(application_folder, conversation)]


def record_time(line: bytes) -> datetime | None:
    """The time one step carries, from its `created_at`; None when it carries none."""
    return time_under_key(line, "created_at")


def copies_mirror(source_gemini_folder: Path) -> Mirror:
    """A `~/.gemini` folder, copied place by place into `gemini/` in the log directory."""
    return Mirror(source_gemini_folder, (COPIES_FOLDER_NAME,), SUPERSEDED_FOLDER_NAME)


def copy_agent_session(agent_session: AgentSession, log_directory: Path, now: datetime) -> Copying:
    """Copy everything Antigravity keeps for one conversation into the log directory, at the same paths.

    Raises OSError when the log directory cannot be written.
    """
    application_folder = agent_session.folder
    places = conversation_places(application_folder.name, agent_session.id)
    return copy_places(copies_mirror(application_folder.parent), log_directory, places, now)


# ---------------------------------------------------------------------------
# The copies, for `goodall delete` (goodall.capture.work_block_deletion)


def find_copied_agent_sessions(log_directory: Path) -> FoundAgentSessions:
    """Every conversation with a copy in `gemini/`, with its application folder there, and problems found on the way.

    The copies keep Antigravity's layout and each file's modification time,
    so has_record_inside reads a copy as it reads the original. Earlier
    copies kept aside are not listed: a conversation's current copy is
    always there beside them.
    """
    agent_sessions = []
    problems = []
    copies_folder = log_directory / COPIES_FOLDER_NAME
    try:
        application_folder_names = list_folders(copies_folder)
    except OSError as error:
        return FoundAgentSessions(
            [], [f"The copied Antigravity conversations, {copies_folder}: {describe_error(error)}."]
        )
    for application_folder_name in application_folder_names:
        application_folder = copies_folder / application_folder_name
        try:
            conversations = list_conversations(application_folder)
        except OSError as error:
            problems.append(f"The copied Antigravity folder {application_folder_name}: {describe_error(error)}.")
            continue
        for conversation in conversations:
            agent_sessions.append(AgentSession(id=conversation, folder=application_folder, is_copy=True))
    return FoundAgentSessions(agent_sessions, problems)


def copied_places(log_directory: Path, conversation: str) -> list[Path]:
    """Every file and folder in the log directory that holds a copy of this one conversation, earlier copies included.

    An id that is not a conversation id has none, so it can never name a
    path outside these folders. Raises OSError when a folder cannot be
    listed.
    """
    if not CONVERSATION_ID_PATTERN.fullmatch(conversation):
        return []
    copies_roots = [log_directory / COPIES_FOLDER_NAME]
    for moment_folder_name in list_folders(log_directory / SUPERSEDED_FOLDER_NAME):
        copies_roots.append(log_directory / SUPERSEDED_FOLDER_NAME / moment_folder_name)
    places = []
    for copies_root in copies_roots:
        for application_folder_name in list_folders(copies_root):
            for place in conversation_places(application_folder_name, conversation):
                if status_or_none(copies_root / place) is not None:
                    places.append(copies_root / place)
    return places


# What the baseline needs to know about the Antigravity family (goodall.capture.agent_session_copies).
def ids_named_in_record(record: records.WorkBlockRecord) -> tuple[str, ...]:
    """The ids of the Antigravity conversations its hooks named while it ran (`antigravity_conversation_ids`)."""
    return record.antigravity_conversation_ids


def opens_as_goodall_run(agent_session: AgentSession) -> bool:
    """Always False: goodall never starts a Antigravity conversation, so no record that it did can be borne out."""
    return False


APP_FAMILY = AppFamily(
    name="Antigravity",
    copies_folder_names=(COPIES_FOLDER_NAME,),
    find_agent_sessions=find_agent_sessions,
    has_record_inside=has_record_inside,
    copy_agent_session=copy_agent_session,
    find_copied_agent_sessions=find_copied_agent_sessions,
    copied_places=copied_places,
    ids_named_in_record=ids_named_in_record,
    opens_as_goodall_run=opens_as_goodall_run,
)

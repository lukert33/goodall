"""The timeline: a derived database, one for each eval, of what happened in time order.

The timeline (GLOSSARY.md, ADR 0019) is one SQLite file in the log
directory, `timeline/timeline.sqlite3`, readable only by this macOS user
account. It lists every entry from every agent app's copied
transcripts, from the copies of ActivityWatch's data, from notes
(including journal entries and interventions written before notes
existed) and agent briefings, and from goodall's records of the agent
sessions it started itself. An entry holds only times, numbers and values
from fixed lists, plus a pointer to its place in a raw record
(goodall.attribution.timeline_entries is that rule).

It is derived (ADR 0003): nothing is stored only here. Goodall builds it
whole each time, from the raw records, into a new file that then replaces
the old one. So it can be deleted at any moment, a build that fails or is
killed leaves the last good file in place, and a change to its shape needs
no migration: a file whose versions are not this goodall's is simply built
again (is_current).

Who calls it: goodall.attribution.timeline_command builds it when asked and reads it,
and builds it when a work block has ended, because the command line passes that
builder to goodall start, stop and status (capture never imports this file).
Python's own `sqlite3` is all it needs.

The shape, version SCHEMA_VERSION (docs/attribution/timeline.md has the same list with
every column's allowed values):

- `metadata`: one row for each fact about the file itself, by key: the schema's
  version, the version of every set of rules that decided what is in it
  (invariant 3), goodall's version, when it was built, and how many
  records are in no entry because they carry no time.
- `raw_records`: one row for each raw record an entry points into: where
  it is kept (`log_directory`, `record_repo`, or `claude_projects` for a
  preview, goodall.attribution.timeline_preview) and its path inside. This
  and a quoted mistake's commit id are the only text in the file that is
  not from a fixed list.
- `work_blocks`: one row for each ended work block: when it started and
  ended, how it ended, the account mode it was recorded in, and the
  pointer to its record.
- `entries`: one row for each entry, in time order. `ended_at` is
  `started_at` plus the duration, kept so that "everything that overlaps
  this work block" is one comparison. A unique index holds every entry to
  an event address of its own (ADR 0026): its raw record, `position`,
  `content_block` and `kind`.
- `briefed_work_blocks` and `quoted_mistakes`: for an `agent_briefing`
  entry, one row for each work block it quoted from and each mistake it
  quoted, pointing at that record, with the commit id of the version
  quoted. Rows are numbered in the order the briefing's record gives them.
- `memory_backups`: for a `tool_call` that changed the agent's memory, one
  row pointing at Claude Code's backup of the memory file as it was just
  before (Claude family rule 7), when that backup was copied.

Times are text in UTC, always written the same way
(`2026-11-16T09:35:00.123000Z`), so that sorting the text sorts the times.

Decisions a reader would otherwise reverse-engineer:

- Building never raises (build_timeline). It runs when a work block has
  just ended, and nothing that goes wrong with a derived file may make
  `goodall stop` fail.
- An entry that breaks the column rule is left out and counted, and the
  build says so. It is never written with the value blanked: a rule that
  produced a value off its list is a rule to fix.
- Every table's `id` is numbered afresh on each build, so it means
  something only inside one file. Anything outside the file, such as an
  analysis layer, points at an entry by its event address instead
  (ADR 0026). Names follow the conventions in AGENTS.md: `id` for a row,
  `raw_record_id` for a reference, and `metadata` for facts about the file.
- Two entries with one event address are a fault in a rule, not in a raw
  record, so the whole build fails and the last good file stays: written
  with a clash, every analysis layer pointing at that address would point
  at two things. The build looks for clashes itself so that it can name
  the address; the unique index is there in case a check ever misses one.
- Which work block an entry belongs to is not stored. An entry with a
  duration can lie across two work blocks, and belonging is a question of
  overlap that the reader asks (read_entries_overlapping). The one
  `work_block_id` on an entry says something else: which work block a
  session goodall started is about, such as the one it summarized, which
  had usually ended before the session started.
- Building reads every copied transcript again. That is seconds for an
  eval of a few days; if it grows too slow, the fix is to keep the rows of
  files that have not changed, which the pointer already identifies.
"""

import os
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import goodall
from goodall.attribution import timeline_activitywatch, timeline_claude, timeline_codex, timeline_records
from goodall.attribution.activitywatch import RULES_VERSION as ACTIVITYWATCH_RULES_VERSION
from goodall.attribution.actor_labels import ACTOR_LABEL_RULES_VERSION
from goodall.attribution.actor_labels_codex import CODEX_ACTOR_LABEL_RULES_VERSION
from goodall.attribution.human_actions import RULES_VERSION as HUMAN_ACTION_RULES_VERSION
from goodall.attribution.timeline_entries import (
    SOURCES,
    TIMELINE_RULES_VERSION,
    EventAddress,
    QuotedMistakePointer,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
    TimelineWorkBlock,
    entry_problems,
    event_address,
    positions_are_lines,
)
from goodall.capture.verbatim_copies import FILE_PERMISSIONS, TEMPORARY_SUFFIX, describe_error, make_folders
from goodall.core.derived_folders import TIMELINE_FOLDER_NAME
from goodall.core.terminal import Failure

# Raise this whenever the tables or columns below change. A file with
# another version is built again, so nothing has to be converted.
SCHEMA_VERSION = "11"

# Where the timeline is, inside the log directory (the folder's name: goodall.core.derived_folders).
TIMELINE_FILE_NAME = "timeline.sqlite3"

SCHEMA = """
CREATE TABLE metadata (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL
);
CREATE TABLE raw_records (
    id INTEGER PRIMARY KEY,
    kept_in TEXT NOT NULL,
    path TEXT NOT NULL,
    UNIQUE (kept_in, path)
);
CREATE TABLE work_blocks (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    end_state TEXT,
    account_mode TEXT,
    raw_record_id INTEGER NOT NULL REFERENCES raw_records (id)
);
CREATE TABLE entries (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_seconds REAL,
    source TEXT NOT NULL,
    source_application TEXT,
    actor TEXT,
    kind TEXT NOT NULL,
    line_type TEXT,
    label_rule TEXT,
    tool TEXT,
    application TEXT,
    category TEXT,
    outcome TEXT,
    memory_access TEXT,
    in_subagent INTEGER NOT NULL,
    purpose TEXT,
    model TEXT,
    work_block_id INTEGER REFERENCES work_blocks (id),
    raw_record_id INTEGER NOT NULL REFERENCES raw_records (id),
    position INTEGER,
    content_block INTEGER
);
CREATE TABLE briefed_work_blocks (
    id INTEGER PRIMARY KEY,
    entry_id INTEGER NOT NULL REFERENCES entries (id),
    raw_record_id INTEGER NOT NULL REFERENCES raw_records (id)
);
CREATE TABLE memory_backups (
    id INTEGER PRIMARY KEY,
    entry_id INTEGER NOT NULL REFERENCES entries (id),
    raw_record_id INTEGER NOT NULL REFERENCES raw_records (id)
);
CREATE TABLE quoted_mistakes (
    id INTEGER PRIMARY KEY,
    entry_id INTEGER NOT NULL REFERENCES entries (id),
    raw_record_id INTEGER NOT NULL REFERENCES raw_records (id),
    version TEXT NOT NULL
);
CREATE INDEX entries_by_time ON entries (started_at, ended_at);
-- The event address (ADR 0026). SQLite counts two empty values as
-- different, so each empty part is compared as -1, which no position or
-- content block can be.
CREATE UNIQUE INDEX entries_by_event_address
    ON entries (raw_record_id, coalesce(position, -1), coalesce(content_block, -1), kind);
"""

# The keys in `metadata` whose values must match this goodall's for a
# file to be read as it is, with the value each must have.
VERSIONS = {
    "schema_version": SCHEMA_VERSION,
    "timeline_rules_version": TIMELINE_RULES_VERSION,
    "actor_label_rules_version": ACTOR_LABEL_RULES_VERSION,
    "codex_actor_label_rules_version": CODEX_ACTOR_LABEL_RULES_VERSION,
    "human_action_rules_version": HUMAN_ACTION_RULES_VERSION,
    "activitywatch_rules_version": ACTIVITYWATCH_RULES_VERSION,
}


@dataclass
class BuildResult:
    """What building the timeline did.

    `built` is false when no new file could be written; the last good one,
    if any, is then still in place. `problems` holds a plain sentence for
    each raw record that could not be read and for anything left out;
    a timeline can be built and still have problems. `event_addresses_clash`
    is true when it was not built because two entries would have had one
    event address, which needs a different next step from a full disk.
    """

    timeline_file: Path
    built: bool = False
    entry_count: int = 0
    problems: list[str] = field(default_factory=list)
    event_addresses_clash: bool = False


def build_problems_failure(result: BuildResult) -> Failure:
    """The warning, or the failure, for a build that had problems; it names files and never what is in them."""
    if result.built:
        what_happened = "The timeline was built, but not from everything. " + " ".join(result.problems)
    else:
        what_happened = "The timeline could not be built. " + " ".join(result.problems)
    if result.event_addresses_clash:
        return Failure(
            kind="timeline_not_built",
            what_happened=what_happened,
            why=(
                "Every entry needs an event address of its own, because analysis layers point at entries by it "
                "(ADR 0026). The raw records are untouched, so nothing is lost, and the last good timeline, if "
                "there is one, is still in place."
            ),
            what_to_do_next=(
                "Leave the raw records as they are: the fault is in goodall's rules, and building again will not "
                "mend it. Please tell the researcher who runs the eval, giving the address above. Once goodall is "
                "fixed, run goodall timeline --rebuild."
            ),
            commands_to_try=("goodall timeline --rebuild",),
        )
    return Failure(
        kind="timeline_incomplete" if result.built else "timeline_not_built",
        what_happened=what_happened,
        why=(
            "The timeline is worked out from the raw records in the log directory and the record repo, which are "
            "untouched: nothing is lost, and it can be built again at any time."
        ),
        what_to_do_next=(
            "Check that the log directory has free space and that this account can read and write it, then run "
            "goodall timeline --rebuild. If it keeps happening, tell the researcher who runs the eval."
        ),
        commands_to_try=("goodall timeline --rebuild",),
    )


def timeline_file_in(log_directory: Path) -> Path:
    """Where an eval's timeline is."""
    return log_directory / TIMELINE_FOLDER_NAME / TIMELINE_FILE_NAME


def format_time(moment: datetime) -> str:
    """A moment as the timeline writes it: UTC to the microsecond, so that sorting the text sorts the times."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_time(text: str) -> datetime:
    """A moment read back from the timeline."""
    return datetime.fromisoformat(text)


def build_timeline(log_directory: Path, record_repo: Path, now: datetime) -> BuildResult:
    """Build the eval's timeline again from its raw records, and replace the file with the new one.

    Never raises, whatever goes wrong: it becomes one of the result's
    problems, and the last good file stays in place.
    """
    result = BuildResult(timeline_file_in(log_directory))
    try:
        gather_and_write(result, log_directory, record_repo, now)
    except Exception as error:
        # Catching every error is deliberate, and this is the one place the
        # timeline does it. The timeline is built once a work block has
        # ended and its record is written, so a build that raised would
        # make `goodall stop` fail after it had done what was asked, which
        # AGENTS.md's exit code rule forbids. And the build reads raw
        # records in shapes nobody has seen yet: the rules below turn the
        # shapes they know of into problems, and this turns the rest into
        # one. Only the kind of error is said, never its message, because a
        # message can quote the raw record that caused it.
        result.built = False
        result.entry_count = 0
        result.problems.append(f"Goodall met an error it did not expect while building it ({type(error).__name__}).")
    return result


def gather_and_write(result: BuildResult, log_directory: Path, record_repo: Path, now: datetime) -> None:
    """Read every raw record, check every entry against the column rule, and write the new file; fill in `result`.

    What it expects to go wrong (a file that cannot be read, an entry off
    its lists, a disk that is full) becomes one of the result's problems
    here. Anything else is raised, for build_timeline to turn into one.
    """
    gathered = SourceEntries()
    gathered.add(timeline_claude.entries_from_transcripts(log_directory))
    gathered.add(timeline_codex.entries_from_rollouts(log_directory))
    gathered.add(timeline_activitywatch.entries_from_activitywatch_copies(log_directory))
    gathered.add(timeline_records.entries_from_records(record_repo))
    gathered.add(timeline_records.entries_from_agent_briefings(record_repo))
    work_blocks = timeline_records.ended_work_blocks(record_repo, log_directory, gathered.problems)
    gathered.add(timeline_records.entries_from_goodall_started_sessions(log_directory, work_blocks))
    result.problems.extend(gathered.problems)

    entries = checked_entries(gathered.entries, result)
    if entries is None:
        return
    try:
        write_timeline(log_directory, built_metadata(gathered, now), work_blocks, entries)
    except (OSError, sqlite3.Error) as error:
        result.problems.append(f"The timeline could not be written: {describe_database_error(error)}.")
        return
    result.built = True
    result.entry_count = len(entries)


def checked_entries(gathered_entries: list[TimelineEntry], result: BuildResult) -> list[TimelineEntry] | None:
    """The entries that pass the column rule, in time order; None when two would have one event address.

    Each refusal and a clash become problems in `result`, and a clash sets
    `event_addresses_clash`, so that the caller writes nothing.
    """
    entries = []
    columns_off_their_lists: set[str] = set()
    refused_count = 0
    for entry in sorted(gathered_entries, key=time_order):
        problems = entry_problems(entry)
        if problems:
            refused_count += 1
            columns_off_their_lists.update(problems)
            continue
        entries.append(entry)
    if refused_count > 0:
        result.problems.append(
            f"{refused_count} entries were left out of the timeline because they broke its rule about what an entry "
            f"may hold ({'; '.join(sorted(columns_off_their_lists))}). Either one of goodall's rules is at fault "
            "or a raw record holds something no rule expected."
        )

    clashes = event_address_clashes(entries)
    if clashes:
        result.problems.append(clashes)
        result.event_addresses_clash = True
        return None
    return entries


def built_metadata(gathered: SourceEntries, now: datetime) -> dict[str, str]:
    """The `metadata` rows of a new file: every version, goodall's own, when, and the records with no time."""
    metadata = dict(VERSIONS)
    metadata["goodall_version"] = goodall.__version__
    metadata["built_at"] = format_time(now)
    metadata["records_without_a_time"] = str(gathered.without_a_time)
    return metadata


def time_order(entry: TimelineEntry) -> tuple[datetime, int, str, int]:
    """What entries are sorted by: time first, then the same order on every build for entries at one moment.

    Python's sort keeps entries that compare equal in the order they were
    made, so the entries of one transcript line stay in the line's order.
    """
    position = -1 if entry.position is None else entry.position
    return (entry.started_at, SOURCES.index(entry.source), str(entry.raw_record.path), position)


def event_address_clashes(entries: list[TimelineEntry]) -> str:
    """A plain sentence naming an event address more than one entry would have; empty when every address is its own.

    Only the first clash is named, with a count of the rest, because a
    faulty rule can give thousands. The address names a file and a place in
    it, never what is there.
    """
    entry_counts: dict[EventAddress, int] = {}
    for entry in entries:
        address = event_address(entry)
        entry_counts[address] = entry_counts.get(address, 0) + 1
    clashing_addresses = []
    for address, entry_count in entry_counts.items():
        if entry_count > 1:
            clashing_addresses.append(address)
    if not clashing_addresses:
        return ""
    first = clashing_addresses[0]
    sentence = f"{entry_counts[first]} entries would have one event address ({describe_event_address(first)})"
    if len(clashing_addresses) > 1:
        sentence += f", as would the entries at {len(clashing_addresses) - 1} other addresses"
    return sentence + ", and an analysis layer could not tell them apart. One of goodall's rules is at fault."


def describe_event_address(address: EventAddress) -> str:
    """An event address in words: the folder, the path, the line or the event, the content block, and the kind."""
    parts = [f"{address.kept_in}: {address.path}"]
    if address.position is not None and positions_are_lines(address.path):
        parts.append(f"line {address.position}")
    elif address.position is not None:
        parts.append(f"event {address.position}")
    if address.content_block is not None:
        parts.append(f"content block {address.content_block}")
    parts.append(address.kind)
    return ", ".join(parts)


def describe_database_error(error: OSError | sqlite3.Error) -> str:
    """What went wrong writing or reading the file, in a few words."""
    if isinstance(error, OSError):
        return describe_error(error)
    return str(error)


def write_timeline(
    log_directory: Path, metadata: dict[str, str], work_blocks: list[TimelineWorkBlock], entries: list[TimelineEntry]
) -> None:
    """Write a whole new eval timeline in the log directory, then rename it over the old one.

    Raises OSError or sqlite3.Error, leaving the old file as it was.
    """
    folder = make_folders(log_directory, [TIMELINE_FOLDER_NAME])
    write_timeline_file(folder, metadata, work_blocks, entries)


def write_timeline_file(
    folder: Path, metadata: dict[str, str], work_blocks: list[TimelineWorkBlock], entries: list[TimelineEntry]
) -> None:
    """Write a whole new timeline file in `folder`, which must exist, then rename it over the old one.

    The new file is made owner-only before SQLite opens it, because SQLite
    would otherwise create it readable by other accounts. Raises OSError or
    sqlite3.Error, leaving the old file as it was.
    """
    temporary_file = folder / f".{TIMELINE_FILE_NAME}.{secrets.token_hex(4)}{TEMPORARY_SUFFIX}"
    try:
        os.close(os.open(temporary_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_PERMISSIONS))
        connection = sqlite3.connect(temporary_file)
        try:
            connection.executescript(SCHEMA)
            with connection:
                insert_everything(connection, metadata, work_blocks, entries)
        finally:
            connection.close()
        os.replace(temporary_file, folder / TIMELINE_FILE_NAME)
    finally:
        temporary_file.unlink(missing_ok=True)
        # What SQLite leaves beside a file it was writing when it was interrupted.
        Path(f"{temporary_file}-journal").unlink(missing_ok=True)


def insert_everything(
    connection: sqlite3.Connection,
    metadata: dict[str, str],
    work_blocks: list[TimelineWorkBlock],
    entries: list[TimelineEntry],
) -> None:
    """Insert every row. Entries are numbered in the order given, which is time order."""
    for key, value in metadata.items():
        connection.execute("INSERT INTO metadata (key, value) VALUES (?, ?)", (key, value))
    raw_record_numbers: dict[RawRecordPointer, int] = {}

    def raw_record_number(raw_record: RawRecordPointer) -> int:
        """The row of a raw record, inserted the first time an entry points into it."""
        number = raw_record_numbers.get(raw_record)
        if number is None:
            number = len(raw_record_numbers) + 1
            raw_record_numbers[raw_record] = number
            connection.execute(
                "INSERT INTO raw_records (id, kept_in, path) VALUES (?, ?, ?)",
                (number, raw_record.kept_in, str(raw_record.path)),
            )
        return number

    work_block_numbers: dict[RawRecordPointer, int | None] = {}
    for work_block in work_blocks:
        cursor = connection.execute(
            "INSERT INTO work_blocks (started_at, ended_at, end_state, account_mode, raw_record_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                format_time(work_block.started_at),
                format_time(work_block.ended_at),
                work_block.end_state,
                work_block.account_mode,
                raw_record_number(work_block.raw_record),
            ),
        )
        work_block_numbers[work_block.raw_record] = cursor.lastrowid
    for entry in entries:
        work_block_number = None
        if entry.work_block is not None:
            work_block_number = work_block_numbers.get(entry.work_block)
        ended_at = entry.started_at
        if entry.duration_seconds is not None:
            ended_at = entry.started_at + timedelta(seconds=entry.duration_seconds)
        cursor = connection.execute(
            "INSERT INTO entries (started_at, ended_at, duration_seconds, source, source_application, actor, kind, "
            "line_type, label_rule, tool, application, category, outcome, memory_access, in_subagent, purpose, "
            "model, work_block_id, raw_record_id, position, content_block) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                format_time(entry.started_at),
                format_time(ended_at),
                entry.duration_seconds,
                entry.source,
                entry.source_application,
                entry.actor,
                entry.kind,
                entry.line_type,
                entry.label_rule,
                entry.tool,
                entry.application,
                entry.category,
                entry.outcome,
                entry.memory_access,
                1 if entry.in_subagent else 0,
                entry.purpose,
                entry.model,
                work_block_number,
                raw_record_number(entry.raw_record),
                entry.position,
                entry.content_block,
            ),
        )
        for briefed_work_block in entry.briefed_work_blocks:
            connection.execute(
                "INSERT INTO briefed_work_blocks (entry_id, raw_record_id) VALUES (?, ?)",
                (cursor.lastrowid, raw_record_number(briefed_work_block)),
            )
        for quoted in entry.quoted_mistakes:
            connection.execute(
                "INSERT INTO quoted_mistakes (entry_id, raw_record_id, version) VALUES (?, ?, ?)",
                (cursor.lastrowid, raw_record_number(quoted.mistake), quoted.version),
            )
        if entry.memory_before is not None:
            connection.execute(
                "INSERT INTO memory_backups (entry_id, raw_record_id) VALUES (?, ?)",
                (cursor.lastrowid, raw_record_number(entry.memory_before)),
            )


# ---------------------------------------------------------------------------
# Reading


def open_to_read(timeline_file: Path) -> sqlite3.Connection:
    """Open the timeline so that nothing can be written to it. Raises sqlite3.Error when it cannot be opened."""
    return sqlite3.connect(f"file:{quote(str(timeline_file))}?mode=ro", uri=True)


def read_metadata(timeline_file: Path) -> dict[str, str]:
    """The facts the timeline holds about itself. Raises sqlite3.Error when the file is not a timeline."""
    connection = open_to_read(timeline_file)
    try:
        return dict(connection.execute("SELECT key, value FROM metadata"))
    finally:
        connection.close()


def is_current(timeline_file: Path) -> bool:
    """True when the file is there and was built by this goodall's schema and rules.

    False means "build it again", whatever the reason: no file yet, a file
    that is not a timeline, or one from other versions.
    """
    if not timeline_file.is_file():
        return False
    try:
        metadata = read_metadata(timeline_file)
    except sqlite3.Error:
        return False
    for key, value in VERSIONS.items():
        if metadata.get(key) != value:
            return False
    return True


def read_work_blocks(timeline_file: Path) -> list[TimelineWorkBlock]:
    """Every ended work block in the timeline, oldest first. Raises sqlite3.Error."""
    connection = open_to_read(timeline_file)
    try:
        rows = connection.execute(
            "SELECT work_blocks.started_at, work_blocks.ended_at, end_state, account_mode, kept_in, path "
            "FROM work_blocks "
            "JOIN raw_records ON raw_records.id = work_blocks.raw_record_id "
            "ORDER BY work_blocks.started_at, work_blocks.id"
        ).fetchall()
    finally:
        connection.close()
    work_blocks = []
    for started_at, ended_at, end_state, account_mode, kept_in, path in rows:
        raw_record = RawRecordPointer(kept_in, PurePosixPath(path))
        work_blocks.append(
            TimelineWorkBlock(parse_time(started_at), parse_time(ended_at), end_state, account_mode, raw_record)
        )
    return work_blocks


def read_entries_overlapping(timeline_file: Path, started_at: datetime, ended_at: datetime) -> list[TimelineEntry]:
    """Every entry that happened at least partly between two moments, in time order. Raises sqlite3.Error.

    Both ends count, and so does the whole of the last second, as for the
    rule that says which records belong to a work block
    (goodall.capture.source_applications.is_inside_work_block). An entry with a
    duration is in when any part of it is.
    """
    connection = open_to_read(timeline_file)
    try:
        rows = connection.execute(
            "SELECT entries.id, entries.started_at, duration_seconds, source, kind, actor, raw_records.kept_in, "
            "raw_records.path, position, source_application, "
            "line_type, label_rule, tool, application, category, outcome, in_subagent, "
            "content_block, memory_access, purpose, model, about.kept_in, about.path FROM entries "
            "JOIN raw_records ON raw_records.id = entries.raw_record_id "
            "LEFT JOIN work_blocks ON work_blocks.id = entries.work_block_id "
            "LEFT JOIN raw_records AS about ON about.id = work_blocks.raw_record_id "
            "WHERE entries.started_at < ? AND entries.ended_at >= ? ORDER BY entries.started_at, entries.id",
            (format_time(ended_at + timedelta(seconds=1)), format_time(started_at)),
        ).fetchall()
        briefed_work_blocks = read_briefed_work_blocks(connection)
        quoted_mistakes = read_quoted_mistakes(connection)
        memory_backups = read_memory_backups(connection)
    finally:
        connection.close()
    entries = []
    for entry_number, *row in rows:
        about_work_block = None
        if row[20] is not None:
            about_work_block = RawRecordPointer(row[20], PurePosixPath(row[21]))
        entries.append(
            TimelineEntry(
                started_at=parse_time(row[0]),
                duration_seconds=row[1],
                source=row[2],
                kind=row[3],
                actor=row[4],
                raw_record=RawRecordPointer(row[5], PurePosixPath(row[6])),
                position=row[7],
                source_application=row[8],
                line_type=row[9],
                label_rule=row[10],
                tool=row[11],
                application=row[12],
                category=row[13],
                outcome=row[14],
                in_subagent=row[15] == 1,
                content_block=row[16],
                memory_access=row[17],
                purpose=row[18],
                model=row[19],
                work_block=about_work_block,
                briefed_work_blocks=tuple(briefed_work_blocks.get(entry_number, [])),
                quoted_mistakes=tuple(quoted_mistakes.get(entry_number, [])),
                memory_before=memory_backups.get(entry_number),
            )
        )
    return entries


def read_memory_backups(connection: sqlite3.Connection) -> dict[int, RawRecordPointer]:
    """The pointer to the backup of the memory a tool call changed, as it was just before, by the entry's row."""
    found: dict[int, RawRecordPointer] = {}
    rows = connection.execute(
        "SELECT entry_id, kept_in, path FROM memory_backups "
        "JOIN raw_records ON raw_records.id = memory_backups.raw_record_id"
    )
    for entry_number, kept_in, path in rows:
        found[entry_number] = RawRecordPointer(kept_in, PurePosixPath(path))
    return found


def read_briefed_work_blocks(connection: sqlite3.Connection) -> dict[int, list[RawRecordPointer]]:
    """The pointers to the work blocks each agent briefing quoted from, by the entry's row, in the briefing's order."""
    found: dict[int, list[RawRecordPointer]] = {}
    rows = connection.execute(
        "SELECT entry_id, kept_in, path FROM briefed_work_blocks "
        "JOIN raw_records ON raw_records.id = briefed_work_blocks.raw_record_id ORDER BY briefed_work_blocks.id"
    )
    for entry_number, kept_in, path in rows:
        found.setdefault(entry_number, []).append(RawRecordPointer(kept_in, PurePosixPath(path)))
    return found


def read_quoted_mistakes(connection: sqlite3.Connection) -> dict[int, list[QuotedMistakePointer]]:
    """The mistakes each agent briefing quoted, with the version quoted, by the entry's row, in the briefing's order."""
    found: dict[int, list[QuotedMistakePointer]] = {}
    rows = connection.execute(
        "SELECT entry_id, kept_in, path, version FROM quoted_mistakes "
        "JOIN raw_records ON raw_records.id = quoted_mistakes.raw_record_id ORDER BY quoted_mistakes.id"
    )
    for entry_number, kept_in, path, version in rows:
        mistake = RawRecordPointer(kept_in, PurePosixPath(path))
        found.setdefault(entry_number, []).append(QuotedMistakePointer(mistake, version))
    return found

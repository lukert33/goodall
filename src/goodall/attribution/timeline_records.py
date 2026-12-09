"""Timeline entries from what a person wrote on purpose and what goodall did itself, and the timeline's work blocks.

Reads the record repo: notes and work block records
(docs/capture/record-schemas.md). It also reads the ended work blocks' records
still waiting in the log directory, so a work block whose record has not
reached the record repo yet is in the timeline all the same, and goodall's
records of the agent sessions it started itself (ADR 0038).

Who calls it: goodall.attribution.timeline, when it builds the timeline. The rules
below are numbered in docs/attribution/timeline.md; change both together and raise
TIMELINE_RULES_VERSION (goodall.attribution.timeline_entries).

1. A note is one entry, of kind `note`, at the moment it is about
   (`occurred_at`), not when it was written. Its actor is `human`:
   `goodall annotate` refuses to run inside an agent. A journal entry or
   an intervention written before notes existed is read as a note
   (records.parse_note, ADR 0029), so it is a `note` entry too: a journal
   entry at the moment it was written, an intervention at the moment it
   happened. Nothing else about it, such as an intervention's category or
   decision, is in the entry.
2. A work block is not an entry. Each ended one is kept beside the
   entries, with when it ran and how it ended, so that a reader can ask
   for the entries of one work block. A work block still running is not
   in the timeline, and neither is a deleted work block (`goodall delete`,
   ADR 0021), whose record no longer says when it ran.
3. An agent session goodall started itself is one entry, of kind
   `goodall_started_session`, source `goodall`, actor `harness`, at the
   moment its record says it started, with what for (`purpose`, from a
   fixed list) and the work block it is about when that work block is in
   the timeline. It is read from the record alone
   (goodall.capture.goodall_started_sessions), never from the session's
   copy, whose opening prompt may hold a note's prose (ADR 0031). A record
   capture noted as not matching its session's transcript
   (`goodall-started-sessions-not-matching/`) is no entry: that session
   was copied as the person's and is in the timeline as theirs, and a
   record written by hand must not vouch for itself here.

What is kept is never the words: no body, no workstream's name. The
pointer leads to the record's file.
"""

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from goodall.attribution.timeline_entries import (
    IN_LOG_DIRECTORY,
    IN_RECORD_REPO,
    KIND_GOODALL_STARTED_SESSION,
    KIND_NOTE,
    SOURCE_GOODALL,
    SOURCE_RECORD_REPO,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
    TimelineWorkBlock,
    listed_purpose,
)
from goodall.capture import goodall_started_sessions, records, work_blocks


def read_record_files[RecordType](
    record_repo: Path,
    folder_name: str,
    pattern: str,
    parse: Callable[[str], records.ParseResult[RecordType]],
    problems: list[str],
) -> list[tuple[RecordType, RawRecordPointer]]:
    """Every record in one folder of the record repo that can be read, each with the pointer to its file.

    A file that cannot be read, or is not a record, becomes a problem
    naming the file and is left out.

    A deleted work block (`goodall delete`) sits in `work-blocks/` in place
    of the record it replaced. That is as it should be, and it says nothing
    of when the work block ran, so it is passed over without a problem.
    """
    found: list[tuple[RecordType, RawRecordPointer]] = []
    folder = record_repo / folder_name
    if not folder.is_dir():
        return found
    for record_file in sorted(folder.glob(pattern)):
        relative_path = PurePosixPath(folder_name, record_file.name)
        try:
            text = record_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            problems.append(f"The record {relative_path} in the record repo could not be read.")
            continue
        if pattern == "*.json" and records.json_record_type(text) == records.DELETED_WORK_BLOCK_RECORD_TYPE:
            continue
        record = parse(text).record
        if record is None:
            problems.append(f"The record {relative_path} in the record repo could not be read.")
            continue
        found.append((record, RawRecordPointer(IN_RECORD_REPO, relative_path)))
    return found


def entries_from_records(record_repo: Path) -> SourceEntries:
    """An entry for every note in the record repo, including those written before notes existed (rule 1)."""
    gathered = SourceEntries()
    for folder_name in records.NOTE_FOLDERS:
        notes = read_record_files(record_repo, folder_name, "*.md", records.parse_note, gathered.problems)
        for note, raw_record in notes:
            gathered.entries.append(
                TimelineEntry(
                    started_at=note.occurred_at,
                    duration_seconds=None,
                    source=SOURCE_RECORD_REPO,
                    kind=KIND_NOTE,
                    actor="human",
                    raw_record=raw_record,
                    position=None,
                )
            )
    return gathered


def ended_work_blocks(record_repo: Path, log_directory: Path, problems: list[str]) -> list[TimelineWorkBlock]:
    """Every ended work block, oldest first: those in the record repo, then those still waiting to be written there.

    A work block found in both places (its record was committed a moment
    ago and the waiting file is not removed yet) is taken once, from the
    record repo.
    """
    found: list[TimelineWorkBlock] = []
    record_ids = set()
    in_record_repo = read_record_files(
        record_repo, records.WORK_BLOCKS_FOLDER, "*.json", records.parse_work_block_record, problems
    )
    waiting: list[tuple[records.WorkBlockRecord, RawRecordPointer]] = []
    for waiting_file in work_blocks.unrecorded_files(log_directory):
        try:
            record = records.parse_work_block_record(waiting_file.read_text(encoding="utf-8")).record
        except (OSError, UnicodeDecodeError):
            record = None
        if record is None:
            # goodall status reports a waiting record it cannot read; the timeline only leaves it out.
            continue
        relative_path = PurePosixPath(waiting_file.relative_to(log_directory).as_posix())
        waiting.append((record, RawRecordPointer(IN_LOG_DIRECTORY, relative_path)))
    for record, raw_record in [*in_record_repo, *waiting]:
        if record.ended_at is None or record.id in record_ids:
            continue
        record_ids.add(record.id)
        end_state = record.end_state if record.end_state in records.END_STATES else None
        found.append(TimelineWorkBlock(record.started_at, record.ended_at, end_state, raw_record))
    return sorted(found, key=lambda work_block: (work_block.started_at, str(work_block.raw_record.path)))


def entries_from_goodall_started_sessions(
    log_directory: Path, work_blocks_in_timeline: list[TimelineWorkBlock]
) -> SourceEntries:
    """An entry for every agent session goodall started itself whose record its transcript did not contradict (rule 3).

    `work_blocks_in_timeline` are the ended work blocks (ended_work_blocks),
    so that an entry can point at the one its session is about. A work
    block's id is the name of its record's file.
    """
    gathered = SourceEntries()
    try:
        sessions = goodall_started_sessions.read_goodall_started_sessions(log_directory)
    except OSError:
        gathered.problems.append(
            f"The folder {goodall_started_sessions.FOLDER_NAME} in the log directory could not be read."
        )
        return gathered
    not_matching_ids = set()
    for not_matching in goodall_started_sessions.read_not_matching(log_directory):
        not_matching_ids.add(not_matching.agent_session_id)
    work_block_records_by_id = {}
    for work_block in work_blocks_in_timeline:
        work_block_records_by_id[work_block.raw_record.path.stem] = work_block.raw_record
    for session in sessions:
        if session.agent_session_id in not_matching_ids:
            continue
        about_work_block = None
        if session.work_block_id is not None:
            about_work_block = work_block_records_by_id.get(session.work_block_id)
        relative_path = PurePosixPath(goodall_started_sessions.FOLDER_NAME, f"{session.agent_session_id}.json")
        gathered.entries.append(
            TimelineEntry(
                started_at=session.started_at,
                duration_seconds=None,
                source=SOURCE_GOODALL,
                kind=KIND_GOODALL_STARTED_SESSION,
                actor="harness",
                raw_record=RawRecordPointer(IN_LOG_DIRECTORY, relative_path),
                position=None,
                purpose=listed_purpose(session.purpose),
                work_block=about_work_block,
            )
        )
    return gathered

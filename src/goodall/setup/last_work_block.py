"""Finding the last finished work block, for `goodall dry-run` (goodall.setup.dry_run_checks).

A work block leaves up to three traces once it has ended, and a trace can be
missing exactly when something went wrong, so all three are looked at:

- its record in the record repo, `work-blocks/<id>.json`;
- its record still waiting in the log directory, `work-blocks/unrecorded/<id>.json`,
  because the record repo could not take it yet (goodall.capture.work_blocks);
- its note that its agent sessions are still to be copied
  (goodall.capture.agent_session_copies).

The last finished work block is the one with the newest id among them (an id
begins with the moment the work block started, so sorting ids sorts by time).
A work block whose record is a deleted work block record is skipped: a person
deleted what it captured, so there is nothing of it to check. The work block
running now has none of the three traces, so it is never chosen.

A file that cannot be read as what it should be is passed over, not chosen:
`goodall logs` and `goodall status` warn about it, and choosing it would
leave this check with no times to look inside.

Read-only: nothing here writes, so `goodall dry-run` stays a diagnostic
(AGENTS.md invariant 5).
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from goodall.capture import agent_session_copies, records, work_blocks
from goodall.capture.fixblock import sorted_json_files
from goodall.capture.logs_command import read_record_file


@dataclass(frozen=True)
class LastWorkBlock:
    """The last finished work block, and when it ran.

    `record` is its work block record, from the record repo or, when it has
    not reached the record repo yet, from the log directory; None when only
    its copy note was found. `started_at` and `ended_at` come from the
    record, or from the note.
    """

    id: str
    started_at: datetime
    ended_at: datetime
    record: records.WorkBlockRecord | None


def find_last_work_block(record_repo: Path, log_directory: Path) -> LastWorkBlock | None:
    """The last finished work block of this eval, or None when none has finished."""
    record_files: dict[str, Path] = {}
    for record_file in sorted_json_files(record_repo / records.WORK_BLOCKS_FOLDER):
        record_files[record_file.stem] = record_file
    waiting_files: dict[str, Path] = {}
    for waiting_file in work_blocks.unrecorded_files(log_directory):
        waiting_files[waiting_file.stem] = waiting_file
    noted_ids = agent_session_copies.work_blocks_to_copy(log_directory)

    candidate_ids = set(record_files) | set(waiting_files) | set(noted_ids)
    for work_block_id in sorted(candidate_ids, reverse=True):
        deleted = False
        record: records.WorkBlockRecord | None = None
        for known_files in (record_files, waiting_files):
            if work_block_id not in known_files or record is not None:
                continue
            record_or_deleted = read_record_file(known_files[work_block_id])
            if isinstance(record_or_deleted, records.DeletedWorkBlock):
                deleted = True
            elif record_or_deleted is not None:
                record = record_or_deleted
        if deleted:
            continue
        if record is not None and record.ended_at is not None:
            return LastWorkBlock(work_block_id, record.started_at, record.ended_at, record)
        if work_block_id in noted_ids:
            times = read_note_times(log_directory, work_block_id)
            if times is not None:
                return LastWorkBlock(work_block_id, times[0], times[1], None)
    return None


def read_note_times(log_directory: Path, work_block_id: str) -> tuple[datetime, datetime] | None:
    """When the work block of one copy note started and ended; None when the note cannot be read."""
    try:
        return agent_session_copies.read_note(log_directory, work_block_id)
    except (OSError, UnicodeDecodeError):
        return None

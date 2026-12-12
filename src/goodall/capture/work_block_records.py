"""Reading work block records, deleted work blocks and work block fixes from their files.

goodall.capture.records turns a record's text into a value and back, and
reads no files. This module is the step before it: it finds a work block's
files in the record repo, and in the log directory while a record waits
there, and reads them. The commands that take a work block's id or list the
work blocks (`goodall delete`, `goodall fixblock`, `goodall logs`,
`goodall timeline`, `goodall summary`) and `goodall dry-run` call it.

Why it is a module of its own: these readers grew up inside the commands
that first needed them, so `goodall dry-run` imported `goodall logs`, and
`goodall logs` imported `goodall fixblock`, to read one file. This module
imports only goodall.capture.records and goodall.capture.work_blocks, so any
command can use it.

One rule decides what state a work block's record is in
(`work_block_state`), so every command that takes a work block's id says
the same thing about it:

- Recorded: its record is in the record repo's `work-blocks/` folder.
- Waiting: its record is still in the log directory's
  `work-blocks/unrecorded/` folder, for `goodall status` to record.
- Deleted: a person deleted what it captured (`goodall delete`), and a
  deleted work block took its record's place, in either folder.
- Missing: neither folder has a file for that id.
- Unreadable: a file is there that goodall cannot read as either record.

Decisions a reader would otherwise reverse-engineer:

- The record repo is looked in first, and its file decides, even when it
  cannot be read: a waiting file beside a record repo file is one whose
  removal was interrupted after the record repo took it, so the record
  repo's file is the one that counts.
- Only an ended work block's record is written to a file, so a record with
  no end, or with an id inside that is not its file's name, is unreadable,
  never recorded or waiting.
- Whether a work block is running is not a state here: that comes from the
  marker (goodall.capture.work_blocks), and each command asks it first.

Like everything in capture/, it is standard library only, and it never
imports attribution/, export/ or analysis/ (AGENTS.md invariants 7 and 8).
Nothing here writes or prints.
"""

from dataclasses import dataclass
from pathlib import Path

from goodall.capture import records, work_blocks


@dataclass(frozen=True)
class Recorded:
    """The work block's record is in the record repo, at `path`."""

    record: records.WorkBlockRecord
    path: Path


@dataclass(frozen=True)
class Waiting:
    """The work block's record is still waiting in the log directory, at `path`, for `goodall status` to record."""

    record: records.WorkBlockRecord
    path: Path


@dataclass(frozen=True)
class Deleted:
    """What the work block captured was deleted; `path` is the deleted work block's file, in either folder."""

    deleted: records.DeletedWorkBlock
    path: Path


@dataclass(frozen=True)
class Missing:
    """No file in the record repo or the log directory has this work block's id."""


@dataclass(frozen=True)
class Unreadable:
    """The file at `path` has the work block's name, but goodall cannot read it as a record."""

    path: Path


WorkBlockState = Recorded | Waiting | Deleted | Missing | Unreadable


def work_block_state(record_repo: Path, log_directory: Path, work_block_id: str) -> WorkBlockState:
    """What state the work block with this id is in, read from its file in the record repo or the log directory.

    `work_block_id` has already matched records.RECORD_ID_PATTERN, so it
    cannot name a file outside the folders it is looked for in.
    """
    record_file = record_repo / records.WORK_BLOCKS_FOLDER / f"{work_block_id}.json"
    waiting_file = work_blocks.WorkBlockFiles(log_directory).unrecorded_file(work_block_id)
    for candidate in [record_file, waiting_file]:
        try:
            text = candidate.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError):
            return Unreadable(candidate)
        record_or_deleted = record_from_text(text, work_block_id)
        if record_or_deleted is None:
            return Unreadable(candidate)
        if isinstance(record_or_deleted, records.DeletedWorkBlock):
            return Deleted(record_or_deleted, candidate)
        if candidate == record_file:
            return Recorded(record_or_deleted, candidate)
        return Waiting(record_or_deleted, candidate)
    return Missing()


def read_record_file(record_file: Path) -> records.WorkBlockRecord | records.DeletedWorkBlock | None:
    """A work block record, or a deleted work block, from its file; None when goodall cannot read it as either.

    For the commands that read every file in a folder (`goodall logs`,
    `goodall dry-run`); it follows the same rule as `work_block_state`.
    """
    try:
        text = record_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return record_from_text(text, record_file.stem)


def record_from_text(text: str, work_block_id: str) -> records.WorkBlockRecord | records.DeletedWorkBlock | None:
    """The ended work block record, or the deleted work block, that `text` holds for this id; None otherwise.

    The id inside must be the file's name, as goodall writes it, and a work
    block record must have ended: only an ended work block's record is
    written to a file.
    """
    if records.json_record_type(text) == records.DELETED_WORK_BLOCK_RECORD_TYPE:
        deleted = records.parse_deleted_work_block(text).record
        if deleted is None or deleted.id != work_block_id:
            return None
        return deleted
    record = records.parse_work_block_record(text).record
    if record is None or record.id != work_block_id or record.ended_at is None or record.end_state is None:
        return None
    return record


def ended_work_block_records(record_repo: Path, log_directory: Path) -> list[records.WorkBlockRecord]:
    """Every ended work block's record goodall can read, oldest first: the recorded ones, then those waiting.

    A deleted work block is left out, and so is a file goodall cannot read.
    A work block found in both folders is taken once, from the record repo
    (see the module docstring). A work block still running has no file and
    is not here. Used to copy ActivityWatch's data for each work block's
    time in mixed account mode (goodall.capture.activitywatch_copies).
    """
    record_files = sorted_json_files(record_repo / records.WORK_BLOCKS_FOLDER)
    record_files.extend(work_blocks.unrecorded_files(log_directory))
    found: list[records.WorkBlockRecord] = []
    ids_seen = set()
    for record_file in record_files:
        if record_file.stem in ids_seen:
            continue
        ids_seen.add(record_file.stem)
        record = read_record_file(record_file)
        if isinstance(record, records.WorkBlockRecord):
            found.append(record)
    return sorted(found, key=lambda record: (record.started_at, record.id))


def read_work_block_fixes(record_repo: Path) -> list[records.WorkBlockFix]:
    """Every work block fix in the record repo that goodall can read; one it cannot is skipped."""
    fixes = []
    for fix_file in sorted_json_files(record_repo / records.WORK_BLOCK_FIXES_FOLDER):
        try:
            fix = records.parse_work_block_fix(fix_file.read_text(encoding="utf-8")).record
        except (OSError, UnicodeDecodeError):
            continue
        if fix is not None:
            fixes.append(fix)
    return fixes


def sorted_json_files(folder: Path) -> list[Path]:
    """The .json files in `folder`, in name order (so in time order); none when it cannot be read."""
    try:
        return sorted(folder.glob("*.json"))
    except OSError:
        return []

"""Reading work block records, deleted work blocks and work block fixes from their files.

goodall.capture.records turns a record's text into a value and back, and
reads no files. This module is the step before it: it finds a work block's
files in the record repo, and in the log directory while a record waits
there, and reads them. The commands that take a work block's id or list the
work blocks (`goodall delete`, `goodall fixblock`, `goodall logs`,
`goodall timeline`, `goodall summary`) and `goodall dry-run` call it.

Why it is a module of its own: these readers grew up inside the commands
that first needed them, so `goodall dry-run` imported `goodall logs`, and
`goodall logs` imported `goodall fixblock`, to read one file. Each reader
here imports only goodall.capture.records, so any command can use it.

Like everything in capture/, it is standard library only, and it never
imports attribution/, export/ or analysis/ (AGENTS.md invariants 7 and 8).
Nothing here writes or prints.
"""

from pathlib import Path

from goodall.capture import records


def read_record_file(record_file: Path) -> records.WorkBlockRecord | records.DeletedWorkBlock | None:
    """A work block record, or a deleted work block, from its file; None when goodall cannot read it as either.

    The id inside must be the file's name, as goodall writes it. Only an
    ended work block's record is written to a file (the record repo, or the
    log directory while it waits), so one with no end is not readable as a
    record, as goodall.capture.work_block_deletion.find_work_block also decides.
    """
    try:
        text = record_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if records.json_record_type(text) == records.DELETED_WORK_BLOCK_RECORD_TYPE:
        deleted = records.parse_deleted_work_block(text).record
        if deleted is None or deleted.id != record_file.stem:
            return None
        return deleted
    record = records.parse_work_block_record(text).record
    if record is None or record.id != record_file.stem or record.ended_at is None or record.end_state is None:
        return None
    return record


def read_deleted_work_block(record_repo: Path, work_block_id: str) -> records.DeletedWorkBlock | None:
    """The deleted work block with this id in the record repo, or None when the id names no deleted work block.

    For the commands that take a work block's id (`goodall timeline`,
    `goodall fixblock`), so that they can say the work block was deleted
    instead of saying they cannot find it. `work_block_id` has already
    matched records.RECORD_ID_PATTERN, so it cannot name a file outside the
    work-blocks folder.
    """
    record_file = record_repo / records.WORK_BLOCKS_FOLDER / f"{work_block_id}.json"
    try:
        text = record_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if records.json_record_type(text) != records.DELETED_WORK_BLOCK_RECORD_TYPE:
        return None
    deleted = records.parse_deleted_work_block(text).record
    if deleted is None or deleted.id != work_block_id:
        return None
    return deleted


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

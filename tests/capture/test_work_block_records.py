"""Unit tests for goodall.capture.work_block_records: one rule for what state a work block's record is in.

What each command then says about each state is pinned in
tests/capture/test_work_block_states.py. Every record here is made up.
"""

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.capture import records, work_blocks
from goodall.capture.work_block_records import (
    Deleted,
    Missing,
    Recorded,
    Unreadable,
    Waiting,
    ended_work_block_records,
    read_record_file,
    work_block_state,
)

STARTED_AT = datetime(2026, 12, 7, 14, 0, 0, tzinfo=UTC)
MACHINE = records.MachineFacts("example-mac", "26.1", "0.0.1", None)


def ended_record() -> records.WorkBlockRecord:
    return records.build_work_block_record(
        "ada-lovelace",
        "research",
        STARTED_AT,
        MACHINE,
        ended_at=STARTED_AT + timedelta(minutes=30),
        end_state="clean",
        suffix="7f3a9c2e",
    )


def deleted_record(work_block_id: str) -> records.DeletedWorkBlock:
    return records.build_deleted_work_block(work_block_id, "ada-lovelace", STARTED_AT + timedelta(hours=2), [])


def in_record_repo(record_repo: Path, work_block_id: str) -> Path:
    return record_repo / records.WORK_BLOCKS_FOLDER / f"{work_block_id}.json"


def waiting_in(log_directory: Path, work_block_id: str) -> Path:
    return work_blocks.WorkBlockFiles(log_directory).unrecorded_file(work_block_id)


def write_file(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_a_record_in_the_record_repo_is_recorded(tmp_path: Path) -> None:
    record = ended_record()
    record_file = write_file(in_record_repo(tmp_path / "records", record.id), records.render_record(record))

    state = work_block_state(tmp_path / "records", tmp_path / "logs", record.id)

    assert state == Recorded(record, record_file)


def test_a_record_still_in_the_log_directory_is_waiting(tmp_path: Path) -> None:
    record = ended_record()
    waiting_file = write_file(waiting_in(tmp_path / "logs", record.id), records.render_record(record))

    state = work_block_state(tmp_path / "records", tmp_path / "logs", record.id)

    assert state == Waiting(record, waiting_file)


def test_a_record_in_both_places_is_recorded_because_only_the_waiting_files_removal_was_interrupted(
    tmp_path: Path,
) -> None:
    record = ended_record()
    record_file = write_file(in_record_repo(tmp_path / "records", record.id), records.render_record(record))
    write_file(waiting_in(tmp_path / "logs", record.id), records.render_record(record))

    state = work_block_state(tmp_path / "records", tmp_path / "logs", record.id)

    assert state == Recorded(record, record_file)


def test_a_deleted_work_block_is_deleted_in_the_record_repo_or_still_waiting(tmp_path: Path) -> None:
    work_block_id = ended_record().id
    deleted = deleted_record(work_block_id)
    record_file = write_file(in_record_repo(tmp_path / "records", work_block_id), records.render_record(deleted))
    waiting_file = write_file(waiting_in(tmp_path / "other-logs", work_block_id), records.render_record(deleted))

    in_the_record_repo = work_block_state(tmp_path / "records", tmp_path / "logs", work_block_id)
    still_waiting = work_block_state(tmp_path / "no-records", tmp_path / "other-logs", work_block_id)

    assert in_the_record_repo == Deleted(deleted, record_file)
    assert still_waiting == Deleted(deleted, waiting_file)


def test_an_id_with_no_file_anywhere_is_missing(tmp_path: Path) -> None:
    state = work_block_state(tmp_path / "records", tmp_path / "logs", ended_record().id)

    assert state == Missing()


def test_a_file_that_is_not_a_record_is_unreadable_and_is_not_looked_past(tmp_path: Path) -> None:
    record = ended_record()
    record_file = write_file(in_record_repo(tmp_path / "records", record.id), '{"record_type": "work_block"}\n')
    # A good record waiting in the log directory does not hide the damaged one in the record repo.
    write_file(waiting_in(tmp_path / "logs", record.id), records.render_record(record))

    state = work_block_state(tmp_path / "records", tmp_path / "logs", record.id)

    assert state == Unreadable(record_file)


def test_a_record_with_another_id_inside_or_with_no_end_is_unreadable(tmp_path: Path) -> None:
    record = ended_record()
    not_ended = dataclasses.replace(record, ended_at=None, end_state=None)
    other_id = records.make_record_id(STARTED_AT, "ada-lovelace", "00000000")
    with_other_id = write_file(in_record_repo(tmp_path / "one", other_id), records.render_record(record))
    with_no_end = write_file(in_record_repo(tmp_path / "two", record.id), records.render_record(not_ended))

    assert work_block_state(tmp_path / "one", tmp_path / "logs", other_id) == Unreadable(with_other_id)
    assert work_block_state(tmp_path / "two", tmp_path / "logs", record.id) == Unreadable(with_no_end)


def test_a_file_that_is_not_text_is_unreadable(tmp_path: Path) -> None:
    record_file = in_record_repo(tmp_path / "records", ended_record().id)
    record_file.parent.mkdir(parents=True)
    record_file.write_bytes(b"\xff\xfe not text")

    state = work_block_state(tmp_path / "records", tmp_path / "logs", ended_record().id)

    assert state == Unreadable(record_file)


def test_reading_one_file_follows_the_same_rule(tmp_path: Path) -> None:
    record = ended_record()
    deleted = deleted_record(record.id)
    record_file = write_file(tmp_path / "a" / f"{record.id}.json", records.render_record(record))
    deleted_file = write_file(tmp_path / "b" / f"{record.id}.json", records.render_record(deleted))
    damaged_file = write_file(tmp_path / "c" / f"{record.id}.json", "{}\n")

    assert read_record_file(record_file) == record
    assert read_record_file(deleted_file) == deleted
    assert read_record_file(damaged_file) is None
    assert read_record_file(tmp_path / "d" / f"{record.id}.json") is None


def test_every_ended_work_block_is_listed_once_oldest_first_and_a_deleted_one_is_left_out(tmp_path: Path) -> None:
    record_repo = tmp_path / "records"
    log_directory = tmp_path / "logs"
    first = ended_record()
    second = dataclasses.replace(
        first,
        id="20261207T160000Z-ada-lovelace-1b2c3d4e",
        started_at=STARTED_AT + timedelta(hours=2),
        ended_at=STARTED_AT + timedelta(hours=3),
    )
    third = dataclasses.replace(
        first,
        id="20261207T190000Z-ada-lovelace-5e6f7a8b",
        started_at=STARTED_AT + timedelta(hours=5),
        ended_at=STARTED_AT + timedelta(hours=6),
    )
    deleted_id = "20261207T200000Z-ada-lovelace-9c0d1e2f"
    write_file(in_record_repo(record_repo, second.id), records.render_record(second))
    write_file(in_record_repo(record_repo, first.id), records.render_record(first))
    # Still waiting to be recorded, and one found in both places.
    write_file(waiting_in(log_directory, third.id), records.render_record(third))
    write_file(waiting_in(log_directory, first.id), records.render_record(first))
    write_file(in_record_repo(record_repo, deleted_id), records.render_record(deleted_record(deleted_id)))
    write_file(in_record_repo(record_repo, "20261207T210000Z-ada-lovelace-00000000"), "not a record")

    found = ended_work_block_records(record_repo, log_directory)

    assert [record.id for record in found] == [first.id, second.id, third.id]


def test_with_no_work_blocks_anywhere_none_are_listed(tmp_path: Path) -> None:
    assert ended_work_block_records(tmp_path / "records", tmp_path / "logs") == []

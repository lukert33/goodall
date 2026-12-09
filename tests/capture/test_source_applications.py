"""Unit tests for goodall.capture.source_applications: which records belong to a work block, and reading their times."""

import io
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from goodall.capture.source_applications import (
    file_has_record_inside,
    is_inside_work_block,
    reading_each_record_file_once,
    time_under_key,
)

STARTED_AT = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
ENDED_AT = datetime(2026, 11, 16, 10, 30, tzinfo=UTC)


def test_a_moment_between_the_start_and_the_end_is_inside_the_work_block() -> None:
    assert is_inside_work_block(STARTED_AT + timedelta(minutes=20), STARTED_AT, ENDED_AT)


def test_the_moment_the_work_block_started_is_inside_it_and_the_moment_before_is_not() -> None:
    assert is_inside_work_block(STARTED_AT, STARTED_AT, ENDED_AT)
    assert not is_inside_work_block(STARTED_AT - timedelta(milliseconds=1), STARTED_AT, ENDED_AT)


def test_the_whole_of_the_work_blocks_last_second_is_inside_it_because_its_end_is_rounded_down() -> None:
    assert is_inside_work_block(ENDED_AT + timedelta(milliseconds=999), STARTED_AT, ENDED_AT)
    assert not is_inside_work_block(ENDED_AT + timedelta(seconds=1), STARTED_AT, ENDED_AT)


def test_a_moment_written_in_another_time_zone_is_compared_as_the_same_moment() -> None:
    five_hours_behind = timezone(timedelta(hours=-5))
    moment = datetime(2026, 11, 16, 5, 0, tzinfo=five_hours_behind)

    assert is_inside_work_block(moment, STARTED_AT, ENDED_AT)


def test_a_line_nested_too_deep_to_read_carries_no_time_rather_than_stopping_goodall() -> None:
    assert time_under_key(b"[" * 200_000, "timestamp") is None


# ---------------------------------------------------------------------------
# Reading each record file once in a command that looks at many work blocks


def record_time(line: bytes) -> datetime | None:
    """The time a test record carries under `timestamp`."""
    return time_under_key(line, "timestamp")


def write_records(record_file: Path, moments: list[datetime], last_changed_at: datetime) -> None:
    """Write one record per moment, in the order given, and set the file's modification time."""
    lines = []
    for moment in moments:
        lines.append(json.dumps({"timestamp": moment.isoformat()}).encode("utf-8") + b"\n")
    record_file.write_bytes(b"".join(lines))
    os.utime(record_file, (last_changed_at.timestamp(), last_changed_at.timestamp()))


def count_opens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record the path of every file opened while the test runs."""
    opened: list[str] = []
    real_open = os.open

    def counting_open(path: str | os.PathLike[str], flags: int, *arguments: int) -> int:
        opened.append(str(path))
        return real_open(path, flags, *arguments)

    monkeypatch.setattr(os, "open", counting_open)
    return opened


# Work blocks of an hour each, every two hours, and the edges of each.
WORK_BLOCKS = []
for hour in range(0, 12, 2):
    block_start = STARTED_AT + timedelta(hours=hour)
    WORK_BLOCKS.append((block_start, block_start + timedelta(hours=1)))


def edge_moments() -> list[datetime]:
    """Moments on and just outside each work block's start and end, written out of order."""
    moments = [WORK_BLOCKS[5][1]]
    for block_start, block_end in WORK_BLOCKS[1:4:2]:
        moments.append(block_end + timedelta(milliseconds=999))
        moments.append(block_start)
    moments.append(WORK_BLOCKS[0][0] - timedelta(milliseconds=1))
    moments.append(WORK_BLOCKS[2][1] + timedelta(seconds=1))
    return moments


def test_reading_each_file_once_gives_the_same_answer_as_reading_it_for_each_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_file = tmp_path / "records.jsonl"
    write_records(record_file, edge_moments(), last_changed_at=WORK_BLOCKS[-1][1])
    answers_read_each_time = []
    for block_start, block_end in WORK_BLOCKS:
        answers_read_each_time.append(file_has_record_inside(record_file, block_start, block_end, record_time))

    opened = count_opens(monkeypatch)
    answers_read_once = []
    with reading_each_record_file_once():
        for block_start, block_end in WORK_BLOCKS:
            answers_read_once.append(file_has_record_inside(record_file, block_start, block_end, record_time))

    assert answers_read_once == answers_read_each_time == [False, True, False, True, False, True]
    assert opened == [str(record_file)]


def test_without_reading_once_every_question_opens_the_file_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_file = tmp_path / "records.jsonl"
    write_records(record_file, [WORK_BLOCKS[-1][0]], last_changed_at=WORK_BLOCKS[-1][1])
    opened = count_opens(monkeypatch)

    for block_start, block_end in WORK_BLOCKS:
        file_has_record_inside(record_file, block_start, block_end, record_time)

    assert len(opened) == len(WORK_BLOCKS)


def test_a_file_last_changed_before_a_work_block_began_is_still_passed_over_for_it_when_read_once(
    tmp_path: Path,
) -> None:
    """A file can hold records later than its own modification time; the per-block skip still decides first."""
    record_file = tmp_path / "records.jsonl"
    later_block_start, later_block_end = WORK_BLOCKS[3]
    write_records(record_file, [later_block_start + timedelta(minutes=5)], last_changed_at=WORK_BLOCKS[1][1])

    with reading_each_record_file_once():
        assert not file_has_record_inside(record_file, later_block_start, later_block_end, record_time)


def test_a_file_changed_after_it_was_first_read_is_read_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    record_file = tmp_path / "records.jsonl"
    block_start, block_end = WORK_BLOCKS[1]
    write_records(record_file, [block_start - timedelta(minutes=5)], last_changed_at=block_end)

    with reading_each_record_file_once():
        assert not file_has_record_inside(record_file, block_start, block_end, record_time)
        write_records(
            record_file, [block_start - timedelta(minutes=5), block_start], last_changed_at=block_end + timedelta(1)
        )
        assert file_has_record_inside(record_file, block_start, block_end, record_time)


@pytest.fixture
def reading_fails_after_the_first_line(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every file opened by descriptor fail to read after its first line, as a failing disk would."""
    real_fdopen = os.fdopen

    class FailingLines(io.RawIOBase):
        def __init__(self, descriptor: int) -> None:
            self.lines = real_fdopen(descriptor, "rb")

        def __iter__(self) -> Iterator[bytes]:
            yield self.lines.readline()
            raise OSError(5, "Input/output error")

        def close(self) -> None:
            self.lines.close()

    def failing_fdopen(descriptor: int, mode: str) -> FailingLines:
        return FailingLines(descriptor)

    monkeypatch.setattr(os, "fdopen", failing_fdopen)


@pytest.mark.usefixtures("reading_fails_after_the_first_line")
def test_a_record_inside_read_before_the_file_failed_still_matches_when_read_once(tmp_path: Path) -> None:
    record_file = tmp_path / "records.jsonl"
    block_start, block_end = WORK_BLOCKS[1]
    write_records(record_file, [block_start, block_start - timedelta(hours=1)], last_changed_at=block_end)

    with reading_each_record_file_once():
        assert file_has_record_inside(record_file, block_start, block_end, record_time)


@pytest.mark.usefixtures("reading_fails_after_the_first_line")
def test_a_file_that_failed_before_any_record_inside_raises_the_same_error_when_read_once(tmp_path: Path) -> None:
    record_file = tmp_path / "records.jsonl"
    block_start, block_end = WORK_BLOCKS[1]
    write_records(record_file, [block_start - timedelta(hours=1), block_start], last_changed_at=block_end)

    with reading_each_record_file_once():
        with pytest.raises(OSError, match="Input/output error"):
            file_has_record_inside(record_file, block_start, block_end, record_time)
        with pytest.raises(OSError, match="Input/output error"):
            file_has_record_inside(record_file, block_start, block_end, record_time)

"""Unit tests for goodall.attribution.timeline_records: entries from notes, and the work blocks."""

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.attribution import timeline_records
from goodall.capture import records, work_blocks

NINE = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
MACHINE = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)


@pytest.fixture
def record_repo(tmp_path: Path) -> Path:
    folder = tmp_path / "records"
    folder.mkdir()
    return folder


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    folder.mkdir()
    return folder


def write_record(record_repo: Path, record: records.Record) -> str:
    """Write a record where goodall keeps it in the record repo; return its path there."""
    relative_path = records.relative_path_for(record)
    (record_repo / relative_path).parent.mkdir(parents=True, exist_ok=True)
    (record_repo / relative_path).write_text(records.render_record(record))
    return str(relative_path)


def ended_work_block(started_at: datetime, minutes: int, end_state: str = "clean") -> records.WorkBlockRecord:
    running = records.build_work_block_record("ada-lovelace", "research", started_at, MACHINE)
    return dataclasses.replace(running, ended_at=started_at + timedelta(minutes=minutes), end_state=end_state)


def test_a_note_is_an_entry_at_the_moment_it_is_about_with_none_of_its_words(record_repo: Path) -> None:
    note = records.build_note("ada-lovelace", NINE, NINE + timedelta(hours=3), "SYNTHETIC decided.")
    path = write_record(record_repo, note)

    gathered = timeline_records.entries_from_records(record_repo)

    [entry] = gathered.entries
    assert (entry.started_at, entry.kind, entry.actor, entry.source) == (NINE, "note", "human", "record_repo")
    assert (entry.raw_record.kept_in, str(entry.raw_record.path), entry.position) == ("record_repo", path, None)
    assert entry.outcome is None
    assert "SYNTHETIC" not in repr(entry)


OLDER_JOURNAL_ENTRY = """+++
schema_version = 2
record_type = "journal_entry"
id = "20261116T090000Z-ada-lovelace-7f3a9c2e"
contributor_id = "ada-lovelace"
written_at = 2026-11-16T09:00:00Z
+++

SYNTHETIC chose Postgres.
"""

OLDER_INTERVENTION = """+++
schema_version = 2
record_type = "intervention"
id = "20261116T090100Z-ada-lovelace-1c2d3e4f"
contributor_id = "ada-lovelace"
occurred_at = 2026-11-16T09:01:00Z
written_at = 2026-11-16T12:00:00Z
category = "infrastructure"
decision = "reject"
+++

SYNTHETIC stopped it.
"""


def test_journal_entries_and_interventions_written_before_notes_are_note_entries_at_their_moments(
    record_repo: Path,
) -> None:
    (record_repo / "journal").mkdir()
    (record_repo / "journal" / "20261116T090000Z-ada-lovelace-7f3a9c2e.md").write_text(OLDER_JOURNAL_ENTRY)
    (record_repo / "interventions").mkdir()
    (record_repo / "interventions" / "20261116T090100Z-ada-lovelace-1c2d3e4f.md").write_text(OLDER_INTERVENTION)

    gathered = timeline_records.entries_from_records(record_repo)

    assert gathered.problems == []
    assert [(entry.started_at, entry.kind, entry.actor, entry.outcome) for entry in gathered.entries] == [
        (NINE, "note", "human", None),
        (NINE + timedelta(minutes=1), "note", "human", None),
    ]
    assert [str(entry.raw_record.path) for entry in gathered.entries] == [
        "journal/20261116T090000Z-ada-lovelace-7f3a9c2e.md",
        "interventions/20261116T090100Z-ada-lovelace-1c2d3e4f.md",
    ]
    assert "SYNTHETIC" not in repr(gathered.entries)


def test_a_record_that_cannot_be_read_is_a_problem_naming_the_file_and_the_others_are_still_read(
    record_repo: Path,
) -> None:
    write_record(record_repo, records.build_note("ada-lovelace", NINE, NINE, "A note."))
    (record_repo / "notes" / "20261116T100000Z-ada-lovelace-00000000.md").write_text("SYNTHETIC not a record")

    gathered = timeline_records.entries_from_records(record_repo)

    assert len(gathered.entries) == 1
    assert gathered.problems == [
        "The record notes/20261116T100000Z-ada-lovelace-00000000.md in the record repo could not be read."
    ]


def test_ended_work_blocks_come_from_the_record_repo_and_from_those_still_waiting_oldest_first(
    record_repo: Path, log_directory: Path
) -> None:
    recorded = ended_work_block(NINE + timedelta(hours=2), 30, "inferred")
    waiting = ended_work_block(NINE, 45)
    recorded_path = write_record(record_repo, recorded)
    assert work_blocks.save_unrecorded(log_directory, waiting)
    # Committed a moment ago and its waiting file not removed yet: taken once, from the record repo.
    assert work_blocks.save_unrecorded(log_directory, recorded)
    problems: list[str] = []

    found = timeline_records.ended_work_blocks(record_repo, log_directory, problems)

    assert problems == []
    assert [(block.started_at, block.ended_at, block.end_state, block.raw_record.kept_in) for block in found] == [
        (NINE, NINE + timedelta(minutes=45), "clean", "log_directory"),
        (NINE + timedelta(hours=2), NINE + timedelta(hours=2, minutes=30), "inferred", "record_repo"),
    ]
    assert str(found[0].raw_record.path) == f"work-blocks/unrecorded/{waiting.id}.json"
    assert str(found[1].raw_record.path) == recorded_path


def test_with_an_empty_record_repo_there_is_nothing_and_no_problem(record_repo: Path, log_directory: Path) -> None:
    problems: list[str] = []

    assert timeline_records.entries_from_records(record_repo).entries == []
    assert timeline_records.ended_work_blocks(record_repo, log_directory, problems) == []
    assert problems == []


def test_a_deleted_work_block_is_passed_over_without_a_problem(record_repo: Path, log_directory: Path) -> None:
    kept = ended_work_block(NINE, 30)
    write_record(record_repo, kept)
    write_record(
        record_repo,
        records.build_deleted_work_block(
            "20261116T100000Z-ada-lovelace-00000000", "ada-lovelace", NINE + timedelta(hours=5), []
        ),
    )
    problems: list[str] = []

    found = timeline_records.ended_work_blocks(record_repo, log_directory, problems)

    assert [work_block.raw_record.path.stem for work_block in found] == [kept.id]
    assert problems == []


def test_a_work_block_file_that_is_no_record_at_all_is_still_a_problem(record_repo: Path, log_directory: Path) -> None:
    (record_repo / "work-blocks").mkdir()
    (record_repo / "work-blocks" / "20261116T100000Z-ada-lovelace-00000000.json").write_text("{}")
    problems: list[str] = []

    timeline_records.ended_work_blocks(record_repo, log_directory, problems)

    assert problems == [
        "The record work-blocks/20261116T100000Z-ada-lovelace-00000000.json in the record repo could not be read."
    ]

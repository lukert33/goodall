"""Unit tests for goodall.attribution.timeline_records: entries from notes, and the work blocks."""

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.attribution import timeline_records
from goodall.capture import goodall_started_sessions, records, work_blocks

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


def test_a_work_block_keeps_its_account_mode_and_one_recorded_before_goodall_wrote_it_is_dedicated(
    record_repo: Path, log_directory: Path
) -> None:
    # ADR 0021: a mixed account's work blocks are a real eval, and every
    # export says which mode each was recorded in.
    mixed = dataclasses.replace(ended_work_block(NINE, 30), account_mode="mixed")
    unsaid = ended_work_block(NINE + timedelta(hours=1), 30)
    assert unsaid.account_mode is None
    write_record(record_repo, mixed)
    write_record(record_repo, unsaid)

    found = timeline_records.ended_work_blocks(record_repo, log_directory, [])

    assert [block.account_mode for block in found] == ["mixed", "dedicated"]


def test_an_account_mode_off_its_list_is_left_empty_and_never_guessed(record_repo: Path, log_directory: Path) -> None:
    # Reading a record does not check value lists, so a hand-edited file can
    # say anything. Its words never reach the timeline, and calling it
    # dedicated would claim what the record does not say.
    recorded = dataclasses.replace(ended_work_block(NINE, 30), account_mode="mixed")
    path = record_repo / write_record(record_repo, recorded)
    path.write_text(path.read_text().replace('"mixed"', '"SYNTHETIC my own Mac"'))

    [found] = timeline_records.ended_work_blocks(record_repo, log_directory, [])

    assert found.account_mode is None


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


# ---------------------------------------------------------------------------
# Sessions goodall started itself (rule 3)

GOODALL_SESSION = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def write_goodall_started_record(
    log_directory: Path,
    agent_session_id: str,
    started_at: datetime,
    purpose: str = "work_block_summary",
    work_block_id: str | None = None,
) -> str:
    """Goodall's record in the log directory that it started a session, as start_goodall_session writes it."""
    folder = log_directory / goodall_started_sessions.FOLDER_NAME
    folder.mkdir(exist_ok=True)
    values = {
        "schema_version": 1,
        "app_family": "Claude",
        "agent_session_id": agent_session_id,
        "started_at": started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "purpose": purpose,
        "work_block_id": work_block_id,
    }
    (folder / f"{agent_session_id}.json").write_text(json.dumps(values) + "\n")
    return f"goodall-started-sessions/{agent_session_id}.json"


def test_a_session_goodall_started_is_one_harness_entry_naming_its_purpose_and_the_work_block_it_is_about(
    record_repo: Path, log_directory: Path
) -> None:
    about = ended_work_block(NINE, 30)
    write_record(record_repo, about)
    work_blocks_found = timeline_records.ended_work_blocks(record_repo, log_directory, [])
    path = write_goodall_started_record(
        log_directory, GOODALL_SESSION, NINE + timedelta(hours=1), "work_block_summary", about.id
    )

    gathered = timeline_records.entries_from_goodall_started_sessions(log_directory, work_blocks_found)

    [entry] = gathered.entries
    assert (entry.started_at, entry.duration_seconds) == (NINE + timedelta(hours=1), None)
    assert (entry.source, entry.kind, entry.actor) == ("goodall", "goodall_started_session", "harness")
    assert entry.purpose == "work_block_summary"
    assert entry.work_block == work_blocks_found[0].raw_record
    assert (entry.raw_record.kept_in, str(entry.raw_record.path), entry.position) == ("log_directory", path, None)
    assert gathered.problems == []


def test_a_purpose_goodall_does_not_list_is_other_purpose_and_a_work_block_not_in_the_timeline_is_none(
    log_directory: Path,
) -> None:
    write_goodall_started_record(
        log_directory, GOODALL_SESSION, NINE, "synthetic_purpose", "20261116T090000Z-ada-lovelace-0a1b2c3d"
    )

    [entry] = timeline_records.entries_from_goodall_started_sessions(log_directory, []).entries

    assert entry.purpose == "other_purpose"
    assert entry.work_block is None


def test_a_record_its_own_session_did_not_bear_out_is_no_entry(log_directory: Path) -> None:
    # A record capture noted as not matching its transcript may have been
    # written by hand, so it cannot vouch for itself in the timeline.
    forged = "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e"
    write_goodall_started_record(log_directory, GOODALL_SESSION, NINE)
    write_goodall_started_record(log_directory, forged, NINE)
    goodall_started_sessions.note_not_matching(log_directory, forged, NINE + timedelta(hours=1))

    gathered = timeline_records.entries_from_goodall_started_sessions(log_directory, [])

    assert [entry.raw_record.path.stem for entry in gathered.entries] == [GOODALL_SESSION]


def test_with_no_session_goodall_started_there_is_no_entry_and_no_problem(log_directory: Path) -> None:
    gathered = timeline_records.entries_from_goodall_started_sessions(log_directory, [])

    assert (gathered.entries, gathered.problems) == ([], [])


# Agent briefings (rule 4)

MISTAKE_ID = "20261116T091500Z-ada-lovelace-2d3e4f5a"
OTHER_MISTAKE_ID = "20261116T092000Z-ada-lovelace-3e4f5a6b"
VERSION = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
OTHER_VERSION = "5c936ed753dc7fcab171f65cf9e99399ffcc5015"
PRIVATE_FOLDER = "/Users/synthetic-account-name/Documents/agent-briefing.md"


def agent_briefing(work_block_ids: list[str], quoted: list[records.QuotedMistake]) -> records.AgentBriefing:
    briefing_id = records.make_record_id(NINE + timedelta(hours=2), "ada-lovelace")
    return records.build_agent_briefing(
        briefing_id,
        "ada-lovelace",
        NINE + timedelta(hours=2),
        PRIVATE_FOLDER,
        work_block_ids,
        quoted,
        "# SYNTHETIC briefing\n\nSYNTHETIC mistake prose quoted word for word.\n",
    )


def test_an_agent_briefing_is_one_human_entry_naming_its_work_blocks_and_quoted_mistakes_and_none_of_its_words(
    record_repo: Path,
) -> None:
    work_block = ended_work_block(NINE, 30)
    quoted = [records.QuotedMistake(MISTAKE_ID, VERSION), records.QuotedMistake(OTHER_MISTAKE_ID, OTHER_VERSION)]
    path = write_record(record_repo, agent_briefing([work_block.id], quoted))

    gathered = timeline_records.entries_from_agent_briefings(record_repo)

    [entry] = gathered.entries
    assert (entry.started_at, entry.duration_seconds) == (NINE + timedelta(hours=2), None)
    assert (entry.source, entry.kind, entry.actor) == ("record_repo", "agent_briefing", "human")
    assert (entry.raw_record.kept_in, str(entry.raw_record.path), entry.position) == ("record_repo", path, None)
    assert [(pointer.kept_in, str(pointer.path)) for pointer in entry.briefed_work_blocks] == [
        ("record_repo", f"work-blocks/{work_block.id}.json")
    ]
    assert [(str(quoted.mistake.path), quoted.version) for quoted in entry.quoted_mistakes] == [
        (f"mistakes/{MISTAKE_ID}.md", VERSION),
        (f"mistakes/{OTHER_MISTAKE_ID}.md", OTHER_VERSION),
    ]
    assert "SYNTHETIC" not in repr(entry)
    assert "synthetic-account-name" not in repr(entry)
    assert gathered.problems == []


def test_an_agent_briefing_quoting_only_mistakes_marked_outside_a_work_block_names_no_work_block(
    record_repo: Path,
) -> None:
    write_record(record_repo, agent_briefing([], [records.QuotedMistake(MISTAKE_ID, VERSION)]))

    [entry] = timeline_records.entries_from_agent_briefings(record_repo).entries

    assert entry.briefed_work_blocks == ()
    assert len(entry.quoted_mistakes) == 1


@pytest.mark.parametrize(
    ("work_block_ids", "quoted"),
    [
        (["../../outside"], [records.QuotedMistake(MISTAKE_ID, VERSION)]),
        ([], [records.QuotedMistake("../notes/secret", VERSION)]),
        ([], [records.QuotedMistake(MISTAKE_ID, "not-a-commit")]),
    ],
)
def test_an_agent_briefing_naming_an_id_or_version_not_in_goodalls_shape_is_a_problem_and_no_entry(
    record_repo: Path, work_block_ids: list[str], quoted: list[records.QuotedMistake]
) -> None:
    # Written by hand, as validation would refuse it: rendered without checks.
    briefing = agent_briefing(work_block_ids, quoted)
    relative_path = records.relative_path_for(briefing)
    (record_repo / relative_path).parent.mkdir(parents=True, exist_ok=True)
    (record_repo / relative_path).write_text(records._render_without_checks(briefing))

    gathered = timeline_records.entries_from_agent_briefings(record_repo)

    assert gathered.entries == []
    assert gathered.problems == [f"The record {relative_path} in the record repo could not be read."]


def test_with_no_agent_briefing_there_is_no_entry_and_no_problem(record_repo: Path) -> None:
    gathered = timeline_records.entries_from_agent_briefings(record_repo)

    assert (gathered.entries, gathered.problems) == ([], [])

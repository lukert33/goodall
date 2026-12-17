"""Unit tests for goodall.export.scout_additions: what goodall adds to the Scout export, as plain values.

These need no Inspect package: the module describes events and metadata in
Inspect's words without importing it. Transcripts are the hand-written
fixtures in tests/fixtures/, copied into a pretend log directory laid out as
transcript sync lays it out.
"""

import shutil
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture import records
from goodall.export.scout_additions import (
    EXPORT_RULES_VERSION,
    NOTE_PROSE_LEFT_OUT,
    AddedEvent,
    event_for_note,
    event_for_work_block,
    gather_additions,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "claude_code_transcripts"
SESSION = "11111111-2222-4333-8444-555555555555"
MACHINE = records.MachineFacts("example-mac", "26.1", "0.0.1", None)


def copy_fixture_as_session(fixture_name: str, log_directory: Path, session_id: str = SESSION) -> None:
    project_folder = log_directory / "transcripts" / "-work-example"
    project_folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURES / fixture_name, project_folder / f"{session_id}.jsonl")


def write_record(record_repo: Path, record: records.Record) -> None:
    path = record_repo / records.relative_path_for(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(records.render_record(record))


def kinds_and_types(events: list[AddedEvent]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for event in events:
        found.append((event.metadata["goodall_kind"], event.event_type))
    return found


def test_each_kind_of_human_action_becomes_the_nearest_inspect_event(tmp_path: Path) -> None:
    copy_fixture_as_session("questions_and_plans.jsonl", tmp_path / "logs")

    additions = gather_additions(tmp_path / "records", tmp_path / "logs", "goodall-pilot")

    events = additions.claude_sessions[SESSION].human_action_events
    assert kinds_and_types(events) == [
        ("question_answer", "input"),
        ("tool_call_rejection", "approval"),
        ("plan_approval", "approval"),
        ("tool_call_rejection", "approval"),
    ]
    question = events[0]
    assert question.fields["input"] == question.fields["input_ansi"]
    assert question.fields["outcome"] == "accepted"
    for event in events[1:]:
        assert event.tool_call_id is not None
        assert event.fields["approver"] == "human"


def test_interruptions_become_interrupt_events_and_other_kinds_info_events(tmp_path: Path) -> None:
    copy_fixture_as_session("interruptions.jsonl", tmp_path / "logs")

    additions = gather_additions(tmp_path / "records", tmp_path / "logs", "goodall-pilot")

    events = additions.claude_sessions[SESSION].human_action_events
    interrupts = []
    for event in events:
        if event.event_type == "interrupt":
            interrupts.append(event)
        else:
            assert event.event_type == "info"
            assert event.fields["source"] == "goodall.human_action"
            assert event.fields["data"]["kind"] == event.metadata["goodall_kind"]
    assert len(interrupts) == 3
    for interrupt in interrupts:
        assert interrupt.fields["source"] == "user_cancel"
        assert interrupt.fields["interrupted"] in ("generate", "tool_call")


def test_added_events_say_where_they_were_found_and_keep_their_ids_from_one_export_to_the_next(
    tmp_path: Path,
) -> None:
    copy_fixture_as_session("permission_decisions.jsonl", tmp_path / "logs")

    first = gather_additions(tmp_path / "records", tmp_path / "logs", "goodall-pilot")
    second = gather_additions(tmp_path / "records", tmp_path / "logs", "goodall-pilot")

    first_ids = []
    for event in first.claude_sessions[SESSION].human_action_events:
        first_ids.append(event.uuid)
        assert event.metadata["goodall_transcript_file"] == f"transcripts/-work-example/{SESSION}.jsonl"
        assert isinstance(event.metadata["goodall_line_number"], int)
        assert event.metadata["goodall_actor_label"] == "human"
    second_ids = []
    for event in second.claude_sessions[SESSION].human_action_events:
        second_ids.append(event.uuid)
    assert first_ids == second_ids
    assert len(set(first_ids)) == len(first_ids)


def test_a_session_in_two_work_blocks_lists_both_and_names_neither_alone(tmp_path: Path) -> None:
    copy_fixture_as_session("typed_prompts.jsonl", tmp_path / "logs")
    record_repo = tmp_path / "records"
    morning = records.build_work_block_record(
        "ada-lovelace", "research", datetime(2026, 11, 16, 9, tzinfo=UTC), MACHINE, claude_session_ids=[SESSION]
    )
    afternoon = records.build_work_block_record(
        "ada-lovelace", "engineering", datetime(2026, 11, 16, 14, tzinfo=UTC), MACHINE, claude_session_ids=[SESSION]
    )
    write_record(record_repo, morning)
    write_record(record_repo, afternoon)

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    metadata = additions.claude_sessions[SESSION].metadata
    assert metadata["goodall_work_block_id"] is None
    assert sorted(metadata["goodall_work_block_ids"]) == sorted([morning.id, afternoon.id])
    assert metadata["goodall_workstream"] is None
    assert sorted(metadata["goodall_workstreams"]) == ["engineering", "research"]
    assert metadata["goodall_contributor_id"] == "ada-lovelace"


def test_every_transcript_says_the_account_mode_its_work_blocks_were_recorded_in(tmp_path: Path) -> None:
    # ADR 0021: a work block recorded in a person's own account is a real
    # eval, and every export says so. A record written before goodall wrote
    # the account mode was recorded in a dedicated eval account.
    copy_fixture_as_session("typed_prompts.jsonl", tmp_path / "logs")
    record_repo = tmp_path / "records"
    mixed = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, tzinfo=UTC),
        MACHINE,
        claude_session_ids=[SESSION],
        account_mode="mixed",
    )
    unsaid = records.build_work_block_record(
        "ada-lovelace", "research", datetime(2026, 11, 16, 14, tzinfo=UTC), MACHINE
    )
    write_record(record_repo, mixed)
    write_record(record_repo, unsaid)

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    session_metadata = additions.claude_sessions[SESSION].metadata
    assert session_metadata["goodall_account_mode"] == "mixed"
    assert session_metadata["goodall_account_modes"] == ["mixed"]
    modes = []
    for transcript in additions.work_block_transcripts:
        modes.append(transcript.metadata["goodall_account_mode"])
    assert modes == ["mixed", "dedicated"]
    assert additions.outside_work_blocks.metadata["goodall_account_mode"] is None
    assert additions.outside_work_blocks.metadata["goodall_account_modes"] == []


def test_an_account_mode_off_its_list_is_in_no_transcripts_metadata(tmp_path: Path) -> None:
    record_repo = tmp_path / "records"
    # Reading a record does not check value lists, so a hand-edited file can say anything.
    recorded = records.build_work_block_record(
        "ada-lovelace", "research", datetime(2026, 11, 16, 9, tzinfo=UTC), MACHINE, account_mode="mixed"
    )
    write_record(record_repo, recorded)
    path = record_repo / records.relative_path_for(recorded)
    path.write_text(path.read_text().replace('"mixed"', '"SYNTHETIC my own Mac"'))

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    [transcript] = additions.work_block_transcripts
    assert transcript.metadata["goodall_account_mode"] is None
    assert transcript.metadata["goodall_account_modes"] == []


def test_a_work_block_fix_decides_the_workstream_the_export_shows(tmp_path: Path) -> None:
    record_repo = tmp_path / "records"
    block = records.build_work_block_record(
        "ada-lovelace",
        records.UNKNOWN_WORKSTREAM,
        datetime(2026, 11, 16, 9, tzinfo=UTC),
        MACHINE,
        ended_at=datetime(2026, 11, 16, 10, tzinfo=UTC),
        end_state="abnormal",
    )
    write_record(record_repo, block)
    write_record(
        record_repo,
        records.build_work_block_fix("ada-lovelace", datetime(2026, 11, 17, tzinfo=UTC), block.id, "research"),
    )

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    [transcript] = additions.work_block_transcripts
    assert transcript.metadata["goodall_workstream"] == "research"
    assert transcript.events[0].fields["data"]["effective_workstream"] == "research"
    assert transcript.events[0].fields["data"]["workstream"] == records.UNKNOWN_WORKSTREAM


def test_an_unreadable_record_is_left_out_with_a_warning_naming_the_file(tmp_path: Path) -> None:
    record_repo = tmp_path / "records"
    (record_repo / "notes").mkdir(parents=True)
    (record_repo / "notes" / "20261116T093000Z-ada-lovelace-7f3a9c2e.md").write_text("not a note\n")
    ten = datetime(2026, 11, 16, 10, tzinfo=UTC)
    write_record(record_repo, records.build_note("ada-lovelace", ten, ten, "A readable note."))

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    assert additions.record_counts["notes"] == 1
    [warning] = additions.warnings
    assert warning.kind == "record_unreadable"
    assert "notes/20261116T093000Z-ada-lovelace-7f3a9c2e.md" in warning.what_happened
    assert "not a note" not in warning.what_happened
    assert len(additions.outside_work_blocks.events) == 1


def test_a_deleted_work_block_is_left_out_of_the_export_without_a_warning(tmp_path: Path) -> None:
    record_repo = tmp_path / "records"
    deleted = records.build_deleted_work_block(
        "20261116T090000Z-ada-lovelace-0a1b2c3d", "ada-lovelace", datetime(2026, 11, 17, tzinfo=UTC), []
    )
    write_record(record_repo, deleted)

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    assert additions.work_block_transcripts == []
    assert additions.warnings == []


def test_superseded_copies_are_never_read(tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    superseded = log_directory / "superseded-transcripts" / "20261116T120000Z" / "-work-example"
    superseded.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "typed_prompts.jsonl", superseded / f"{SESSION}.jsonl")

    additions = gather_additions(tmp_path / "records", log_directory, "goodall-pilot")

    assert additions.claude_sessions == {}


def test_records_an_older_goodall_wrote_are_exported_under_todays_names_and_left_as_they_were(
    tmp_path: Path,
) -> None:
    copy_fixture_as_session("typed_prompts.jsonl", tmp_path / "logs")
    record_repo = tmp_path / "records"
    work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
    deleted_work_block_id = "20261115T090000Z-ada-lovelace-9e8d7c6b"
    # One record of each kind, exactly as goodall wrote it at schema version 1,
    # before references were named `<thing>_id` (ADR 0028).
    version_1_files = {
        record_repo / "work-blocks" / f"{work_block_id}.json": (
            "{\n"
            '  "schema_version": 1,\n'
            '  "record_type": "work_block",\n'
            f'  "id": "{work_block_id}",\n'
            '  "contributor": "ada-lovelace",\n'
            '  "workstream": "research",\n'
            '  "started_at": "2026-11-16T09:00:00Z",\n'
            '  "ended_at": "2026-11-16T10:00:00Z",\n'
            '  "end_state": "clean",\n'
            '  "machine": {"hostname": "example-mac", "macos_version": "26.1", "goodall_version": "0.0.1", '
            '"claude_code_version": null},\n'
            f'  "claude_sessions": ["{SESSION}"]\n'
            "}\n"
        ),
        record_repo / "interventions" / "20261116T093000Z-ada-lovelace-1c2d3e4f.md": (
            "+++\n"
            "schema_version = 1\n"
            'record_type = "intervention"\n'
            'id = "20261116T093000Z-ada-lovelace-1c2d3e4f"\n'
            'contributor = "ada-lovelace"\n'
            "occurred_at = 2026-11-16T09:30:00Z\n"
            "written_at = 2026-11-16T09:35:00Z\n"
            f'work_block = "{work_block_id}"\n'
            f'claude_session = "{SESSION}"\n'
            'category = "agent-limitation"\n'
            'decision = "modify"\n'
            "+++\n"
            "\n"
            "I rewrote the assertion.\n"
        ),
        record_repo / "journal" / "20261116T094500Z-ada-lovelace-7f3a9c2e.md": (
            "+++\n"
            "schema_version = 1\n"
            'record_type = "journal_entry"\n'
            'id = "20261116T094500Z-ada-lovelace-7f3a9c2e"\n'
            'contributor = "ada-lovelace"\n'
            "written_at = 2026-11-16T09:45:00Z\n"
            f'work_block = "{work_block_id}"\n'
            "+++\n"
            "\n"
            "Chose Postgres over SQLite.\n"
        ),
        record_repo / "work-block-fixes" / "20261117T090000Z-ada-lovelace-5e6f7a8b.json": (
            "{\n"
            '  "schema_version": 1,\n'
            '  "record_type": "work_block_fix",\n'
            '  "id": "20261117T090000Z-ada-lovelace-5e6f7a8b",\n'
            '  "contributor": "ada-lovelace",\n'
            '  "written_at": "2026-11-17T09:00:00Z",\n'
            f'  "work_block": "{work_block_id}",\n'
            '  "workstream": "engineering"\n'
            "}\n"
        ),
        record_repo / "work-blocks" / f"{deleted_work_block_id}.json": (
            "{\n"
            '  "schema_version": 1,\n'
            '  "record_type": "deleted_work_block",\n'
            f'  "id": "{deleted_work_block_id}",\n'
            '  "contributor": "ada-lovelace",\n'
            '  "deleted_at": "2026-11-16T08:00:00Z",\n'
            f'  "other_work_blocks_lost_transcripts": ["{work_block_id}"]\n'
            "}\n"
        ),
    }
    for path, text in version_1_files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    additions = gather_additions(record_repo, tmp_path / "logs", "goodall-pilot")

    assert additions.warnings == []
    session_metadata = additions.claude_sessions[SESSION].metadata
    assert session_metadata["goodall_claude_session_id"] == SESSION
    assert session_metadata["goodall_work_block_id"] == work_block_id
    assert session_metadata["goodall_work_block_ids"] == [work_block_id]
    assert session_metadata["goodall_contributor_id"] == "ada-lovelace"
    assert session_metadata["goodall_contributor_ids"] == ["ada-lovelace"]
    assert session_metadata["goodall_export_rules_version"] == EXPORT_RULES_VERSION
    assert session_metadata["goodall_workstream"] == "engineering"
    [transcript] = additions.work_block_transcripts
    assert transcript.metadata["goodall_claude_session_ids"] == [SESSION]
    # The intervention and the journal entry are read as notes (ADR 0029).
    assert transcript.metadata["goodall_notes"] == 2
    note_sources = []
    for event in transcript.events[1:]:
        note_sources.append((event.fields["source"], event.metadata["goodall_upgraded_from"]))
    assert note_sources == [("goodall.note", "intervention"), ("goodall.note", "journal_entry")]
    assert transcript.events[1].fields["data"]["kept_fields"]["decision"] == "modify"
    assert transcript.events[0].fields["data"]["contributor_id"] == "ada-lovelace"
    assert transcript.events[0].fields["data"]["claude_session_ids"] == [SESSION]
    for path, text in version_1_files.items():
        assert path.read_text() == text


def test_a_notes_event_keeps_its_moment_and_work_block_but_not_its_prose() -> None:
    # ADR 0031: no export carries a note's prose until redaction exists.
    occurred_at = datetime(2026, 11, 16, 10, 10, tzinfo=UTC)
    work_block_id = "20261116T093000Z-ada-lovelace-0000000a"
    note = records.build_note(
        "ada-lovelace", occurred_at, occurred_at, "Asked grace.hopper@example.com first.", work_block_id
    )

    event = event_for_note(note)

    assert "body" not in event.fields["data"]
    assert "grace.hopper" not in repr(event)
    assert event.timestamp == occurred_at
    assert event.fields["data"]["work_block_id"] == work_block_id
    assert event.fields["data"]["id"] == note.id
    assert event.metadata["goodall_note_prose"] == NOTE_PROSE_LEFT_OUT


def test_a_work_blocks_event_keeps_its_times_and_ids_but_not_its_machine_facts() -> None:
    # goodall-5rj.5: the owner decided on 2026-11-17 that a work block's
    # hostname never leaves before release; its other machine facts go with it.
    started_at = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
    machine = records.MachineFacts("zq7-hostname", "zq7-macos", "zq7-goodall", "zq7-claude-code")
    work_block = records.build_work_block_record(
        "ada-lovelace", "research", started_at, machine, claude_session_ids=[SESSION]
    )

    event = event_for_work_block(work_block, "research")

    assert "machine" not in event.fields["data"]
    assert "zq7" not in repr(event)
    assert event.timestamp == started_at
    assert event.fields["data"]["id"] == work_block.id
    assert event.fields["data"]["claude_session_ids"] == [SESSION]
    assert event.fields["data"]["effective_workstream"] == "research"


def write_lines(transcript: Path, lines: list[str]) -> None:
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(lines))


def test_a_session_kept_whole_in_two_project_folders_gives_its_actions_once_from_the_first_by_path(
    tmp_path: Path,
) -> None:
    # Claude Code sometimes keeps one session under two project folders.
    # Each entry is counted once, in the file first by path (human-action
    # rule 0b), and the other file gives the export nothing.
    log_directory = tmp_path / "logs"
    lines = (FIXTURES / "permission_decisions.jsonl").read_text().splitlines(keepends=True)
    first = log_directory / "transcripts" / "-work-a" / f"{SESSION}.jsonl"
    second = log_directory / "transcripts" / "-work-b" / f"{SESSION}.jsonl"
    write_lines(first, lines)
    write_lines(second, lines)

    additions = gather_additions(tmp_path / "records", log_directory, "goodall-pilot")

    assert list(additions.claude_sessions) == [SESSION]
    session = additions.claude_sessions[SESSION]
    places = set()
    for event in session.human_action_events:
        places.add(event.metadata["goodall_transcript_file"])
    assert places == {f"transcripts/-work-a/{SESSION}.jsonl"}
    single_copy = tmp_path / "single"
    write_lines(single_copy / "transcripts" / "-work-a" / f"{SESSION}.jsonl", lines)
    expected = gather_additions(tmp_path / "records", single_copy, "goodall-pilot").claude_sessions[SESSION]
    assert len(session.human_action_events) == len(expected.human_action_events)
    for key in ["goodall_human_entries", "goodall_ai_entries", "goodall_harness_entries", "goodall_human_actions"]:
        assert session.metadata[key] == expected.metadata[key]
    assert list(additions.kept_elsewhere) == [second]
    assert additions.kept_elsewhere[second].whole_file is True


def test_a_partial_copy_gives_only_the_actions_of_the_entries_the_first_file_lacks(tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    lines = (FIXTURES / "permission_decisions.jsonl").read_text().splitlines(keepends=True)
    first = log_directory / "transcripts" / "-work-a" / f"{SESSION}.jsonl"
    second = log_directory / "transcripts" / "-work-b" / f"{SESSION}.jsonl"
    write_lines(first, lines[:4])
    write_lines(second, lines)
    single_copy = tmp_path / "single"
    write_lines(single_copy / "transcripts" / "-work-a" / f"{SESSION}.jsonl", lines)
    expected = gather_additions(tmp_path / "records", single_copy, "goodall-pilot").claude_sessions[SESSION]

    additions = gather_additions(tmp_path / "records", log_directory, "goodall-pilot")

    session = additions.claude_sessions[SESSION]
    places = []
    for event in session.human_action_events:
        places.append((event.metadata["goodall_transcript_file"].split("/")[1], event.metadata["goodall_line_number"]))
    expected_lines = []
    for event in expected.human_action_events:
        line_number = event.metadata["goodall_line_number"]
        expected_lines.append(("-work-a" if line_number <= 4 else "-work-b", line_number))
    assert sorted(places) == sorted(expected_lines)
    assert session.metadata["goodall_ai_entries"] == expected.metadata["goodall_ai_entries"]
    assert session.metadata["goodall_human_actions"] == expected.metadata["goodall_human_actions"]
    kept_elsewhere = additions.kept_elsewhere[second]
    assert kept_elsewhere.whole_file is False
    assert kept_elsewhere.line_numbers == frozenset({1, 2, 3, 4})
    assert first not in additions.kept_elsewhere


def test_the_lines_goodall_cannot_read_are_named_by_transcript_and_line_number(tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    lines = (FIXTURES / "permission_decisions.jsonl").read_text().splitlines(keepends=True)
    session_file = log_directory / "transcripts" / "-work-a" / f"{SESSION}.jsonl"
    subagent_file = log_directory / "transcripts" / "-work-a" / SESSION / "subagents" / "agent-1.jsonl"
    write_lines(session_file, [lines[0], "[1]\n", "not json\n", *lines[1:], "[" * 1_000_000 + "]" * 1_000_000 + "\n"])
    write_lines(subagent_file, lines)

    additions = gather_additions(tmp_path / "records", log_directory, "goodall-pilot")

    assert additions.unreadable_lines == {session_file: frozenset({2, 3, len(lines) + 3})}

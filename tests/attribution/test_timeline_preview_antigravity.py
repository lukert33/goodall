"""Unit tests for goodall.attribution.timeline_preview_antigravity: Antigravity's steps as coarse timeline entries.

Every conversation is made up (tests/antigravity_history.py) and written
inside `tmp_path`. The preview timeline's own tests
(tests/attribution/test_timeline_preview.py) drive these entries through
build_preview_timeline.
"""

import json
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from antigravity_history import (
    CONVERSATION,
    OTHER_CONVERSATION,
    logs_folder,
    step_lines,
    write_antigravity_conversation,
    write_lines,
)
from goodall.attribution import timeline_preview_antigravity
from goodall.attribution.timeline_entries import IN_GEMINI_FOLDER, SourceEntries, entry_problems

FIRST = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
SECOND = datetime(2026, 12, 1, 10, 5, tzinfo=UTC)
THIRD = datetime(2026, 12, 1, 10, 9, tzinfo=UTC)


def read(home: Path, conversations: list[tuple[str, str]] | None = None) -> SourceEntries:
    return timeline_preview_antigravity.entries_from_gemini_folder(
        home / ".gemini", IN_GEMINI_FOLDER, PurePosixPath(), conversations
    )


def test_each_step_is_one_entry_with_no_actor_and_every_value_on_its_list(tmp_path: Path) -> None:
    write_antigravity_conversation(tmp_path, [FIRST, SECOND], application_folder_name="antigravity-cli")

    gathered = read(tmp_path)

    assert gathered.problems == []
    assert len(gathered.entries) == 2
    for entry in gathered.entries:
        assert entry_problems(entry) == []
        assert entry.actor is None
        assert entry.label_rule is None
        assert entry.duration_seconds is None
        assert entry.source_application == "antigravity_cli"
    assert [entry.started_at for entry in gathered.entries] == [FIRST, SECOND]


def test_each_application_folder_has_its_own_source_application(tmp_path: Path) -> None:
    for application_folder_name in ("antigravity", "antigravity-cli", "antigravity-ide"):
        write_antigravity_conversation(tmp_path, [FIRST], application_folder_name=application_folder_name)

    gathered = read(tmp_path)

    found = sorted(entry.source_application or "" for entry in gathered.entries)
    assert found == ["antigravity_app", "antigravity_cli", "antigravity_ide"]


def test_only_the_conversations_asked_for_are_read(tmp_path: Path) -> None:
    write_antigravity_conversation(tmp_path, [FIRST])
    write_antigravity_conversation(tmp_path, [SECOND], conversation=OTHER_CONVERSATION)

    gathered = read(tmp_path, [("antigravity", OTHER_CONVERSATION)])

    assert [entry.started_at for entry in gathered.entries] == [SECOND]


def test_a_step_type_goodall_does_not_list_has_no_line_type(tmp_path: Path) -> None:
    logs = logs_folder(tmp_path, CONVERSATION)
    step = {"step_index": 0, "source": "SYSTEM", "type": "A_TYPE_NOBODY_HAS_SEEN", "created_at": "2026-12-01T10:00:00Z"}
    write_lines(logs / "transcript_full.jsonl", [json.dumps(step)], FIRST)

    [entry] = read(tmp_path).entries

    assert entry.line_type is None
    assert entry_problems(entry) == []


def test_a_line_with_no_time_or_that_is_not_json_is_counted_and_in_no_entry(tmp_path: Path) -> None:
    logs = logs_folder(tmp_path, CONVERSATION)
    no_time = json.dumps({"step_index": 1, "type": "GENERIC"})
    write_lines(logs / "transcript_full.jsonl", [*step_lines([FIRST]), no_time, "not json at all"], FIRST)

    gathered = read(tmp_path)

    assert len(gathered.entries) == 1
    assert gathered.without_a_time == 2


def test_steps_in_chunks_are_read_when_the_whole_transcript_lacks_them(tmp_path: Path) -> None:
    logs = logs_folder(tmp_path, CONVERSATION)
    write_lines(logs / "transcript_full.jsonl", step_lines([FIRST, SECOND]), SECOND)
    # The chunk repeats steps 0 and 1 and holds step 2, which the whole transcript does not have yet.
    write_lines(logs / "chunks" / "transcript_full" / "0.jsonl", step_lines([FIRST, SECOND, THIRD]), THIRD)

    gathered = read(tmp_path)

    assert sorted(entry.started_at for entry in gathered.entries) == [FIRST, SECOND, THIRD]
    [from_chunk] = [entry for entry in gathered.entries if entry.started_at == THIRD]
    assert from_chunk.raw_record.path.name == "0.jsonl"
    assert from_chunk.position == 3


def test_a_transcript_that_cannot_be_read_is_a_problem_and_the_rest_are_read(tmp_path: Path) -> None:
    unreadable = write_antigravity_conversation(tmp_path, [FIRST])
    write_antigravity_conversation(tmp_path, [SECOND], conversation=OTHER_CONVERSATION)
    unreadable.chmod(0)
    try:
        gathered = read(tmp_path)
    finally:
        unreadable.chmod(0o600)

    assert [entry.started_at for entry in gathered.entries] == [SECOND]
    assert len(gathered.problems) == 1


def test_an_application_folder_that_is_a_symbolic_link_is_not_followed(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    write_antigravity_conversation(elsewhere, [FIRST])
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    (home / ".gemini" / "antigravity").symlink_to(elsewhere / ".gemini" / "antigravity")

    gathered = read(home)

    assert gathered.entries == []
    assert len(gathered.problems) == 1
    assert "symbolic link" in gathered.problems[0]


def test_with_no_gemini_folder_there_is_nothing_and_nothing_is_wrong(tmp_path: Path) -> None:
    gathered = read(tmp_path)

    assert gathered.entries == []
    assert gathered.problems == []

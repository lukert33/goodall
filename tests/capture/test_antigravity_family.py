"""Unit tests for goodall.capture.antigravity_family: finding Antigravity's conversations, dating and copying them.

tests/capture/test_agent_session_copies.py drives the family through `goodall
start` and `goodall stop`, and tests/capture/test_delete_work_block.py through
`goodall delete`. These tests pin the family's own pieces. Every file is
synthetic; the layout and key names are those seen in the development
account on 2026-12-01 (docs/capture/source-applications.md).
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import antigravity_family
from goodall.capture.source_applications import AgentSession, reading_each_record_file_once

CONVERSATION = "4a3e57b5-f0cd-4f57-a7d7-6aec01ccd812"
OTHER_CONVERSATION = "b4eaea45-9fd4-4fb5-b30f-de0389b95392"

STARTED_AT = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
ENDED_AT = datetime(2026, 11, 16, 10, 30, tzinfo=UTC)
NOW = datetime(2026, 11, 16, 10, 30, 5, tzinfo=UTC)


@pytest.fixture
def gemini_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home_folder = tmp_path / "home"
    home_folder.mkdir()
    monkeypatch.setenv("HOME", str(home_folder))
    return home_folder / ".gemini"


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    folder.mkdir()
    return folder


def write_file(path: Path, contents: bytes, last_written_at: datetime = ENDED_AT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    os.utime(path, (last_written_at.timestamp(), last_written_at.timestamp()))


def step_line(moment: datetime) -> bytes:
    return json.dumps({"step_index": 0, "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ")}).encode() + b"\n"


def logs_folder(gemini_folder: Path, root_folder_name: str, conversation: str) -> Path:
    return gemini_folder / root_folder_name / "brain" / conversation / ".system_generated" / "logs"


def session_ids(gemini_folder: Path, log_directory: Path) -> list[tuple[str, str]]:
    found = antigravity_family.find_agent_sessions(log_directory)
    assert found.problems == []
    pairs = []
    for agent_session in found.agent_sessions:
        pairs.append((agent_session.folder.name, agent_session.id))
    return pairs


# ---------------------------------------------------------------------------
# Finding conversations


def test_conversations_of_the_app_agy_and_the_ide_are_all_found(gemini_folder: Path, log_directory: Path) -> None:
    for root_folder_name in ["antigravity", "antigravity-cli", "antigravity-ide"]:
        (gemini_folder / root_folder_name / "brain" / CONVERSATION).mkdir(parents=True)

    assert session_ids(gemini_folder, log_directory) == [
        ("antigravity", CONVERSATION),
        ("antigravity-cli", CONVERSATION),
        ("antigravity-ide", CONVERSATION),
    ]


def test_a_brain_folder_whose_name_is_not_a_conversation_id_is_not_a_conversation(
    gemini_folder: Path, log_directory: Path
) -> None:
    (gemini_folder / "antigravity" / "brain" / "tempmediaStorage").mkdir(parents=True)
    (gemini_folder / "antigravity" / "brain" / OTHER_CONVERSATION).mkdir(parents=True)

    assert session_ids(gemini_folder, log_directory) == [("antigravity", OTHER_CONVERSATION)]


def test_a_conversation_with_only_its_database_is_found(gemini_folder: Path, log_directory: Path) -> None:
    write_file(gemini_folder / "antigravity" / "conversations" / f"{CONVERSATION}.db", b"SQLite")

    assert session_ids(gemini_folder, log_directory) == [("antigravity", CONVERSATION)]


def test_with_no_gemini_folder_nothing_is_found_and_nothing_is_wrong(gemini_folder: Path, log_directory: Path) -> None:
    assert session_ids(gemini_folder, log_directory) == []


def test_an_antigravity_folder_that_is_a_symbolic_link_is_not_followed_and_is_reported(
    gemini_folder: Path, log_directory: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "brain" / CONVERSATION).mkdir(parents=True)
    gemini_folder.mkdir()
    (gemini_folder / "antigravity").symlink_to(elsewhere)

    found = antigravity_family.find_agent_sessions(log_directory)

    assert found.agent_sessions == []
    assert len(found.problems) == 1
    assert "symbolic link" in found.problems[0]


# ---------------------------------------------------------------------------
# Dating a conversation


def agent_session(gemini_folder: Path, root_folder_name: str = "antigravity") -> AgentSession:
    return AgentSession(id=CONVERSATION, folder=gemini_folder / root_folder_name)


def test_a_step_inside_the_work_block_puts_the_conversation_in_it(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity", CONVERSATION)
    write_file(logs / "transcript_full.jsonl", step_line(STARTED_AT - timedelta(hours=2)) + step_line(ENDED_AT))

    assert antigravity_family.has_record_inside(agent_session(gemini_folder), STARTED_AT, ENDED_AT)


def test_steps_only_before_the_work_block_leave_the_conversation_out(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity", CONVERSATION)
    write_file(logs / "transcript_full.jsonl", step_line(STARTED_AT - timedelta(seconds=1)))

    assert not antigravity_family.has_record_inside(agent_session(gemini_folder), STARTED_AT, ENDED_AT)


def test_a_step_in_a_chunk_of_the_transcript_counts_when_the_whole_transcript_is_not_written_yet(
    gemini_folder: Path,
) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    write_file(logs / "chunks" / "transcript_full" / "00000003.jsonl", step_line(STARTED_AT + timedelta(minutes=1)))

    assert antigravity_family.has_record_inside(agent_session(gemini_folder, "antigravity-cli"), STARTED_AT, ENDED_AT)


def step_line_with_accent(moment: datetime) -> bytes:
    """A step whose content holds a two-byte UTF-8 character, written as Antigravity writes it, not escaped."""
    step = {"step_index": 0, "content": "Café", "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ")}
    return json.dumps(step, ensure_ascii=False).encode("utf-8") + b"\n"


def write_chunks(logs: Path, pieces: list[bytes], last_written_at: datetime = ENDED_AT) -> None:
    """Write `pieces` as Antigravity's chunk files, named with eight digits in order."""
    for number, piece in enumerate(pieces):
        write_file(logs / "chunks" / "transcript_full" / f"{number:08d}.jsonl", piece, last_written_at)


def test_a_step_cut_across_two_chunks_inside_a_character_counts(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    line = step_line_with_accent(STARTED_AT + timedelta(minutes=1))
    # Antigravity cuts its chunks at a fixed size, so a cut can fall
    # between the two bytes of "é".
    cut = line.index("é".encode()) + 1
    write_chunks(logs, [line[:cut], line[cut:]])

    assert antigravity_family.has_record_inside(agent_session(gemini_folder, "antigravity-cli"), STARTED_AT, ENDED_AT)


def test_a_step_cut_across_chunks_counts_when_each_file_is_read_once(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    line = step_line(STARTED_AT + timedelta(minutes=1))
    write_chunks(logs, [line[:10], line[10:30], line[30:]])
    session = agent_session(gemini_folder, "antigravity-cli")

    with reading_each_record_file_once():
        assert antigravity_family.has_record_inside(session, STARTED_AT, ENDED_AT)
        assert not antigravity_family.has_record_inside(
            session, ENDED_AT + timedelta(hours=1), NOW + timedelta(hours=2)
        )


def test_chunks_read_once_are_read_again_when_the_last_one_grows(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    line = step_line(STARTED_AT + timedelta(minutes=1))
    last_chunk = logs / "chunks" / "transcript_full" / "00000001.jsonl"
    write_chunks(logs, [line[:20], line[20:30]])
    session = agent_session(gemini_folder, "antigravity-cli")

    with reading_each_record_file_once():
        assert not antigravity_family.has_record_inside(session, STARTED_AT, ENDED_AT)
        write_file(last_chunk, line[20:], NOW)
        assert antigravity_family.has_record_inside(session, STARTED_AT, ENDED_AT)


def test_a_half_written_last_chunk_is_not_a_step(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    # The last chunk ends without a newline: copied mid-write, its tail is
    # not a whole step, even if what is there would read as one.
    whole_step = step_line(STARTED_AT - timedelta(hours=1))
    unfinished_step = step_line(STARTED_AT + timedelta(minutes=1)).rstrip(b"\n")
    write_chunks(logs, [whole_step, unfinished_step])

    assert not antigravity_family.has_record_inside(
        agent_session(gemini_folder, "antigravity-cli"), STARTED_AT, ENDED_AT
    )


def test_chunks_are_read_together_when_any_one_changed_inside_the_work_block(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    line = step_line(STARTED_AT + timedelta(minutes=1))
    write_chunks(logs, [line[:20]], last_written_at=STARTED_AT - timedelta(minutes=1))
    write_file(logs / "chunks" / "transcript_full" / "00000001.jsonl", line[20:], ENDED_AT)

    assert antigravity_family.has_record_inside(agent_session(gemini_folder, "antigravity-cli"), STARTED_AT, ENDED_AT)


def test_chunks_all_last_changed_before_the_work_block_are_not_opened(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity-cli", CONVERSATION)
    line = step_line(STARTED_AT + timedelta(minutes=1))
    write_chunks(logs, [line[:20], line[20:]], last_written_at=STARTED_AT - timedelta(minutes=1))

    assert not antigravity_family.has_record_inside(
        agent_session(gemini_folder, "antigravity-cli"), STARTED_AT, ENDED_AT
    )


def test_a_transcript_last_changed_before_the_work_block_is_not_opened(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity", CONVERSATION)
    # The step claims a time inside the work block, but the file was last
    # changed before it began, so it cannot hold one: it is not read.
    write_file(
        logs / "transcript_full.jsonl",
        step_line(STARTED_AT + timedelta(minutes=1)),
        last_written_at=STARTED_AT - timedelta(minutes=1),
    )

    assert not antigravity_family.has_record_inside(agent_session(gemini_folder), STARTED_AT, ENDED_AT)


def test_lines_that_are_not_steps_with_a_zoned_time_are_passed_over(gemini_folder: Path) -> None:
    logs = logs_folder(gemini_folder, "antigravity", CONVERSATION)
    write_file(
        logs / "transcript_full.jsonl",
        b"not json\n"
        b'["a list"]\n'
        b'{"created_at": 5}\n'
        b'{"created_at": "2026-11-16T10:00:00"}\n'
        b'{"created_at": "yesterday"}\n',
    )

    assert not antigravity_family.has_record_inside(agent_session(gemini_folder), STARTED_AT, ENDED_AT)


def test_a_conversation_with_no_transcript_has_no_record_inside(gemini_folder: Path) -> None:
    write_file(gemini_folder / "antigravity" / "conversations" / f"{CONVERSATION}.db", b"SQLite")

    assert not antigravity_family.has_record_inside(agent_session(gemini_folder), STARTED_AT, ENDED_AT)


def test_the_time_of_a_step_is_read_from_created_at_in_utc() -> None:
    assert antigravity_family.record_time(b'{"created_at": "2026-11-16T16:31:46Z"}') == datetime(
        2026, 11, 16, 16, 31, 46, tzinfo=UTC
    )
    assert antigravity_family.record_time(b'{"timestamp": "2026-11-16T16:31:46Z"}') is None


# ---------------------------------------------------------------------------
# Copying, and the copies for `goodall delete`


def write_conversation(gemini_folder: Path, root_folder_name: str, conversation: str) -> None:
    root = gemini_folder / root_folder_name
    write_file(
        logs_folder(gemini_folder, root_folder_name, conversation) / "transcript_full.jsonl",
        step_line(STARTED_AT + timedelta(minutes=5)),
    )
    write_file(root / "brain" / conversation / "scratch" / "notes.md", b"synthetic")
    write_file(root / "conversations" / f"{conversation}.db", b"SQLite")
    write_file(root / "annotations" / f"{conversation}.pbtxt", b'title: "synthetic"\n')


def test_a_copy_holds_the_conversation_and_nothing_antigravity_keeps_for_every_conversation(
    gemini_folder: Path, log_directory: Path
) -> None:
    write_conversation(gemini_folder, "antigravity", CONVERSATION)
    write_conversation(gemini_folder, "antigravity", OTHER_CONVERSATION)
    write_file(gemini_folder / "antigravity" / "conversation_summaries.db", b"shared")
    write_file(gemini_folder / "antigravity" / "antigravity_state.pbtxt", b"shared")

    copying = antigravity_family.copy_agent_session(agent_session(gemini_folder), log_directory, NOW)

    assert copying.skipped == []
    copied = []
    for path in sorted((log_directory / "gemini").rglob("*")):
        if path.is_file():
            copied.append(str(path.relative_to(log_directory / "gemini")))
    assert copied == [
        f"antigravity/annotations/{CONVERSATION}.pbtxt",
        f"antigravity/brain/{CONVERSATION}/.system_generated/logs/transcript_full.jsonl",
        f"antigravity/brain/{CONVERSATION}/scratch/notes.md",
        f"antigravity/conversations/{CONVERSATION}.db",
    ]


def test_copies_are_found_again_laid_out_as_antigravitys_own(gemini_folder: Path, log_directory: Path) -> None:
    write_conversation(gemini_folder, "antigravity-cli", CONVERSATION)
    antigravity_family.copy_agent_session(agent_session(gemini_folder, "antigravity-cli"), log_directory, NOW)

    found = antigravity_family.find_copied_agent_sessions(log_directory)

    assert found.problems == []
    copies_folder = log_directory / "gemini" / "antigravity-cli"
    assert found.agent_sessions == [AgentSession(id=CONVERSATION, folder=copies_folder, is_copy=True)]
    assert antigravity_family.has_record_inside(found.agent_sessions[0], STARTED_AT, ENDED_AT)


def test_the_copied_places_of_a_conversation_include_earlier_copies_kept_aside_and_nothing_of_another(
    gemini_folder: Path, log_directory: Path
) -> None:
    write_conversation(gemini_folder, "antigravity", CONVERSATION)
    write_conversation(gemini_folder, "antigravity", OTHER_CONVERSATION)
    antigravity_family.copy_agent_session(agent_session(gemini_folder), log_directory, NOW)
    other = AgentSession(id=OTHER_CONVERSATION, folder=gemini_folder / "antigravity")
    antigravity_family.copy_agent_session(other, log_directory, NOW)
    # Antigravity rewrites its database in place, so the next copy keeps the earlier one aside.
    later = NOW + timedelta(hours=1)
    write_file(gemini_folder / "antigravity" / "conversations" / f"{CONVERSATION}.db", b"Rewritten", later)
    antigravity_family.copy_agent_session(agent_session(gemini_folder), log_directory, later)

    places = antigravity_family.copied_places(log_directory, CONVERSATION)

    relative_places = []
    for place in places:
        relative_places.append(str(place.relative_to(log_directory)))
    assert relative_places == [
        f"gemini/antigravity/annotations/{CONVERSATION}.pbtxt",
        f"gemini/antigravity/brain/{CONVERSATION}",
        f"gemini/antigravity/conversations/{CONVERSATION}.db",
        f"superseded-gemini/20261116T113005.000000Z/antigravity/conversations/{CONVERSATION}.db",
    ]


def test_an_id_that_is_not_a_conversation_id_has_no_copied_places(log_directory: Path) -> None:
    (log_directory / "gemini" / "antigravity" / "brain" / "..").mkdir(parents=True, exist_ok=True)

    assert antigravity_family.copied_places(log_directory, "..") == []

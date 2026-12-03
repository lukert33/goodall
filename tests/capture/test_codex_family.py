"""Unit tests for goodall.capture.codex_family: finding Codex's threads, dating and copying them.

tests/capture/test_agent_session_copies.py drives the family through `goodall
start` and `goodall stop`, and tests/capture/test_delete_work_block.py through
`goodall delete`. These tests pin the family's own pieces. Every file is
synthetic; the layout and key names are those seen in the development
account on 2026-12-03 (docs/capture/source-applications.md).
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import codex_family
from goodall.capture.source_applications import AgentSession

THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
OTHER_THREAD = "019ae5b3-08a2-7e11-8c3d-6a7b8c9d0e1f"
# The id Codex gives the second rollout file of a thread it reverted.
ROLLOUT_AFTER_REVERT = "019ae5b4-11b3-7f22-9d4e-7b8c9d0e1f2a"

STARTED_AT = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
ENDED_AT = datetime(2026, 11, 16, 10, 30, tzinfo=UTC)
NOW = datetime(2026, 11, 16, 10, 30, 5, tzinfo=UTC)

ROLLOUT = f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{THREAD}.jsonl"
OTHER_ROLLOUT = f"sessions/2026/11/16/rollout-2026-11-16T09-40-00-{OTHER_THREAD}.jsonl"


@pytest.fixture
def codex_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home_folder = tmp_path / "home"
    home_folder.mkdir()
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return home_folder / ".codex"


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    folder.mkdir()
    return folder


def write_file(path: Path, contents: bytes, last_written_at: datetime = ENDED_AT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    os.utime(path, (last_written_at.timestamp(), last_written_at.timestamp()))


def record_line(moment: datetime) -> bytes:
    timestamp = moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return json.dumps({"timestamp": timestamp, "type": "event_msg", "ordinal": 1, "payload": {}}).encode() + b"\n"


def thread_ids(log_directory: Path) -> list[str]:
    found = codex_family.find_agent_sessions(log_directory)
    assert found.problems == []
    ids = []
    for agent_session in found.agent_sessions:
        ids.append(agent_session.id)
    return ids


def agent_session(codex_home: Path, thread: str = THREAD) -> AgentSession:
    return AgentSession(id=thread, folder=codex_home)


# ---------------------------------------------------------------------------
# Finding threads


def test_threads_are_found_in_the_dated_folders_and_among_the_archived(codex_home: Path, log_directory: Path) -> None:
    write_file(codex_home / ROLLOUT, b"")
    write_file(codex_home / "archived_sessions" / f"rollout-2026-11-16T09-40-00-{OTHER_THREAD}.jsonl", b"")

    found = codex_family.find_agent_sessions(log_directory)

    assert found.problems == []
    assert found.agent_sessions == [
        AgentSession(id=THREAD, folder=codex_home.resolve()),
        AgentSession(id=OTHER_THREAD, folder=codex_home.resolve()),
    ]


def test_a_thread_codex_reverted_or_compressed_is_one_thread_however_many_files_it_has(
    codex_home: Path, log_directory: Path
) -> None:
    write_file(codex_home / ROLLOUT, b"")
    reverted_name = f"rollout-2026-11-17T08-00-00-{THREAD}_{ROLLOUT_AFTER_REVERT}.jsonl"
    write_file(codex_home / "sessions" / "2026" / "11" / "17" / reverted_name, b"")
    write_file(codex_home / (OTHER_ROLLOUT + ".zst"), b"compressed")

    assert thread_ids(log_directory) == [THREAD, OTHER_THREAD]


def test_a_file_whose_name_is_not_a_rollouts_is_not_a_thread(codex_home: Path, log_directory: Path) -> None:
    sessions_day = codex_home / "sessions" / "2026" / "11" / "16"
    write_file(sessions_day / f"{THREAD}.jsonl", b"")
    write_file(sessions_day / "rollout-2026-11-16T09-35-00-not-an-id.jsonl", b"")
    write_file(sessions_day / f".rollout-materialize-{THREAD}", b"")
    write_file(sessions_day / f"rollout-2026-11-16T09-35-00-{THREAD}.jsonl.tmp", b"")

    assert thread_ids(log_directory) == []


def test_with_no_codex_folder_nothing_is_found_and_nothing_is_wrong(codex_home: Path, log_directory: Path) -> None:
    assert thread_ids(log_directory) == []


def test_the_folder_codex_home_names_is_searched_as_well_as_the_default_one(
    codex_home: Path, log_directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    write_file(codex_home / ROLLOUT, b"")
    write_file(elsewhere / OTHER_ROLLOUT, b"")
    monkeypatch.setenv("CODEX_HOME", str(elsewhere))

    found = codex_family.find_agent_sessions(log_directory)

    assert found.problems == []
    assert found.agent_sessions == [
        AgentSession(id=OTHER_THREAD, folder=elsewhere.resolve()),
        AgentSession(id=THREAD, folder=codex_home.resolve()),
    ]


def test_a_sessions_folder_that_is_a_symbolic_link_is_not_followed_and_is_reported(
    codex_home: Path, log_directory: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    write_file(elsewhere / "2026" / "11" / "16" / f"rollout-2026-11-16T09-35-00-{THREAD}.jsonl", b"")
    codex_home.mkdir()
    (codex_home / "sessions").symlink_to(elsewhere)

    found = codex_family.find_agent_sessions(log_directory)

    assert found.agent_sessions == []
    assert len(found.problems) == 1
    assert "symbolic link" in found.problems[0]


# ---------------------------------------------------------------------------
# Dating a thread


def test_a_record_inside_the_work_block_puts_the_thread_in_it(codex_home: Path) -> None:
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT - timedelta(hours=2)) + record_line(ENDED_AT))

    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


def test_records_only_before_the_work_block_leave_the_thread_out(codex_home: Path) -> None:
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT - timedelta(seconds=1)))

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


def test_a_record_in_any_rollout_file_of_the_thread_counts_and_another_threads_does_not(codex_home: Path) -> None:
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT - timedelta(days=1)))
    reverted_name = f"rollout-2026-11-16T09-50-00-{THREAD}_{ROLLOUT_AFTER_REVERT}.jsonl"
    write_file(codex_home / "archived_sessions" / reverted_name, record_line(STARTED_AT + timedelta(minutes=20)))
    write_file(codex_home / OTHER_ROLLOUT, record_line(STARTED_AT - timedelta(days=1)))

    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)
    assert not codex_family.has_record_inside(agent_session(codex_home, OTHER_THREAD), STARTED_AT, ENDED_AT)


def test_a_rollout_last_changed_before_the_work_block_is_not_opened(codex_home: Path) -> None:
    # The record claims a time inside the work block, but the file was last
    # changed before it began, so it cannot hold one: it is not read.
    write_file(
        codex_home / ROLLOUT,
        record_line(STARTED_AT + timedelta(minutes=1)),
        last_written_at=STARTED_AT - timedelta(minutes=1),
    )

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


def test_lines_that_are_not_records_with_a_zoned_time_are_passed_over(codex_home: Path) -> None:
    write_file(
        codex_home / ROLLOUT,
        b"not json\n"
        b'["a list"]\n'
        b'{"timestamp": 5}\n'
        b'{"timestamp": "2026-11-16T10:00:00"}\n'
        b'{"payload": {"timestamp": "2026-11-16T10:00:00.000Z"}}\n',
    )

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


def test_the_time_of_a_record_is_read_from_its_top_level_timestamp_in_utc() -> None:
    assert codex_family.record_time(b'{"timestamp": "2026-11-16T16:31:46.123Z"}') == datetime(
        2026, 11, 16, 16, 31, 46, 123000, tzinfo=UTC
    )
    assert codex_family.record_time(b'{"created_at": "2026-11-16T16:31:46Z"}') is None


# A compressed rollout (`.jsonl.zst`) cannot be read with the standard
# library, so its modification time, which Codex keeps when it compresses,
# has to say what it can.


def test_a_compressed_rollout_last_changed_before_the_work_block_leaves_the_thread_out(codex_home: Path) -> None:
    write_file(codex_home / (ROLLOUT + ".zst"), b"compressed", last_written_at=STARTED_AT - timedelta(days=8))

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


def test_a_compressed_rollout_last_changed_inside_the_work_block_puts_the_thread_in_it(codex_home: Path) -> None:
    write_file(codex_home / (ROLLOUT + ".zst"), b"compressed", last_written_at=STARTED_AT + timedelta(minutes=10))

    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


def test_a_compressed_rollout_last_changed_after_the_work_block_cannot_be_dated_and_says_so(codex_home: Path) -> None:
    write_file(codex_home / (ROLLOUT + ".zst"), b"compressed", last_written_at=ENDED_AT + timedelta(hours=3))

    with pytest.raises(OSError, match="compressed") as raised:
        codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)

    assert "plain again" in str(raised.value)


# ---------------------------------------------------------------------------
# Copying, and the copies for `goodall delete`


def test_a_copy_holds_the_threads_rollout_files_and_nothing_codex_keeps_for_every_thread(
    codex_home: Path, log_directory: Path
) -> None:
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT + timedelta(minutes=5)))
    reverted = f"archived_sessions/rollout-2026-11-16T09-50-00-{THREAD}_{ROLLOUT_AFTER_REVERT}.jsonl"
    write_file(codex_home / reverted, record_line(STARTED_AT + timedelta(minutes=20)))
    write_file(codex_home / OTHER_ROLLOUT, record_line(STARTED_AT + timedelta(minutes=5)))
    for shared_file in ["auth.json", "config.toml", "history.jsonl", "state_5.sqlite", "sessions/notes.txt"]:
        write_file(codex_home / shared_file, b"shared")

    copying = codex_family.copy_agent_session(agent_session(codex_home), log_directory, NOW)

    assert copying.skipped == []
    copied = []
    for path in sorted((log_directory / "codex").rglob("*")):
        if path.is_file():
            copied.append(str(path.relative_to(log_directory / "codex")))
    assert copied == [reverted, ROLLOUT]
    assert (log_directory / "codex" / ROLLOUT).read_bytes() == (codex_home / ROLLOUT).read_bytes()


def test_copies_are_found_again_laid_out_as_codexs_own(codex_home: Path, log_directory: Path) -> None:
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT + timedelta(minutes=5)))
    codex_family.copy_agent_session(agent_session(codex_home), log_directory, NOW)

    found = codex_family.find_copied_agent_sessions(log_directory)

    assert found.problems == []
    assert found.agent_sessions == [AgentSession(id=THREAD, folder=log_directory / "codex")]
    assert codex_family.has_record_inside(found.agent_sessions[0], STARTED_AT, ENDED_AT)


def test_the_copied_places_of_a_thread_include_earlier_copies_kept_aside_and_nothing_of_another(
    codex_home: Path, log_directory: Path
) -> None:
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT + timedelta(minutes=5)))
    write_file(codex_home / OTHER_ROLLOUT, record_line(STARTED_AT + timedelta(minutes=5)))
    codex_family.copy_agent_session(agent_session(codex_home), log_directory, NOW)
    codex_family.copy_agent_session(agent_session(codex_home, OTHER_THREAD), log_directory, NOW)
    # Something rewrote the rollout file, so the next copy keeps the earlier one aside.
    later = NOW + timedelta(hours=1)
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT + timedelta(minutes=7)), later)
    codex_family.copy_agent_session(agent_session(codex_home), log_directory, later)

    places = codex_family.copied_places(log_directory, THREAD)

    relative_places = []
    for place in places:
        relative_places.append(str(place.relative_to(log_directory)))
    assert relative_places == [f"codex/{ROLLOUT}", f"superseded-codex/20261116T113005.000000Z/{ROLLOUT}"]


def test_an_id_that_is_not_a_thread_id_has_no_copied_places(log_directory: Path) -> None:
    write_file(log_directory / "codex" / "sessions" / "rollout-2026-11-16T09-35-00-...jsonl", b"")

    assert codex_family.copied_places(log_directory, "..") == []

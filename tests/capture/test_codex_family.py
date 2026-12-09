"""Unit tests for goodall.capture.codex_family: finding Codex's threads, dating and copying them.

tests/capture/test_agent_session_copies.py drives the family through `goodall
start` and `goodall stop`, and tests/capture/test_delete_work_block.py through
`goodall delete`. These tests pin the family's own pieces. Every file is
synthetic; the layout and key names are those seen in the development
account on 2026-12-03 (docs/capture/source-applications.md).
"""

import gzip
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO

import pytest

from goodall.capture import codex_family
from goodall.capture.source_applications import AgentSession, reading_each_record_file_once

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


# A compressed rollout (`.jsonl.zst`) is read with the standard library's
# compression.zstd, which Python has from 3.14. Before that goodall has no
# evidence of what one holds, and its modification time can only rule it
# out, as it does for a plain file. Both cases are tested here on any
# Python: `standard_library_zstd` is replaced, with nothing for the first
# and with gzip standing in for zstd for the second.


@pytest.fixture
def without_zstd(monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall runs on a Python without compression.zstd, as on 3.12 and 3.13."""
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: None)


@pytest.fixture
def with_zstd_stand_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall runs on a Python with compression.zstd, played here by gzip, which every Python has."""
    stand_in = SimpleNamespace(
        ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"),
        ZstdError=gzip.BadGzipFile,
    )
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)


@pytest.mark.usefixtures("without_zstd")
def test_without_zstd_a_compressed_rollout_last_changed_before_the_work_block_leaves_the_thread_out(
    codex_home: Path,
) -> None:
    write_file(codex_home / (ROLLOUT + ".zst"), b"compressed", last_written_at=STARTED_AT - timedelta(days=8))

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("without_zstd")
@pytest.mark.parametrize("last_written_at", [STARTED_AT + timedelta(minutes=10), ENDED_AT + timedelta(hours=3)])
def test_without_zstd_a_compressed_rollout_last_changed_since_the_work_block_began_is_not_taken_on_its_time_alone(
    codex_home: Path, last_written_at: datetime
) -> None:
    # An old thread's compressed file that was restored from a backup during
    # the work block has a time inside it and nothing from inside it.
    write_file(codex_home / (ROLLOUT + ".zst"), b"compressed", last_written_at=last_written_at)

    with pytest.raises(OSError, match="cannot read a compressed file") as raised:
        codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)

    assert "has not copied it" in str(raised.value)
    assert "Codex still holds the file" in str(raised.value)


@pytest.mark.usefixtures("without_zstd")
def test_without_zstd_a_record_in_a_plain_rollout_settles_it_whatever_a_compressed_one_holds(codex_home: Path) -> None:
    # The compressed file sorts first, so it is looked at first.
    write_file(codex_home / "archived_sessions" / (Path(ROLLOUT).name + ".zst"), b"compressed", ENDED_AT)
    write_file(codex_home / ROLLOUT, record_line(STARTED_AT + timedelta(minutes=5)))

    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("without_zstd")
def test_without_zstd_a_compressed_copy_in_the_log_directory_is_no_evidence_and_no_problem(
    log_directory: Path,
) -> None:
    # A copy never becomes readable again, so saying "cannot tell" about
    # one would stop `goodall delete` for good.
    write_file(log_directory / "codex" / (ROLLOUT + ".zst"), b"compressed", last_written_at=ENDED_AT)

    [copied] = codex_family.find_copied_agent_sessions(log_directory).agent_sessions

    assert copied.is_copy
    assert not codex_family.has_record_inside(copied, STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_rollout_with_a_record_inside_the_work_block_puts_the_thread_in_it(
    codex_home: Path,
) -> None:
    contents = record_line(STARTED_AT - timedelta(days=1)) + record_line(STARTED_AT + timedelta(minutes=5))
    write_file(codex_home / (ROLLOUT + ".zst"), gzip.compress(contents), last_written_at=ENDED_AT)

    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_rollout_touched_inside_the_work_block_with_records_only_outside_it_is_left_out(
    codex_home: Path,
) -> None:
    # Restored from a backup during the work block: a time inside it, and
    # records only from a week before. Read, it settles the question.
    contents = record_line(STARTED_AT - timedelta(days=8))
    write_file(codex_home / (ROLLOUT + ".zst"), gzip.compress(contents), STARTED_AT + timedelta(minutes=10))

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_rollout_last_changed_before_the_work_block_is_not_opened(codex_home: Path) -> None:
    # The record claims a time inside the work block, but the file was last
    # changed before it began, so it cannot hold one, as for a plain file.
    contents = record_line(STARTED_AT + timedelta(minutes=1))
    write_file(codex_home / (ROLLOUT + ".zst"), gzip.compress(contents), STARTED_AT - timedelta(minutes=1))

    assert not codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("with_zstd_stand_in")
@pytest.mark.parametrize(
    "contents",
    [
        b"compressed",
        gzip.compress(record_line(STARTED_AT - timedelta(days=8)))[:-10],
    ],
    ids=["not compressed data", "cut short"],
)
def test_with_zstd_a_compressed_rollout_that_cannot_be_decompressed_keeps_the_safe_default(
    codex_home: Path, contents: bytes
) -> None:
    write_file(codex_home / (ROLLOUT + ".zst"), contents, last_written_at=STARTED_AT + timedelta(minutes=10))

    with pytest.raises(codex_family.CannotDateRollout, match="could not read") as raised:
        codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)

    assert "has not copied it" in str(raised.value)
    assert "Codex still holds the file" in str(raised.value)


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_record_read_before_the_compressed_data_breaks_off_still_counts(codex_home: Path) -> None:
    # Reading stops at the first record inside the work block, as it does
    # for a plain file, so what lies past it is never reached.
    contents = record_line(STARTED_AT + timedelta(minutes=5)) * 2000
    write_file(codex_home / (ROLLOUT + ".zst"), gzip.compress(contents)[:-10], last_written_at=ENDED_AT)

    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_copy_in_the_log_directory_is_dated_by_its_records(log_directory: Path) -> None:
    contents = record_line(STARTED_AT + timedelta(minutes=5))
    write_file(log_directory / "codex" / (ROLLOUT + ".zst"), gzip.compress(contents), last_written_at=ENDED_AT)

    [copied] = codex_family.find_copied_agent_sessions(log_directory).agent_sessions

    assert codex_family.has_record_inside(copied, STARTED_AT, ENDED_AT)
    assert not codex_family.has_record_inside(copied, STARTED_AT + timedelta(days=1), ENDED_AT + timedelta(days=1))


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_copy_that_cannot_be_decompressed_is_passed_over_without_a_problem(
    log_directory: Path,
) -> None:
    # A copy never changes, so "cannot tell" about one would stop `goodall delete` for good.
    write_file(log_directory / "codex" / (ROLLOUT + ".zst"), b"compressed", last_written_at=ENDED_AT)

    [copied] = codex_family.find_copied_agent_sessions(log_directory).agent_sessions

    assert not codex_family.has_record_inside(copied, STARTED_AT, ENDED_AT)


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_reading_each_record_file_once_decompresses_a_compressed_rollout_once(
    codex_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    contents = record_line(STARTED_AT + timedelta(minutes=5))
    write_file(codex_home / (ROLLOUT + ".zst"), gzip.compress(contents), last_written_at=ENDED_AT)
    opened = []
    stand_in = codex_family.standard_library_zstd()
    assert stand_in is not None
    open_compressed = stand_in.ZstdFile

    def counting_zstd_file(raw: BinaryIO) -> object:
        opened.append(raw)
        return open_compressed(raw)

    monkeypatch.setattr(stand_in, "ZstdFile", counting_zstd_file)

    with reading_each_record_file_once():
        assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)
        assert not codex_family.has_record_inside(
            agent_session(codex_home), STARTED_AT + timedelta(days=1), ENDED_AT + timedelta(days=1)
        )

    assert len(opened) == 1


def test_with_the_real_zstd_a_compressed_rollout_is_dated_by_its_records(codex_home: Path) -> None:
    # Runs only on a Python that has compression.zstd (3.14 and later).
    zstd = pytest.importorskip("compression.zstd")
    inside = record_line(STARTED_AT + timedelta(minutes=5))
    outside = record_line(STARTED_AT - timedelta(days=8))
    write_file(codex_home / (ROLLOUT + ".zst"), zstd.compress(inside), last_written_at=ENDED_AT)
    write_file(codex_home / (OTHER_ROLLOUT + ".zst"), zstd.compress(outside), last_written_at=ENDED_AT)

    assert codex_family.standard_library_zstd() is zstd
    assert codex_family.has_record_inside(agent_session(codex_home), STARTED_AT, ENDED_AT)
    assert not codex_family.has_record_inside(agent_session(codex_home, OTHER_THREAD), STARTED_AT, ENDED_AT)


def test_with_the_real_zstd_a_compressed_rollout_that_is_empty_or_cut_short_keeps_the_safe_default(
    codex_home: Path,
) -> None:
    # Runs only on a Python that has compression.zstd (3.14 and later).
    zstd = pytest.importorskip("compression.zstd")
    write_file(codex_home / (ROLLOUT + ".zst"), b"", last_written_at=ENDED_AT)
    cut_short = zstd.compress(record_line(STARTED_AT - timedelta(days=8)) * 50)[:-4]
    write_file(codex_home / (OTHER_ROLLOUT + ".zst"), cut_short, last_written_at=ENDED_AT)

    for thread in [THREAD, OTHER_THREAD]:
        with pytest.raises(codex_family.CannotDateRollout, match="could not read"):
            codex_family.has_record_inside(agent_session(codex_home, thread), STARTED_AT, ENDED_AT)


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
    assert found.agent_sessions == [AgentSession(id=THREAD, folder=log_directory / "codex", is_copy=True)]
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


# ---------------------------------------------------------------------------
# Review findings on the first version (lukert33/goodall pull request 140)


def test_a_codex_home_naming_a_user_that_does_not_exist_is_passed_over(
    codex_home: Path, log_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_file(codex_home / ROLLOUT, b"")
    monkeypatch.setenv("CODEX_HOME", "~no-such-user-of-this-mac/codex")

    assert thread_ids(log_directory) == [THREAD]


def test_a_codex_home_that_is_a_loop_of_symbolic_links_is_reported_and_the_default_is_still_searched(
    codex_home: Path, log_directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_file(codex_home / ROLLOUT, b"")
    (tmp_path / "one").symlink_to(tmp_path / "two")
    (tmp_path / "two").symlink_to(tmp_path / "one")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "one"))

    found = codex_family.find_agent_sessions(log_directory)

    assert found.agent_sessions == [AgentSession(id=THREAD, folder=codex_home.resolve())]
    [problem] = found.problems
    assert str(tmp_path / "one") in problem


def test_a_thread_kept_in_two_codex_folders_is_copied_from_the_one_changed_last_every_time(
    codex_home: Path, log_directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A person moved Codex's folder and went on in the new one: the old
    # folder still holds the thread as it was.
    named_home = tmp_path / "named"
    monkeypatch.setenv("CODEX_HOME", str(named_home))
    older = record_line(STARTED_AT + timedelta(minutes=5))
    newer = record_line(STARTED_AT + timedelta(minutes=6)) + record_line(STARTED_AT + timedelta(minutes=9))
    write_file(named_home / ROLLOUT, older, STARTED_AT + timedelta(minutes=5))
    write_file(codex_home / ROLLOUT, newer, STARTED_AT + timedelta(minutes=9))

    for _ in range(3):
        found = codex_family.find_agent_sessions(log_directory)
        assert found.problems == []
        assert found.agent_sessions == [AgentSession(id=THREAD, folder=codex_home.resolve())]
        for found_session in found.agent_sessions:
            codex_family.copy_agent_session(found_session, log_directory, NOW)

    assert (log_directory / "codex" / ROLLOUT).read_bytes() == newer
    assert not (log_directory / "superseded-codex").exists()


def test_a_rollout_with_a_second_name_elsewhere_is_not_copied_and_is_noted(
    codex_home: Path, log_directory: Path
) -> None:
    # A hard link could give Codex's sign-in file a rollout file's name.
    write_file(codex_home / "auth.json", b"synthetic sign-in")
    (codex_home / ROLLOUT).parent.mkdir(parents=True)
    os.link(codex_home / "auth.json", codex_home / ROLLOUT)

    copying = codex_family.copy_agent_session(agent_session(codex_home), log_directory, NOW)

    assert not (log_directory / "codex").exists()
    [note] = copying.skipped
    assert "more than one name" in note


def test_a_rollout_that_moved_between_being_listed_and_being_copied_is_noted_so_goodall_tries_again(
    codex_home: Path, log_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Codex moves a file when a thread is archived, and renames it when it compresses it.
    monkeypatch.setattr(codex_family, "rollouts_of", lambda agent_session: [Path(ROLLOUT)])

    copying = codex_family.copy_agent_session(agent_session(codex_home), log_directory, NOW)

    [note] = copying.skipped
    assert "moved them while goodall was copying" in note


# ---------------------------------------------------------------------------
# Looking at every thread (goodall-fs9.42)


def test_looking_at_every_thread_lists_codexs_folders_once_not_once_per_thread(
    codex_home: Path, log_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(5):
        thread = f"019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f{number:02d}"
        write_file(codex_home / f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{thread}.jsonl", b"")
    listings = []
    real_list_rollouts = codex_family.list_rollouts

    def counting_list_rollouts(folder: Path) -> tuple[dict[str, list[Path]], list[str]]:
        listings.append(folder)
        return real_list_rollouts(folder)

    monkeypatch.setattr(codex_family, "list_rollouts", counting_list_rollouts)

    found = codex_family.find_agent_sessions(log_directory)
    for found_session in found.agent_sessions:
        codex_family.has_record_inside(found_session, STARTED_AT, ENDED_AT)
        codex_family.copy_agent_session(found_session, log_directory, NOW)

    assert len(found.agent_sessions) == 5
    assert len(listings) == 1


def test_looking_at_five_thousand_threads_none_in_the_work_block_takes_under_two_seconds(
    codex_home: Path, log_directory: Path
) -> None:
    folder = codex_home / "sessions/2026/11/01"
    folder.mkdir(parents=True)
    before_the_work_block = (STARTED_AT - timedelta(days=5)).timestamp()
    for number in range(5000):
        thread = f"019ae5b2-7c41-7d83-9f0a-{number:012d}"
        rollout = folder / f"rollout-2026-11-01T09-35-00-{thread}.jsonl"
        rollout.write_bytes(b"")
        os.utime(rollout, (before_the_work_block, before_the_work_block))

    started = time.monotonic()
    found = codex_family.find_agent_sessions(log_directory)
    inside = []
    for found_session in found.agent_sessions:
        if codex_family.has_record_inside(found_session, STARTED_AT, ENDED_AT):
            inside.append(found_session)
    seconds = time.monotonic() - started

    assert len(found.agent_sessions) == 5000
    assert inside == []
    assert seconds < 2

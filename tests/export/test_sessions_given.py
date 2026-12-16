"""Tests of goodall.export.sessions_given: the log directory's record of which sessions' words were given, and when.

The log directory is a folder inside `tmp_path`.
"""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from goodall.export import sessions_given

GIVEN_AT = datetime(2026, 12, 16, 10, 0, 0, tzinfo=UTC)
CLAUDE_SESSION = "0f3a9c2e-1b4d-4e6f-8a7b-9c0d1e2f3a4b"
CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"


def test_sessions_given_are_written_and_read_back_with_when_they_were_given(tmp_path: Path) -> None:
    sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION), ("codex", CODEX_THREAD)], GIVEN_AT)

    read = sessions_given.read_sessions_given(tmp_path)

    assert read.problems == []
    assert read.sessions == [
        sessions_given.SessionGiven("claude", CLAUDE_SESSION, GIVEN_AT),
        sessions_given.SessionGiven("codex", CODEX_THREAD, GIVEN_AT),
    ]


def test_a_later_request_adds_to_the_record_and_never_rewrites_what_is_there(tmp_path: Path) -> None:
    sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION)], GIVEN_AT)
    before = sessions_given.sessions_given_file(tmp_path).read_bytes()
    later = GIVEN_AT + timedelta(days=1)

    sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION)], later)

    after = sessions_given.sessions_given_file(tmp_path).read_bytes()
    assert after.startswith(before)
    given_at = []
    for session in sessions_given.read_sessions_given(tmp_path).sessions:
        given_at.append(session.given_at)
    assert given_at == [GIVEN_AT, later]


def test_each_line_carries_the_version_of_its_shape_and_a_time_in_utc(tmp_path: Path) -> None:
    in_new_york = GIVEN_AT.astimezone(timezone(timedelta(hours=-5)))
    sessions_given.record_sessions_given(tmp_path, [("antigravity", "7d1c3b0e")], in_new_york)

    [line] = sessions_given.sessions_given_file(tmp_path).read_text(encoding="utf-8").splitlines()

    assert json.loads(line) == {
        "version": sessions_given.SESSIONS_GIVEN_VERSION,
        "app_family": "antigravity",
        "session_id": "7d1c3b0e",
        "given_at": "2026-12-16T10:00:00.000000Z",
    }


def test_no_record_yet_reads_as_no_sessions_given(tmp_path: Path) -> None:
    read = sessions_given.read_sessions_given(tmp_path)

    assert read.sessions == []
    assert read.problems == []


def test_a_line_of_a_newer_version_than_this_goodall_knows_is_refused_with_what_to_do(tmp_path: Path) -> None:
    sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION)], GIVEN_AT)
    newer = {
        "version": sessions_given.SESSIONS_GIVEN_VERSION + 1,
        "app_family": "claude",
        "session_id": "x",
        "given_at": "2026-12-17T10:00:00.000000Z",
    }
    with sessions_given.sessions_given_file(tmp_path).open("a", encoding="utf-8") as file:
        file.write(json.dumps(newer) + "\n")

    with pytest.raises(sessions_given.SessionsGivenTooNew, match="update goodall"):
        sessions_given.read_sessions_given(tmp_path)


def test_a_line_that_cannot_be_read_is_a_problem_and_the_rest_are_still_read(tmp_path: Path) -> None:
    sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION)], GIVEN_AT)
    with sessions_given.sessions_given_file(tmp_path).open("a", encoding="utf-8") as file:
        file.write("not json\n")
        file.write(json.dumps({"version": 1, "app_family": "codex"}) + "\n")
        never_written = {"version": 0, "app_family": "codex", "session_id": "x", "given_at": "2026-12-16T10:00:00Z"}
        file.write(json.dumps(never_written) + "\n")
        not_a_number = {"version": True, "app_family": "codex", "session_id": "x", "given_at": "2026-12-16T10:00:00Z"}
        file.write(json.dumps(not_a_number) + "\n")
        no_zone = {"version": 1, "app_family": "codex", "session_id": "x", "given_at": "2026-12-16T10:00:00"}
        file.write(json.dumps(no_zone) + "\n")

    read = sessions_given.read_sessions_given(tmp_path)

    assert read.sessions == [sessions_given.SessionGiven("claude", CLAUDE_SESSION, GIVEN_AT)]
    assert len(read.problems) == 5
    for problem in read.problems:
        assert "line" in problem


def test_an_app_family_goodall_does_not_know_is_refused_before_anything_is_written(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION), ("cowork", "x")], GIVEN_AT)

    assert not sessions_given.sessions_given_file(tmp_path).exists()


def test_a_time_with_no_zone_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        sessions_given.record_sessions_given(tmp_path, [("claude", CLAUDE_SESSION)], datetime(2026, 12, 16, 10, 0))

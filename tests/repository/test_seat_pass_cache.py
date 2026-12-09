"""Tests for the one-pass cache of `bd show` and `bd ready` (goodall-fogy).

A factory pass reads each seat's record and queue about ten times. Inside `seat.reading_once()` the
same read is answered from memory, and any other `bd` command (a write) empties the memory, so a seat
changed during the pass is read fresh afterwards. Outside it, nothing is remembered.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "tools"))
import seat  # noqa: E402


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The `bd` commands that really ran, each answered with how many times it has run."""
    started: list[list[str]] = []

    def fake_run(arguments: list[str]) -> tuple[bool, str, str]:
        started.append(arguments)
        return True, f"answer {len(started)}", ""

    monkeypatch.setattr(seat, "run_bd_process", fake_run)
    return started


def test_the_same_read_is_made_once_inside_a_pass(started: list[list[str]]) -> None:
    with seat.reading_once():
        first = seat.run_bd(["show", "goodall-seat-capture", "--json"])
        second = seat.run_bd(["show", "goodall-seat-capture", "--json"])

    assert first == second
    assert len(started) == 1


def test_nothing_is_remembered_outside_a_pass(started: list[list[str]]) -> None:
    seat.run_bd(["show", "goodall-seat-capture", "--json"])
    seat.run_bd(["show", "goodall-seat-capture", "--json"])

    assert len(started) == 2


def test_a_write_makes_the_next_read_fresh(started: list[list[str]]) -> None:
    with seat.reading_once():
        before = seat.run_bd(["show", "goodall-seat-capture", "--json"])
        seat.run_bd(["update", "goodall-seat-capture", "--set-metadata", "a=b"])
        after = seat.run_bd(["show", "goodall-seat-capture", "--json"])

    assert before != after
    assert len(started) == 3


def test_a_failed_read_is_not_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = [(False, "", "not found"), (True, "[]", "")]
    monkeypatch.setattr(seat, "run_bd_process", lambda arguments: answers.pop(0))

    with seat.reading_once():
        first = seat.run_bd(["show", "goodall-seat-capture", "--json"])
        second = seat.run_bd(["show", "goodall-seat-capture", "--json"])

    assert first[0] is False
    assert second[0] is True


def test_the_memory_is_gone_after_the_pass(started: list[list[str]]) -> None:
    with seat.reading_once():
        seat.run_bd(["show", "goodall-seat-capture", "--json"])
    seat.run_bd(["show", "goodall-seat-capture", "--json"])

    assert len(started) == 2


def test_a_metadata_write_updates_the_remembered_record_without_reading_again(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[list[str]] = []

    def fake_run(arguments: list[str]) -> tuple[bool, str, str]:
        started.append(arguments)
        return True, '[{"id": "goodall-seat-capture", "metadata": {"a": "1"}}]', ""

    monkeypatch.setattr(seat, "run_bd_process", fake_run)

    with seat.reading_once():
        seat.run_bd(["show", "goodall-seat-capture", "--json"])
        seat.run_bd(["update", "goodall-seat-capture", "--set-metadata", "b=2"])
        succeeded, output, _complaint = seat.run_bd(["show", "goodall-seat-capture", "--json"])

    assert succeeded
    assert '"b": "2"' in output
    assert '"a": "1"' in output
    assert [call[0] for call in started] == ["show", "update"]

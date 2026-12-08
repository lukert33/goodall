"""Tests for the reader that keeps the factory's views answering while Beads is slow (goodall-g6t.2).

A view draws from the last good read and asks for the next one in the background, so these tests
drive the refresher with a read function of their own: one that waits on an event, one that fails.
"""

from __future__ import annotations

import sys
import threading
import time

from factory_workspace import FACTORY_COMMAND

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_refresher  # noqa: E402


class ReadProblem(Exception):
    pass


def reads_from(answers: list[str | None]) -> factory_refresher.Refresher[str]:
    """A refresher whose reads give these answers in turn; None is a read that fails."""

    def read() -> str:
        answer = answers.pop(0)
        if answer is None:
            raise ReadProblem("Beads could not answer.")
        return answer

    return factory_refresher.Refresher(read, (ReadProblem,))


def read_once(refresher: factory_refresher.Refresher[str]) -> None:
    reads_before = refresher.latest().reads_finished
    refresher.read_in_background()
    assert refresher.wait_for_a_read_after(reads_before, timeout_seconds=5)


def test_asking_for_a_read_returns_at_once_and_the_value_arrives_when_it_ends() -> None:
    may_finish = threading.Event()

    def read() -> str:
        may_finish.wait(timeout=10)
        return "the value"

    refresher = factory_refresher.Refresher(read, (ReadProblem,))
    started = time.monotonic()
    refresher.read_in_background()
    assert time.monotonic() - started < 0.1
    assert refresher.latest().value is None

    may_finish.set()
    assert refresher.wait_for_a_read_after(0, timeout_seconds=5)
    assert refresher.latest().value == "the value"
    assert refresher.latest().reads_finished == 1


def test_a_failed_read_keeps_the_last_good_value_and_says_why() -> None:
    refresher = reads_from(["the value", None])

    read_once(refresher)
    read_once(refresher)

    latest = refresher.latest()
    assert latest.value == "the value"
    assert latest.failure == "Beads could not answer."
    assert latest.failed_at is not None and latest.read_at is not None
    assert latest.failed_at >= latest.read_at


def test_a_read_that_succeeds_clears_the_last_failure() -> None:
    refresher = reads_from([None, "the value"])

    read_once(refresher)
    assert refresher.latest().failure == "Beads could not answer."
    read_once(refresher)

    assert refresher.latest().failure == ""


def test_a_second_request_while_a_read_runs_starts_no_second_read() -> None:
    may_finish = threading.Event()
    reads: list[int] = []

    def read() -> int:
        reads.append(1)
        may_finish.wait(timeout=10)
        return len(reads)

    refresher = factory_refresher.Refresher(read, (ReadProblem,))
    assert refresher.read_in_background()
    assert not refresher.read_in_background()
    may_finish.set()
    refresher.wait_for_a_read_after(0, timeout_seconds=5)

    assert reads == [1]


def test_an_unexpected_error_in_a_read_is_kept_as_a_failure_and_the_view_goes_on() -> None:
    def read() -> str:
        raise KeyError("surprise")

    refresher = factory_refresher.Refresher(read, (ReadProblem,))
    refresher.read_in_background()
    assert refresher.wait_for_a_read_after(0, timeout_seconds=5)

    assert "KeyError" in refresher.latest().failure

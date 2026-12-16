"""Tests of the written-out lengths of time in goodall's sentences (goodall-naov)."""

from datetime import timedelta

import pytest

from goodall.core.durations import counted, written_out, written_out_seconds


@pytest.mark.parametrize(
    ("seconds", "words"),
    [
        (1, "1 second"),
        (30, "30 seconds"),
        (60, "1 minute"),
        (125, "2 minutes and 5 seconds"),
        (3600, "1 hour"),
        (3630, "1 hour and 30 seconds"),
        (3665, "1 hour, 1 minute and 5 seconds"),
        (7500, "2 hours and 5 minutes"),
    ],
)
def test_a_length_of_time_is_written_out_to_the_second(seconds: int, words: str) -> None:
    assert written_out(timedelta(seconds=seconds)) == words


def test_no_time_at_all_is_zero_seconds() -> None:
    assert written_out(timedelta(0)) == "0 seconds"


def test_seconds_are_rounded_to_the_nearest_whole_second() -> None:
    assert written_out(timedelta(seconds=29.6)) == "30 seconds"


def test_a_count_is_made_plural_unless_it_is_one() -> None:
    assert counted(1, "minute") == "1 minute"
    assert counted(0, "minute") == "0 minutes"
    assert counted(5, "minute") == "5 minutes"


def test_a_timeout_in_seconds_may_be_a_fraction() -> None:
    assert written_out_seconds(10.0) == "10 seconds"
    assert written_out_seconds(1) == "1 second"
    assert written_out_seconds(0.5) == "0.5 seconds"

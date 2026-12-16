"""Unit tests for goodall.core.durations, which writes a length of time out in words for a sentence.

The outside-in tests in tests/capture/test_work_blocks.py and
tests/capture/test_check_time_limit.py prove that goodall's sentences use
these words; these pin down the words themselves.
"""

from datetime import timedelta

import pytest

from goodall.core.durations import (
    counted,
    describe_seconds,
    describe_time,
    written_out,
    written_out_seconds,
)


def test_a_time_in_a_sentence_is_written_out_in_words() -> None:
    # The owner, 2026-12-16: in sentences, write out "minutes" and "hours";
    # abbreviations are for labels, such as a timeline row's "(10 min)".
    assert describe_time(timedelta(minutes=1)) == "1 minute"
    assert describe_time(timedelta(minutes=24, seconds=50)) == "24 minutes"
    assert describe_time(timedelta(hours=1)) == "1 hour"
    assert describe_time(timedelta(hours=2)) == "2 hours"
    assert describe_time(timedelta(hours=1, minutes=1)) == "1 hour and 1 minute"
    assert describe_time(timedelta(hours=2, minutes=5)) == "2 hours and 5 minutes"


def test_a_time_under_a_minute_is_under_a_minute_not_zero_minutes() -> None:
    assert describe_time(timedelta(0)) == "under a minute"
    assert describe_time(timedelta(seconds=59)) == "under a minute"


def test_a_number_of_seconds_is_written_out_singular_or_plural() -> None:
    assert describe_seconds(1) == "1 second"
    assert describe_seconds(5) == "5 seconds"
    assert describe_seconds(5.0) == "5 seconds"
    assert describe_seconds(0.5) == "0.5 seconds"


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

"""Tests of what goodall insights gives and how it fits the limit (goodall.analysis.insights_words).

These are the defaults the analysis seat took for the owner on goodall-4ev6.12:
only turns stamped inside the chosen days; sessions newest first, each
whole while it fits; a cut inside the newest session only when it alone
does not fit; and every session and day the cut left out, named.
"""

import json
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest

from goodall.analysis import insights_words
from goodall.analysis.insights_words import (
    CHARACTERS,
    UTF8_BYTES,
    InsightsWords,
    Limit,
    SessionToGive,
    cut_to_fit,
    document_of,
    redacted,
    size_of,
    text_of,
    turns_inside,
)
from goodall.attribution.session_words import TURN_PROMPT, TURN_REPLY, TURN_TOOL_CALL, SessionWords, Turn
from goodall.capture.backfill_inventory import Selection
from goodall.export.redaction import Redactor

DAY_ONE = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def utc_local_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def session(session_id: str, day: int, words: int = 1, project: str | None = "~/work/garden") -> SessionToGive:
    """A Claude session on December `day`, with `words` prompts of a made-up sentence, an hour apart."""
    turns = []
    for number in range(words):
        at = DAY_ONE + timedelta(days=day - 1, hours=number)
        turns.append(Turn(at, TURN_PROMPT, text=f"Example prompt number {number} about the garden."))
    return SessionToGive("claude", "Claude Code", session_id, project, turns)


def empty_words(sessions: list[SessionToGive]) -> InsightsWords:
    return InsightsWords(
        first_day=date(2026, 12, 1),
        last_day=date(2026, 12, 7),
        asking_app=None,
        sessions=sessions,
        left_out={},
        problems=[],
    )


def test_only_turns_stamped_inside_the_days_are_kept_and_the_rest_counted() -> None:
    words = SessionWords("claude", "s1")
    words.turns = [
        Turn(datetime(2026, 11, 30, 23, 0, tzinfo=UTC), TURN_PROMPT, text="Before the range."),
        Turn(datetime(2026, 12, 1, 9, 0, tzinfo=UTC), TURN_PROMPT, text="Inside the range."),
        Turn(datetime(2026, 12, 8, 0, 0, tzinfo=UTC), TURN_REPLY, text="After the range."),
    ]
    selection = Selection(started_at=datetime(2026, 12, 1, tzinfo=UTC), ended_before=datetime(2026, 12, 8, tzinfo=UTC))

    kept, outside = turns_inside(words, selection)

    assert [turn.text for turn in kept] == ["Inside the range."]
    assert outside == 2


def test_the_shared_redaction_policy_runs_over_every_prompt_and_reply_and_the_project() -> None:
    to_give = SessionToGive(
        "claude",
        "Claude Code",
        "s1",
        "~/work/Zebra Mills",
        [
            Turn(DAY_ONE, TURN_PROMPT, text="Write to ada@example.com about Zebra Mills."),
            Turn(DAY_ONE, TURN_TOOL_CALL, tool="Bash"),
        ],
    )

    given = redacted(to_give, Redactor(["Zebra Mills"]))

    assert given.turns[0].text is not None
    assert "ada@example.com" not in given.turns[0].text
    assert "Zebra Mills" not in given.turns[0].text
    assert given.project is not None and "Zebra Mills" not in given.project
    assert given.turns[1].tool == "Bash"


def test_claude_code_is_measured_in_characters_and_everything_else_in_utf8_bytes() -> None:
    assert size_of("é" * 10, Limit(100, CHARACTERS)) == 10
    assert size_of("é" * 10, Limit(100, UTF8_BYTES)) == 20


def test_sessions_are_given_newest_first_and_whole_while_they_fit() -> None:
    sessions = [session("newest", 5, words=8), session("middle", 3, words=8), session("oldest", 1, words=8)]
    whole = empty_words(sessions)
    # One character short of all three: the oldest goes, and its notice is shorter than it was.
    limit = Limit(size_of(text_of(whole), Limit(0, CHARACTERS)) - 1, CHARACTERS)

    fitted = cut_to_fit(whole, limit, text_of)

    assert [given.session_id for given in fitted.sessions] == ["newest", "middle"]
    assert fitted.cut is not None
    assert [left.session_id for left in fitted.cut.sessions_left_out] == ["oldest"]
    assert size_of(text_of(fitted), limit) <= limit.size


def test_what_the_cut_left_out_is_named_by_session_and_day() -> None:
    sessions = [session("newest", 5, words=3), session("oldest", 1, words=20)]
    limit = Limit(1500, CHARACTERS)

    fitted = cut_to_fit(empty_words(sessions), limit, text_of)
    text = text_of(fitted)

    assert "oldest" in text
    assert "2026-12-01" in text
    assert fitted.cut is not None
    assert fitted.cut.days_left_out() == [date(2026, 12, 1)]


def test_a_newest_session_too_big_alone_gives_its_newest_turns_and_says_it_was_cut() -> None:
    sessions = [session("huge", 5, words=200), session("older", 2, words=2)]
    limit = Limit(3000, UTF8_BYTES)

    fitted = cut_to_fit(empty_words(sessions), limit, text_of)

    assert len(fitted.sessions) == 1
    given = fitted.sessions[0]
    assert given.session_id == "huge"
    assert 0 < len(given.turns) < 200
    assert given.turns[-1].text == "Example prompt number 199 about the garden."
    assert fitted.cut is not None
    assert fitted.cut.cut_inside is not None
    assert fitted.cut.cut_inside.turns_left_out == 200 - len(given.turns)
    assert size_of(text_of(fitted), limit) <= limit.size


def test_nothing_cut_means_no_cut_notice() -> None:
    fitted = cut_to_fit(empty_words([session("only", 1)]), Limit(25000, CHARACTERS), text_of)

    assert fitted.cut is None
    assert "cut" not in text_of(fitted).lower()


def test_the_json_limit_is_measured_on_the_json_printed() -> None:
    sessions = [session("newest", 5, words=5), session("oldest", 1, words=5)]
    limit = Limit(1800, UTF8_BYTES)

    fitted = cut_to_fit(empty_words(sessions), limit, insights_words.json_text_of)

    assert size_of(insights_words.json_text_of(fitted), limit) <= limit.size
    document = json.loads(insights_words.json_text_of(fitted))
    assert document == document_of(fitted)


def test_the_json_document_has_the_promised_keys() -> None:
    fitted = cut_to_fit(empty_words([session("only", 1)]), Limit(25000, CHARACTERS), text_of)

    document = document_of(fitted)

    assert set(document) == {
        "insights_version",
        "outcome",
        "first_day",
        "last_day",
        "asking_app",
        "sessions",
        "left_out",
        "cut",
        "problems",
        "problems_not_shown",
        "redaction_policy_version",
        "session_words_rules_version",
    }
    assert document["insights_version"] == 1
    assert document["outcome"] == "given"
    sessions = document["sessions"]
    assert isinstance(sessions, list)
    given = sessions[0]
    assert set(given) == {"app_family", "session_id", "project", "turns"}
    assert set(given["turns"][0]) == {"at", "kind", "text", "tool"}
    assert given["turns"][0]["at"] == "2026-12-01T00:00:00Z"


def many_sessions(count: int) -> list[SessionToGive]:
    sessions = []
    for number in range(count):
        sessions.append(session(f"{number:08d}-0000-4000-8000-000000000000", 1 + number % 7, words=2))
    return sessions


def test_hundreds_of_sessions_still_give_the_newest_and_count_the_rest_within_the_limit() -> None:
    limit = Limit(8000, UTF8_BYTES)

    fitted = cut_to_fit(empty_words(many_sessions(400)), limit, text_of)

    assert len(fitted.sessions) > 0
    assert size_of(text_of(fitted), limit) <= limit.size
    assert fitted.cut is not None
    assert f"Sessions left out ({400 - len(fitted.sessions)})" in text_of(fitted)


def test_many_problems_never_push_the_output_past_the_limit() -> None:
    limit = Limit(8000, UTF8_BYTES)
    words = empty_words([session("only", 1)])
    for number in range(200):
        words.problems.append(f"The made-up transcript number {number} could not be read for an example reason.")

    for render in (text_of, insights_words.json_text_of):
        fitted = cut_to_fit(words, limit, render)
        assert size_of(render(fitted), limit) <= limit.size
        assert [given.session_id for given in fitted.sessions] == ["only"]


def test_a_newest_turn_larger_than_the_limit_gives_its_beginning_and_says_it_was_cut() -> None:
    huge = SessionToGive("claude", "Claude Code", "huge", None, [Turn(DAY_ONE, TURN_PROMPT, text="word " * 3000)])
    limit = Limit(8000, UTF8_BYTES)

    fitted = cut_to_fit(empty_words([huge, session("older", 1)]), limit, text_of)
    text = text_of(fitted)

    assert len(fitted.sessions) == 1
    given_text = fitted.sessions[0].turns[0].text
    assert given_text is not None and given_text.startswith("word word")
    assert insights_words.TURN_CUT_MARK in given_text
    assert size_of(text, limit) <= limit.size
    assert "older" in text


def test_tool_names_pass_through_redaction_too() -> None:
    to_give = SessionToGive(
        "antigravity", "Antigravity", "s1", None, [Turn(DAY_ONE, TURN_TOOL_CALL, tool="mcp__Zebra Mills__query")]
    )

    given = redacted(to_give, Redactor(["Zebra Mills"]))

    assert given.turns[0].tool is not None and "Zebra Mills" not in given.turns[0].tool


def test_a_lone_surrogate_is_measured_and_printed_without_an_error() -> None:
    assert size_of("a\ud800b", Limit(10, UTF8_BYTES)) == 3


def test_the_text_header_says_transcript_of_one_session_and_transcripts_of_more() -> None:
    one = text_of(empty_words([session("only", 1)]))
    two = text_of(empty_words([session("first", 1), session("second", 2)]))

    assert one.startswith("Transcript of 1 session from 2026-12-01 to 2026-12-07")
    assert two.startswith("Transcripts of 2 sessions from 2026-12-01 to 2026-12-07")

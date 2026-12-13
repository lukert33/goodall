"""Tests of the numbers behind the activity page (goodall.attribution.activity_summary).

Every application, window title and time here is made up.
"""

from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Any

from goodall.attribution import activity_summary
from goodall.attribution.activity_summary import Span, WorkBlockSpan
from goodall.attribution.timeline_entries import (
    IN_LOG_DIRECTORY,
    KIND_ENTRY,
    KIND_MESSAGE_TEXT,
    KIND_TOOL_CALL,
    KIND_TOOL_RESULT,
    SOURCE_ANTIGRAVITY,
    SOURCE_CLAUDE,
    RawRecordPointer,
    TimelineEntry,
)

NINE = datetime(2026, 12, 7, 9, 0, 0, tzinfo=UTC)


def window_event(event_id: int, started_at: datetime, seconds: float, app: str, title: str) -> dict[str, Any]:
    return {
        "id": event_id,
        "timestamp": started_at.isoformat(),
        "duration": seconds,
        "data": {"app": app, "title": title},
    }


def afk_event(event_id: int, started_at: datetime, seconds: float, status: str) -> dict[str, Any]:
    return {"id": event_id, "timestamp": started_at.isoformat(), "duration": seconds, "data": {"status": status}}


def window_bucket(events: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": "aw-watcher-window_example-mac", "type": "currentwindow", "hostname": "example-mac", "events": events}


def afk_bucket(events: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": "aw-watcher-afk_example-mac", "type": "afkstatus", "hostname": "example-mac", "events": events}


def test_time_by_application_leaves_out_the_time_away_and_sets_it_apart_as_idle() -> None:
    watched = activity_summary.watched_time_from(
        [
            window_bucket(
                [
                    window_event(1, NINE, 3600, "Xcode", "Planner.swift"),
                    window_event(2, NINE + timedelta(hours=1), 1800, "Safari", "Tomato varieties"),
                ]
            ),
            # Away for the last twenty minutes of the first hour.
            afk_bucket([afk_event(1, NINE + timedelta(minutes=40), 1200, "afk"), afk_event(2, NINE, 2400, "not-afk")]),
        ]
    )

    rows, idle = activity_summary.application_days(watched, [], UTC)

    assert [(row.day, row.application, row.seconds) for row in rows] == [
        (date(2026, 12, 7), "Xcode", 2400.0),
        (date(2026, 12, 7), "Safari", 1800.0),
    ]
    assert [(idle_day.day, idle_day.seconds) for idle_day in idle] == [(date(2026, 12, 7), 1200.0)]


def test_an_event_in_two_copies_is_counted_once_at_its_longest() -> None:
    shorter = window_bucket([window_event(7, NINE, 600, "Xcode", "Planner.swift")])
    longer = window_bucket([window_event(7, NINE, 900, "Xcode", "Planner.swift")])

    watched = activity_summary.watched_time_from([shorter, longer])

    assert len(watched.focus) == 1
    assert (watched.focus[0].ended_at - watched.focus[0].started_at).total_seconds() == 900


def test_a_window_left_in_front_overnight_counts_toward_each_day_in_local_time() -> None:
    one_hour_ahead = timezone(timedelta(hours=1))
    # 22:30 UTC is 23:30 in the zone, so thirty minutes fall on the 7th and ninety on the 8th.
    started_at = datetime(2026, 12, 7, 22, 30, 0, tzinfo=UTC)
    watched = activity_summary.watched_time_from([window_bucket([window_event(1, started_at, 7200, "Notes", "Beds")])])

    rows, _idle = activity_summary.application_days(watched, [], one_hour_ahead)

    assert [(row.day, row.seconds) for row in rows] == [(date(2026, 12, 7), 1800.0), (date(2026, 12, 8), 5400.0)]


def test_each_row_says_how_much_of_its_time_was_inside_a_work_block() -> None:
    watched = activity_summary.watched_time_from([window_bucket([window_event(1, NINE, 3600, "Xcode", "Planner")])])
    work_block = WorkBlockSpan("block-1", NINE + timedelta(minutes=30), NINE + timedelta(hours=2))

    rows, _idle = activity_summary.application_days(watched, [work_block], UTC)

    assert rows[0].seconds == 3600.0
    assert rows[0].work_block_seconds == 1800.0


def test_an_application_day_keeps_its_longest_shown_titles_and_counts_the_rest() -> None:
    events = []
    for number in range(activity_summary.MAXIMUM_TITLES + 2):
        started_at = NINE + timedelta(minutes=10 * number)
        events.append(window_event(number, started_at, 60 * (number + 1), "Safari", f"Page {number}"))
    watched = activity_summary.watched_time_from([window_bucket(events)])

    rows, _idle = activity_summary.application_days(watched, [], UTC)

    assert rows[0].titles[0] == (f"Page {activity_summary.MAXIMUM_TITLES + 1}", 60.0 * (len(events)))
    assert len(rows[0].titles) == activity_summary.MAXIMUM_TITLES
    assert rows[0].titles_left_out == 2
    assert "Page" not in repr(rows[0])


def test_spans_that_touch_or_overlap_are_merged() -> None:
    spans = [
        Span(NINE + timedelta(minutes=30), NINE + timedelta(minutes=50)),
        Span(NINE, NINE + timedelta(minutes=30)),
        Span(NINE + timedelta(hours=2), NINE + timedelta(hours=3)),
    ]

    merged = activity_summary.merged_spans(spans)

    assert merged == [
        Span(NINE, NINE + timedelta(minutes=50)),
        Span(NINE + timedelta(hours=2), NINE + timedelta(hours=3)),
    ]


def entry(
    seconds: int, kind: str, actor: str | None, path: str = "transcripts/-project/session-1.jsonl", **more: Any
) -> TimelineEntry:
    return TimelineEntry(
        started_at=NINE + timedelta(seconds=seconds),
        duration_seconds=None,
        source=more.pop("source", SOURCE_CLAUDE),
        kind=kind,
        actor=actor,
        raw_record=RawRecordPointer(IN_LOG_DIRECTORY, PurePosixPath(path)),
        position=seconds,
        **more,
    )


def test_agent_steps_are_counted_by_who_acted_and_by_the_work_block_they_fell_in() -> None:
    entries = [
        entry(0, "typed_prompt", "human"),
        entry(10, KIND_TOOL_CALL, "ai"),
        entry(20, KIND_TOOL_RESULT, "harness"),
        entry(30, KIND_ENTRY, "harness"),
        entry(40, KIND_MESSAGE_TEXT, "ai"),
        # After the work block has ended.
        entry(4000, "typed_prompt", "human"),
    ]
    work_block = WorkBlockSpan("block-1", NINE - timedelta(minutes=1), NINE + timedelta(minutes=30))

    rows = activity_summary.agent_session_days(entries, [work_block], UTC)

    assert [(row.work_block_id, row.person_steps, row.agent_steps) for row in rows] == [("block-1", 1, 2), (None, 1, 0)]
    assert rows[0].tool == "Claude Code"
    assert rows[0].day == date(2026, 12, 7)


def test_a_subagents_steps_count_toward_its_session_and_a_copied_record_is_no_step() -> None:
    entries = [
        entry(0, KIND_TOOL_CALL, "ai"),
        entry(10, KIND_TOOL_CALL, "ai", path="transcripts/-project/session-1/subagents/agent-a.jsonl"),
        entry(20, KIND_MESSAGE_TEXT, "ai", label_rule="entry_copied_from_another_session"),
    ]

    rows = activity_summary.agent_session_days(entries, [], UTC)

    assert len(rows) == 1
    assert rows[0].agent_steps == 2
    assert rows[0].session == "transcripts/-project/session-1.jsonl"


def test_an_antigravity_step_has_no_actor_and_is_counted_as_not_labeled() -> None:
    entries = [
        entry(0, KIND_ENTRY, None, path="gemini/antigravity/brain/conversation-1/steps.json", source=SOURCE_ANTIGRAVITY)
    ]

    rows = activity_summary.agent_session_days(entries, [], UTC)

    assert [(row.tool, row.unlabeled_steps, row.session) for row in rows] == [
        ("Antigravity", 1, "gemini/antigravity/brain/conversation-1")
    ]

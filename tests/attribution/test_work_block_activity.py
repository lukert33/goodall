"""Tests of goodall.attribution.work_block_activity: ActivityWatch's activity inside ended work blocks.

The fixture is the same made-up hour `goodall report --json` is tested on
(tests/analysis/test_preview_report.py), so the numbers can be compared
with the report's: they must agree.
"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from goodall.attribution.work_block_activity import (
    KIND_APPLICATION_FOCUS,
    KIND_AWAY_FROM_KEYBOARD,
    activity_inside_work_blocks,
    activity_recorded_on_this_mac,
    work_block_id_of,
)
from goodall.capture import records

AW_HOSTNAME = "synthetic-mac"
AW_WINDOW_BUCKET = f"aw-watcher-window_{AW_HOSTNAME}"
AW_AFK_BUCKET = f"aw-watcher-afk_{AW_HOSTNAME}"
PRIVATE_TITLE = "SYNTHETIC private window title"
PRIVATE_ADDRESS = "https://example.invalid/synthetic-private-page"
PRIVATE_APPLICATION = "Synthetic Unlisted App"


def aw_event(event_id: int, at: str, seconds: float, data: dict[str, object]) -> dict[str, object]:
    return {"id": event_id, "timestamp": at, "duration": seconds, "data": data}


def write_activitywatch_copy(log_directory: Path, copy_name: str, buckets: dict[str, tuple[str, list[object]]]) -> None:
    """One copy of ActivityWatch's data, in the layout goodall.capture.activitywatch_copies leaves."""
    copy_folder = log_directory / "activitywatch" / copy_name
    (copy_folder / "events").mkdir(parents=True)
    listed: dict[str, object] = {}
    for bucket_id, (bucket_type, events) in buckets.items():
        listed[bucket_id] = {"id": bucket_id, "type": bucket_type, "hostname": AW_HOSTNAME}
        (copy_folder / "events" / f"{bucket_id}.json").write_text(json.dumps(events), encoding="utf-8")
    (copy_folder / "buckets.json").write_text(json.dumps(listed), encoding="utf-8")


def write_ended_work_block(record_repo: Path, started_at: datetime, ended_at: datetime, suffix: str) -> None:
    """A work block's record in the record repo, ended."""
    machine = records.MachineFacts("synthetic-mac", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace", "synthetic-workstream", started_at, machine, ended_at=ended_at, end_state="clean", suffix=suffix
    )
    record_file = record_repo / records.relative_path_for(record)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(record), encoding="utf-8")


def write_one_hour(log_directory: Path, record_repo: Path) -> None:
    """One work block on 1 December from 09:00 to 10:00 UTC, and a copy of what ActivityWatch saw.

    Inside it: Terminal for 25 minutes, then nothing in front for 5, an
    unlisted application for 20 minutes of which 5 were away from the
    keyboard, and Safari, on a private page, from 09:50 to 10:10, so 10
    minutes of it fall inside. On 2 December, outside every work block,
    Terminal again: copies made before goodall-g2g hold such events.
    """
    write_ended_work_block(
        record_repo, datetime(2026, 12, 1, 9, 0, tzinfo=UTC), datetime(2026, 12, 1, 10, 0, tzinfo=UTC), "0a1b2c3d"
    )
    window_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 1500, {"app": "Terminal", "title": PRIVATE_TITLE}),
        aw_event(2, "2026-12-01T09:30:00+00:00", 1200, {"app": PRIVATE_APPLICATION, "title": PRIVATE_TITLE}),
        aw_event(
            3, "2026-12-01T09:50:00+00:00", 1200, {"app": "Safari", "title": PRIVATE_TITLE, "url": PRIVATE_ADDRESS}
        ),
        aw_event(4, "2026-12-02T09:00:00+00:00", 600, {"app": "Terminal", "title": PRIVATE_TITLE}),
    ]
    afk_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 2400, {"status": "not-afk"}),
        aw_event(2, "2026-12-01T09:40:00+00:00", 300, {"status": "afk"}),
    ]
    write_activitywatch_copy(
        log_directory,
        "20261201T100500.000000Z",
        {AW_WINDOW_BUCKET: ("currentwindow", window_events), AW_AFK_BUCKET: ("afkstatus", afk_events)},
    )


def test_only_time_inside_a_work_block_counts_and_the_totals_match_the_reports(tmp_path: Path) -> None:
    write_one_hour(tmp_path / "logs", tmp_path / "records")

    activity = activity_inside_work_blocks(tmp_path / "logs", tmp_path / "records", None, None, [], UTC)

    assert len(activity.days) == 1
    day = activity.days[0]
    assert day.day == date(2026, 12, 1)
    assert day.work_block_seconds == 3600
    # The same numbers `goodall report --json` gives for this hour.
    assert day.seconds_by_application == {"Terminal": 1500, "other_application": 900, "Safari": 600}
    assert day.away_from_keyboard_seconds == 300
    # Nothing from 2 December, outside every work block, and nothing after the work block ended.
    for span in activity.spans:
        assert datetime(2026, 12, 1, 9, 0, tzinfo=UTC) <= span.started_at < span.ended_at
        assert span.ended_at <= datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def test_spans_say_which_application_was_in_front_and_when_the_person_was_away(tmp_path: Path) -> None:
    write_one_hour(tmp_path / "logs", tmp_path / "records")

    activity = activity_inside_work_blocks(tmp_path / "logs", tmp_path / "records", None, None, [], UTC)

    described = []
    for span in activity.spans:
        described.append(
            (span.started_at.strftime("%H:%M"), span.ended_at.strftime("%H:%M"), span.kind, span.application)
        )
    assert described == [
        ("09:00", "09:25", KIND_APPLICATION_FOCUS, "Terminal"),
        ("09:30", "09:40", KIND_APPLICATION_FOCUS, "other_application"),
        ("09:40", "09:45", KIND_AWAY_FROM_KEYBOARD, None),
        ("09:45", "09:50", KIND_APPLICATION_FOCUS, "other_application"),
        ("09:50", "10:00", KIND_APPLICATION_FOCUS, "Safari"),
    ]
    assert {span.work_block_id for span in activity.spans} == {work_block_id_of(activity.work_blocks[0])}


def test_no_window_title_address_or_unlisted_application_is_returned(tmp_path: Path) -> None:
    write_one_hour(tmp_path / "logs", tmp_path / "records")

    activity = activity_inside_work_blocks(tmp_path / "logs", tmp_path / "records", None, None, [], UTC)

    returned = repr(activity)
    for private in (PRIVATE_TITLE, PRIVATE_ADDRESS, PRIVATE_APPLICATION, "example.invalid"):
        assert private not in returned


def test_a_work_block_crossing_the_last_day_is_cut_to_the_days_asked(tmp_path: Path) -> None:
    write_ended_work_block(
        tmp_path / "records",
        datetime(2026, 12, 1, 23, 30, tzinfo=UTC),
        datetime(2026, 12, 2, 0, 30, tzinfo=UTC),
        "1a2b3c4d",
    )
    window_events: list[object] = [
        aw_event(1, "2026-12-01T23:40:00+00:00", 1800, {"app": "Terminal", "title": PRIVATE_TITLE}),
    ]
    write_activitywatch_copy(
        tmp_path / "logs", "20261202T003500.000000Z", {AW_WINDOW_BUCKET: ("currentwindow", window_events)}
    )

    first_day_only = activity_inside_work_blocks(
        tmp_path / "logs", tmp_path / "records", date(2026, 12, 1), date(2026, 12, 1), [], UTC
    )
    both_days = activity_inside_work_blocks(tmp_path / "logs", tmp_path / "records", None, None, [], UTC)

    assert first_day_only.work_blocks[0].ended_at == datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    assert [(day.day, day.work_block_seconds) for day in first_day_only.days] == [(date(2026, 12, 1), 1800)]
    assert first_day_only.days[0].seconds_by_application == {"Terminal": 1200}
    # Over both days, the span is cut at midnight and each day adds up its own part.
    assert [(day.day, day.seconds_by_application) for day in both_days.days] == [
        (date(2026, 12, 1), {"Terminal": 1200}),
        (date(2026, 12, 2), {"Terminal": 600}),
    ]


def test_with_no_copies_there_is_no_activity_but_the_work_blocks_are_known(tmp_path: Path) -> None:
    write_ended_work_block(
        tmp_path / "records",
        datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        "5e6f7a8b",
    )
    (tmp_path / "logs").mkdir()

    activity = activity_inside_work_blocks(tmp_path / "logs", tmp_path / "records", None, None, [], UTC)

    assert activity.spans == []
    assert len(activity.work_blocks) == 1


def test_with_goodall_never_set_up_on_this_mac_there_is_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "no-goodall-config"))

    assert activity_recorded_on_this_mac() is None

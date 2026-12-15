"""Unit tests for goodall.attribution.activitywatch_buckets: the buckets held in the log directory's copies.

Each test writes synthetic copies in the layout goodall.capture.activitywatch_copies
leaves (docs/attribution/activitywatch-rules.md, "Copies in the log directory").
Every title, hostname and identifier is made up.
"""

import json
from pathlib import Path
from urllib.parse import quote

from goodall.attribution import activitywatch_buckets

HOSTNAME = "SYNTHETIC-hostname"
WINDOW_BUCKET_ID = f"aw-watcher-window_{HOSTNAME}"
AFK_BUCKET_ID = f"aw-watcher-afk_{HOSTNAME}"
WEB_BUCKET_ID = f"aw-watcher-web-firefox_{HOSTNAME}"

WINDOW_EVENT = {
    "timestamp": "2026-11-16T09:00:00.000000+00:00",
    "duration": 60.0,
    "data": {"app": "Synthetic Editor", "title": "made-up title"},
}
AFK_EVENT = {"timestamp": "2026-11-16T09:00:00.000000+00:00", "duration": 60.0, "data": {"status": "not-afk"}}


def write_copy(log_directory: Path, copy_name: str, buckets: dict[str, tuple[str, list[object]]]) -> Path:
    """One copy of ActivityWatch's data: its buckets file and one events file for each bucket."""
    copy_folder = log_directory / "activitywatch" / copy_name
    (copy_folder / "events").mkdir(parents=True)
    listed: dict[str, object] = {}
    for bucket_id, (bucket_type, events) in buckets.items():
        listed[bucket_id] = {"id": bucket_id, "type": bucket_type, "hostname": HOSTNAME}
        events_file = copy_folder / "events" / f"{quote(bucket_id, safe='')}.json"
        events_file.write_text(json.dumps(events), encoding="utf-8")
    (copy_folder / "buckets.json").write_text(json.dumps(listed), encoding="utf-8")
    return copy_folder


def test_reads_the_window_and_afk_buckets_of_every_copy_with_their_events(tmp_path: Path) -> None:
    write_copy(tmp_path, "20261116T100000.000000Z", {WINDOW_BUCKET_ID: ("currentwindow", [WINDOW_EVENT])})
    write_copy(tmp_path, "20261116T110000.000000Z", {AFK_BUCKET_ID: ("afkstatus", [AFK_EVENT])})

    buckets = activitywatch_buckets.buckets_from_copies(tmp_path)

    assert buckets == [
        {"id": WINDOW_BUCKET_ID, "type": "currentwindow", "events": [WINDOW_EVENT]},
        {"id": AFK_BUCKET_ID, "type": "afkstatus", "events": [AFK_EVENT]},
    ]


def test_a_bucket_of_another_type_is_left_out(tmp_path: Path) -> None:
    write_copy(
        tmp_path,
        "20261116T100000.000000Z",
        {WEB_BUCKET_ID: ("web.tab.current", [WINDOW_EVENT]), WINDOW_BUCKET_ID: ("currentwindow", [WINDOW_EVENT])},
    )

    buckets = activitywatch_buckets.buckets_from_copies(tmp_path)

    assert [bucket["id"] for bucket in buckets] == [WINDOW_BUCKET_ID]


def test_no_copies_folder_gives_no_buckets(tmp_path: Path) -> None:
    assert activitywatch_buckets.buckets_from_copies(tmp_path) == []


def test_a_copy_or_events_file_that_cannot_be_read_is_passed_over_and_the_rest_are_read(tmp_path: Path) -> None:
    broken_copy = write_copy(tmp_path, "20261116T100000.000000Z", {})
    (broken_copy / "buckets.json").write_text("not json", encoding="utf-8")
    missing_events = write_copy(tmp_path, "20261116T110000.000000Z", {AFK_BUCKET_ID: ("afkstatus", [AFK_EVENT])})
    (missing_events / "events" / f"{quote(AFK_BUCKET_ID, safe='')}.json").unlink()
    write_copy(tmp_path, "20261116T120000.000000Z", {WINDOW_BUCKET_ID: ("currentwindow", [WINDOW_EVENT])})

    buckets = activitywatch_buckets.buckets_from_copies(tmp_path)

    assert [bucket["id"] for bucket in buckets] == [WINDOW_BUCKET_ID]


def test_a_buckets_file_that_is_not_an_object_is_passed_over(tmp_path: Path) -> None:
    copy_folder = write_copy(tmp_path, "20261116T100000.000000Z", {})
    (copy_folder / "buckets.json").write_text("[]", encoding="utf-8")

    assert activitywatch_buckets.buckets_from_copies(tmp_path) == []

"""Timeline entries from the copies of ActivityWatch's data in the log directory.

Reads `<log directory>/activitywatch/<moment of a copy>/`, which
goodall.capture.activitywatch_copies fills when a work block ends: `info.json`,
`buckets.json` and one events file for each bucket
(docs/attribution/activitywatch-rules.md, "Copies in the log directory").

Who calls it: goodall.attribution.timeline, when it builds the timeline. The rules
below are numbered in docs/attribution/timeline.md; change both together and raise
TIMELINE_RULES_VERSION (goodall.attribution.timeline_entries).

How events become entries:

1. Each event is read by the rule for its bucket's type, the same rules
   goodall.attribution.activitywatch applies to an export. The entry's kind is the
   action's kind (`application_focus`, `active_at_keyboard` and so on) and
   its actor is `human`: ActivityWatch records what happened at this macOS
   user account.
2. Copies overlap, and the server cuts an event that crosses the start of
   a range while keeping its `id`. So events with one `id`, in one bucket,
   from one ActivityWatch (one `device_id`), whose times overlap or
   touch, are one entry, running from the earliest start seen to the
   latest end seen. Its pointer leads to the earliest copy that holds the
   event, however much longer a later copy's version is, so that the
   entry's event address never moves when a later work block copies a
   longer version (ADR 0026). Two sightings with time between them stay
   two entries: in mixed account mode a copy holds one work block's time
   (ADR 0021, amended 2026-12-12), so an event that ran from one work
   block into the next was cut to each, and joining the pieces would
   claim the time between them, which no raw record holds.
3. An event without an `id` is an entry of its own.
4. An event no rule can read is in no entry and is counted: one in a
   bucket of an unknown type, one with no time, and one whose duration
   cannot be added to its start (not a number, or so long that the end
   would be past the last date there is).

What is kept: the time, the duration, the kind, and the name of the
application in front when goodall lists it. A window's title, a page's
address and a file's path are read into memory with the rest of the event
and are never kept, and no problem names a bucket, because a bucket's id
holds the Mac's hostname.
"""

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from goodall.attribution.activitywatch import (
    ActivityWatchAction,
    ApplicationFocus,
    UnfamiliarRecord,
    actions_from_bucket,
)
from goodall.attribution.human_activity import category_of
from goodall.attribution.timeline_entries import (
    IN_LOG_DIRECTORY,
    SOURCE_ACTIVITYWATCH,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
    listed_application,
)
from goodall.capture.activitywatch_copies import (
    BUCKETS_FILE_NAME,
    COPIES_FOLDER_NAME,
    EVENTS_FOLDER_NAME,
    INFO_FILE_NAME,
)
from goodall.capture.verbatim_copies import describe_error, list_folders


@dataclass
class SeenEvent:
    """One event as seen so far across the copies: its widest reach, and the pointer to its earliest sighting."""

    started_at: datetime
    ended_at: datetime
    has_duration: bool
    action: ActivityWatchAction
    raw_record: RawRecordPointer
    position: int


def entries_from_activitywatch_copies(log_directory: Path) -> SourceEntries:
    """Every entry from every copy of ActivityWatch's data in the log directory, in no particular order.

    Never raises for anything on the disk or in a file's shape: a copy
    that cannot be read becomes a problem naming the copy by its moment,
    and the rest are still read.
    """
    gathered = SourceEntries()
    copies_folder = log_directory / COPIES_FOLDER_NAME
    try:
        copy_names = list_folders(copies_folder)
    except OSError as error:
        gathered.problems.append(f"The copies of ActivityWatch's data in the log directory: {describe_error(error)}.")
        return gathered
    # Events that carry an id, by (device id, bucket id, event id): rule 2.
    # A list, because sightings with time between them are kept apart.
    seen_by_identity: dict[tuple[str, str, int], list[SeenEvent]] = {}
    # Events that carry none: rule 3.
    seen_without_id: list[SeenEvent] = []
    # Oldest copy first. A copy's folder is named after the moment it was taken
    # (a fixed-width UTC time), so sorted names run in the order the copies were
    # made, and the first sighting of an event is the earliest copy's. The name,
    # not the work block's start, is what decides: it is what the pointer holds.
    for copy_name in copy_names:
        try:
            read_copy(log_directory, copy_name, seen_by_identity, seen_without_id, gathered)
        except OSError as error:
            gathered.problems.append(f"The copy of ActivityWatch's data taken at {copy_name}: {describe_error(error)}.")
        except ValueError:
            gathered.problems.append(
                f"The copy of ActivityWatch's data taken at {copy_name} is not in the shape goodall copies."
            )
    for seen_with_one_identity in seen_by_identity.values():
        for seen in seen_with_one_identity:
            gathered.entries.append(entry_from_seen_event(seen))
    for seen in seen_without_id:
        gathered.entries.append(entry_from_seen_event(seen))
    return gathered


def read_copy(
    log_directory: Path,
    copy_name: str,
    seen_by_identity: dict[tuple[str, str, int], list[SeenEvent]],
    seen_without_id: list[SeenEvent],
    gathered: SourceEntries,
) -> None:
    """Read one copy's events into what has been seen so far.

    Raises OSError when a file cannot be read and ValueError when one is
    not the JSON goodall copies. A bucket whose events file is missing is
    passed over: the copy asked for none.
    """
    copy_folder = log_directory / COPIES_FOLDER_NAME / copy_name
    info = read_json(copy_folder / INFO_FILE_NAME)
    buckets = read_json(copy_folder / BUCKETS_FILE_NAME)
    if not isinstance(info, dict) or not isinstance(buckets, dict):
        raise ValueError("the copy's files are not JSON objects")
    device_id = info.get("device_id")
    if not isinstance(device_id, str):
        raise ValueError("the copy does not say which ActivityWatch it came from")
    for bucket_id, bucket in buckets.items():
        if not isinstance(bucket, dict):
            gathered.without_a_time += 1
            continue
        events_path = PurePosixPath(
            COPIES_FOLDER_NAME, copy_name, EVENTS_FOLDER_NAME, f"{quote(bucket_id, safe='')}.json"
        )
        try:
            events = read_json(log_directory / events_path)
        except FileNotFoundError:
            continue
        unfamiliar_records: list[UnfamiliarRecord] = []
        bucket_as_exported = {
            "id": bucket_id,
            "type": bucket.get("type"),
            "hostname": bucket.get("hostname"),
            "events": events,
        }
        actions = actions_from_bucket(bucket_as_exported, unfamiliar_records)
        gathered.without_a_time += len(unfamiliar_records)
        raw_record = RawRecordPointer(IN_LOG_DIRECTORY, events_path)
        for started_at, action in actions:
            sighting = sighting_of(started_at, action, raw_record)
            if sighting is None:
                gathered.without_a_time += 1
                continue
            if action.event_id is None:
                seen_without_id.append(sighting)
                continue
            identity = (device_id.lower(), bucket_id, action.event_id)
            add_sighting(seen_by_identity.setdefault(identity, []), sighting)


def read_json(path: Path) -> Any:
    """Read one JSON file. Raises OSError when it cannot be read and ValueError when it is not JSON."""
    with path.open(encoding="utf-8") as json_file:
        return json.load(json_file)


def sighting_of(started_at: datetime, action: ActivityWatchAction, raw_record: RawRecordPointer) -> SeenEvent | None:
    """One event as one copy holds it; None when its duration cannot be added to its start (rule 4).

    JSON can hold `Infinity`, `NaN` and numbers of any size, and Python
    raises rather than add such a duration to a time. An event like that
    is one no rule can read, not a reason to stop.
    """
    seconds = 0.0
    if action.duration_seconds is not None:
        if not math.isfinite(action.duration_seconds):
            return None
        if action.duration_seconds > 0:
            seconds = action.duration_seconds
    try:
        ended_at = started_at + timedelta(seconds=seconds)
        # The timeline writes times in UTC, which the edge of the calendar can also refuse.
        started_at.astimezone(UTC)
        ended_at.astimezone(UTC)
    except OverflowError:
        return None
    return SeenEvent(
        started_at=started_at,
        ended_at=ended_at,
        has_duration=action.duration_seconds is not None,
        action=action,
        raw_record=raw_record,
        position=action.event_index,
    )


def add_sighting(seen_so_far: list[SeenEvent], sighting: SeenEvent) -> None:
    """Join `sighting` to the earlier sighting of the same event it overlaps or touches, or keep it apart (rule 2).

    `seen_so_far` holds the sightings of one event (one identity) from
    the copies read before this one, and is changed in place.
    """
    for position, earlier in enumerate(seen_so_far):
        if sighting.started_at <= earlier.ended_at and earlier.started_at <= sighting.ended_at:
            seen_so_far[position] = merged(earlier, sighting)
            return
    seen_so_far.append(sighting)


def merged(earlier: SeenEvent, later: SeenEvent) -> SeenEvent:
    """Two sightings of one event as one: from the earliest start to the latest end (rule 2).

    The pointer, and the action read from it, stay with the earlier copy's
    sighting, which is the one `earlier` holds: copies are read oldest
    first. A later copy may hold a longer version, and the entry's
    duration shows it, but the pointer is part of the entry's event
    address, which an analysis layer keeps, so it must not move.
    """
    return SeenEvent(
        started_at=min(earlier.started_at, later.started_at),
        ended_at=max(earlier.ended_at, later.ended_at),
        has_duration=earlier.has_duration or later.has_duration,
        action=earlier.action,
        raw_record=earlier.raw_record,
        position=earlier.position,
    )


def entry_from_seen_event(seen: SeenEvent) -> TimelineEntry:
    """The timeline entry for one event, once every copy has been read."""
    duration_seconds = None
    if seen.has_duration:
        duration_seconds = (seen.ended_at - seen.started_at).total_seconds()
    application = None
    if isinstance(seen.action, ApplicationFocus):
        application = listed_application(seen.action.app)
    return TimelineEntry(
        started_at=seen.started_at,
        duration_seconds=duration_seconds,
        source=SOURCE_ACTIVITYWATCH,
        kind=seen.action.kind,
        actor="human",
        raw_record=seen.raw_record,
        position=seen.position,
        application=application,
        category=category_of(seen.action.kind),
    )

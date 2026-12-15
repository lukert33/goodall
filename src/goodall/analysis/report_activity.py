"""Time by application and time away, per day, from ActivityWatch's copies: `activity` in `goodall report --json`.

Who calls it: goodall.analysis.report_command, which hands what this
returns to goodall.analysis.preview_report for the JSON. The rule is rule
15 of docs/analysis/preview-report.md; change both together and raise
REPORT_RULES_VERSION there.

What it reads: goodall's local settings, for the log directory and the
record repo; the copies of ActivityWatch's data in the log directory
(goodall.attribution.activitywatch_buckets, as `goodall activity` reads
them); and the ended work blocks' records (goodall.attribution.timeline_records).
It never asks a running ActivityWatch anything, and reads no other
account's data: what it shows is what this account's eval copied.

Decisions a reader would otherwise reverse-engineer:

- Only time inside a work block is counted (the owner's choice on
  goodall-4ev6.3, "work blocks only"). A copy can hold window events from
  outside every work block (goodall-g2g), and those are left out here,
  whatever is decided there. A day with no work block has no row.
- The adding up is goodall.attribution.activity_summary's, the same as
  the activity page's, so the two never disagree about a number.
- No window title, page address or file path leaves this module, and no
  application's own name unless goodall lists it
  (goodall.attribution.timeline_entries.listed_application): an unlisted
  application can itself say something private, so it is
  `other_application`. activity_summary keeps a few titles for each
  application's day, for the activity page; they are dropped here.
- Why there is nothing is a word from a fixed list (WHY_NONE), never a
  sentence, so a program reading the JSON can act on it. The text output
  says nothing of any of this yet: words a person reads are the owner's.
- Each day's parts add up to its time inside work blocks: the time per
  application, the time away from the keyboard, and `not_watched_seconds`,
  the rest, when ActivityWatch recorded no window in front. Each part is
  rounded to the second before the rest is worked out, so the sum is
  exact. The rest is never below zero; the parts can then add up to more
  only if ActivityWatch's window events overlap, which one window watcher
  does not do.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, tzinfo
from pathlib import Path

from goodall.attribution import activity_summary
from goodall.attribution.activity_summary import Span, WorkBlockSpan
from goodall.attribution.activitywatch_buckets import buckets_from_copies
from goodall.attribution.timeline_entries import listed_application
from goodall.attribution.timeline_records import ended_work_blocks
from goodall.capture.backfill_inventory import Selection
from goodall.core.local_settings import read_local_settings

# Why the report has no activity, one word each.
NO_LOCAL_SETTINGS = "no_local_settings"
LOCAL_SETTINGS_UNREADABLE = "local_settings_unreadable"
LOG_DIRECTORY_NOT_FOUND = "log_directory_not_found"
NO_ACTIVITYWATCH_COPIES = "no_activitywatch_copies"
WHY_NONE = (NO_LOCAL_SETTINGS, LOCAL_SETTINGS_UNREADABLE, LOG_DIRECTORY_NOT_FOUND, NO_ACTIVITYWATCH_COPIES)

# What the activity covers, said in the JSON so no reader takes it for the whole day.
COVERS = "work_blocks_only"


@dataclass
class ActivityDay:
    """One local day's time inside work blocks, in whole seconds, split into parts that add up to it."""

    day: date
    work_block_seconds: int
    seconds_by_application: dict[str, int]
    away_from_keyboard_seconds: int
    not_watched_seconds: int


@dataclass
class ReportActivity:
    """The report's activity: a row for each day, or a word from WHY_NONE saying why there are none."""

    why_none: str | None = None
    days: list[ActivityDay] = field(default_factory=list)


def activity_from_settings(selection: Selection, problems: list[str]) -> ReportActivity:
    """Read local settings and the eval's ActivityWatch copies, and add up the days `selection` asks for.

    A record of a work block that cannot be read is a sentence in
    `problems`, naming its file, and is left out.
    """
    settings = read_local_settings()
    if isinstance(settings, list):
        for failure in settings:
            if failure.kind != "local_settings_missing":
                # goodall_started_from_settings already puts what is wrong in the problems.
                return ReportActivity(why_none=LOCAL_SETTINGS_UNREADABLE)
        return ReportActivity(why_none=NO_LOCAL_SETTINGS)
    log_directory = settings.log_directory.path
    if not log_directory.is_dir():
        return ReportActivity(why_none=LOG_DIRECTORY_NOT_FOUND)
    return activity_in(log_directory, settings.record_repo.path, selection, problems)


def activity_in(
    log_directory: Path, record_repo: Path, selection: Selection, problems: list[str], time_zone: tzinfo | None = None
) -> ReportActivity:
    """The days `selection` asks for, from the copies in `log_directory` and the work blocks recorded.

    `time_zone` is the zone days are counted in; None is this Mac's.
    """
    buckets = buckets_from_copies(log_directory)
    if not buckets:
        return ReportActivity(why_none=NO_ACTIVITYWATCH_COPIES)
    blocks = []
    for work_block in ended_work_blocks(record_repo, log_directory, problems):
        blocks.append(WorkBlockSpan(work_block.raw_record.path.stem, work_block.started_at, work_block.ended_at))
    watched = activity_summary.watched_time_from(buckets)
    application_days, idle_days = activity_summary.application_days(watched, blocks, time_zone)

    by_day: dict[date, ActivityDay] = {}
    unrounded_work_block_seconds: dict[date, float] = {}
    merged_blocks = activity_summary.merged_spans([Span(block.started_at, block.ended_at) for block in blocks])
    for block in merged_blocks:
        for day, part in activity_summary.parts_by_day(block, time_zone):
            if day_is_asked(day, selection, time_zone):
                seconds = unrounded_work_block_seconds.get(day, 0.0)
                unrounded_work_block_seconds[day] = seconds + activity_summary.seconds_of([part])
    for day, seconds in unrounded_work_block_seconds.items():
        by_day[day] = ActivityDay(day, round(seconds), {}, 0, 0)

    unrounded_by_application: dict[date, dict[str, float]] = {}
    for application_day in application_days:
        if application_day.day not in by_day or application_day.work_block_seconds <= 0:
            continue
        seconds_by_name = unrounded_by_application.setdefault(application_day.day, {})
        name = listed_application(application_day.application)
        seconds_by_name[name] = seconds_by_name.get(name, 0.0) + application_day.work_block_seconds
    for idle_day in idle_days:
        if idle_day.day in by_day:
            by_day[idle_day.day].away_from_keyboard_seconds = round(idle_day.work_block_seconds)

    for day, activity_day in by_day.items():
        seconds_by_name = unrounded_by_application.get(day, {})
        longest_first = sorted(seconds_by_name.items(), key=lambda item: (-item[1], item[0]))
        for name, seconds in longest_first:
            if round(seconds) > 0:
                activity_day.seconds_by_application[name] = round(seconds)
        watched_seconds = activity_day.away_from_keyboard_seconds + sum(activity_day.seconds_by_application.values())
        activity_day.not_watched_seconds = max(0, activity_day.work_block_seconds - watched_seconds)
    days = sorted(by_day.values(), key=lambda activity_day: activity_day.day)
    return ReportActivity(days=days)


def day_is_asked(day: date, selection: Selection, time_zone: tzinfo | None) -> bool:
    """True when the local `day` is one of the days `selection` asks for (--since and --until are whole local days).

    The day's noon is asked about, not its midnight: where the clocks
    change, midnight can be missing or come twice.
    """
    if time_zone is None:
        noon = datetime.combine(day, time(12)).astimezone()
    else:
        noon = datetime.combine(day, time(12), tzinfo=time_zone)
    return selection.holds(noon)


def activity_as_json(activity: ReportActivity) -> dict[str, object]:
    """The `activity` object of the report's JSON, in the shape docs/analysis/preview-report.md gives."""
    days = []
    for activity_day in activity.days:
        applications = []
        for name, seconds in activity_day.seconds_by_application.items():
            applications.append({"application": name, "seconds": seconds})
        days.append(
            {
                "day": activity_day.day.isoformat(),
                "work_block_seconds": activity_day.work_block_seconds,
                "applications": applications,
                "away_from_keyboard_seconds": activity_day.away_from_keyboard_seconds,
                "not_watched_seconds": activity_day.not_watched_seconds,
            }
        )
    return {"why_none": activity.why_none, "covers": COVERS, "days": days}

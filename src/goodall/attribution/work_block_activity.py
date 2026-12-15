"""The person's own activity from ActivityWatch inside ended work blocks: spans for a timeline's lane, and day totals.

Who calls it:

- goodall.export.metadata_export, when `goodall export metadata` is asked
  for a preview with `--activity` (docs/export/metadata-export.md, "The
  person's own activity").
- the export wizard on the setup page, through
  `activity_recorded_on_this_mac`, to draw the activity lane and say how
  much time the days chosen hold (Beads goodall-cw4m.2).

Both call `activity_inside_work_blocks`, so the page and the export never
disagree about a number. It imports only the standard library.

Rules, numbered in docs/export/metadata-export.md; change both together and
raise METADATA_EXPORT_RULES_VERSION there:

1. Only time inside an ended, recorded work block counts, and only on the
   days asked for, in the time zone given (this Mac's by default). Each
   event is cut to the work block and to those days. Copies made before
   goodall-g2g can hold window events from outside every work block, and
   those stay out here whatever the copy holds.
2. Only the application in front and the time away from the keyboard are
   kept. The application is named only when goodall lists it
   (timeline_entries.listed_application), and is `other_application`
   otherwise: an unlisted application's own name can say something
   private. A window title, a page address and a file path are read into
   memory by activity_summary.watched_time_from and dropped here.
3. Away from the keyboard is the time a window was in front while
   ActivityWatch's AFK watcher said the person was away, as
   activity_summary.application_days counts it for `goodall report`; the
   rest of the time in front is time at the keyboard, by application.
4. Each span is also cut at local midnight, so it belongs to one day, and
   each day's totals are the sum of its spans.
5. Nothing here is a step of any agent session. A caller that counts steps
   never counts these.

Decisions a reader would otherwise reverse-engineer:

- A work block crossing the first or last day asked for is cut to the days,
  so no time outside them is in what this returns.
- `work_blocks` lists every ended work block with time in the days, even
  one where ActivityWatch saw nothing, so a reader can tell time away and
  time not watched from the time between work blocks.
- A work block's id here is its record's file name, which holds the
  contributor's id. It is for telling work blocks apart inside goodall,
  and an export gives its own ids instead.
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo
from pathlib import Path

from goodall.attribution import activity_summary
from goodall.attribution.activity_summary import Span
from goodall.attribution.activitywatch_buckets import buckets_from_copies
from goodall.attribution.timeline_entries import TimelineWorkBlock, listed_application
from goodall.attribution.timeline_records import ended_work_blocks
from goodall.core.local_settings import read_local_settings

# What a span's `kind` says: the timeline's own kinds for the two ActivityWatch actions.
KIND_APPLICATION_FOCUS = "application_focus"
KIND_AWAY_FROM_KEYBOARD = "away_from_keyboard"
ACTIVITY_KINDS = (KIND_APPLICATION_FOCUS, KIND_AWAY_FROM_KEYBOARD)

# What the activity covers, said wherever it is shown, so no reader takes it for the whole day.
COVERS = "work_blocks_only"


@dataclass(frozen=True)
class ActivitySpan:
    """A stretch of one day inside one work block: an application in front with the person there, or the person away.

    `application` is a name goodall lists, or `other_application`, and is
    None for time away. `work_block_id` is the id (work_block_id_of) of
    one of `WorkBlockActivity.work_blocks`.
    """

    started_at: datetime
    ended_at: datetime
    kind: str
    application: str | None
    work_block_id: str


@dataclass
class ActivityDayTotals:
    """One day's time inside work blocks, in seconds, with the part at the keyboard by application and the part away."""

    day: date
    work_block_seconds: float = 0.0
    seconds_by_application: dict[str, float] = field(default_factory=dict)
    away_from_keyboard_seconds: float = 0.0


@dataclass
class WorkBlockActivity:
    """What ActivityWatch saw inside the work blocks of the days asked for: spans in time order, and each day's totals.

    `work_blocks` are the ended work blocks with time in the days, oldest
    first, each cut to the days.

    `spans` is empty when there are no copies, no work blocks, or nothing
    in front in them; a caller with no spans has no activity to show.
    """

    work_blocks: list[TimelineWorkBlock] = field(default_factory=list)
    spans: list[ActivitySpan] = field(default_factory=list)
    days: list[ActivityDayTotals] = field(default_factory=list)


def activity_inside_work_blocks(
    log_directory: Path,
    record_repo: Path,
    first_day: date | None,
    last_day: date | None,
    problems: list[str],
    time_zone: tzinfo | None = None,
) -> WorkBlockActivity:
    """The activity inside the ended work blocks from the start of `first_day` to the end of `last_day`.

    Either day may be None for no bound. `time_zone` is the zone the days
    are in; None is this Mac's. A work block's record that cannot be read
    is a sentence in `problems`, naming its file, and is left out.
    """
    activity = WorkBlockActivity()
    range_started_at = start_of(first_day, time_zone)
    range_ended_at = start_of(last_day + timedelta(days=1), time_zone) if last_day is not None else None
    for work_block in ended_work_blocks(record_repo, log_directory, problems):
        cut = work_block_in_days(work_block, range_started_at, range_ended_at)
        if cut is not None:
            activity.work_blocks.append(cut)
    if not activity.work_blocks:
        return activity
    buckets = buckets_from_copies(log_directory)
    if not buckets:
        return activity
    watched = activity_summary.watched_time_from(buckets)
    away = activity_summary.merged_spans(watched.away)
    for focus in watched.focus:
        whole = Span(focus.started_at, focus.ended_at)
        application = listed_application(focus.application)
        for at_the_keyboard in activity_summary.parts_outside(whole, away):
            add_spans(activity, at_the_keyboard, KIND_APPLICATION_FOCUS, application, time_zone)
        for away_part in activity_summary.parts_inside(whole, away):
            add_spans(activity, away_part, KIND_AWAY_FROM_KEYBOARD, None, time_zone)
    activity.spans.sort(key=lambda span: (span.started_at, span.kind))
    activity.days = day_totals(activity, time_zone)
    return activity


def activity_recorded_on_this_mac(
    first_day: date | None = None, last_day: date | None = None, time_zone: tzinfo | None = None
) -> WorkBlockActivity | None:
    """The activity inside work blocks on this Mac, from the log directory and record repo local settings name.

    None when goodall was never set up to record here, or its log directory
    is gone: there is then no activity to offer. This is what the setup
    page calls, so it shows the time the export would hold.
    """
    settings = read_local_settings()
    if isinstance(settings, list):
        return None
    log_directory = settings.log_directory.path
    if not log_directory.is_dir():
        return None
    problems: list[str] = []
    return activity_inside_work_blocks(
        log_directory, settings.record_repo.path, first_day, last_day, problems, time_zone
    )


def start_of(day: date | None, time_zone: tzinfo | None) -> datetime | None:
    """The first moment of `day` in `time_zone` (this Mac's when None), or None for no day."""
    if day is None:
        return None
    if time_zone is None:
        return datetime.combine(day, time(0)).astimezone()
    return datetime.combine(day, time(0), tzinfo=time_zone)


def work_block_in_days(
    work_block: TimelineWorkBlock, range_started_at: datetime | None, range_ended_at: datetime | None
) -> TimelineWorkBlock | None:
    """`work_block` cut to the range, or None when no part of it is inside."""
    started_at = work_block.started_at
    ended_at = work_block.ended_at
    if range_started_at is not None and started_at < range_started_at:
        started_at = range_started_at
    if range_ended_at is not None and ended_at > range_ended_at:
        ended_at = range_ended_at
    if ended_at <= started_at:
        return None
    return replace(work_block, started_at=started_at, ended_at=ended_at)


def add_spans(
    activity: WorkBlockActivity, part: Span, kind: str, application: str | None, time_zone: tzinfo | None
) -> None:
    """Add the pieces of `part` inside each work block, each cut at local midnight (rules 1 and 4)."""
    for work_block in activity.work_blocks:
        started_at = max(part.started_at, work_block.started_at)
        ended_at = min(part.ended_at, work_block.ended_at)
        if ended_at <= started_at:
            continue
        for _, piece in activity_summary.parts_by_day(Span(started_at, ended_at), time_zone):
            activity.spans.append(
                ActivitySpan(piece.started_at, piece.ended_at, kind, application, work_block_id_of(work_block))
            )


def work_block_id_of(work_block: TimelineWorkBlock) -> str:
    """A work block's id inside goodall: its record's file name, which holds the contributor's id."""
    return work_block.raw_record.path.stem


def day_totals(activity: WorkBlockActivity, time_zone: tzinfo | None) -> list[ActivityDayTotals]:
    """Each day's totals, in day order: the time inside work blocks, and the sums of its spans (rule 4)."""
    by_day: dict[date, ActivityDayTotals] = {}
    for work_block in activity.work_blocks:
        for day, piece in activity_summary.parts_by_day(Span(work_block.started_at, work_block.ended_at), time_zone):
            totals = by_day.setdefault(day, ActivityDayTotals(day))
            totals.work_block_seconds += activity_summary.seconds_of([piece])
    for span in activity.spans:
        day = span.started_at.astimezone(time_zone).date()
        totals = by_day.setdefault(day, ActivityDayTotals(day))
        seconds = (span.ended_at - span.started_at).total_seconds()
        if span.kind == KIND_AWAY_FROM_KEYBOARD:
            totals.away_from_keyboard_seconds += seconds
        elif span.application is not None:
            totals.seconds_by_application[span.application] = (
                totals.seconds_by_application.get(span.application, 0.0) + seconds
            )
    return sorted(by_day.values(), key=lambda totals: totals.day)

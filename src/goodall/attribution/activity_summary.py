"""The numbers behind the activity page: an account's recorded activity, added up by day.

Who calls it: goodall.surfaces.activity_page, for `goodall activity`. That
module gathers what this account recorded (the eval's timeline, its work
block summaries, what ActivityWatch saw) and hands it here; this module only
adds up, so every number on the page can be tested without a browser, a
server or a clock. It imports only the standard library.

What it adds up, each by the day it happened on, in this Mac's time zone:

- **Time by application** (`application_days`): how long each application
  was in front while the person was at the keyboard, from ActivityWatch's
  window events with its away-from-keyboard spans taken out. The time taken
  out is kept apart as idle time (`idle_days`), never added to an
  application. Each row also says how much of its time fell inside a work
  block, which is how the page tells recorded work from everything else in
  mixed account mode (ADR 0021).
- **Agent steps** (`agent_session_days`): for each agent session, day and
  work block, how many steps the person took and how many the agent took,
  by the timeline's actor labels (ADR 0004).

Decisions a reader would otherwise reverse-engineer:

- The same event can be in two copies of ActivityWatch's data, cut shorter
  in one of them (goodall.capture.activitywatch_copies), so `watched_time_from`
  keeps the longest version of each event, by its bucket and id.
- An event is split at local midnight, so a window left in front overnight
  counts toward each day it covered and no day holds more than 24 hours.
- A step is an entry a person would call something done: not a bookkeeping
  line, not a tool's result (the program wrote that, nobody did it), and
  not a record copied from another session. Antigravity's steps carry no
  actor yet, so they are counted apart as not labeled, never guessed.
- Window titles are among the most private text goodall holds. They are
  kept here only as the few longest-shown titles of an application's day,
  for the page to show when the person opens that row, and are left out of
  every record's printed form.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from pathlib import PurePosixPath
from typing import Any

from goodall.attribution.activitywatch import (
    ApplicationFocus,
    AwayFromKeyboard,
    UnfamiliarRecord,
    actions_from_bucket,
)
from goodall.attribution.timeline_entries import (
    KIND_ENTRY,
    KIND_TOOL_RESULT,
    KIND_UNFAMILIAR_ENTRY,
    SOURCE_ANTIGRAVITY,
    SOURCE_CLAUDE,
    SOURCE_CODEX,
    TimelineEntry,
)

# The agent tools as a person says them, by the timeline's source.
TOOL_NAMES = {SOURCE_CLAUDE: "Claude Code", SOURCE_CODEX: "Codex", SOURCE_ANTIGRAVITY: "Antigravity"}

# How many window titles an application's day keeps, the longest shown first.
MAXIMUM_TITLES = 6

# Label rules that mark a record copied from another session, which is not a step of this one.
COPY_LABEL_RULES = ("entry_copied_from_another_session", "codex_replayed_from_parent")

# The folder inside a Claude session's own folder that holds its subagents' transcripts.
SUBAGENTS_FOLDER_NAME = "subagents"

# The folder inside an Antigravity application folder that holds one folder for each conversation.
ANTIGRAVITY_CONVERSATIONS_FOLDER_NAME = "brain"


@dataclass(frozen=True)
class Span:
    """A stretch of time, from `started_at` up to `ended_at`."""

    started_at: datetime
    ended_at: datetime


@dataclass(frozen=True)
class FocusSpan:
    """An application's window was in front for a stretch of time. `title` is private."""

    started_at: datetime
    ended_at: datetime
    application: str
    title: str | None = field(repr=False)


@dataclass
class WatchedTime:
    """What ActivityWatch saw: the windows in front, and when the person was away from the keyboard."""

    focus: list[FocusSpan] = field(default_factory=list)
    away: list[Span] = field(default_factory=list)
    not_read: int = 0


@dataclass
class ApplicationDay:
    """One application on one day: seconds in front with the person at the keyboard.

    `work_block_seconds` is the part of `seconds` inside a work block.
    `titles` are its longest-shown window titles that day with their
    seconds, and `titles_left_out` counts the rest.
    """

    day: date
    application: str
    seconds: float = 0.0
    work_block_seconds: float = 0.0
    titles: list[tuple[str, float]] = field(default_factory=list, repr=False)
    titles_left_out: int = 0


@dataclass
class IdleDay:
    """The time on one day when a window was in front and the person was away from the keyboard."""

    day: date
    seconds: float = 0.0
    work_block_seconds: float = 0.0


@dataclass(frozen=True)
class WorkBlockSpan:
    """An ended work block, as much as the adding up needs: its id and when it ran."""

    id: str
    started_at: datetime
    ended_at: datetime


@dataclass
class AgentSessionDay:
    """The steps of one agent session on one day, inside one work block or outside any.

    `session` is the session's key in the timeline (its transcript's path),
    which the page turns into a number. `work_block_id` is None for steps
    outside every work block.
    """

    tool: str
    session: str
    day: date
    work_block_id: str | None
    person_steps: int = 0
    agent_steps: int = 0
    unlabeled_steps: int = 0


def watched_time_from(buckets: list[dict[str, Any]]) -> WatchedTime:
    """The windows in front and the spans away, from ActivityWatch buckets as it exports them.

    Each bucket is `{"id", "type", "hostname", "events"}`. A bucket may be
    given more than once (one for each copy): the longest version of each
    event is kept. An event no rule can read is counted in `not_read`.
    """
    watched = WatchedTime()
    longest: dict[tuple[str, object], tuple[datetime, datetime, ApplicationFocus | AwayFromKeyboard]] = {}
    for bucket in buckets:
        unfamiliar: list[UnfamiliarRecord] = []
        for started_at, action in actions_from_bucket(bucket, unfamiliar):
            if not isinstance(action, ApplicationFocus | AwayFromKeyboard):
                continue
            seconds = action.duration_seconds or 0.0
            # JSON can hold Infinity, NaN and numbers no time can be added to.
            if not (0.0 < seconds < 10 * 365 * 24 * 3600):
                continue
            ended_at = started_at + timedelta(seconds=seconds)
            identity: object = action.event_id if action.event_id is not None else action.timestamp
            key = (action.bucket_id, identity)
            earlier = longest.get(key)
            if earlier is None or (earlier[1] - earlier[0]) < (ended_at - started_at):
                longest[key] = (started_at, ended_at, action)
        watched.not_read += len(unfamiliar)
    for kept_started_at, kept_ended_at, kept in longest.values():
        if isinstance(kept, ApplicationFocus):
            watched.focus.append(FocusSpan(kept_started_at, kept_ended_at, kept.app, kept.title))
        else:
            watched.away.append(Span(kept_started_at, kept_ended_at))
    watched.focus.sort(key=lambda span: span.started_at)
    watched.away.sort(key=lambda span: span.started_at)
    return watched


def merged_spans(spans: list[Span]) -> list[Span]:
    """The same time as `spans` covers, as spans in time order that never touch or overlap."""
    merged: list[Span] = []
    for span in sorted(spans, key=lambda one: one.started_at):
        if merged and span.started_at <= merged[-1].ended_at:
            if span.ended_at > merged[-1].ended_at:
                merged[-1] = Span(merged[-1].started_at, span.ended_at)
        else:
            merged.append(span)
    return merged


def parts_inside(span: Span, merged: list[Span]) -> list[Span]:
    """The parts of `span` that are inside one of `merged`, which must be in time order and not overlap."""
    parts = []
    for other in merged:
        if other.ended_at <= span.started_at:
            continue
        if other.started_at >= span.ended_at:
            break
        parts.append(Span(max(span.started_at, other.started_at), min(span.ended_at, other.ended_at)))
    return parts


def parts_outside(span: Span, merged: list[Span]) -> list[Span]:
    """The parts of `span` that are inside none of `merged`."""
    parts = []
    cursor = span.started_at
    for inside in parts_inside(span, merged):
        if inside.started_at > cursor:
            parts.append(Span(cursor, inside.started_at))
        cursor = inside.ended_at
    if cursor < span.ended_at:
        parts.append(Span(cursor, span.ended_at))
    return parts


def parts_by_day(span: Span, time_zone: tzinfo | None) -> list[tuple[date, Span]]:
    """`span` cut at each local midnight, each part with the day it is on. `time_zone` None is this Mac's."""
    parts = []
    cursor = span.started_at.astimezone(time_zone)
    ended_at = span.ended_at.astimezone(time_zone)
    while cursor < ended_at:
        next_midnight = datetime.combine(cursor.date() + timedelta(days=1), time(0), tzinfo=cursor.tzinfo)
        # Trap: where the clocks change, the same wall time has another offset; ask the zone again.
        next_midnight = next_midnight.astimezone(UTC).astimezone(time_zone)
        part_end = min(ended_at, next_midnight)
        if part_end <= cursor:
            break
        parts.append((cursor.date(), Span(cursor, part_end)))
        cursor = part_end
    return parts


def seconds_of(spans: list[Span]) -> float:
    """How long `spans` last in all."""
    total = 0.0
    for span in spans:
        total += (span.ended_at - span.started_at).total_seconds()
    return total


def application_days(
    watched: WatchedTime, work_blocks: list[WorkBlockSpan], time_zone: tzinfo | None = None
) -> tuple[list[ApplicationDay], list[IdleDay]]:
    """Time by application for each day, and the idle time of each day set apart.

    Rows come in day order, and within a day the application longest in
    front first.
    """
    away = merged_spans(watched.away)
    blocks = merged_spans([Span(block.started_at, block.ended_at) for block in work_blocks])
    rows: dict[tuple[date, str], ApplicationDay] = {}
    title_seconds: dict[tuple[date, str], dict[str, float]] = {}
    idle: dict[date, IdleDay] = {}
    for focus in watched.focus:
        whole = Span(focus.started_at, focus.ended_at)
        for active in parts_outside(whole, away):
            for day, part in parts_by_day(active, time_zone):
                row = rows.setdefault((day, focus.application), ApplicationDay(day, focus.application))
                seconds = seconds_of([part])
                row.seconds += seconds
                row.work_block_seconds += seconds_of(parts_inside(part, blocks))
                if focus.title:
                    titles = title_seconds.setdefault((day, focus.application), {})
                    titles[focus.title] = titles.get(focus.title, 0.0) + seconds
        for idle_part in parts_inside(whole, away):
            for day, part in parts_by_day(idle_part, time_zone):
                idle_day = idle.setdefault(day, IdleDay(day))
                idle_day.seconds += seconds_of([part])
                idle_day.work_block_seconds += seconds_of(parts_inside(part, blocks))
    for key, row in rows.items():
        longest_first = sorted(title_seconds.get(key, {}).items(), key=lambda item: (-item[1], item[0]))
        row.titles = longest_first[:MAXIMUM_TITLES]
        row.titles_left_out = len(longest_first) - len(row.titles)
    ordered = sorted(rows.values(), key=lambda row: (row.day, -row.seconds, row.application))
    return ordered, sorted(idle.values(), key=lambda idle_day: idle_day.day)


def session_key_of(entry: TimelineEntry) -> str | None:
    """What makes an entry's agent session one, as text; None for an entry of no agent session.

    A Claude session's subagents write their own transcripts under
    `<session id>/subagents/`, and count as that session. An Antigravity
    conversation is its folder, `brain/<conversation id>`, wherever that
    is in the path: the whole transcript and its chunks are one. The same
    rule decides a session in goodall.export.metadata_export, which this
    directory may not import (AGENTS.md invariant 8).
    """
    parts = entry.raw_record.path.parts
    if entry.source == SOURCE_CLAUDE:
        for index in range(2, len(parts) - 1):
            if parts[index] == SUBAGENTS_FOLDER_NAME:
                return str(PurePosixPath(*parts[: index - 1], parts[index - 1] + ".jsonl"))
        return str(entry.raw_record.path)
    if entry.source == SOURCE_CODEX:
        return str(entry.raw_record.path)
    if entry.source == SOURCE_ANTIGRAVITY:
        if ANTIGRAVITY_CONVERSATIONS_FOLDER_NAME in parts[:-1]:
            return str(PurePosixPath(*parts[: parts.index(ANTIGRAVITY_CONVERSATIONS_FOLDER_NAME) + 2]))
        return str(PurePosixPath(*parts[:3]))
    return None


def is_a_step(entry: TimelineEntry) -> bool:
    """True for an entry the page counts as a step (see the module docstring)."""
    if entry.source not in TOOL_NAMES or entry.label_rule in COPY_LABEL_RULES:
        return False
    if entry.source == SOURCE_ANTIGRAVITY:
        return True
    return entry.kind not in (KIND_ENTRY, KIND_UNFAMILIAR_ENTRY, KIND_TOOL_RESULT) and entry.actor != "harness"


def agent_session_days(
    entries: list[TimelineEntry], work_blocks: list[WorkBlockSpan], time_zone: tzinfo | None = None
) -> list[AgentSessionDay]:
    """Each agent session's steps, by day and by the work block they fell in, in the order first met.

    `entries` must be in time order. A step belongs to the work block
    running at the moment it happened, both ends counted, or to none.
    """
    ordered_blocks = sorted(work_blocks, key=lambda block: block.started_at)
    rows: dict[tuple[str, date, str | None], AgentSessionDay] = {}
    block_index = 0
    for entry in entries:
        if not is_a_step(entry):
            continue
        session = session_key_of(entry)
        if session is None:
            continue
        while block_index < len(ordered_blocks) and ordered_blocks[block_index].ended_at < entry.started_at:
            block_index += 1
        work_block_id = None
        # Work blocks do not overlap, so the first one not yet over is the only one that can hold the step.
        if block_index < len(ordered_blocks) and ordered_blocks[block_index].started_at <= entry.started_at:
            work_block_id = ordered_blocks[block_index].id
        day = entry.started_at.astimezone(time_zone).date()
        row = rows.setdefault(
            (session, day, work_block_id), AgentSessionDay(TOOL_NAMES[entry.source], session, day, work_block_id)
        )
        if entry.actor == "human":
            row.person_steps += 1
        elif entry.actor == "ai":
            row.agent_steps += 1
        else:
            row.unlabeled_steps += 1
    return list(rows.values())

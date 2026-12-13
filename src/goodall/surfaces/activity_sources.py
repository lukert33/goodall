"""What the activity page shows, gathered from this account's own records into one document.

Who calls it: goodall.surfaces.activity_page, for `goodall activity`. That
module writes the page and waits for the export it asks for; this one reads.
The adding up is done by goodall.attribution.activity_summary, so this
module only finds things and lays them out as the page's script reads them.

Where each part comes from, all of it this macOS user account's own:

- **Work blocks**, with their workstream, notes, marked mistakes and what
  was asked: the eval's timeline and work block summaries
  (goodall.attribution.work_block_summary), as `goodall summary` reads them.
- **Agent steps**: the eval's timeline. Each Claude session's project is the
  repository its copied transcript worked in, asked of git through the runner.
- **Time by application**: the copies of ActivityWatch's data in the log
  directory (ADR 0016), read the way the timeline reads them, whatever the
  account mode, and only for an eval whose config includes ActivityWatch
  (`activitywatch = true`). An eval that leaves it out shows one line
  saying so and how to add it, and the rest of the page works. The page
  never asks a running ActivityWatch anything: what it shows is what was
  recorded.
- **Sessions outside the record**: the Claude Code, Codex and Antigravity
  sessions on this Mac since the first recorded day that the timeline does
  not hold, found as `goodall backfill` finds them
  (goodall.capture.backfill_inventory). Only that they happened, in which
  project and on which days: their steps are not read, which keeps the page
  quick to open on a Mac with months of history. In mixed account mode
  (ADR 0021) these are "everything else", the work outside any work block.
  In dedicated account mode they are few: today, the Antigravity
  conversations, which goodall copies and the timeline does not read yet.

Decisions a reader would otherwise reverse-engineer:

- The page covers the days the record covers: from the first work block,
  or the first thing ActivityWatch's copies hold, to the last thing
  recorded. It never opens on a fixed "last 30 days", most of
  which would be empty for an eval a week old.
- The timeline is built again only when it is missing or was built by
  other rules, as `goodall export metadata` does: `goodall stop` builds it
  when a work block ends, and building it at every run would make a person
  wait on a large record. Trap: a note written after the last work block
  ended shows once the timeline is next built (`goodall timeline --rebuild`).
- Nothing here raises for what it cannot read. A part that could not be
  read is empty and carries one plain line saying why, which the page shows
  in its place.
"""

import importlib.util
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import quote

from goodall.attribution import activity_summary, timeline, work_block_summary
from goodall.attribution.activity_summary import AgentSessionDay, WatchedTime, WorkBlockSpan
from goodall.attribution.timeline_entries import IN_LOG_DIRECTORY, SOURCE_CLAUDE, TimelineEntry
from goodall.attribution.work_block_summary import ROW_MISTAKE, ROW_NOTE, ROW_PROMPT, WorkBlockSummary
from goodall.capture import backfill_inventory
from goodall.capture.activitywatch_copies import BUCKETS_FILE_NAME, COPIES_FOLDER_NAME, EVENTS_FOLDER_NAME
from goodall.capture.backfill_command import goodall_started_from_settings, selection_from_flags
from goodall.capture.claude_family import claude_projects_folder
from goodall.capture.session_repositories import RepositoryFinder, repositories_of_sessions
from goodall.capture.verbatim_copies import list_folders
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.runner import Runner
from goodall.core.terminal import Failure

# The timeline's widest range: every entry it holds.
EARLIEST = datetime(1970, 1, 1).astimezone()
LATEST = datetime(9000, 1, 1).astimezone()

# How many work blocks the page holds, the latest ones, and how many of a work block's prompts it shows.
MAXIMUM_WORK_BLOCKS = 200
MAXIMUM_PROMPTS_SHOWN = 5

# The bucket types the page reads: the window in front, and whether the person was at the keyboard.
BUCKET_TYPES_READ = ("currentwindow", "afkstatus")

# Why there is no time by application to show, one plain line each.
NOTHING_COPIED_YET = (
    "Nothing from ActivityWatch has been recorded yet. Goodall copies it when a work block ends, so it shows "
    "after your next one."
)
NOT_IN_THIS_EVAL = (
    "ActivityWatch is not part of this eval, so there is no time by application to show. To add it, run "
    "goodall activitywatch add."
)


@dataclass
class ApplicationTimeRead:
    """What ActivityWatch gave: the buckets read, or one plain line saying why there are none."""

    buckets: list[dict[str, Any]] = field(default_factory=list)
    why_not: str | None = None


def buckets_from_copies(log_directory: Path) -> list[dict[str, Any]]:
    """Every bucket in every copy of ActivityWatch's data in the log directory, as ActivityWatch exports a bucket.

    A copy or a file that cannot be read is passed over: the page shows
    what could be read.
    """
    buckets: list[dict[str, Any]] = []
    copies_folder = log_directory / COPIES_FOLDER_NAME
    try:
        copy_names = list_folders(copies_folder)
    except OSError:
        return buckets
    for copy_name in copy_names:
        copy_folder = copies_folder / copy_name
        try:
            listed = json.loads((copy_folder / BUCKETS_FILE_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(listed, dict):
            continue
        for bucket_id, bucket in listed.items():
            if not isinstance(bucket, dict) or bucket.get("type") not in BUCKET_TYPES_READ:
                continue
            events_file = copy_folder / EVENTS_FOLDER_NAME / f"{quote(bucket_id, safe='')}.json"
            try:
                events = json.loads(events_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            buckets.append({"id": bucket_id, "type": bucket.get("type"), "events": events})
    return buckets


def application_time_read(eval_reading: EvalForThisAccount) -> ApplicationTimeRead:
    """Read what ActivityWatch recorded for this eval, or say in one line why there is nothing to show."""
    if not eval_reading.eval_config.activitywatch:
        return ApplicationTimeRead(why_not=NOT_IN_THIS_EVAL)
    buckets = buckets_from_copies(eval_reading.local_settings.log_directory.path)
    if not buckets:
        return ApplicationTimeRead(why_not=NOTHING_COPIED_YET)
    return ApplicationTimeRead(buckets=buckets)


def projects_of_sessions(runner: Runner, log_directory: Path, entries: list[TimelineEntry]) -> dict[str, str]:
    """The project each Claude session in the eval's records worked in, by the session's key: a repository's name."""
    session_files: dict[Path, str] = {}
    for entry in entries:
        if entry.source != SOURCE_CLAUDE or entry.raw_record.kept_in != IN_LOG_DIRECTORY:
            continue
        key = activity_summary.session_key_of(entry)
        if key is not None:
            session_files.setdefault(log_directory / key, key)
    projects: dict[str, str] = {}
    answers = repositories_of_sessions(RepositoryFinder(runner), list(session_files))
    for session_file, answer in answers.items():
        if answer.repository is not None:
            projects[session_files[session_file]] = answer.repository.name
    return projects


def day_text(moment: datetime, time_zone: tzinfo | None) -> str:
    """The local day a moment is on, as the page's script reads days: `2026-12-07`."""
    return moment.astimezone(time_zone).date().isoformat()


def clock_text(moment: datetime, time_zone: tzinfo | None) -> str:
    """The local time of a moment, to the minute: `09:30`."""
    return moment.astimezone(time_zone).strftime("%H:%M")


def work_block_for_page(summary: WorkBlockSummary, time_zone: tzinfo | None) -> dict[str, object]:
    """One work block as the page lists it: when, how long, its workstream and counts, and what opening it shows."""
    notes: list[dict[str, object]] = []
    mistakes: list[dict[str, object]] = []
    asked: list[dict[str, object]] = []
    asked_left_out = 0
    for row in summary.rows:
        shown: dict[str, object] = {"time": clock_text(row.at, time_zone), "text": row.text, "text_cut": row.text_cut}
        if row.kind == ROW_NOTE:
            notes.append(shown)
        elif row.kind == ROW_MISTAKE:
            shown["detail"] = row.detail
            mistakes.append(shown)
        elif row.kind == ROW_PROMPT and row.actor == "human" and row.text and not row.in_subagent:
            if len(asked) < MAXIMUM_PROMPTS_SHOWN:
                asked.append(shown)
            else:
                asked_left_out += 1
    return {
        "id": summary.id,
        "day": day_text(summary.started_at, time_zone),
        "started": clock_text(summary.started_at, time_zone),
        "ended": clock_text(summary.ended_at, time_zone),
        "ended_day": day_text(summary.ended_at, time_zone),
        "seconds": round((summary.ended_at - summary.started_at).total_seconds()),
        "workstream": summary.workstream,
        "prompts": summary.counts.get("prompts", 0),
        "replies": summary.counts.get("replies", 0),
        "tool_calls": summary.counts.get("tool_calls", 0),
        "notes": notes,
        "mistakes": mistakes,
        "asked": asked,
        "asked_left_out": asked_left_out,
    }


def agent_rows_for_page(
    session_days: list[AgentSessionDay], projects: dict[str, str], workstream_of: dict[str, str | None]
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """The agent steps as the page reads them, and the number each session was given in place of its key."""
    numbers: dict[str, int] = {}
    rows: list[dict[str, object]] = []
    for row in session_days:
        number = numbers.setdefault(row.session, len(numbers) + 1)
        rows.append(
            {
                "tool": row.tool,
                "session": number,
                "day": row.day.isoformat(),
                "work_block_id": row.work_block_id,
                "workstream": workstream_of.get(row.work_block_id) if row.work_block_id is not None else None,
                "project": projects.get(row.session),
                "recorded": True,
                "person_steps": row.person_steps,
                "agent_steps": row.agent_steps,
                "unlabeled_steps": row.unlabeled_steps,
            }
        )
    return rows, numbers


def sessions_outside_the_record(
    runner: Runner, first_day: str, last_day: str, recorded_sessions: list[str], next_number: int
) -> list[dict[str, object]]:
    """The agent sessions on this Mac in those days that the eval's records do not hold, a row for each day of each.

    `recorded_sessions` are the keys of the sessions the timeline holds. A
    Claude session is the same one when its id is the key's file name, a
    Codex thread when its id is in the key, and an Antigravity conversation
    when its id ends the key.
    """
    selection = selection_from_flags(first_day, last_day, [], [])
    if isinstance(selection, Failure):
        return []
    goodall_started, _problems = goodall_started_from_settings()
    inventory = backfill_inventory.find_history(
        selection, runner, claude_projects_folder(), backfill_inventory.desktop_sessions_folder(), goodall_started
    )
    recorded_names = set()
    for key in recorded_sessions:
        recorded_names.add(Path(key).name)
    rows: list[dict[str, object]] = []
    number = next_number

    def add(tool: str, project: Path | None, days: set[Any]) -> None:
        nonlocal number
        for day in sorted(days):
            rows.append(
                {
                    "tool": tool,
                    "session": number,
                    "day": day.isoformat(),
                    "work_block_id": None,
                    "workstream": None,
                    "project": project.name if project is not None else None,
                    "recorded": False,
                    "person_steps": 0,
                    "agent_steps": 0,
                    "unlabeled_steps": 0,
                }
            )
        number += 1

    for history in inventory.listed_histories(include_unattributed=True):
        for session in history.sessions:
            if f"{session.id}.jsonl" not in recorded_names:
                add(activity_summary.TOOL_NAMES["claude"], history.repository, session.active_days)
    for thread_history in inventory.listed_thread_histories(include_unattributed=True):
        for thread in thread_history.threads:
            if not any(thread.id in name for name in recorded_names):
                add(activity_summary.TOOL_NAMES["codex"], thread_history.repository, thread.active_days)
    for conversation in inventory.antigravity.conversations:
        if conversation.id not in recorded_names:
            add(activity_summary.TOOL_NAMES["antigravity"], None, conversation.active_days)
    return rows


def application_rows_for_page(
    watched: WatchedTime, blocks: list[WorkBlockSpan], time_zone: tzinfo | None
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Time by application and idle time, as the page reads them."""
    application_days, idle_days = activity_summary.application_days(watched, blocks, time_zone)
    rows: list[dict[str, object]] = []
    for row in application_days:
        titles = []
        for title, seconds in row.titles:
            titles.append({"title": title, "seconds": round(seconds)})
        rows.append(
            {
                "day": row.day.isoformat(),
                "application": row.application,
                "seconds": round(row.seconds),
                "work_block_seconds": round(row.work_block_seconds),
                "titles": titles,
                "titles_left_out": row.titles_left_out,
            }
        )
    idle: list[dict[str, object]] = []
    for idle_day in idle_days:
        idle.append(
            {
                "day": idle_day.day.isoformat(),
                "seconds": round(idle_day.seconds),
                "work_block_seconds": round(idle_day.work_block_seconds),
            }
        )
    return rows, idle


def redacted_record_can_be_made() -> bool:
    """True when goodall's optional scout extra is installed, which `goodall export scout --redact` needs."""
    return importlib.util.find_spec("inspect_scout") is not None and importlib.util.find_spec("inspect_ai") is not None


def gather_activity(
    runner: Runner, eval_reading: EvalForThisAccount, now: datetime, time_zone: tzinfo | None = None
) -> dict[str, object] | Failure:
    """Everything the activity page shows, as one JSON document; a failure when the timeline cannot be read.

    `time_zone` is the zone days are counted in; None is this Mac's.
    """
    settings = eval_reading.local_settings
    log_directory = settings.log_directory.path
    record_repo = settings.record_repo.path
    timeline_file = timeline.timeline_file_in(log_directory)
    if not timeline.is_current(timeline_file):
        build = timeline.build_timeline(log_directory, record_repo, now)
        if not build.built:
            return timeline.build_problems_failure(build)
    try:
        summaries = work_block_summary.summarize_work_blocks(
            log_directory, record_repo, timeline_file, limit=MAXIMUM_WORK_BLOCKS
        )
        entries = timeline.read_entries_overlapping(timeline_file, EARLIEST, LATEST)
    except sqlite3.Error:
        return timeline_unreadable_failure(timeline_file)

    blocks: list[WorkBlockSpan] = []
    workstream_of: dict[str, str | None] = {}
    work_blocks: list[dict[str, object]] = []
    for summary in summaries:
        blocks.append(WorkBlockSpan(summary.id, summary.started_at, summary.ended_at))
        workstream_of[summary.id] = summary.workstream
        work_blocks.append(work_block_for_page(summary, time_zone))

    session_days = activity_summary.agent_session_days(entries, blocks, time_zone)
    projects = projects_of_sessions(runner, log_directory, entries)
    agent_rows, numbers = agent_rows_for_page(session_days, projects, workstream_of)

    read = application_time_read(eval_reading)
    watched = activity_summary.watched_time_from(read.buckets)
    application_rows, idle_rows = application_rows_for_page(watched, blocks, time_zone)

    days = set()
    for row in [*application_rows, *idle_rows, *agent_rows, *work_blocks]:
        days.add(str(row["day"]))
    if days:
        agent_rows.extend(
            sessions_outside_the_record(runner, min(days), day_text(now, time_zone), list(numbers), len(numbers) + 1)
        )
        for row in agent_rows:
            days.add(str(row["day"]))
    first_day = min(days, default=None)
    last_day = max(days, default=None)
    work_block_days = [str(row["day"]) for row in work_blocks]
    if settings.account_mode == "mixed" and work_block_days:
        # Until earlier history can be opted in, the page covers the days of recorded work and no others.
        first_day = min(work_block_days)
        last_day = max(work_block_days)

    workstreams: list[str] = []
    for work_block in work_blocks:
        name = work_block["workstream"]
        if isinstance(name, str) and name not in workstreams:
            workstreams.append(name)
    return {
        "account_mode": settings.account_mode,
        "eval_name": eval_reading.eval_config.name,
        "first_day": first_day,
        "last_day": last_day,
        "application_time": {"why_not": read.why_not, "rows": application_rows, "idle": idle_rows},
        "agent_sessions": agent_rows,
        "work_blocks": work_blocks,
        "workstreams": workstreams,
        "maximum_work_blocks": MAXIMUM_WORK_BLOCKS,
        "redacted_record_can_be_made": redacted_record_can_be_made(),
    }


def timeline_unreadable_failure(timeline_file: Path) -> Failure:
    """The failure when the timeline is there but cannot be read."""
    return Failure(
        kind="activity_timeline_unreadable",
        what_happened=f"Goodall could not read the timeline at {timeline_file}, so no page was written.",
        why="The activity page adds up what the timeline holds, and the timeline is built from your records.",
        what_to_do_next="Build the timeline again, then run goodall activity again. Your records are untouched.",
        commands_to_try=("goodall timeline --rebuild", "goodall activity"),
    )

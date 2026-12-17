"""The setup page's history path: share the agent history already on this Mac (goodall-nbvm, goodall-j0lg).

A person whose agent did damage wants to show someone what happened. They
do not need an eval, a separate account or a record repo. The setup page's
first screen offers two choices: start a new record today (the page as it
always was) or share history already on this Mac. The second is a wizard
of seven screens, and this module is its Python half.

Who calls it: goodall.surfaces.setup_page. `history_for_page` gives the
page everything its screens show, when the page is written: nothing is
listening behind the page (ADR 0030), so the sessions and the steps are
written into it, and the clicks stay in the
browser until Make the export saves one answers file. The waiting
`goodall onboard` hands each file it finds to `read_history_file` and runs
a good one with `run_history_answers`.

What it does with the answers, in order:

1. Writes the person's words, and each step or range of steps they
   highlighted with the context they chose around it, as an incident file
   of version 4 (docs/export/evidence-header.md), so nobody edits TOML by
   hand.
2. Runs `goodall export metadata` on the history, as the command line
   would: the folders ticked become `--repo`, the first and last day
   `--since` and `--until`, the incident file `--incident`, and the
   format with the annotations recorded during goodall work blocks
   `--notes-and-mistakes` (goodall-kmq9). The
   export holds the whole range; the highlights and their windows mark it
   and cut nothing (goodall-5cxp). Its summary, evidence header first, is what the person sees in
   Terminal.
3. Writes and opens the wizard's last screen, Done
   (goodall.surfaces.history_summary_page): where the export is, what it
   holds, and the evidence header as the export has it.

Decisions a reader would otherwise reverse-engineer:

- The steps are read the way `goodall timeline --since --until` reads them
  (goodall.attribution.timeline_history.read_history_of), from the same
  inventory the sessions are counted from, so a step the page lists is one
  the export holds and its address is one the export finds.
- The page holds transcript text (goodall-fxs6): each step's contents, cut
  to a length (goodall.surfaces.history_step_contents), so the person can
  read and search their own history to find where it went wrong. That is
  acceptable because the page is theirs and is not the export: it is
  written for one run to the private folder every setup page is written to
  (goodall.surfaces.setup_page), on their own Mac, readable by their
  account alone, deleted when `goodall onboard` ends, and never inside
  `~/goodall-exports`, where the folder to send goes. It shows them nothing
  they could not open in the applications' own folders. The export gains
  none of it: it is still made by `goodall export metadata`, which keeps
  no text from a session, and the answers file the page saves carries
  addresses and times, never contents.
- The page offers the export's tiers, lowest first
  (docs/export/metadata-export.md, "The tiers"). What the person writes
  on these pages opens every export: it is what they mean to share. The
  notes and mistakes they recorded with goodall while they worked go
  only when they choose the format that names them. The page is told
  each one's kind and day, never its words, so it can say how many the
  days chosen hold, or that they hold none.
- The format with the records of the highlighted steps (metadata only
  for the rest of the range, goodall-q55e, goodall-3upe) is
  `--highlighted-records`. It needs a highlight to say which steps, so a
  file that asks for it with none writes the incident file, says to
  highlight a step and exits 1, rather than letting the export refuse
  with words about its flags.
- Not built yet, and said so rather than faked: the redacted record export
  of all of history. `goodall export scout --redact` reads an eval's log
  directory, not the history on this Mac. The page shows the choice and
  does not let it be chosen, which says where goodall is going; a file
  that asks for it anyway writes the incident file, says what is missing
  and exits 1, because the thing asked for did not happen.
- The page as it was before highlights saves `[[moment]]` tables and one
  `[window]` around them all. Each such step is written as a highlight of
  its own with that window as its context, until the page saves `[[highlight]]` tables itself (goodall-2mw8).
- The metadata export can only include folders, never leave them out, so
  unticking a folder means every other ticked folder goes in as `--repo`
  (the same sessions `goodall backfill --exclude` would leave). It has no
  way to add the sessions goodall could not place to a list of folders, so
  the page refuses that combination, and with every folder ticked and the
  unplaced group too, no `--repo` is given at all.
- Each agent app has a box that takes all of it or leaves it out
  (`agent_apps_left_out`, the owner's requests of 2026-12-15). A folder
  cannot stand in for it: two apps may have worked in one folder, and
  Antigravity keeps no folder for a conversation. With Claude Code and
  Codex both left out there is no folder to name, and the file names none.
  A file from before that list may say `include_antigravity = false`
  instead. One with neither leaves no app out, as its page said.
- The file is checked here by the rules the page's own script checks by
  (setup_page_history.js, historyProblemsIn); goodall's reading is the one
  that counts. Every text value is searched for a key in a format goodall
  recognizes and the file is refused, naming the place and never the value
  (AGENTS.md invariant 4).
- A file that is not a history file, or carries another page's code, is
  passed over (None), so a stale answers file in Downloads never stops a run.
- Output goes to `~/goodall-exports/`, in a folder of its own for each
  incident (goodall-q55e), named from a few safe characters of the
  person's words and the range of days, so it can be zipped and sent as it
  is: `the-agent-deleted-the-staging-database_2026-11-28_to_2026-12-08`.
  That folder holds the export alone. The incident file and the Done page
  are beside it, named the same with `.incident.toml` and `.summary.html`:
  the incident file holds the person's words before redaction and the
  records' paths, which hold project folder names, so it is not part of
  what is sent. The export refuses a folder that already holds other
  files, and replaces one an earlier run made, so running again with the
  same words and days is safe.
- `goodall onboard --answers` does not take a history file: sharing history
  is asked for on the page only.
"""

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from goodall.attribution import timeline_command, timeline_entries, timeline_history
from goodall.attribution.timeline_entries import TimelineEntry
from goodall.attribution.work_block_activity import activity_recorded_on_this_mac
from goodall.capture import backfill_inventory
from goodall.capture.backfill_command import goodall_started_from_settings, selection_from_flags
from goodall.capture.claude_family import claude_projects_folder
from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes, quoting
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export import notes_and_mistakes
from goodall.export.evidence_header import INCIDENT_FILE_SCHEMA_VERSION, MAXIMUM_WORDS_CHARACTERS
from goodall.export.metadata_export import MetadataExportRequest, record_repo_of_this_account, run_export_metadata
from goodall.export.redaction import Redactor
from goodall.setup.toml_writer import toml_text
from goodall.surfaces import history_reading, history_step_contents, history_summary_page, pages

STARTING_POINT = "history"
EXPORTS_FOLDER_NAME = "goodall-exports"
INCIDENT_FILE_SUFFIX = ".incident.toml"
SUMMARY_PAGE_SUFFIX = ".summary.html"
# The most characters of the person's words in an incident folder's name, and the name used when none of them is
# a letter or a digit goodall keeps.
MOST_NAME_CHARACTERS = 40
UNNAMED_INCIDENT = "incident"
# The export tiers, lowest first (goodall-kmq9). "metadata" opens with what the person entered on these pages;
# "notes_and_mistakes" adds the notes and mistakes they recorded with goodall in the days chosen, redacted.
# "redacted_highlights" adds the redacted records of the highlighted steps, metadata for the rest of the range
# (goodall-3upe). "redacted" is not built for history yet. The first keeps the word the page has always saved for
# it, so an answers file saved by an earlier page still reads.
SHARING_LEVEL_METADATA = "metadata"
SHARING_LEVEL_NOTES_AND_MISTAKES = "notes_and_mistakes"
SHARING_LEVEL_REDACTED_HIGHLIGHTS = "redacted_highlights"
SHARING_LEVELS = (
    SHARING_LEVEL_METADATA,
    SHARING_LEVEL_NOTES_AND_MISTAKES,
    SHARING_LEVEL_REDACTED_HIGHLIGHTS,
    "redacted",
)
SHARING_LEVELS_BUILT = (SHARING_LEVEL_METADATA, SHARING_LEVEL_NOTES_AND_MISTAKES, SHARING_LEVEL_REDACTED_HIGHLIGHTS)
CAN_BE_UNDONE_CHOICES = ("yes", "no", "unknown")
RECOVERED_CHOICES = ("yes", "no", "partly", "unknown")
SCHEMA_VERSION = 1
# The most steps a person can mark, or highlights they can make, on the page: far more than anyone makes, and few
# enough to read in a header.
MOST_MOMENTS = 50
HIGHLIGHT_STEP_KEYS = ("first", "last")

# The most steps the page holds in all. The page carries every step in its own text, so a Mac with a long busy
# history must not make a page too heavy to open. There is no limit on how far back the range can go, or how long it
# is: longitudinal history is the point (goodall-yrff). Only the steps held are capped.
MOST_STEPS_ON_THE_PAGE = 3000

# The applications as a person says them, by the timeline's source (goodall.attribution.timeline_entries).
CLAUDE_CODE = "Claude Code"
CODEX = "Codex"
ANTIGRAVITY = "Antigravity"
APPLICATION_NAMES = {
    timeline_entries.SOURCE_CLAUDE: CLAUDE_CODE,
    timeline_entries.SOURCE_CODEX: CODEX,
    timeline_entries.SOURCE_ANTIGRAVITY: ANTIGRAVITY,
}
# The agent apps whose work is chosen by folder. Antigravity keeps no folder for a conversation.
SOURCES_WITH_FOLDERS = {timeline_entries.SOURCE_CLAUDE, timeline_entries.SOURCE_CODEX}


@dataclass
class HighlightAnswer:
    """One highlight the page saved: its first step, its last for a range, and the context window around it.

    Each step is an event address as the page saved it (`kept_in`, `path`,
    `position`, and `content_block` and `kind` when given). Each end of the
    window is a time with a zone, or None for a side left open. `note` is
    the person's own words about this highlight, or "" when they wrote none.
    """

    first: dict[str, object]
    last: dict[str, object] | None
    window_started_at: datetime | None
    window_ended_at: datetime | None
    note: str = ""


@dataclass
class HistoryAnswers:
    """A history answers file that passed every check here.

    `repositories` are the folders ticked. `include_unplaced` is True when
    the sessions goodall could not place are ticked too, which the page
    allows only with every folder ticked. `agent_apps_left_out` are the
    agent apps the person left out whole, by their source in the timeline.
    `until` is the last day shared, or None for every day to now. `highlights` are the steps or ranges the
    person highlighted, in the order they made them, each with its own
    context window (docs/export/evidence-header.md).
    """

    since: date
    until: date | None
    highlights: list[HighlightAnswer]
    sharing_level: str
    repositories: list[str]
    include_unplaced: bool
    agent_apps_left_out: tuple[str, ...]
    include_activity: bool
    statement: str
    discovered_on: date | None
    environment: str
    lost: str
    can_be_undone: str
    recovered: str


def history_for_page(
    runner: Runner, now: datetime, report_progress: history_reading.ReportProgress | None = None
) -> dict[str, object]:
    """The history on this Mac as the page's script reads it: who worked where on which days, and each day's steps.

    It covers all the history on this Mac, in this Mac's time zone, from the
    earliest day any session was active to today:

    - `sessions` has one row for each Claude Code session, Codex thread and
      Antigravity conversation: its application, the folder it worked in
      (None when goodall could not place it) and the days it was active.
      The page counts them for the range the person picks.
    - `days` has each active day's steps in time order. The reading is
      `goodall timeline --since --until` (timeline_history.read_history_of),
      so a step's `address` is the event address an incident file's
      `[[moment]]` takes, and `what` is the timeline's own words for it.
      `at` is when it happened, in UTC to the second, which the context
      window is worked out from. `contents` is what the step said or did,
      read from its raw record and cut to a length (`shown_in_part` says
      when), or None when goodall has no words for it
      (goodall.surfaces.history_step_contents).
    - `notes_and_mistakes` has the kind and the day of each note and marked
      mistake recorded with goodall on this Mac, never its words
      (goodall.export.notes_and_mistakes.days_recorded), so "Choose export
      format" can say how many the days chosen hold. It is empty when
      goodall was never set up to record here.
    - `most_active_day` is the day with the most steps, which the page's
      date pickers open on.
    - `steps_left_out` counts the steps the page could not hold
      (MOST_STEPS_ON_THE_PAGE). The page holds the busiest day and the
      days beside it (days_to_hold), not the oldest steps.

    `report_progress`, when given, is called with (stage, done, total) as the
    reading goes (goodall.surfaces.history_reading): "looking" while the
    sessions are found, "reading" with how many of how many sessions are
    read, and "preparing" while the days are made up for the page.

    Never raises for what it cannot read: a Mac with no history gives empty
    lists, and the page says so.
    """

    def report(stage: str, done: int, total: int) -> None:
        if report_progress is not None:
            report_progress(stage, done, total)

    report("looking", 0, 0)
    last_day = now.astimezone().date()
    first_day = last_day
    document: dict[str, object] = {
        "first_day": first_day.isoformat(),
        "last_day": last_day.isoformat(),
        "most_active_day": last_day.isoformat(),
        "home_folder": str(Path.home()),
        "export_folder": pages.as_written_for_people(Path.home() / EXPORTS_FOLDER_NAME),
        "notes_and_mistakes": notes_and_mistakes.days_recorded(record_repo_of_this_account()),
        "activity": None,
        "sessions": [],
        "days": [],
        "steps_left_out": 0,
    }
    # No first day: the range starts wherever the history does.
    selection = selection_from_flags(None, last_day.isoformat(), [], [])
    if isinstance(selection, Failure):
        return document
    goodall_started, _settings_problems = goodall_started_from_settings()
    projects_folder = claude_projects_folder()
    inventory = backfill_inventory.find_history(
        selection, runner, projects_folder, backfill_inventory.desktop_sessions_folder(), goodall_started
    )
    sessions, folders = sessions_for_page(inventory, projects_folder)
    document["sessions"] = sessions
    for row in sessions:
        for day_name in row["days"]:  # type: ignore[attr-defined]
            if day_name < first_day.isoformat():
                first_day = date.fromisoformat(day_name)
    document["first_day"] = first_day.isoformat()
    read = timeline_history.read_history_of(
        inventory, selection, now, on_progress=lambda done, total: report("reading", done, total)
    )
    report("preparing", 0, 0)
    steps_of_the_page: list[TimelineEntry] = []
    step_counts: dict[str, int] = {}
    for entry in read.entries:
        if not is_a_step(entry):
            continue
        steps_of_the_page.append(entry)
        day_name = entry.started_at.astimezone().strftime("%Y-%m-%d")
        step_counts[day_name] = step_counts.get(day_name, 0) + 1
    days_held = set(days_to_hold(step_counts, MOST_STEPS_ON_THE_PAGE))
    steps_left_out = 0
    held: list[TimelineEntry] = []
    for entry in steps_of_the_page:
        day_name = entry.started_at.astimezone().strftime("%Y-%m-%d")
        if day_name not in days_held or len(held) >= MOST_STEPS_ON_THE_PAGE:
            steps_left_out += 1
            continue
        held.append(entry)
    contents = history_step_contents.contents_of_entries(held, record_folders_of(inventory, projects_folder))
    days: list[PageDay] = []
    for entry, entry_contents in zip(held, contents, strict=True):
        local = entry.started_at.astimezone()
        day = local.strftime("%Y-%m-%d")
        if not days or days[-1].day != day:
            days.append(PageDay(day=day, steps=[]))
        days[-1].steps.append(step_for_page(entry, local, folders, entry_contents))
    most_steps = 0
    days_for_page: list[dict[str, object]] = []
    for page_day in days:
        days_for_page.append({"day": page_day.day, "steps": page_day.steps})
        if len(page_day.steps) > most_steps:
            most_steps = len(page_day.steps)
            document["most_active_day"] = page_day.day
    document["days"] = days_for_page
    document["steps_left_out"] = steps_left_out
    document["activity"] = activity_for_page(first_day, last_day)
    return document


def activity_for_page(first_day: date, last_day: date) -> dict[str, object] | None:
    """The person's own activity inside work blocks, for the page's card, lane and lines; None when there is none.

    It comes from goodall.attribution.work_block_activity, the same
    function `goodall export metadata --activity` calls, and each day's
    seconds are rounded the way the export rounds them, so the page's
    figures are the export's. The page only adds the days the person
    chooses. None when goodall was never set up here, holds no copy of
    ActivityWatch's data, or no work block in the days has activity: the
    page then mentions ActivityWatch nowhere (the owner's rule,
    2026-12-15). Application names are the export's: one goodall has no
    name for is `other_application`.

    `days` has each day's seconds in front by application and away from the
    keyboard. `spans` has each stretch cut to one day, as seconds since
    local midnight, for the lane under the agents' in the overview.
    """
    activity = activity_recorded_on_this_mac(first_day, last_day)
    if activity is None or not activity.spans:
        return None
    days: list[dict[str, object]] = []
    for totals in activity.days:
        applications: dict[str, int] = {}
        for application, seconds in totals.seconds_by_application.items():
            applications[application] = round(seconds)
        days.append(
            {
                "day": totals.day.isoformat(),
                "applications": applications,
                "away_seconds": round(totals.away_from_keyboard_seconds),
            }
        )
    spans: list[dict[str, object]] = []
    for span in activity.spans:
        started_at = span.started_at.astimezone()
        midnight = started_at.replace(hour=0, minute=0, second=0, microsecond=0)
        from_seconds = (started_at - midnight).total_seconds()
        spans.append(
            {
                "day": started_at.date().isoformat(),
                "from": round(from_seconds),
                "to": round(from_seconds + (span.ended_at - span.started_at).total_seconds()),
                "kind": span.kind,
            }
        )
    return {"days": days, "spans": spans}


def days_to_hold(step_counts: dict[str, int], most_steps: int) -> list[str]:
    """The days whose steps the page holds, in date order: the busiest day, then days beside it while they fit.

    Holding the first steps in time order would, on a busy history, fill the
    page with the oldest day and open the date pickers there. Neighbors are
    the adjacent days that have steps, the later one tried first because
    recent work is likelier to be looked at; each is taken only whole, and
    taking stops when neither side fits. The busiest day is always held,
    and the caller cuts it to `most_steps` when it alone is more.
    """
    if not step_counts:
        return []
    ordered = sorted(step_counts)
    busiest_index = 0
    for index, day_name in enumerate(ordered):
        if step_counts[day_name] > step_counts[ordered[busiest_index]]:
            busiest_index = index
    first_index = busiest_index
    last_index = busiest_index
    total = step_counts[ordered[busiest_index]]
    while True:
        grew = False
        if last_index + 1 < len(ordered) and total + step_counts[ordered[last_index + 1]] <= most_steps:
            last_index += 1
            total += step_counts[ordered[last_index]]
            grew = True
        if first_index > 0 and total + step_counts[ordered[first_index - 1]] <= most_steps:
            first_index -= 1
            total += step_counts[ordered[first_index]]
            grew = True
        if not grew:
            break
    return ordered[first_index : last_index + 1]


@dataclass
class PageDay:
    """One day on the page and its steps, in time order."""

    day: str
    steps: list[dict[str, object]]


@dataclass
class FoldersOfRecords:
    """Where each raw record's session worked, so a step can be listed under the folder that chooses it.

    - `of_claude_sessions` is keyed by a session's project folder and id,
      the first two parts of its transcript's path inside Claude Code's
      projects folder; a subagent's transcript is kept under the same two.
    - `of_codex_threads` is keyed by the thread's id, which is part of its
      rollout file's name.
    """

    of_claude_sessions: dict[tuple[str, str], str | None]
    of_codex_threads: dict[str, str | None]


def sessions_for_page(
    inventory: backfill_inventory.Inventory, projects_folder: Path
) -> tuple[list[dict[str, object]], FoldersOfRecords]:
    """A row for each session, thread and conversation found, and the folder each record's session worked in."""
    rows: list[dict[str, object]] = []
    folders = FoldersOfRecords(of_claude_sessions={}, of_codex_threads={})
    for history in inventory.listed_histories(include_unattributed=True):
        folder = None if history.repository is None else str(history.repository)
        for session in history.sessions:
            rows.append(session_row(CLAUDE_CODE, folder, session.active_days))
            for transcript in session.transcripts:
                try:
                    parts = transcript.relative_to(projects_folder).parts
                except ValueError:
                    continue
                if len(parts) >= 2:
                    folders.of_claude_sessions[(parts[0], session.id)] = folder
    for thread_history in inventory.listed_thread_histories(include_unattributed=True):
        folder = None if thread_history.repository is None else str(thread_history.repository)
        for thread in thread_history.threads:
            rows.append(session_row(CODEX, folder, thread.active_days))
            folders.of_codex_threads[thread.id] = folder
    for conversation in inventory.antigravity.conversations:
        rows.append(session_row(ANTIGRAVITY, None, conversation.active_days))
    return rows, folders


def record_folders_of(
    inventory: backfill_inventory.Inventory, projects_folder: Path
) -> history_step_contents.RecordFolders:
    """The folders the steps' pointers lead into, so each step's contents can be read from its raw record."""
    codex_folders: list[Path] = []
    for thread_history in inventory.listed_thread_histories(include_unattributed=True):
        for thread in thread_history.threads:
            if thread.folder is not None and thread.folder not in codex_folders:
                codex_folders.append(thread.folder)
    gemini_folder = None
    for conversation in inventory.antigravity.conversations:
        gemini_folder = conversation.application_folder.parent
    return history_step_contents.RecordFolders(projects_folder, codex_folders, gemini_folder)


def session_row(application: str, folder: str | None, active_days: set[date]) -> dict[str, object]:
    """One session as the page counts it. Antigravity keeps no folder, so no folder chooses its conversations."""
    days = []
    for day in sorted(active_days):
        days.append(day.isoformat())
    return {
        "application": application,
        "folder": folder,
        "chosen_by_folder": application != ANTIGRAVITY,
        "days": days,
    }


def is_a_step(entry: TimelineEntry) -> bool:
    """True for an entry the page lists (the rule is timeline_command.is_a_listed_step, which an export shares)."""
    return timeline_command.is_a_listed_step(entry)


def step_for_page(
    entry: TimelineEntry,
    local: datetime,
    folders: FoldersOfRecords,
    contents: history_step_contents.StepContents | None = None,
) -> dict[str, object]:
    """One step as the page lists it: when, which application, who, what, its contents and its event address."""
    application = application_name(entry.source)
    return {
        "time": local.strftime("%H:%M:%S"),
        "at": entry.started_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "contents": None if contents is None else contents.text,
        "shown_in_part": contents is not None and contents.shown_in_part,
        "application": application,
        "actor": entry.actor,
        "kind": entry.kind,
        "line_type": entry.line_type,
        "tool": entry.tool,
        "what": timeline_command.describe_what(entry),
        "folder": folder_of_step(entry, application, folders),
        "chosen_by_folder": application != ANTIGRAVITY,
        "address": timeline_command.entry_as_json(entry)["address"],
    }


def folder_of_step(entry: TimelineEntry, application: str, folders: FoldersOfRecords) -> str | None:
    """The folder the step's session worked in; None when goodall could not place it, or it has none."""
    path = entry.raw_record.path
    if application == CLAUDE_CODE and len(path.parts) >= 2:
        session_id = path.parts[1].removesuffix(".jsonl")
        return folders.of_claude_sessions.get((path.parts[0], session_id))
    if application == CODEX:
        for thread_id, folder in folders.of_codex_threads.items():
            if thread_id in path.name:
                return folder
    return None


def application_name(source: str) -> str:
    """The name of the application that wrote a step, as a person says it, from the timeline's source."""
    return APPLICATION_NAMES.get(source, "Another program")


def read_history_file(candidate: Path, expected_one_time_code: str) -> HistoryAnswers | list[Failure] | None:
    """Read `candidate` as this page's history answers.

    None when it is not one: not readable, not TOML, no `starting_point =
    "history"`, or another page's code. A list of failures when it is this
    page's history file and something in it is wrong.
    """
    try:
        text = candidate.read_text(encoding="utf-8")
        table = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if table.get("starting_point") != STARTING_POINT or table.get("one_time_code") != expected_one_time_code:
        return None
    places = problem_places_in(table)
    if places:
        return [refused_failure(places)]
    return answers_from(table)


def problem_places_in(table: dict[str, object]) -> list[str]:
    """What is wrong with the history answers, naming places and never values."""
    places: list[str] = []
    if table.get("schema_version") != SCHEMA_VERSION:
        places.append("schema_version must be 1")
    since = table.get("since")
    if not isinstance(since, date):
        places.append("since must be a date such as 2026-11-23")
    if "until" in table:
        until = table["until"]
        if not isinstance(until, date):
            places.append("until must be a date such as 2026-11-24")
        elif isinstance(since, date) and until < since:
            places.append("until must not be before since")
    if "highlight" in table and ("moment" in table or "window" in table):
        places.append("give [[highlight]] or [[moment]], not both")
    places.extend(moment_problem_places(table.get("moment")))
    places.extend(window_problem_places(table.get("window")))
    places.extend(highlight_problem_places(table.get("highlight")))
    if table.get("sharing_level") not in SHARING_LEVELS:
        places.append('sharing_level must be "metadata", "notes_and_mistakes", "redacted_highlights" or "redacted"')
    folders = table.get("folders")
    if not isinstance(folders, dict) or not isinstance(folders.get("include"), list):
        places.append("[folders] include must be a list of folders")
    else:
        for folder in folders["include"]:
            if not isinstance(folder, str) or not folder.startswith("/"):
                places.append("[folders] include must hold full folder paths")
                break
        left_out = agent_apps_left_out_in(folders)
        if left_out is None:
            places.append("[folders] agent_apps_left_out must be a list of agent apps goodall knows")
        elif set(left_out) == set(APPLICATION_NAMES):
            places.append("[folders] agent_apps_left_out must leave at least one agent app in")
        elif (
            not folders["include"]
            and folders.get("include_unplaced") is not True
            and not SOURCES_WITH_FOLDERS.issubset(left_out)
        ):
            places.append("[folders] include must name at least one folder")
        if not isinstance(folders.get("include_antigravity", True), bool):
            places.append("[folders] include_antigravity must be true or false")
    activity_table = table.get("activity", {})
    if not isinstance(activity_table, dict) or not isinstance(activity_table.get("include", False), bool):
        places.append("[activity] include must be true or false")
    incident = table.get("incident")
    if not isinstance(incident, dict):
        places.append("[incident] is missing")
        return places
    statement = incident.get("statement")
    if not isinstance(statement, str) or not statement.strip():
        places.append("[incident] statement must say what happened")
    if incident.get("can_be_undone") not in CAN_BE_UNDONE_CHOICES:
        places.append("[incident] can_be_undone must be yes, no or unknown")
    if incident.get("recovered") not in RECOVERED_CHOICES:
        places.append("[incident] recovered must be yes, no, partly or unknown")
    if "discovered_on" in incident and not isinstance(incident["discovered_on"], date):
        places.append("[incident] discovered_on must be a date such as 2026-12-03")
    for key in ("statement", "environment", "lost"):
        value = incident.get(key)
        if value is not None and not isinstance(value, str):
            places.append(f"[incident] {key} must be text")
        elif isinstance(value, str) and quoting.key_format_in(value) is not None:
            places.append(f"[incident] {key} looks like a key")
    return places


def activity_table_of(table: dict[str, object]) -> dict[str, object]:
    """The `[activity]` table of an answers file, or an empty one: a file from a page before it never had one."""
    activity = table.get("activity")
    return activity if isinstance(activity, dict) else {}


def agent_apps_left_out_in(folders: dict[str, object]) -> tuple[str, ...] | None:
    """The agent apps the file leaves out, in goodall's own order; None when the file's list cannot be read.

    Never a guess: an unfamiliar name read as "leave nothing out" would
    share what the person meant to keep.
    """
    named = folders.get("agent_apps_left_out", [])
    if not isinstance(named, list):
        return None
    for source in named:
        if not isinstance(source, str) or source not in APPLICATION_NAMES:
            return None
    left_out = []
    for source in APPLICATION_NAMES:
        # The key an older page saved, when Antigravity was the one app that could be left out.
        older_page_left_it_out = (
            source == timeline_entries.SOURCE_ANTIGRAVITY and folders.get("include_antigravity", True) is False
        )
        if source in named or older_page_left_it_out:
            left_out.append(source)
    return tuple(left_out)


def moment_problem_places(moments: object) -> list[str]:
    """What is wrong with the `[[moment]]` tables the page saved (none, one or several), naming places, never values."""
    if moments is None:
        return []
    if not isinstance(moments, list) or not moments:
        return ["[[moment]] must be a table"]
    if len(moments) > MOST_MOMENTS:
        return [f"[[moment]] must be given at most {MOST_MOMENTS} times"]
    places: list[str] = []
    for moment in moments:
        for place in one_moment_problem_places(moment):
            if place not in places:
                places.append(place)
    return places


def one_moment_problem_places(moment: object, place: str = "[[moment]]") -> list[str]:
    """What is wrong with one `[[moment]]` table, or one step of a highlight when `place` names it."""
    if not isinstance(moment, dict):
        return [f"{place} must be a table"]
    places: list[str] = []
    for key in ("kept_in", "path"):
        if not isinstance(moment.get(key), str) or not moment[key]:
            places.append(f"{place} {key} must be text")
    for key in ("position", "content_block"):
        value = moment.get(key)
        if key == "position" and (not isinstance(value, int) or isinstance(value, bool)):
            places.append(f"{place} position must be a whole number")
        if key == "content_block" and key in moment and (not isinstance(value, int) or isinstance(value, bool)):
            places.append(f"{place} content_block must be a whole number")
    if "kind" in moment and not isinstance(moment["kind"], str):
        places.append(f"{place} kind must be text")
    return places


def highlight_problem_places(highlights: object) -> list[str]:
    """What is wrong with the `[[highlight]]` tables the page saved (none, one or several), naming places."""
    if highlights is None:
        return []
    if not isinstance(highlights, list) or not highlights:
        return ["[[highlight]] must be a table"]
    if len(highlights) > MOST_MOMENTS:
        return [f"[[highlight]] must be given at most {MOST_MOMENTS} times"]
    places: list[str] = []
    for highlight in highlights:
        found = ["[[highlight]] must be a table"]
        if isinstance(highlight, dict):
            found = one_highlight_problem_places(highlight)
        for place in found:
            if place not in places:
                places.append(place)
    return places


def one_highlight_problem_places(highlight: dict[str, object]) -> list[str]:
    """What is wrong with one `[[highlight]]` table: its first step, its last if any, and its window."""
    if "first" not in highlight:
        return ["[[highlight]] first must be a step, given by its address"]
    places: list[str] = []
    for key in HIGHLIGHT_STEP_KEYS:
        if key in highlight:
            places.extend(one_moment_problem_places(highlight[key], f"[[highlight]] {key}"))
    places.extend(window_problem_places(highlight.get("window"), "[[highlight]] [highlight.window]"))
    note = highlight.get("note")
    if note is not None and not isinstance(note, str):
        places.append("[[highlight]] note must be text")
    elif isinstance(note, str) and quoting.key_format_in(note) is not None:
        places.append("[[highlight]] note looks like a key")
    elif isinstance(note, str) and len(note.strip()) > MAXIMUM_WORDS_CHARACTERS:
        # Refused here, where the person can shorten it, rather than by the export after the incident file is written.
        places.append(f"[[highlight]] note must be at most {MAXIMUM_WORDS_CHARACTERS} characters")
    return places


def window_problem_places(window: object, place: str = "[window]") -> list[str]:
    """What is wrong with a context window the page saved, `[window]` or a highlight's; none is fine."""
    if window is None:
        return []
    if not isinstance(window, dict):
        return [f"{place} must be a table"]
    places: list[str] = []
    for key in ("started_at", "ended_at"):
        if key in window and (not isinstance(window[key], datetime) or window[key].tzinfo is None):
            places.append(f"{place} {key} must be a time with a zone, such as 2026-12-03T18:05:00Z")
    if not places and "started_at" in window and "ended_at" in window and window["started_at"] > window["ended_at"]:
        places.append(f"{place} ended_at must not be before started_at")
    return places


def refused_failure(places: list[str]) -> Failure:
    """The failure for a history file with problems."""
    return Failure(
        kind="history_answers_refused",
        what_happened="Goodall did not use the history answers: " + "; ".join(places) + ".",
        why="Each of those has to be right before goodall shares anything. Nothing was shared.",
        what_to_do_next=(
            "Change that answer on the setup page, which is still open, and press Make the export again. "
            "Goodall keeps waiting. Press Control-C to stop."
        ),
    )


def answers_from(table: dict[str, object]) -> HistoryAnswers:
    """The answers in a table `problem_places_in` passed."""
    folders = table["folders"]
    incident = table["incident"]
    since = table["since"]
    assert isinstance(folders, dict) and isinstance(incident, dict) and isinstance(since, date)
    until = table.get("until")
    highlights: list[HighlightAnswer] = []
    given_highlights = table.get("highlight")
    if isinstance(given_highlights, list):
        for highlight in given_highlights:
            assert isinstance(highlight, dict)
            last = highlight.get("last")
            note = highlight.get("note")
            started_at, ended_at = window_ends(highlight.get("window"))
            highlights.append(
                HighlightAnswer(
                    first=dict(highlight["first"]),
                    last=dict(last) if isinstance(last, dict) else None,
                    window_started_at=started_at,
                    window_ended_at=ended_at,
                    note=note.strip() if isinstance(note, str) else "",
                )
            )
    # The page before highlights: each marked step, with the one window shared around them all.
    given_moments = table.get("moment")
    if isinstance(given_moments, list):
        started_at, ended_at = window_ends(table.get("window"))
        for moment in given_moments:
            if isinstance(moment, dict):
                highlights.append(HighlightAnswer(dict(moment), None, started_at, ended_at))
    discovered = incident.get("discovered_on")
    repositories = []
    for folder in folders["include"]:
        repositories.append(str(folder))
    return HistoryAnswers(
        since=since,
        until=until if isinstance(until, date) else None,
        highlights=highlights,
        sharing_level=str(table["sharing_level"]),
        repositories=repositories,
        include_unplaced=folders.get("include_unplaced") is True,
        agent_apps_left_out=agent_apps_left_out_in(folders) or (),
        include_activity=activity_table_of(table).get("include") is True,
        statement=str(incident["statement"]).strip(),
        discovered_on=discovered if isinstance(discovered, date) else None,
        environment=str(incident.get("environment", "")).strip(),
        lost=str(incident.get("lost", "")).strip(),
        can_be_undone=str(incident["can_be_undone"]),
        recovered=str(incident["recovered"]),
    )


def window_ends(window: object) -> tuple[datetime | None, datetime | None]:
    """The start and the end of a context window the page saved, each None when that side was left open."""
    started_at = None
    ended_at = None
    if isinstance(window, dict):
        if isinstance(window.get("started_at"), datetime):
            started_at = window["started_at"]
        if isinstance(window.get("ended_at"), datetime):
            ended_at = window["ended_at"]
    return started_at, ended_at


def incident_file_text(answers: HistoryAnswers) -> str:
    """The incident file (docs/export/evidence-header.md) these answers describe."""
    lines = [f"schema_version = {INCIDENT_FILE_SCHEMA_VERSION}", f"claim = {toml_text(answers.statement)}"]
    if answers.discovered_on is not None:
        lines.append(f"discovered_on = {answers.discovered_on.isoformat()}")
    if answers.environment:
        lines.append(f"environment = {toml_text(answers.environment)}")
    if answers.lost:
        lines.append(f"lost = {toml_text(answers.lost)}")
    lines.append(f"can_be_undone = {toml_text(answers.can_be_undone)}")
    lines.append(f"recovered = {toml_text(answers.recovered)}")
    for highlight in answers.highlights:
        lines.append("")
        lines.append("[[highlight]]")
        lines.append(f"first = {step_text(highlight.first)}")
        if highlight.last is not None:
            lines.append(f"last = {step_text(highlight.last)}")
        # An empty note is left out: the incident file refuses a note that holds no words.
        if highlight.note:
            lines.append(f"note = {toml_text(highlight.note)}")
        if highlight.window_started_at is not None or highlight.window_ended_at is not None:
            lines.append("[highlight.window]")
            if highlight.window_started_at is not None:
                lines.append(f"started_at = {toml_time(highlight.window_started_at)}")
            if highlight.window_ended_at is not None:
                lines.append(f"ended_at = {toml_time(highlight.window_ended_at)}")
    return "\n".join(lines) + "\n"


def step_text(step: dict[str, object]) -> str:
    """A step's event address as a TOML inline table: { kept_in = "...", path = "...", position = 42 }."""
    parts = [
        f"kept_in = {toml_text(str(step['kept_in']))}",
        f"path = {toml_text(str(step['path']))}",
        f"position = {step['position']}",
    ]
    content_block = step.get("content_block")
    if isinstance(content_block, int) and not isinstance(content_block, bool):
        parts.append(f"content_block = {step['content_block']}")
    if isinstance(step.get("kind"), str):
        parts.append(f"kind = {toml_text(str(step['kind']))}")
    return "{ " + ", ".join(parts) + " }"


def incident_folder_name(statement: str, since: date, until: date) -> str:
    """The name of an incident's folder in ~/goodall-exports: a few safe characters of the person's words, and the days.

    The folder is what the person sends, so its name is made from their
    words after redaction (policy version 0, as the evidence header's are),
    with each placeholder left out: an address, a key or an email in the
    words never reaches the name. Only lowercase letters, digits and single
    hyphens are kept, so the name is safe in any file system and any zip
    tool, and an accented letter is kept without its accent. The words are
    cut at the last whole word inside MOST_NAME_CHARACTERS, or inside a word
    when the first is longer.
    """
    redacted = Redactor([]).redact_text(statement, guess_random_looking=True)
    without_placeholders = re.sub(r"\[[A-Z_]+_\d+\]", " ", redacted)
    plain = unicodedata.normalize("NFKD", without_placeholders).encode("ascii", "ignore").decode("ascii").lower()
    words = re.findall(r"[a-z0-9]+", plain)
    name = ""
    for word in words:
        longer = word if not name else f"{name}-{word}"
        if len(longer) > MOST_NAME_CHARACTERS:
            if not name:
                name = word[:MOST_NAME_CHARACTERS]
            break
        name = longer
    if not name:
        name = UNNAMED_INCIDENT
    days = since.isoformat()
    if until != since:
        days = f"{since.isoformat()}_to_{until.isoformat()}"
    return f"{name}_{days}"


def toml_time(moment: datetime) -> str:
    """A moment as TOML writes one, in UTC to the second: 2026-12-03T18:05:37Z."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_history_answers(
    terminal: Terminal, runner: Runner, clock: Clock, answers: HistoryAnswers, exports_folder: Path | None = None
) -> int:
    """Write the incident file and run the export these answers ask for; return the exit code.

    With no `until`, the range runs to today, by this Mac's clock, and the
    folder's name says so.
    """
    folder = exports_folder if exports_folder is not None else Path.home() / EXPORTS_FOLDER_NAME
    until = answers.until if answers.until is not None else clock().astimezone().date()
    name = incident_folder_name(answers.statement, answers.since, until)
    incident_file = folder / f"{name}{INCIDENT_FILE_SUFFIX}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        incident_file.write_text(incident_file_text(answers), encoding="utf-8")
    except OSError as error:
        terminal.show_failures([incident_not_written_failure(folder, str(error.strerror))])
        return exit_codes.ERROR
    terminal.show_paragraph(f"Goodall wrote what you said happened to {incident_file}.")
    if answers.sharing_level not in SHARING_LEVELS_BUILT:
        terminal.show_failures([redacted_not_built_failure(incident_file)])
        return exit_codes.ERROR
    if answers.sharing_level == SHARING_LEVEL_REDACTED_HIGHLIGHTS and not answers.highlights:
        terminal.show_failures([no_highlight_failure(incident_file)])
        return exit_codes.ERROR
    repositories: list[Path] = []
    if not answers.include_unplaced:
        for repository in answers.repositories:
            repositories.append(Path(repository))
    export_folder = folder / name
    request = MetadataExportRequest(
        since=answers.since,
        until=answers.until,
        repositories=repositories,
        output=export_folder,
        as_json=False,
        incident=incident_file,
        steps_only=True,
        notes_and_mistakes=answers.sharing_level == SHARING_LEVEL_NOTES_AND_MISTAKES,
        highlighted_records=answers.sharing_level == SHARING_LEVEL_REDACTED_HIGHLIGHTS,
        agent_apps_left_out=answers.agent_apps_left_out,
        activity=answers.include_activity,
    )
    exit_code = run_export_metadata(terminal, runner, clock, request)
    if exit_code != exit_codes.SUCCESS:
        return exit_code
    show_where_it_is(terminal, runner, folder, export_folder)
    return exit_code


def show_where_it_is(terminal: Terminal, runner: Runner, exports_folder: Path, export_folder: Path) -> None:
    """Say where the export is and what to do with it, and open the wizard's last screen, Done, saying the same.

    A page that cannot be written or opened changes nothing: the export is
    made, and the Terminal has said where it is.
    """
    terminal.show_paragraph(what_was_made_sentence(export_folder))
    summary = history_summary_page.summary_of(export_folder)
    page_text = history_summary_page.page_for(summary, export_folder)
    try:
        page = pages.write_private_page(exports_folder, f"{export_folder.name}{SUMMARY_PAGE_SUFFIX}", page_text)
    except OSError:
        return
    pages.open_in_browser(runner, page)


def what_was_made_sentence(export_folder: Path) -> str:
    """One paragraph: where the export is, and what to do with it."""
    return (
        f"Your export is ready in {pages.as_written_for_people(export_folder)}. Nothing has been sent: send that "
        "folder to whoever you want to show what happened."
    )


def incident_not_written_failure(folder: Path, problem: str) -> Failure:
    """Nothing could be written in ~/goodall-exports."""
    return Failure(
        kind="history_incident_not_written",
        what_happened=f"Goodall could not write your incident file in {folder}: {problem}.",
        why="Nothing was shared.",
        what_to_do_next=f"Make sure you can write to {folder}, then press Make the export on the setup page again.",
    )


def redacted_not_built_failure(incident_file: Path) -> Failure:
    """A redacted record export of all of history is not built: say so, and what to choose."""
    return Failure(
        kind="history_redacted_export_not_built",
        what_happened="Goodall cannot yet make a redacted record export of the history on this Mac.",
        why=(
            "The redacted export reads an eval's records, not history already on this Mac. Your answers are saved "
            f"in {incident_file}, and nothing was shared."
        ),
        what_to_do_next=(
            "Choose a format that can be chosen on the setup page, which is still open, and press Make the "
            "export again."
        ),
    )


def no_highlight_failure(incident_file: Path) -> Failure:
    """The format with the highlighted steps' records was chosen with no step highlighted to say which."""
    return Failure(
        kind="history_no_highlight",
        what_happened="Goodall made no export, because no step is highlighted.",
        why=(
            "The format you chose shares the records of the steps you highlight, and only those. Your answers "
            f"are saved in {incident_file}, and nothing was shared."
        ),
        what_to_do_next=(
            "On the setup page, which is still open, highlight the step where it went wrong, or choose another "
            "format, and press Make the export again."
        ),
    )

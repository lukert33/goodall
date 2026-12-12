"""The setup page's history path: share the agent history already on this Mac (goodall-nbvm, goodall-j0lg).

A person whose agent did damage wants to show someone what happened. They
do not need an eval, a separate account or a record repo. The setup page's
first screen offers two choices: start a new record today (the page as it
always was) or share history already on this Mac. The second is a wizard
of seven screens, and this module is its Python half.

Who calls it: goodall.surfaces.setup_page. `history_for_page` gives the
page everything its screens show, when the page is written: nothing is
listening behind the page (ADR 0030), so the sessions and the steps of the
last DAYS_ON_THE_PAGE days are written into it, and the clicks stay in the
browser until Make the export saves one answers file. The waiting
`goodall onboard` hands each file it finds to `read_history_file` and runs
a good one with `run_history_answers`.

What it does with the answers, in order:

1. Writes the person's words, and the step they clicked as where it went
   wrong, as an incident file (docs/export/evidence-header.md), so nobody
   edits TOML by hand.
2. Runs `goodall export metadata` on the history, as the command line
   would: the folders ticked become `--repo`, the first and last day
   `--since` and `--until`, and the incident file `--incident`. Its
   summary, evidence header first, is what the person sees in Terminal.
3. Writes and opens the wizard's last screen, Done
   (goodall.surfaces.history_summary_page): where the export is, what it
   holds, and the evidence header as the export has it.

Decisions a reader would otherwise reverse-engineer:

- The steps are read the way `goodall timeline --since --until` reads them
  (goodall.attribution.timeline_history.read_history_of), from the same
  inventory the sessions are counted from, so a step the page lists is one
  the export holds and its address is one the export finds. The page holds
  the timeline's own words for a step and never a prompt, a reply or a
  command.
- Not built yet, and said so rather than faked: the redacted record export
  of history. `goodall export scout --redact` reads an eval's log directory,
  not the history on this Mac. The page shows the choice and does not let
  it be chosen; a file that asks for it anyway writes the incident file,
  says what is missing and exits 1, because the thing asked for did not happen.
- The metadata export can only include folders, never leave them out, so
  unticking a folder means every other ticked folder goes in as `--repo`
  (the same sessions `goodall backfill --exclude` would leave). It has no
  way to add the sessions goodall could not place to a list of folders, so
  the page refuses that combination, and with every folder ticked and the
  unplaced group too, no `--repo` is given at all. Antigravity keeps no
  folder for a conversation, so its conversations go whatever is ticked,
  and the page says so.
- The file is checked here by the rules the page's own script checks by
  (setup_page_history.js, historyProblemsIn); goodall's reading is the one
  that counts. Every text value is searched for a key in a format goodall
  recognizes and the file is refused, naming the place and never the value
  (AGENTS.md invariant 4).
- A file that is not a history file, or carries another page's code, is
  passed over (None), so a stale answers file in Downloads never stops a run.
- Output goes to `~/goodall-share/`: the incident file and the Done page
  beside a `metadata` folder, which is the part to send. The export refuses
  a folder that already holds other files, and replaces one an earlier run
  made, so running again is safe.
- `goodall onboard --answers` does not take a history file: sharing history
  is asked for on the page only.
"""

import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from goodall.attribution import timeline_command, timeline_entries, timeline_history
from goodall.attribution.timeline_entries import TimelineEntry
from goodall.capture import backfill_inventory
from goodall.capture.backfill_command import goodall_started_from_settings, selection_from_flags
from goodall.capture.claude_family import claude_projects_folder
from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes, quoting
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export.metadata_export import MetadataExportRequest, run_export_metadata
from goodall.setup.toml_writer import toml_text
from goodall.surfaces import history_summary_page, pages
from goodall.surfaces.backfill_choice_page import UNPLACED_GROUP_NAME

STARTING_POINT = "history"
SHARE_FOLDER_NAME = "goodall-share"
INCIDENT_FILE_NAME = "incident.toml"
EXPORT_FOLDER_NAME = "metadata"
SHARING_LEVELS = ("metadata", "redacted")
CAN_BE_UNDONE_CHOICES = ("yes", "no", "unknown")
RECOVERED_CHOICES = ("yes", "no", "partly", "unknown")
SCHEMA_VERSION = 1
SUMMARY_PAGE_NAME = "export-summary.html"

# How many days of history the page holds, counted back from today, and the most steps it holds in all. The page
# carries every step in its own text, so a Mac with a long busy history must not make a page too heavy to open.
DAYS_ON_THE_PAGE = 30
MOST_STEPS_ON_THE_PAGE = 3000
# The longest range a person can share from the page, in days, both ends counted.
MOST_DAYS_SHARED = 14

# The applications as a person says them, by the timeline's source (goodall.attribution.timeline_entries).
CLAUDE_CODE = "Claude Code"
CODEX = "Codex"
ANTIGRAVITY = "Antigravity"
APPLICATION_NAMES = {
    timeline_entries.SOURCE_CLAUDE: CLAUDE_CODE,
    timeline_entries.SOURCE_CODEX: CODEX,
    timeline_entries.SOURCE_ANTIGRAVITY: ANTIGRAVITY,
}


@dataclass
class HistoryAnswers:
    """A history answers file that passed every check here.

    `repositories` are the folders ticked. `include_unplaced` is True when
    the sessions goodall could not place are ticked too, which the page
    allows only with every folder ticked. `until` is the last day shared,
    or None for every day to now. `moment` is the step the person clicked as
    where it went wrong, by its event address, or None.
    """

    since: date
    until: date | None
    moment: dict[str, object] | None
    sharing_level: str
    repositories: list[str]
    include_unplaced: bool
    statement: str
    discovered_on: date | None
    environment: str
    lost: str
    can_be_undone: str
    recovered: str


def history_for_page(runner: Runner, now: datetime) -> dict[str, object]:
    """The history on this Mac as the page's script reads it: who worked where on which days, and each day's steps.

    It covers the last DAYS_ON_THE_PAGE days, in this Mac's time zone:

    - `sessions` has one row for each Claude Code session, Codex thread and
      Antigravity conversation: its application, the folder it worked in
      (None when goodall could not place it) and the days it was active.
      The page counts them for the range the person picks.
    - `days` has each active day's steps in time order. The reading is
      `goodall timeline --since --until` (timeline_history.read_history_of),
      so a step's `address` is the event address an incident file's
      `[[moment]]` takes, and `what` is the timeline's own words for it:
      never a prompt, a reply or a command.
    - `most_active_day` is the day with the most steps, which the page's
      date pickers open on.
    - `steps_left_out` counts the steps the page could not hold
      (MOST_STEPS_ON_THE_PAGE).

    Never raises for what it cannot read: a Mac with no history gives empty
    lists, and the page says so.
    """
    last_day = now.astimezone().date()
    first_day = last_day - timedelta(days=DAYS_ON_THE_PAGE - 1)
    document: dict[str, object] = {
        "first_day": first_day.isoformat(),
        "last_day": last_day.isoformat(),
        "most_active_day": last_day.isoformat(),
        "home_folder": str(Path.home()),
        "export_folder": pages.as_written_for_people(Path.home() / SHARE_FOLDER_NAME / EXPORT_FOLDER_NAME),
        "sessions": [],
        "days": [],
        "steps_left_out": 0,
        "unplaced_group_name": UNPLACED_GROUP_NAME,
    }
    selection = selection_from_flags(first_day.isoformat(), last_day.isoformat(), [], [])
    if isinstance(selection, Failure):
        return document
    goodall_started, _settings_problems = goodall_started_from_settings()
    projects_folder = claude_projects_folder()
    inventory = backfill_inventory.find_history(
        selection, runner, projects_folder, backfill_inventory.desktop_sessions_folder(), goodall_started
    )
    sessions, folders = sessions_for_page(inventory, projects_folder)
    document["sessions"] = sessions
    read = timeline_history.read_history_of(inventory, selection, now)
    days: list[PageDay] = []
    steps_left_out = 0
    held = 0
    for entry in read.entries:
        if not is_a_step(entry):
            continue
        if held >= MOST_STEPS_ON_THE_PAGE:
            steps_left_out += 1
            continue
        local = entry.started_at.astimezone()
        day = local.strftime("%Y-%m-%d")
        if not days or days[-1].day != day:
            days.append(PageDay(day=day, steps=[]))
        days[-1].steps.append(step_for_page(entry, local, folders))
        held += 1
    most_steps = 0
    days_for_page: list[dict[str, object]] = []
    for page_day in days:
        days_for_page.append({"day": page_day.day, "steps": page_day.steps})
        if len(page_day.steps) > most_steps:
            most_steps = len(page_day.steps)
            document["most_active_day"] = page_day.day
    document["days"] = days_for_page
    document["steps_left_out"] = steps_left_out
    return document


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
    """True for an entry the page lists.

    Bookkeeping entries are left out, as `goodall timeline` leaves them out
    without `--all`, except Antigravity's: every step of an Antigravity
    conversation is one today, because goodall has no finer rule for them
    yet, and a person must be able to see that application's part of the day.
    """
    if entry.kind not in timeline_command.BOOKKEEPING_KINDS:
        return True
    return application_name(entry.source) == ANTIGRAVITY


def step_for_page(entry: TimelineEntry, local: datetime, folders: FoldersOfRecords) -> dict[str, object]:
    """One step as the page lists it: when, which application, who, what, and its event address."""
    application = application_name(entry.source)
    return {
        "time": local.strftime("%H:%M:%S"),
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
        elif isinstance(since, date) and (until - since).days >= MOST_DAYS_SHARED:
            places.append(f"since and until must be at most {MOST_DAYS_SHARED} days, both counted")
    places.extend(moment_problem_places(table.get("moment")))
    if table.get("sharing_level") not in SHARING_LEVELS:
        places.append('sharing_level must be "metadata" or "redacted"')
    folders = table.get("folders")
    if not isinstance(folders, dict) or not isinstance(folders.get("include"), list):
        places.append("[folders] include must be a list of folders")
    else:
        for folder in folders["include"]:
            if not isinstance(folder, str) or not folder.startswith("/"):
                places.append("[folders] include must hold full folder paths")
                break
        if not folders["include"] and folders.get("include_unplaced") is not True:
            places.append("[folders] include must name at least one folder")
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


def moment_problem_places(moments: object) -> list[str]:
    """What is wrong with the `[[moment]]` the page saved (none, or one), naming places and never values."""
    if moments is None:
        return []
    if not isinstance(moments, list) or len(moments) != 1 or not isinstance(moments[0], dict):
        return ["[[moment]] must be one table"]
    moment = moments[0]
    places: list[str] = []
    for key in ("kept_in", "path"):
        if not isinstance(moment.get(key), str) or not moment[key]:
            places.append(f"[[moment]] {key} must be text")
    for key in ("position", "content_block"):
        value = moment.get(key)
        if key == "position" and (not isinstance(value, int) or isinstance(value, bool)):
            places.append("[[moment]] position must be a whole number")
        if key == "content_block" and key in moment and (not isinstance(value, int) or isinstance(value, bool)):
            places.append("[[moment]] content_block must be a whole number")
    if "kind" in moment and not isinstance(moment["kind"], str):
        places.append("[[moment]] kind must be text")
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
    moments = table.get("moment")
    moment = None
    if isinstance(moments, list) and moments and isinstance(moments[0], dict):
        moment = dict(moments[0])
    discovered = incident.get("discovered_on")
    repositories = []
    for folder in folders["include"]:
        repositories.append(str(folder))
    return HistoryAnswers(
        since=since,
        until=until if isinstance(until, date) else None,
        moment=moment,
        sharing_level=str(table["sharing_level"]),
        repositories=repositories,
        include_unplaced=folders.get("include_unplaced") is True,
        statement=str(incident["statement"]).strip(),
        discovered_on=discovered if isinstance(discovered, date) else None,
        environment=str(incident.get("environment", "")).strip(),
        lost=str(incident.get("lost", "")).strip(),
        can_be_undone=str(incident["can_be_undone"]),
        recovered=str(incident["recovered"]),
    )


def incident_file_text(answers: HistoryAnswers) -> str:
    """The incident file (docs/export/evidence-header.md) these answers describe."""
    lines = ["schema_version = 1", f"claim = {toml_text(answers.statement)}"]
    if answers.discovered_on is not None:
        lines.append(f"discovered_on = {answers.discovered_on.isoformat()}")
    if answers.environment:
        lines.append(f"environment = {toml_text(answers.environment)}")
    if answers.lost:
        lines.append(f"lost = {toml_text(answers.lost)}")
    lines.append(f"can_be_undone = {toml_text(answers.can_be_undone)}")
    lines.append(f"recovered = {toml_text(answers.recovered)}")
    if answers.moment is not None:
        lines.append("")
        lines.append("[[moment]]")
        lines.append(f"kept_in = {toml_text(str(answers.moment['kept_in']))}")
        lines.append(f"path = {toml_text(str(answers.moment['path']))}")
        lines.append(f"position = {answers.moment['position']}")
        if isinstance(answers.moment.get("content_block"), int):
            lines.append(f"content_block = {answers.moment['content_block']}")
        if isinstance(answers.moment.get("kind"), str):
            lines.append(f"kind = {toml_text(str(answers.moment['kind']))}")
    return "\n".join(lines) + "\n"


def run_history_answers(
    terminal: Terminal, runner: Runner, clock: Clock, answers: HistoryAnswers, share_folder: Path | None = None
) -> int:
    """Write the incident file and run the export these answers ask for; return the exit code."""
    folder = share_folder if share_folder is not None else Path.home() / SHARE_FOLDER_NAME
    incident_file = folder / INCIDENT_FILE_NAME
    try:
        folder.mkdir(parents=True, exist_ok=True)
        incident_file.write_text(incident_file_text(answers), encoding="utf-8")
    except OSError as error:
        terminal.show_failures([incident_not_written_failure(folder, str(error.strerror))])
        return exit_codes.ERROR
    terminal.show_paragraph(f"Goodall wrote what you said happened to {incident_file}.")
    if answers.sharing_level == "redacted":
        terminal.show_failures([redacted_not_built_failure(incident_file)])
        return exit_codes.ERROR
    repositories: list[Path] = []
    if not answers.include_unplaced:
        for repository in answers.repositories:
            repositories.append(Path(repository))
    export_folder = folder / EXPORT_FOLDER_NAME
    request = MetadataExportRequest(
        since=answers.since,
        until=answers.until,
        repositories=repositories,
        output=export_folder,
        as_json=False,
        incident=incident_file,
    )
    exit_code = run_export_metadata(terminal, runner, clock, request)
    if exit_code != exit_codes.SUCCESS:
        return exit_code
    show_where_it_is(terminal, runner, folder, export_folder)
    return exit_code


def show_where_it_is(terminal: Terminal, runner: Runner, share_folder: Path, export_folder: Path) -> None:
    """Say where the export is and what to do with it, and open the wizard's last screen, Done, saying the same.

    A page that cannot be written or opened changes nothing: the export is
    made, and the Terminal has said where it is.
    """
    terminal.show_paragraph(what_was_made_sentence(export_folder))
    summary = history_summary_page.summary_of(export_folder)
    page_text = history_summary_page.page_for(summary, export_folder)
    try:
        page = pages.write_private_page(share_folder, SUMMARY_PAGE_NAME, page_text)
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
    """Nothing could be written in the share folder."""
    return Failure(
        kind="history_incident_not_written",
        what_happened=f"Goodall could not write your incident file in {folder}: {problem}.",
        why="Nothing was shared.",
        what_to_do_next=f"Make sure you can write to {folder}, then press Make the export on the setup page again.",
    )


def redacted_not_built_failure(incident_file: Path) -> Failure:
    """The redacted export of history is not built: say so, and what to choose instead."""
    return Failure(
        kind="history_redacted_export_not_built",
        what_happened="Goodall cannot yet make a redacted record export of the history on this Mac.",
        why=(
            "The redacted export reads an eval's records, not history already on this Mac. Your answers are saved "
            f"in {incident_file}, and nothing was shared."
        ),
        what_to_do_next=(
            'Choose "Metadata only" on the setup page, which is still open, and press Make the export again. '
            "That shares times and counts, and no text you or your agents wrote."
        ),
    )

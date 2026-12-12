"""The setup page's history path: share the agent history already on this Mac (goodall-nbvm).

A person who read about an agent doing damage and wants to share their own,
smaller record of it does not need an eval, a separate account or a record
repo. The setup page's first screen offers two choices: start a new record
today (the page as it always was) or share history already on this Mac.
This module is the second choice's Python half.

Who calls it: goodall.surfaces.setup_page. `history_for_page` fills the
page's list of folders when the page is written, and the waiting
`goodall onboard` hands each file it finds to `read_history_file` and runs a
good one with `run_history_answers`.

What it does with the answers, in order:

1. Writes the person's words as an incident file
   (docs/export/evidence-header.md), so nobody edits TOML by hand.
2. Runs `goodall export metadata` on the history, as the command line
   would: the folders ticked become `--repo`, the first day `--since`, and
   the incident file `--incident`. Its summary, evidence header first, is
   what the person sees in Terminal.

Decisions a reader would otherwise reverse-engineer:

- Not built yet, and said so rather than faked: the redacted record export
  of history. `goodall export scout --redact` reads an eval's log directory,
  not the history on this Mac. Choosing it on the page writes the incident
  file, says what is missing and exits 1, because the thing asked for did
  not happen.
- The metadata export can only include folders, never leave them out, so
  unticking a folder means every other ticked folder goes in as `--repo`
  (the same sessions `goodall backfill --exclude` would leave). It has no
  way to add the sessions goodall could not place to a list of folders, so
  the page refuses that combination, and with every folder ticked and the
  unplaced group too, no `--repo` is given at all.
- The file is checked here by the rules the page's own script checks by
  (setup_page_answers.js, historyProblemsIn); goodall's reading is the one
  that counts. Every text value is searched for a key in a format goodall
  recognizes and the file is refused, naming the place and never the value
  (AGENTS.md invariant 4).
- A file that is not a history file, or carries another page's code, is
  passed over (None), so a stale answers file in Downloads never stops a run.
- Output goes to `~/goodall-share/`: the incident file beside a `metadata`
  folder. The export refuses a folder that already holds other files, and
  replaces one an earlier run made, so running again is safe.
- `goodall onboard --answers` does not take a history file: sharing history
  is asked for on the page only.
"""

import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from goodall.capture import backfill_inventory
from goodall.capture.backfill_command import goodall_started_from_settings
from goodall.capture.claude_family import claude_projects_folder
from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes, quoting
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export.metadata_export import MetadataExportRequest, run_export_metadata
from goodall.setup.toml_writer import toml_text
from goodall.surfaces.backfill_choice_page import UNPLACED_GROUP_NAME, InventoryGroup, what_was_found

STARTING_POINT = "history"
SHARE_FOLDER_NAME = "goodall-share"
INCIDENT_FILE_NAME = "incident.toml"
EXPORT_FOLDER_NAME = "metadata"
SHARING_LEVELS = ("metadata", "redacted")
CAN_BE_UNDONE_CHOICES = ("yes", "no", "unknown")
RECOVERED_CHOICES = ("yes", "no", "partly", "unknown")
SCHEMA_VERSION = 1


@dataclass
class HistoryAnswers:
    """A history answers file that passed every check here.

    `repositories` are the folders ticked. `include_unplaced` is True when
    the sessions goodall could not place are ticked too, which the page
    allows only with every folder ticked.
    """

    since: date
    sharing_level: str
    repositories: list[str]
    include_unplaced: bool
    statement: str
    discovered_on: date | None
    environment: str
    lost: str
    can_be_undone: str
    recovered: str


def history_for_page(runner: Runner) -> dict[str, object]:
    """The history on this Mac as the page's script reads it: one group for each folder, then the unplaced group.

    Never raises for what it cannot read: a Mac with no Claude Code history
    gives an empty list, and the page says so.
    """
    goodall_started, _settings_problems = goodall_started_from_settings()
    inventory = backfill_inventory.find_history(
        backfill_inventory.Selection(),
        runner,
        claude_projects_folder(),
        backfill_inventory.desktop_sessions_folder(),
        goodall_started,
    )
    groups: list[dict[str, object]] = []
    for history in inventory.listed_histories(include_unattributed=True):
        days = history.active_days()
        if not days or not history.sessions:
            continue
        group = InventoryGroup(
            folder=None if history.repository is None else str(history.repository),
            sessions=len(history.sessions),
            first_day=days[0],
            last_day=days[-1],
        )
        groups.append(
            {
                "folder": group.folder,
                "sessions": group.sessions,
                "first_day": group.first_day.isoformat(),
                "last_day": group.last_day.isoformat(),
                "found": what_was_found(group),
            }
        )
    return {"groups": groups, "unplaced_group_name": UNPLACED_GROUP_NAME}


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
    if not isinstance(table.get("since"), date):
        places.append("since must be a date such as 2026-11-23")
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


def refused_failure(places: list[str]) -> Failure:
    """The failure for a history file with problems."""
    return Failure(
        kind="history_answers_refused",
        what_happened="Goodall did not use the history answers: " + "; ".join(places) + ".",
        why="Each of those has to be right before goodall shares anything. Nothing was shared.",
        what_to_do_next=(
            "Change that answer on the setup page, which is still open, and press Finish setup again. "
            "Goodall keeps waiting. Press Control-C to stop."
        ),
    )


def answers_from(table: dict[str, object]) -> HistoryAnswers:
    """The answers in a table `problem_places_in` passed."""
    folders = table["folders"]
    incident = table["incident"]
    since = table["since"]
    assert isinstance(folders, dict) and isinstance(incident, dict) and isinstance(since, date)
    discovered = incident.get("discovered_on")
    repositories = []
    for folder in folders["include"]:
        repositories.append(str(folder))
    return HistoryAnswers(
        since=since,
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
    request = MetadataExportRequest(
        since=answers.since,
        repositories=repositories,
        output=folder / EXPORT_FOLDER_NAME,
        as_json=False,
        incident=incident_file,
    )
    return run_export_metadata(terminal, runner, clock, request)


def incident_not_written_failure(folder: Path, problem: str) -> Failure:
    """Nothing could be written in the share folder."""
    return Failure(
        kind="history_incident_not_written",
        what_happened=f"Goodall could not write your incident file in {folder}: {problem}.",
        why="Nothing was shared.",
        what_to_do_next=f"Make sure you can write to {folder}, then press Finish setup on the setup page again.",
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
            'Choose "Metadata only" on the setup page, which is still open, and press Finish setup again. '
            "That shares times and counts, and no text you or your agents wrote."
        ),
    )

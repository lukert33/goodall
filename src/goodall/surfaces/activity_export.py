"""The activity page's export step: read what the page asked for, make that export, and write the Done page.

Who calls it: goodall.surfaces.activity_page, which waits for the small file
the page's Make the export button has the browser save, as every goodall
page hands its answers over (ADR 0030, goodall.surfaces.pages). This module
checks that file, runs the export it names as the command line would, and
writes the last screen, Done, which says where the export is.

The three exports the page can ask for, each one an export goodall already
makes, with nothing changed about what it holds:

- `metadata`, the whole record: `goodall export metadata`, this eval's
  timeline with no text anyone wrote.
- `metadata` with `only_chosen_days`: `goodall export metadata --since
  --until`, which reads the Claude Code, Codex and Antigravity history on
  this Mac for those days. It is the one export that can be narrowed to
  days today, and it holds agent sessions only: no time by application and
  no work blocks. The page says so before the person chooses it.
- `redacted`: `goodall export scout --redact`, this eval's records with
  text matching known patterns replaced. It always holds every work block.

Decisions a reader would otherwise reverse-engineer:

- No export can leave out an application or a workstream yet, so the file
  carries neither choice: the page shows those two disabled, with one line
  saying so, rather than send a choice goodall would ignore.
- Each export goes where its own command puts it by default, inside the log
  directory's `exports` folder; the days export goes beside them in
  `metadata-days`, since a preview has no default. Each replaces only a
  folder an earlier export made.
- The Done page is written beside the activity page, in a folder only this
  account can open: it names where things are on this Mac, which an export
  never does. It has no script and loads nothing, like the history
  wizard's (goodall.surfaces.history_summary_page), whose reading of an
  export's own `timeline.json` it reuses, so it shows what the export
  holds and never a second count.
- A file that is not this page's, or carries another page's code, is
  passed over (None), so a stale file in Downloads never stops the wait.
"""

import html
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export import metadata_export, scout_export
from goodall.export.metadata_export import MetadataExportRequest
from goodall.surfaces import history_summary_page, pages

ACTION = "export"
SCHEMA_VERSION = 1
EXPORT_FILE_NAME = "goodall-activity-export.toml"
EXPORT_FILE_NAMES = pages.SavedFileNames("goodall-activity-export", (".toml", ".toml.txt"))
SHARING_LEVELS = ("metadata", "redacted")
DAYS_EXPORT_FOLDER = Path("exports") / "metadata-days"
DONE_PAGE_FILE_NAME = "goodall-activity-export.html"

FOLDER_PLACE = "<!--GOODALL_EXPORT_FOLDER-->"
FOLDER_LINK_PLACE = "GOODALL_EXPORT_FOLDER_LINK"
HOLDS_PLACE = "<!--GOODALL_EXPORT_HOLDS-->"
PARTS_PLACE = "<!--GOODALL_EVIDENCE_PARTS-->"
WIZARD_STYLE_PLACE = "/*GOODALL_WIZARD_STYLE*/"

METADATA_HOLDS = "No prompt, reply, command, file name or path is in it."
REDACTED_HOLDS = (
    "It holds the words of your agent conversations, with text that matches known patterns replaced. Redaction "
    "matches patterns only and misses names and context, so read it before you send it."
)


@dataclass(frozen=True)
class ExportAsked:
    """An export the page asked for, in a file that passed every check here.

    `since` and `until` are set only with `only_chosen_days`, which only
    the metadata export can honor.
    """

    sharing_level: str
    only_chosen_days: bool
    since: date | None
    until: date | None


@dataclass(frozen=True)
class ExportMade:
    """An export that was made: where it is, one sentence on what it holds, and its evidence header's parts."""

    folder: Path
    holds: str
    evidence: list[tuple[str, str]]


def read_export_file(candidate: Path, expected_one_time_code: str) -> ExportAsked | list[Failure] | None:
    """Read `candidate` as this page's export request.

    None when it is not one: not readable, not TOML, not `action =
    "export"`, or another page's code. A list of failures when it is this
    page's and something in it is wrong.
    """
    try:
        table = tomllib.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if table.get("action") != ACTION or table.get("one_time_code") != expected_one_time_code:
        return None
    places = problem_places_in(table)
    if places:
        return [refused_failure(places)]
    only_chosen_days = table.get("only_chosen_days") is True
    since = table.get("since") if only_chosen_days else None
    until = table.get("until") if only_chosen_days else None
    return ExportAsked(
        sharing_level=str(table["sharing_level"]),
        only_chosen_days=only_chosen_days,
        since=since if isinstance(since, date) else None,
        until=until if isinstance(until, date) else None,
    )


def problem_places_in(table: dict[str, object]) -> list[str]:
    """What is wrong with the export request, naming places and never values."""
    places: list[str] = []
    if table.get("schema_version") != SCHEMA_VERSION:
        places.append("schema_version must be 1")
    if table.get("sharing_level") not in SHARING_LEVELS:
        places.append('sharing_level must be "metadata" or "redacted"')
    only_chosen_days = table.get("only_chosen_days", False)
    if not isinstance(only_chosen_days, bool):
        places.append("only_chosen_days must be true or false")
    elif only_chosen_days:
        if table.get("sharing_level") == "redacted":
            places.append("only_chosen_days cannot be true for the redacted record, which holds every work block")
        since = table.get("since")
        until = table.get("until")
        if not isinstance(since, date) or not isinstance(until, date):
            places.append("since and until must each be a date such as 2026-12-07")
        elif until < since:
            places.append("until must not be before since")
    return places


def run_export(
    terminal: Terminal, runner: Runner, clock: Clock, asked: ExportAsked, log_directory: Path
) -> ExportMade | None:
    """Make the export asked for and show its result as its own command does; None when it was not made."""
    if asked.sharing_level == "redacted":
        scout_result = scout_export.export_scout(None, redact=True)
        scout_export.show_result(terminal, scout_result, as_json=False)
        if scout_result.failures or scout_result.database is None:
            return None
        evidence = list(scout_result.evidence.parts) if scout_result.evidence is not None else []
        return ExportMade(scout_result.database, REDACTED_HOLDS, evidence)
    request = MetadataExportRequest(since=None, repositories=[], output=None, as_json=False)
    if asked.only_chosen_days:
        request = MetadataExportRequest(
            since=asked.since,
            until=asked.until,
            repositories=[],
            output=log_directory / DAYS_EXPORT_FOLDER,
            as_json=False,
        )
    result = metadata_export.export_metadata(runner, clock, request)
    metadata_export.show_result(terminal, result, as_json=False)
    if result.exit_code != exit_codes.SUCCESS or result.folder is None:
        return None
    summary = history_summary_page.summary_of(result.folder)
    holds = f"It holds {history_summary_page.counts_sentence(summary)} {METADATA_HOLDS}"
    return ExportMade(result.folder, holds, summary.evidence)


def done_page_text(made: ExportMade) -> str:
    """The Done page: where the export is, what it holds, and how it opens."""
    rows = []
    for label, text in made.evidence:
        rows.append(f"      <dt>{html.escape(label)}</dt><dd>{html.escape(text)}</dd>")
    return pages.filled_page(
        "activity_done_page.html",
        {
            FOLDER_PLACE: html.escape(pages.as_written_for_people(made.folder)),
            FOLDER_LINK_PLACE: html.escape(made.folder.as_uri(), quote=True),
            HOLDS_PLACE: html.escape(made.holds),
            PARTS_PLACE: "\n".join(rows),
            WIZARD_STYLE_PLACE: pages.packaged_text("history_wizard_style.css"),
        },
        masthead_tagline=False,
    )


def show_done_page(terminal: Terminal, runner: Runner, page_folder: Path, made: ExportMade) -> None:
    """Say where the export is, and write and open the Done page saying the same.

    A page that cannot be written or opened changes nothing: the export is
    made, and the Terminal has said where it is.
    """
    terminal.show_paragraph(
        f"Your export is ready in {pages.as_written_for_people(made.folder)}. Nothing has been sent: sharing it "
        "is your choice."
    )
    try:
        page = pages.write_private_page(page_folder, DONE_PAGE_FILE_NAME, done_page_text(made))
    except OSError:
        return
    pages.open_in_browser(runner, page)


def refused_failure(places: list[str]) -> Failure:
    """The failure for an export request with problems."""
    return Failure(
        kind="activity_export_refused",
        what_happened="Goodall did not make the export: " + "; ".join(places) + ".",
        why="Each of those has to be right before goodall exports anything. Nothing was exported.",
        what_to_do_next=(
            "Change that choice on the activity page, which is still open, and press Make the export again. "
            "Goodall keeps waiting. Press Control-C to stop."
        ),
    )

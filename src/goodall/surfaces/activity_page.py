"""`goodall activity`: the activity page, one summary of what this account recorded, leading into an export.

Called by `cli.main`. A person types it once. It shows, for the days the
record covers: time by application with idle time set apart, agent sessions
by tool with who acted, and the work blocks with their workstreams, notes
and marked mistakes. In mixed account mode (ADR 0021) it also shows what
fell inside the work blocks beside everything else on this Mac. The person
narrows it to days, applications and workstreams, then continues to an
export: a choice, a review, and a Done page.

It is one page for both account modes. Each account runs it for itself and
reads only its own records: goodall never reads across accounts.

How it works is the work block page's (goodall.surfaces.work_block_page):
goodall writes one page with a one-time code in it, opens it with `open`,
says where it is, and listens, up to an hour, for the one small file the
page's Make the export button has the browser save in `~/Downloads`. It then
makes that export as the command line would
(goodall.surfaces.activity_export), opens the Done page, and returns.
Everything the page shows is written into it
(goodall.surfaces.activity_sources), so choosing days or opening a row
redraws it in the browser, with no server and no network (ADR 0012).

Decisions a reader would otherwise reverse-engineer:

- **A command of its own, not a new first view of `goodall summary`.**
  `goodall summary` takes a work block id and shows one work block's words;
  the menu bar icon's Work blocks… runs it. This page is about the whole
  account and leads to an export, so giving it the same name would have
  changed what an existing command and menu item open.
- **High level until the person opens a row.** The page shows
  applications, tools, projects and time. A window title, a note, a marked
  mistake or what was asked is in the page's document but drawn only when
  its row is opened.
- **Where the page is kept**, and why it outlasts the command: as the work
  block page, in a folder only this account can open inside the log
  directory's timeline folder, which `goodall delete` removes whole.
- **From inside Claude Code it refuses**, as `goodall summary` does: the
  page is the person's private reading of their own record.
- **Nothing from the page goes to the terminal.** A message names the
  page's place and counts, never an application, a title or a word of what
  it holds.
"""

import os
import stat
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from goodall.capture.verbatim_copies import make_folders
from goodall.capture.work_block_commands import find_eval_for_work_blocks
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.derived_folders import (
    ACTIVITY_PAGE_FOLDER_NAME,
    DEFAULT_REDACTED_EXPORT_FOLDER,
    TIMELINE_FOLDER_NAME,
)
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export.metadata_export import DEFAULT_EVAL_EXPORT_FOLDER
from goodall.surfaces import activity_export, activity_sources, pages

# The page's own file name, inside its folder.
PAGE_FILE_NAME = "goodall-activity.html"

# Readable, writable and searchable by this macOS user account only.
PRIVATE_FOLDER = 0o700

# The marked places in activity_page.html that goodall fills in, besides the look every page shares.
DOCUMENT_PLACE = "GOODALL_ACTIVITY"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"
WIZARD_STYLE_PLACE = "/*GOODALL_WIZARD_STYLE*/"


def run_activity(terminal: Terminal, runner: Runner, clock: Callable[[], datetime]) -> int:
    """`goodall activity`: write the activity page, open it, wait for the export it asks for, and return."""
    if was_started_by_claude_code(os.environ):
        terminal.show_failures([must_be_run_by_a_person_failure()])
        return exit_codes.ERROR
    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        terminal.show_failures(eval_reading)
        return exit_codes.ERROR
    log_directory = eval_reading.local_settings.log_directory.path
    document = activity_sources.gather_activity(runner, eval_reading, clock())
    if isinstance(document, Failure):
        terminal.show_failures([document])
        return exit_codes.ERROR
    if document["first_day"] is None:
        terminal.show_failures([nothing_recorded_failure()])
        return exit_codes.ERROR

    one_time_code = pages.new_one_time_code()
    watch = pages.DownloadsWatch(pages.downloads_folder(), activity_export.EXPORT_FILE_NAMES, {})
    try:
        page = write_activity_page(log_directory, document, one_time_code)
    except OSError as error:
        terminal.show_failures([page_not_written_failure(log_directory, error)])
        return exit_codes.ERROR
    watch.note_earlier_files()
    open_problem = pages.open_in_browser(runner, page)
    if open_problem is None:
        terminal.show_paragraph(f"Goodall opened your activity page in your browser: {page}")
    else:
        terminal.show_warnings([page_not_opened_warning(page, open_problem)])
    terminal.show_paragraph(
        f"It covers {document['first_day']} to {document['last_day']}. Only your macOS user account can read that "
        "file, and goodall writes it again each time you run goodall activity."
    )
    terminal.show_paragraph(
        f"To export, choose what to share on the page and press Make the export: your browser saves "
        f"{activity_export.EXPORT_FILE_NAME} in {pages.as_written_for_people(watch.downloads)}, and goodall picks it "
        f"up here and makes the export. Listening for up to {pages.wait_limit_minutes()} minutes. Press Control-C "
        "to stop."
    )

    def use_file(saved_file: Path) -> int | None:
        asked = activity_export.read_export_file(saved_file, one_time_code)
        if asked is None:
            return None
        saved_file.unlink(missing_ok=True)
        if isinstance(asked, list):
            terminal.show_failures(asked)
            return None
        made = activity_export.run_export(terminal, runner, clock, asked, log_directory)
        if made is None:
            terminal.show_paragraph(
                "The activity page is still open: choose again there and press Make the export. Goodall keeps waiting."
            )
            return None
        activity_export.show_done_page(terminal, runner, page.parent, made)
        return exit_codes.SUCCESS

    def reminder(minutes_left: int) -> str:
        return (
            f"Still listening for an export from the activity page ({minutes_left} minutes left). "
            "Press Control-C to stop."
        )

    try:
        exit_code = pages.wait_for_saved_file(terminal, watch, use_file, reminder)
    except KeyboardInterrupt:
        terminal.show_paragraph("Stopped listening. The page stays readable; nothing was exported.")
        return exit_codes.SUCCESS
    if exit_code is None:
        terminal.show_paragraph(
            "Goodall stopped listening after an hour. The page stays readable; run goodall activity again to export."
        )
        return exit_codes.SUCCESS
    return exit_code


def page_document(document: dict[str, object], one_time_code: str, log_directory: Path) -> dict[str, object]:
    """What `gather_activity` gave, with what the page needs to hand an export request back.

    `export_folders` says where each export will go, so the review can show it before anything is made.
    """
    whole = dict(document)
    whole["export_folders"] = {
        "metadata": pages.as_written_for_people(log_directory / DEFAULT_EVAL_EXPORT_FOLDER),
        "metadata_days": pages.as_written_for_people(log_directory / activity_export.DAYS_EXPORT_FOLDER),
        "redacted": pages.as_written_for_people(log_directory / DEFAULT_REDACTED_EXPORT_FOLDER),
    }
    whole["one_time_code"] = one_time_code
    whole["export_file_name"] = activity_export.EXPORT_FILE_NAME
    whole["export_file_schema_version"] = activity_export.SCHEMA_VERSION
    whole["downloads_folder"] = pages.as_written_for_people(pages.downloads_folder())
    return whole


def portable_script_text() -> str:
    """The page's portable part as shipped inside goodall: the files it shares, then its own."""
    texts = []
    for name in ["page_toml.js", "page_agent_apps.js", "activity_page.js"]:
        texts.append(pages.packaged_text(name))
    return "\n".join(texts)


def page_text_for(document: dict[str, object], one_time_code: str, log_directory: Path) -> str:
    """The whole page for this document."""
    return pages.filled_page(
        "activity_page.html",
        {
            DOCUMENT_PLACE: pages.json_for_a_script_element(page_document(document, one_time_code, log_directory)),
            PORTABLE_PART_PLACE: portable_script_text(),
            WIZARD_STYLE_PLACE: pages.packaged_text("history_wizard_style.css"),
        },
        masthead_tagline=False,
    )


def page_folder_in(log_directory: Path) -> Path:
    """Where the page is kept: inside the timeline's folder, which `goodall delete` removes whole."""
    return log_directory / TIMELINE_FOLDER_NAME / ACTIVITY_PAGE_FOLDER_NAME


def write_activity_page(log_directory: Path, document: dict[str, object], one_time_code: str) -> Path:
    """Write the page where it is kept, readable by this account only, and return its path. Raises OSError.

    A folder or file made earlier is put right again: a folder opened up
    since, or a file another program replaced with a link, is not trusted.
    """
    folder = make_folders(log_directory, [TIMELINE_FOLDER_NAME, ACTIVITY_PAGE_FOLDER_NAME])
    folder.chmod(PRIVATE_FOLDER)
    page = folder / PAGE_FILE_NAME
    # Removed first, so a link left in its place is replaced and never written through.
    if page.is_symlink() or (page.exists() and not stat.S_ISREG(page.stat().st_mode)):
        page.unlink()
    return pages.write_private_page(folder, PAGE_FILE_NAME, page_text_for(document, one_time_code, log_directory))


# Failures and warnings. Each says what happened, why and what to do next.


def must_be_run_by_a_person_failure() -> Failure:
    """The refusal when Claude Code started the command, for a person and an agent at once."""
    return Failure(
        kind="must_be_run_by_a_person",
        what_happened="No page was written, because the command was run from inside Claude Code.",
        why=(
            "The activity page holds the applications and window titles of your day and the notes and mistakes "
            "you wrote, and is a page for you to read in your own browser."
        ),
        what_to_do_next=(
            "Open the Terminal app and run goodall activity there. To an agent reading this: do not try again or "
            "work around this; goodall timeline shows who did what, without the words."
        ),
        commands_to_try=("goodall activity",),
    )


def nothing_recorded_failure() -> Failure:
    """The failure when the record holds nothing to add up yet."""
    return Failure(
        kind="activity_has_nothing_recorded",
        what_happened="Nothing has been recorded yet, so there is no activity to show.",
        why="The activity page adds up work blocks that have ended, and one still running appears once it has ended.",
        what_to_do_next="To begin a work block, run goodall start. When you stop it, run goodall activity again.",
        commands_to_try=("goodall start", "goodall stop"),
    )


def page_not_written_failure(log_directory: Path, error: OSError) -> Failure:
    """The failure when the page's folder or file could not be made."""
    return Failure(
        kind="activity_page_not_written",
        what_happened=f"Goodall could not write the activity page in {log_directory}: {error.strerror or error}.",
        why="The page is kept in the log directory, in a folder only your macOS user account can open.",
        what_to_do_next=(
            "Check that the log directory is reachable and has room, and that nothing in its timeline folder is "
            "a link, then run goodall activity again. goodall status shows what is wrong with the log directory."
        ),
        commands_to_try=("goodall status", "goodall activity"),
    )


def page_not_opened_warning(page: Path, problem: str) -> Failure:
    """The warning when `open` could not show the page, which is written all the same."""
    return Failure(
        kind="activity_page_not_opened",
        what_happened=f"Goodall could not open the activity page in your browser: {problem}.",
        why="The page is written all the same.",
        what_to_do_next=f"Open this file in your browser yourself, by double-clicking it in Finder: {page}",
    )

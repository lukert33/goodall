"""The teardown steps page: where a person confirms or skips the steps of winding an eval down that are their own.

Called by `goodall teardown --remove-setup --account-steps`
(goodall.setup.teardown), after it has removed what goodall installed. The
steps are a final export, revoking tokens and API keys, closing paid
accounts and deleting the eval account. Goodall cannot do or check any of
them, so the page asks the person whether they did each one, or skipped it,
and teardown writes the answers into its teardown record
(goodall.capture.records.AccountStep).

The terminal never asks (ADR 0030), so this is a page like the note form,
built from what goodall's pages share (goodall.surfaces.pages): goodall
writes it with a one-time code, opens it, and waits for the file its Save
button makes the browser save into `~/Downloads`.

Decisions a reader would otherwise reverse-engineer:

- A step with `built` false (the final export, whose command does not exist
  yet) is listed with the words "not built" and no choice, and is recorded
  as `not_built`: the page never lets a person confirm what goodall cannot
  yet help with, so the record does not say an export happened that
  goodall has no way to make.
- Goodall accepts a file only if it holds a choice for every step that can
  be chosen. A file that leaves one out is refused with a failure naming it,
  and goodall keeps waiting, as the page is still open to correct. Whatever
  the person confirms is taken on trust: goodall cannot see whether a key
  was revoked.
- The saved file holds only step ids and choices, no prose and no secret,
  so goodall leaves it where the browser saved it, as it leaves the setup
  page's answers file. A file carrying another page's code is ignored.
- When nothing valid arrives, or the person presses Control-C, `ask` returns
  None and the caller says the steps are still the person's to do: removing
  goodall already succeeded and nothing is lost.
- The step texts are goodall's own, but one names variables from the env
  file, so every text is escaped when written into the page.
"""

import html
import tomllib
from dataclasses import dataclass
from pathlib import Path

from goodall.capture import records
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.surfaces import pages
from goodall.surfaces.pages import as_written_for_people, downloads_folder

# The name the page asks the browser to save the file under, and every name
# a browser may give it instead (goodall.surfaces.pages explains the endings).
FILE_NAME = "goodall-teardown-steps.toml"
FILE_NAMES = pages.SavedFileNames("goodall-teardown-steps", (".toml", ".toml.txt"))

# The newest layout of that file this goodall reads (teardown_steps_page.js writes it).
FILE_SCHEMA_VERSION = 1

# The page's own file name, inside the folder made for it.
PAGE_FILE_NAME = "goodall-teardown-steps-page.html"

# The marked places in teardown_steps_page.html that goodall fills in.
DOCUMENT_PLACE = "GOODALL_TEARDOWN_STEPS"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"
ROWS_PLACE = "<!--GOODALL_STEP_ROWS-->"

CHOICES = ("confirmed", "skipped")


@dataclass(frozen=True)
class PageStep:
    """One step as the page shows it: its id (records.ACCOUNT_STEP_IDS), its words, and whether it can be chosen."""

    id: str
    what: str
    built: bool


@dataclass(frozen=True)
class FileReading:
    """What one saved file came to: how each step ended, or why goodall cannot use it (never both)."""

    outcomes: list[records.AccountStep]
    failures: list[Failure]


def ask(terminal: Terminal, runner: Runner, steps: list[PageStep]) -> list[records.AccountStep] | None:
    """Open the page, wait for the person's choices, and return how each step ended, in the page's order.

    None when no valid file arrived in time or the person pressed
    Control-C; the caller says the steps are still theirs.
    """
    one_time_code = pages.new_one_time_code()
    watch = pages.DownloadsWatch(downloads_folder(), FILE_NAMES, {})
    answer: list[list[records.AccountStep]] = []

    def use_file(saved_file: Path) -> int | None:
        reading = read_file(saved_file, one_time_code, steps)
        if reading is None:
            return None
        if reading.failures:
            terminal.show_failures(reading.failures)
            return None
        answer.append(reading.outcomes)
        return exit_codes.SUCCESS

    def reminder(minutes_left: int) -> str:
        return (
            f"Still waiting for {FILE_NAME} in {as_written_for_people(watch.downloads)} "
            f"({minutes_left} minutes left). Press Control-C to stop."
        )

    try:
        with pages.private_page_folder("goodall-teardown-steps-") as page_folder:
            page = write_page(page_folder, one_time_code, steps)
            earlier_files = watch.note_earlier_files()
            open_problem = pages.open_in_browser(runner, page)
            show_opening(terminal, page, open_problem, earlier_files, watch.downloads)
            pages.wait_for_saved_file(terminal, watch, use_file, reminder)
    except KeyboardInterrupt:
        terminal.show_paragraph("Stopped. No choices were recorded.")
        return None
    if not answer:
        return None
    return answer[0]


def page_document(one_time_code: str, steps: list[PageStep]) -> dict[str, object]:
    """Everything the page's script reads when it opens, as one JSON document."""
    step_documents: list[object] = []
    for step in steps:
        step_documents.append({"id": step.id, "what": step.what, "built": step.built})
    return {
        "one_time_code": one_time_code,
        "file_name": FILE_NAME,
        "file_schema_version": FILE_SCHEMA_VERSION,
        "downloads_folder": as_written_for_people(downloads_folder()),
        "steps": step_documents,
    }


def row_for(step: PageStep) -> str:
    """One step's row: a group of two radio buttons named by the step's words, or "not built" for one with none."""
    what = html.escape(step.what)
    if not step.built:
        return (
            f'      <li><p><span class="what">{what}</span>'
            f'<span class="not-built"><strong>Not built yet:</strong> goodall has no export to offer, so this '
            f"is recorded as not built. Do it by hand.</span></p></li>"
        )
    return (
        f'      <li><fieldset><legend id="{step.id}-what">{what}</legend>'
        f'<label class="choice"><input type="radio" name="{step.id}" value="confirmed" '
        f'aria-describedby="{step.id}-what">I did this</label>'
        f'<label class="choice"><input type="radio" name="{step.id}" value="skipped" '
        f'aria-describedby="{step.id}-what">Skip this</label></fieldset></li>'
    )


def portable_script_text() -> str:
    """The page's portable part, page_toml.js then teardown_steps_page.js, as shipped inside goodall."""
    return pages.packaged_text("page_toml.js") + "\n" + pages.packaged_text("teardown_steps_page.js")


def write_page(folder: Path, one_time_code: str, steps: list[PageStep]) -> Path:
    """Write the page into `folder`, readable by this account only, and return its path."""
    rows = []
    for step in steps:
        rows.append(row_for(step))
    page_text = pages.filled_page(
        "teardown_steps_page.html",
        {
            ROWS_PLACE: "\n".join(rows),
            DOCUMENT_PLACE: pages.json_for_a_script_element(page_document(one_time_code, steps)),
            PORTABLE_PART_PLACE: portable_script_text(),
        },
    )
    return pages.write_private_page(folder, PAGE_FILE_NAME, page_text)


def show_opening(
    terminal: Terminal, page: Path, open_problem: str | None, earlier_files: list[Path], downloads: Path
) -> None:
    """Say what goodall did, what the person does now, and how to stop."""
    if open_problem is None:
        terminal.show_paragraph(f"Goodall opened the teardown steps page in your browser: {page}")
    else:
        terminal.show_warnings([page_not_opened_warning(page, open_problem)])
    terminal.show_paragraph(
        f"For each step, choose I did this or Skip this, then press Save my choices. Your browser saves them as "
        f"{FILE_NAME} in {as_written_for_people(downloads)}; goodall picks the file up here and records them in "
        "the teardown record."
    )
    if earlier_files:
        names = []
        for earlier_file in earlier_files:
            names.append(earlier_file.name)
        terminal.show_paragraph(
            f"Goodall leaves alone the files already in {as_written_for_people(downloads)} ({', '.join(names)}): "
            "they came from an earlier page."
        )
    terminal.show_paragraph(
        f"Waiting up to {pages.wait_limit_minutes()} minutes. Press Control-C to stop without recording any choice."
    )


def read_file(saved_file: Path, one_time_code: str, steps: list[PageStep]) -> FileReading | None:
    """Read a file the page may have saved: the steps' outcomes, why goodall cannot use it, or None if not this page's.

    None covers a file a browser is still writing (not yet whole TOML) and
    one carrying another code or none: goodall leaves those alone, and a
    file still being written is read again once it changes.
    """
    try:
        table = tomllib.loads(saved_file.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if table.get("one_time_code") != one_time_code:
        return None
    if table.get("schema_version") != FILE_SCHEMA_VERSION:
        problem = f"its schema_version is {table.get('schema_version')!r}"
        return FileReading([], [file_unreadable_failure(saved_file, problem)])
    chosen: dict[str, str] = {}
    listed = table.get("steps")
    if not isinstance(listed, list):
        listed = []
    for item in listed:
        if isinstance(item, dict) and isinstance(item.get("step"), str) and item.get("outcome") in CHOICES:
            chosen[item["step"]] = item["outcome"]
    outcomes: list[records.AccountStep] = []
    missing: list[str] = []
    for step in steps:
        if not step.built:
            outcomes.append(records.AccountStep(step.id, "not_built"))
        elif step.id in chosen:
            outcomes.append(records.AccountStep(step.id, chosen[step.id]))
        else:
            missing.append(step.id)
    if missing:
        return FileReading([], [step_missing_failure(missing)])
    return FileReading(outcomes, [])


# Failures and warnings. Each says what happened, why and what to do next.


def step_missing_failure(missing: list[str]) -> Failure:
    """The failure for a saved file with no choice for some step."""
    return Failure(
        kind="teardown_steps_choice_missing",
        what_happened=f"The file the page saved has no choice for {', '.join(missing)}. Nothing was recorded.",
        why="Each step is recorded as confirmed or skipped, so the record never leaves one unsaid.",
        what_to_do_next=(
            "Choose I did this or Skip this for every step on the teardown steps page, which is still open, and "
            "press Save my choices again."
        ),
    )


def file_unreadable_failure(saved_file: Path, problem: str) -> Failure:
    """The failure for a file carrying this page's code that goodall cannot read."""
    return Failure(
        kind="teardown_steps_file_unreadable",
        what_happened=f"Goodall could not read {saved_file} as the teardown steps: {problem}. Nothing was recorded.",
        why="The page saves its choices in a fixed layout, and goodall reads only that layout.",
        what_to_do_next=("The steps are still yours to do by hand. This is a mistake in goodall; please report it."),
    )


def page_not_opened_warning(page: Path, problem: str) -> Failure:
    """The warning when `open` could not show the page."""
    return Failure(
        kind="teardown_steps_page_not_opened",
        what_happened=f"Goodall could not open the teardown steps page in your browser: {problem}.",
        why="The page is written, and goodall is waiting for your choices all the same.",
        what_to_do_next=f"Open this file in your browser yourself, by double-clicking it in Finder: {page}",
    )

"""`goodall annotate --page`: the note form, a page in the browser that asks for one note.

Called by `cli.main`. The menu bar icon's **Add note…** item runs it, with
no terminal in sight (ADR 0030), and a person may type it too. It asks two
things only, as ADR 0029 has a note hold: the prose, and the moment the
note is about. The moment starts as the moment the command started, which
is when the person chose Add note…, and can be moved earlier, never later.

How it works, using what goodall's pages share (goodall.surfaces.pages): goodall
writes the form with a one-time code and that moment in it, opens it, and
waits for the file its Save note button makes the browser save into
`~/Downloads`. It reads that file, and writes the note through
goodall.capture.annotate_command's `check_note_text` and `write_note`, so a note
from the form meets exactly the checks and gets exactly the commit of one
typed with `goodall annotate`.

Decisions a reader would otherwise reverse-engineer:

- The saved file is TOML, `goodall-note.toml`, like the setup page's
  answers file and written by the same page code (page_toml.js), and read
  with Python's tomllib. A `.json` file would have been as easy, but Safari
  opens "safe" downloads such as text and JSON by itself unless told not
  to, which would put the person's note in front of them in another app.
- The file holds the person's own prose, so goodall removes it from
  `~/Downloads` once the note is committed: the record repo then holds the
  only copy (ADR 0030). A file from this form that goodall refuses is
  removed too, since the form still holds the text. A file carrying another
  code, from an earlier form, is left alone, and mentioned once.
- What the person sees when a note is refused. From the menu bar nobody
  sees what this command prints until it ends, and the page cannot show
  goodall's answer. So the form itself checks what it can before it saves
  (note_form_note.js mirrors goodall's checks), and whenever goodall does
  not record what the form saved, for any reason, it says why in a "Note
  not saved" notification (goodall.surfaces.notifications) as well as in the
  terminal (the owner's decision on lukert33/goodall#119). What the person
  can fix on the form (FIXABLE_ON_THE_FORM: a secret, empty text, a moment
  later than the form opened) keeps goodall waiting for a corrected note,
  as the setup page waits for corrected answers. Anything else (the record
  repo cannot be read or committed to) ends the command with exit 1, so the
  menu shows that Add note… did not work and its log has the details now
  rather than an hour later; the form still holds the text.
- A note written into the record repo but not committed ends the command
  too: saving again would write a second copy, and goodall never deletes a
  record. Its downloaded file is removed, because the record repo holds the
  text.
- The moment may not be later than when the form opened. That is stricter
  than `goodall annotate --at`, whose limit is when the note is written,
  and it is what the form promises: the moment starts at the command's
  start and only moves back.
- How long it waits: an hour, as the setup page does (goodall.surfaces.pages). A
  note is written in a minute or two, but a person called away mid-note
  should find the form still good when they come back.
- `--page` takes no text, no `--file`, no `--at` and no `--json`: the form
  asks for the text and the moment, and is for a person at a browser.
- From inside Claude Code it opens nothing, as `goodall annotate` refuses:
  a note is the person's own account.
"""

import dataclasses
import os
import shlex
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture.annotate_command import (
    MAXIMUM_TEXT_CHARACTERS,
    NoteRequest,
    check_note_text,
    must_be_run_by_a_person_failure,
    show_result,
    write_note,
)
from goodall.capture.record_repo import find_eval_for_this_account
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.surfaces import notifications, pages
from goodall.surfaces.pages import as_written_for_people, downloads_folder

# The name the form asks the browser to save the note under, and every name
# a browser may give it instead (goodall.surfaces.pages explains the endings).
NOTE_FILE_NAME = "goodall-note.toml"
NOTE_FILE_NAMES = pages.SavedFileNames("goodall-note", (".toml", ".toml.txt"))

# The newest layout of that file this goodall reads (note_form_note.js writes it).
NOTE_FILE_SCHEMA_VERSION = 1

# The form's own file name, inside the folder made for it.
PAGE_FILE_NAME = "goodall-note-form.html"

# The marked places in note_form.html that goodall fills in, besides the
# look goodall.surfaces.pages fills in for every page.
FORM_DOCUMENT_PLACE = "GOODALL_NOTE_FORM"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"

# The kinds of refusal the person can put right on the form, which is still
# open, so goodall keeps waiting for a corrected note.
FIXABLE_ON_THE_FORM = ["record_refused", "note_text_empty", "note_text_too_long", "note_form_moment_later"]

# The next step for any of those, in place of the terminal's "run the command again".
FIX_ON_THE_FORM = "Change your note on the note form, which is still open, and press Save note again."


@dataclass(frozen=True)
class SavedNote:
    """What one file the form saved holds: the prose and the moment it is about (UTC)."""

    text: str
    occurred_at: datetime


def run_note_form(terminal: Terminal, runner: Runner, clock: Callable[[], datetime], request: NoteRequest) -> int:
    """`goodall annotate --page`: open the note form, wait for its note, and write it; return the exit code."""
    if request.text is not None or request.text_file is not None or request.at is not None or request.as_json:
        terminal.show_failures([page_takes_nothing_else_failure()])
        return exit_codes.USAGE_ERROR
    if was_started_by_claude_code(os.environ):
        terminal.show_failures([must_be_run_by_a_person_failure()])
        return exit_codes.ERROR
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        terminal.show_failures(eval_reading)
        return exit_codes.ERROR
    # Whole seconds, so the moment the form starts at reads back exactly.
    opened_at = clock().astimezone(UTC).replace(microsecond=0)
    one_time_code = pages.new_one_time_code()
    pages.mark_as_newest_form("note", one_time_code)
    watch = pages.DownloadsWatch(downloads_folder(), NOTE_FILE_NAMES, {})
    try:
        with pages.private_page_folder("goodall-note-form-") as page_folder:
            page = write_note_form(page_folder, one_time_code, opened_at)
            earlier_files = watch.note_earlier_files()
            open_problem = pages.open_in_browser(runner, page)
            show_opening(terminal, page, open_problem, earlier_files, watch.downloads)
            return wait_for_note(terminal, runner, clock, watch, one_time_code, opened_at)
    except KeyboardInterrupt:
        terminal.show_paragraph("Stopped. No note was recorded. Choose Add note… or run goodall annotate --page again.")
        return exit_codes.ERROR


def form_document(one_time_code: str, opened_at: datetime) -> dict[str, object]:
    """Everything the form's script reads when it opens, as one JSON document."""
    return {
        "one_time_code": one_time_code,
        "opened_at": format_moment(opened_at),
        "note_file_name": NOTE_FILE_NAME,
        "note_file_schema_version": NOTE_FILE_SCHEMA_VERSION,
        "downloads_folder": as_written_for_people(downloads_folder()),
        "maximum_text_characters": MAXIMUM_TEXT_CHARACTERS,
        "correcting_the_record": "A note is never edited: to correct the record, add a new note.",
    }


def format_moment(moment: datetime) -> str:
    """A moment in UTC to the second, as the form and its saved file write it: `2026-12-01T14:05:37Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def portable_script_text() -> str:
    """The form's portable part, page_toml.js, page_secrets.js then note_form_note.js, as shipped inside goodall."""
    return (
        pages.packaged_text("page_toml.js")
        + "\n"
        + pages.packaged_text("page_secrets.js")
        + "\n"
        + pages.packaged_text("note_form_note.js")
    )


def write_note_form(folder: Path, one_time_code: str, opened_at: datetime) -> Path:
    """Write the note form into `folder`, readable by this account only, and return its path."""
    page_text = pages.filled_page(
        "note_form.html",
        {
            FORM_DOCUMENT_PLACE: pages.json_for_a_script_element(form_document(one_time_code, opened_at)),
            PORTABLE_PART_PLACE: portable_script_text(),
        },
    )
    return pages.write_private_page(folder, PAGE_FILE_NAME, page_text)


def show_opening(
    terminal: Terminal, page: Path, open_problem: str | None, earlier_files: list[Path], downloads: Path
) -> None:
    """Say what goodall did, what the person does now, and how to stop."""
    if open_problem is None:
        terminal.show_paragraph(f"Goodall opened the note form in your browser: {page}")
    else:
        terminal.show_warnings([form_not_opened_warning(page, open_problem)])
    terminal.show_paragraph(
        f"Write your note and press Save note. Your browser saves it as {NOTE_FILE_NAME} in "
        f"{as_written_for_people(downloads)}; goodall picks it up here, records it, and removes that file."
    )
    if earlier_files:
        names = []
        for earlier_file in earlier_files:
            names.append(earlier_file.name)
        terminal.show_paragraph(
            f"Goodall leaves alone the note files already in {as_written_for_people(downloads)} "
            f"({', '.join(names)}): they came from an earlier note form."
        )
    terminal.show_paragraph(
        f"Waiting up to {pages.wait_limit_minutes()} minutes. Press Control-C to stop without recording anything."
    )


def wait_for_note(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    watch: pages.DownloadsWatch,
    one_time_code: str,
    opened_at: datetime,
) -> int:
    """Look for the form's note until one is recorded, one cannot be, or the wait runs out."""

    def use_note_file(note_file: Path) -> int | None:
        return record_saved_note(terminal, runner, clock, note_file, one_time_code, opened_at)

    def reminder(minutes_left: int) -> str:
        return (
            f"Still waiting for {NOTE_FILE_NAME} in {as_written_for_people(watch.downloads)} "
            f"({minutes_left} minutes left). Press Control-C to stop."
        )

    def is_newest() -> bool:
        return pages.is_newest_form("note", one_time_code)

    try:
        exit_code = pages.wait_for_saved_file(terminal, watch, use_note_file, reminder, is_newest)
    except pages.NewerFormOpened:
        terminal.show_paragraph(
            "A newer note form was opened, so goodall stopped waiting for this one. Nothing was recorded from it."
        )
        return exit_codes.SUCCESS
    if exit_code is not None:
        return exit_code
    terminal.show_failures([wait_ran_out_failure(watch.downloads)])
    return exit_codes.ERROR


def record_saved_note(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    note_file: Path,
    one_time_code: str,
    opened_at: datetime,
) -> int | None:
    """Record the note in `note_file` if it is this form's; the exit code once settled, None to keep waiting."""
    reading = read_note_file(note_file, one_time_code)
    if reading is None:
        return None
    if isinstance(reading, list):
        return refused(terminal, runner, note_file, reading)
    if reading.occurred_at > opened_at:
        return refused(terminal, runner, note_file, [moment_later_failure()])
    text = check_note_text(reading.text)
    if isinstance(text, Failure):
        return refused(terminal, runner, note_file, [text])

    result = write_note(runner, text, reading.occurred_at, clock())
    if result.committed:
        show_result(terminal, result, as_json=False)
        remove_downloaded_file(terminal, note_file, "your note is now in the record repo")
        return exit_codes.SUCCESS
    if result.written:
        terminal.show_failures(result.failures)
        show_notification(terminal, runner, notifications.note_not_committed())
        remove_downloaded_file(terminal, note_file, "the record repo holds your note")
        return exit_codes.ERROR
    return refused(terminal, runner, note_file, result.failures)


def refused(terminal: Terminal, runner: Runner, note_file: Path, failures: list[Failure]) -> int | None:
    """Say why the note was not recorded, there and in a notification, and remove its file.

    Goodall keeps waiting (None) when the person can put it right on the
    form; otherwise the command ends with exit 1. A refusal shared with
    `goodall annotate` ends "run the command again", which is wrong here,
    so for one the person fixes on the form that step names the form.
    """
    shown = []
    for failure in failures:
        if failure.kind in FIXABLE_ON_THE_FORM:
            failure = dataclasses.replace(failure, what_to_do_next=FIX_ON_THE_FORM, commands_to_try=())
        shown.append(failure)
    terminal.show_failures(shown)
    show_notification(terminal, runner, notifications.note_not_saved(failures[0].kind))
    remove_downloaded_file(terminal, note_file, "the note form still holds your text")
    if failures[0].kind in FIXABLE_ON_THE_FORM:
        terminal.show_paragraph(
            "Nothing was recorded. Change your note on the note form, which is still open, and press Save note "
            "again; goodall keeps waiting. Press Control-C to stop."
        )
        return None
    terminal.show_paragraph(
        "Nothing was recorded. The note form still holds your text: copy it before you close the form, and write "
        "the note with goodall annotate once the problem above is fixed."
    )
    return exit_codes.ERROR


def show_notification(terminal: Terminal, runner: Runner, notification: notifications.Notification) -> None:
    """Show `notification`, or warn in the terminal that it could not be shown."""
    warning = notifications.show(runner, notification)
    if warning is not None:
        terminal.show_warnings([warning])


def remove_downloaded_file(terminal: Terminal, note_file: Path, because: str) -> None:
    """Remove the file the browser saved, since it holds the person's prose; warn when that fails."""
    try:
        note_file.unlink(missing_ok=True)
    except OSError as remove_error:
        terminal.show_warnings([file_not_removed_warning(note_file, remove_error)])
        return
    terminal.show_paragraph(f"Goodall removed {note_file}, which the note form saved: {because}.")


def read_note_file(note_file: Path, one_time_code: str) -> SavedNote | list[Failure] | None:
    """Read a file the form may have saved: the note, why goodall cannot use it, or None when it is not this form's.

    None covers a file a browser is still writing (not yet whole TOML), and
    one carrying another code or none: goodall leaves those alone, and a
    file still being written is read again once it changes.
    """
    try:
        text = note_file.read_bytes().decode("utf-8")
        table = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if table.get("one_time_code") != one_time_code:
        return None
    schema_version = table.get("schema_version")
    if schema_version != NOTE_FILE_SCHEMA_VERSION:
        return [note_file_unreadable_failure(note_file, f"its schema_version is {schema_version!r}, not 1")]
    occurred_at = table.get("occurred_at")
    if not isinstance(occurred_at, datetime) or occurred_at.utcoffset() is None:
        return [note_file_unreadable_failure(note_file, "its occurred_at is not a moment with a time zone")]
    note_text = table.get("text")
    if not isinstance(note_text, str):
        return [note_file_unreadable_failure(note_file, "its text is not text")]
    return SavedNote(text=note_text, occurred_at=occurred_at.astimezone(UTC))


# Failures and warnings. Each says what happened, why and what to do next.


def page_takes_nothing_else_failure() -> Failure:
    """The usage failure for --page given with text, --file, --at or --json."""
    return Failure(
        kind="note_page_takes_nothing_else",
        what_happened="goodall annotate --page was given text, --file, --at or --json as well. Nothing was recorded.",
        why="With --page, the note form asks for the text and the moment, and it is for a person at a browser.",
        what_to_do_next="Run goodall annotate --page on its own, or goodall annotate with the text and no --page.",
        commands_to_try=("goodall annotate --page", 'goodall annotate --at 14:05 "What happened, and who decided"'),
    )


def moment_later_failure() -> Failure:
    """The failure for a saved note whose moment is later than when the form opened."""
    return Failure(
        kind="note_form_moment_later",
        what_happened="The moment on the note form is later than when the form opened. Nothing was recorded.",
        why=(
            "A note is about a moment that has already happened, so the form starts at the moment you opened it "
            "and can only move earlier."
        ),
        what_to_do_next="Set the moment on the note form no later than when you opened it, and press Save note again.",
    )


def note_file_unreadable_failure(note_file: Path, problem: str) -> Failure:
    """The failure for a file carrying this form's code that goodall cannot read as a note."""
    return Failure(
        kind="note_file_unreadable",
        what_happened=f"Goodall could not read {note_file} as a note: {problem}. Nothing was recorded.",
        why="The note form saves the note in a fixed layout, and goodall reads only that layout.",
        what_to_do_next=(
            "Copy your note from the note form, then write it with goodall annotate in Terminal. This is a mistake "
            "in goodall; please report it."
        ),
        commands_to_try=("pbpaste | goodall annotate",),
    )


def form_not_opened_warning(page: Path, problem: str) -> Failure:
    """The warning when `open` could not show the form."""
    return Failure(
        kind="note_form_not_opened",
        what_happened=f"Goodall could not open the note form in your browser: {problem}.",
        why="The form is written, and goodall is waiting for its note all the same.",
        what_to_do_next=f"Open this file in your browser yourself, by double-clicking it in Finder: {page}",
    )


def file_not_removed_warning(note_file: Path, remove_error: OSError) -> Failure:
    """The warning when the file the form saved could not be removed from the Downloads folder."""
    return Failure(
        kind="note_file_not_removed",
        what_happened=f"Goodall could not remove {note_file}: {remove_error.strerror}.",
        why="It holds the text of your note, which should be kept only in the record repo.",
        what_to_do_next="Delete that file yourself, in Finder or with rm.",
        # Quoted, because a browser names a second download `goodall-note (1).toml`.
        commands_to_try=(f"rm {shlex.quote(str(note_file))}",),
    )


def wait_ran_out_failure(downloads: Path) -> Failure:
    """The failure when no note from this form arrived in time."""
    return Failure(
        kind="note_form_wait_ran_out",
        what_happened=(
            f"Goodall waited {pages.wait_limit_minutes()} minutes and no note from the note form arrived in "
            f"{as_written_for_people(downloads)}. No note was recorded."
        ),
        why=(
            "Goodall stops waiting after a while, so a note form left open does not keep goodall waiting forever. "
            "The form has no server behind it, so goodall can learn of your note only from the file your browser "
            "saves."
        ),
        what_to_do_next=("Choose Add note… again, or run goodall annotate in Terminal with your text."),
        commands_to_try=("goodall annotate --page", 'goodall annotate "What happened, and who decided"'),
    )

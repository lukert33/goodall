"""`goodall mistake mark --page`: the mistake form, a page in the browser that marks one mistake.

Called by `cli.main`. The menu bar icon's **Mark mistake…** item runs it,
with no terminal in sight (ADR 0030), and a person may type it too. It asks
for the person's words only: marking a mistake during a work block asks for
prose and nothing else (ADR 0039), and impact, who made it, where it was
caught, its mistake origin and a postmortem summary are added later with
`goodall mistake change`. The mistake is marked at the moment the command
started, which is when the person chose Mark mistake…, so the form has no
moment to set: the moment they noticed is the one worth keeping, however
long the words take.

How it works is the note form's (goodall.surfaces.note_form), using what
goodall's pages share (goodall.surfaces.pages): goodall writes the form
with a one-time code and that moment in it, opens it, and waits for the
file its Save mistake button makes the browser save into `~/Downloads`. It
reads that file and marks the mistake through
goodall.capture.mistake_command's `check_mistake_text` and `mark_mistake`,
the one way a mistake is marked, so a mistake from the form meets exactly
the checks and gets exactly the commit of one typed with
`goodall mistake mark`.

Decisions a reader would otherwise reverse-engineer, beyond the note
form's, which all hold here too (TOML, the downloaded file removed, a
notification for every refusal, an hour's wait):

- The saved file, `goodall-mistake.toml`, holds the code and the words,
  and no moment: goodall already knows when the form opened, and a moment
  in the file would only be one more thing to check.
- What the person can fix on the form (FIXABLE_ON_THE_FORM: a secret,
  empty text, text too long) keeps goodall waiting for a corrected
  mistake. Anything else ends the command with exit 1, as for a note.
- `mark_mistake` takes its file away again when git refuses the commit, so
  marking again is the retry. Only when it could not take the file away is
  the mistake left in the record repo uncommitted; that ends the command
  with "Mistake not committed", so the person does not mark it twice.
- `--page` takes no text and no `--json`: the form asks for the text, and
  is for a person at a browser.
- From inside Claude Code it opens nothing, as `goodall mistake mark`
  refuses: a marked mistake is the person's own account.
"""

import dataclasses
import os
import shlex
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture.annotate_command import MAXIMUM_TEXT_CHARACTERS
from goodall.capture.mistake_command import (
    MistakeRequest,
    check_mistake_text,
    mark_mistake,
    must_be_run_by_a_person_failure,
    show_result,
)
from goodall.capture.record_repo import find_eval_for_this_account
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.surfaces import notifications, pages
from goodall.surfaces.pages import as_written_for_people, downloads_folder

# The name the form asks the browser to save the mistake under, and every
# name a browser may give it instead (goodall.surfaces.pages explains the endings).
MISTAKE_FILE_NAME = "goodall-mistake.toml"
MISTAKE_FILE_NAMES = pages.SavedFileNames("goodall-mistake", (".toml", ".toml.txt"))

# The newest layout of that file this goodall reads (mistake_form_mistake.js writes it).
MISTAKE_FILE_SCHEMA_VERSION = 1

# The form's own file name, inside the folder made for it.
PAGE_FILE_NAME = "goodall-mistake-form.html"

# The marked places in mistake_form.html that goodall fills in, besides the
# look goodall.surfaces.pages fills in for every page.
FORM_DOCUMENT_PLACE = "GOODALL_MISTAKE_FORM"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"

# The kinds of refusal the person can put right on the form, which is still
# open, so goodall keeps waiting for a corrected mistake.
FIXABLE_ON_THE_FORM = ["record_refused", "mistake_text_empty", "mistake_text_too_long"]

# The next step for any of those, in place of the terminal's "run the command again".
FIX_ON_THE_FORM = "Change your words on the mistake form, which is still open, and press Save mistake again."


def run_mistake_form(terminal: Terminal, runner: Runner, clock: Callable[[], datetime], request: MistakeRequest) -> int:
    """`goodall mistake mark --page`: open the mistake form, wait for its words, and mark the mistake."""
    if request.text is not None or request.as_json:
        terminal.show_failures([page_takes_nothing_else_failure()])
        return exit_codes.USAGE_ERROR
    if was_started_by_claude_code(os.environ):
        terminal.show_failures([must_be_run_by_a_person_failure()])
        return exit_codes.ERROR
    eval_reading = find_eval_for_this_account()
    if isinstance(eval_reading, list):
        terminal.show_failures(eval_reading)
        return exit_codes.ERROR
    # Whole seconds, as a marked mistake's `marked_at` is written.
    opened_at = clock().astimezone(UTC).replace(microsecond=0)
    one_time_code = pages.new_one_time_code()
    pages.mark_as_newest_form("mistake", one_time_code)
    watch = pages.DownloadsWatch(downloads_folder(), MISTAKE_FILE_NAMES, {})
    try:
        with pages.private_page_folder("goodall-mistake-form-") as page_folder:
            page = write_mistake_form(page_folder, one_time_code, opened_at)
            earlier_files = watch.note_earlier_files()
            open_problem = pages.open_in_browser(runner, page)
            show_opening(terminal, page, open_problem, earlier_files, watch.downloads)
            return wait_for_mistake(terminal, runner, watch, one_time_code, opened_at)
    except KeyboardInterrupt:
        terminal.show_paragraph(
            "Stopped. No mistake was marked. Choose Mark mistake… or run goodall mistake mark --page again."
        )
        return exit_codes.ERROR


def form_document(one_time_code: str, opened_at: datetime) -> dict[str, object]:
    """Everything the form's script reads when it opens, as one JSON document."""
    return {
        "one_time_code": one_time_code,
        "opened_at": opened_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mistake_file_name": MISTAKE_FILE_NAME,
        "mistake_file_schema_version": MISTAKE_FILE_SCHEMA_VERSION,
        "downloads_folder": as_written_for_people(downloads_folder()),
        "maximum_text_characters": MAXIMUM_TEXT_CHARACTERS,
    }


def portable_script_text() -> str:
    """The form's portable part, page_toml.js, page_secrets.js then mistake_form_mistake.js."""
    return (
        pages.packaged_text("page_toml.js")
        + "\n"
        + pages.packaged_text("page_secrets.js")
        + "\n"
        + pages.packaged_text("mistake_form_mistake.js")
    )


def write_mistake_form(folder: Path, one_time_code: str, opened_at: datetime) -> Path:
    """Write the mistake form into `folder`, readable by this account only, and return its path."""
    page_text = pages.filled_page(
        "mistake_form.html",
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
        terminal.show_paragraph(f"Goodall opened the mistake form in your browser: {page}")
    else:
        terminal.show_warnings([form_not_opened_warning(page, open_problem)])
    terminal.show_paragraph(
        f"Say what went wrong and press Save mistake. Your browser saves it as {MISTAKE_FILE_NAME} in "
        f"{as_written_for_people(downloads)}; goodall picks it up here, marks the mistake, and removes that file."
    )
    if earlier_files:
        names = []
        for earlier_file in earlier_files:
            names.append(earlier_file.name)
        terminal.show_paragraph(
            f"Goodall leaves alone the mistake files already in {as_written_for_people(downloads)} "
            f"({', '.join(names)}): they came from an earlier mistake form."
        )
    terminal.show_paragraph(
        f"Waiting up to {pages.wait_limit_minutes()} minutes. Press Control-C to stop without marking anything."
    )


def wait_for_mistake(
    terminal: Terminal, runner: Runner, watch: pages.DownloadsWatch, one_time_code: str, opened_at: datetime
) -> int:
    """Look for the form's mistake until one is marked, one cannot be, or the wait runs out."""

    def use_mistake_file(mistake_file: Path) -> int | None:
        return mark_saved_mistake(terminal, runner, mistake_file, one_time_code, opened_at)

    def reminder(minutes_left: int) -> str:
        return (
            f"Still waiting for {MISTAKE_FILE_NAME} in {as_written_for_people(watch.downloads)} "
            f"({minutes_left} minutes left). Press Control-C to stop."
        )

    def is_newest() -> bool:
        return pages.is_newest_form("mistake", one_time_code)

    try:
        exit_code = pages.wait_for_saved_file(terminal, watch, use_mistake_file, reminder, is_newest)
    except pages.NewerFormOpened:
        terminal.show_paragraph(
            "A newer mistake form was opened, so goodall stopped waiting for this one. Nothing was marked from it."
        )
        return exit_codes.SUCCESS
    if exit_code is not None:
        return exit_code
    terminal.show_failures([wait_ran_out_failure(watch.downloads)])
    return exit_codes.ERROR


def mark_saved_mistake(
    terminal: Terminal, runner: Runner, mistake_file: Path, one_time_code: str, opened_at: datetime
) -> int | None:
    """Mark the mistake in `mistake_file` if it is this form's; the exit code once settled, None to keep waiting."""
    reading = read_mistake_file(mistake_file, one_time_code)
    if reading is None:
        return None
    if isinstance(reading, Failure):
        return refused(terminal, runner, mistake_file, [reading])
    text = check_mistake_text(reading)
    if isinstance(text, Failure):
        return refused(terminal, runner, mistake_file, [text])

    result = mark_mistake(runner, text, opened_at)
    if result.exit_code == exit_codes.SUCCESS:
        show_result(terminal, result, as_json=False)
        remove_downloaded_file(terminal, mistake_file, "your words are now in the record repo")
        return exit_codes.SUCCESS
    if result.path is not None and result.path.exists():
        terminal.show_failures(result.failures)
        show_notification(terminal, runner, notifications.mistake_not_committed())
        remove_downloaded_file(terminal, mistake_file, "the record repo holds your words")
        return exit_codes.ERROR
    return refused(terminal, runner, mistake_file, result.failures)


def refused(terminal: Terminal, runner: Runner, mistake_file: Path, failures: list[Failure]) -> int | None:
    """Say why the mistake was not marked, there and in a notification, and remove its file.

    Goodall keeps waiting (None) when the person can put it right on the
    form; otherwise the command ends with exit 1. A refusal shared with
    `goodall mistake mark` ends "run the command again", which is wrong
    here, so for one the person fixes on the form that step names the form.
    """
    shown = []
    for failure in failures:
        if failure.kind in FIXABLE_ON_THE_FORM:
            failure = dataclasses.replace(failure, what_to_do_next=FIX_ON_THE_FORM, commands_to_try=())
        shown.append(failure)
    terminal.show_failures(shown)
    show_notification(terminal, runner, notifications.mistake_not_saved(failures[0].kind))
    remove_downloaded_file(terminal, mistake_file, "the mistake form still holds your words")
    if failures[0].kind in FIXABLE_ON_THE_FORM:
        terminal.show_paragraph(
            "Nothing was marked. Change your words on the mistake form, which is still open, and press Save "
            "mistake again; goodall keeps waiting. Press Control-C to stop."
        )
        return None
    terminal.show_paragraph(
        "Nothing was marked. The mistake form still holds your words: copy them before you close the form, and "
        "mark the mistake with goodall mistake mark once the problem above is fixed."
    )
    return exit_codes.ERROR


def show_notification(terminal: Terminal, runner: Runner, notification: notifications.Notification) -> None:
    """Show `notification`, or warn in the terminal that it could not be shown."""
    warning = notifications.show(runner, notification)
    if warning is not None:
        terminal.show_warnings([warning])


def remove_downloaded_file(terminal: Terminal, mistake_file: Path, because: str) -> None:
    """Remove the file the browser saved, since it holds the person's prose; warn when that fails."""
    try:
        mistake_file.unlink(missing_ok=True)
    except OSError as remove_error:
        terminal.show_warnings([file_not_removed_warning(mistake_file, remove_error)])
        return
    terminal.show_paragraph(f"Goodall removed {mistake_file}, which the mistake form saved: {because}.")


def read_mistake_file(mistake_file: Path, one_time_code: str) -> str | Failure | None:
    """Read a file the form may have saved: its words, why goodall cannot use it, or None when it is not this form's.

    None covers a file a browser is still writing (not yet whole TOML), and
    one carrying another code or none: goodall leaves those alone, and a
    file still being written is read again once it changes.
    """
    try:
        text = mistake_file.read_bytes().decode("utf-8")
        table = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if table.get("one_time_code") != one_time_code:
        return None
    schema_version = table.get("schema_version")
    if schema_version != MISTAKE_FILE_SCHEMA_VERSION:
        return mistake_file_unreadable_failure(mistake_file, f"its schema_version is {schema_version!r}, not 1")
    mistake_text = table.get("text")
    if not isinstance(mistake_text, str):
        return mistake_file_unreadable_failure(mistake_file, "its text is not text")
    return mistake_text


# Failures and warnings. Each says what happened, why and what to do next.


def page_takes_nothing_else_failure() -> Failure:
    """The usage failure for --page given with text or --json."""
    return Failure(
        kind="mistake_page_takes_nothing_else",
        what_happened="goodall mistake mark --page was given text or --json as well. Nothing was marked.",
        why="With --page, the mistake form asks for the text, and it is for a person at a browser.",
        what_to_do_next=(
            "Run goodall mistake mark --page on its own, or goodall mistake mark with the text and no --page."
        ),
        commands_to_try=(
            "goodall mistake mark --page",
            'goodall mistake mark "The agent pushed to main without asking"',
        ),
    )


def mistake_file_unreadable_failure(mistake_file: Path, problem: str) -> Failure:
    """The failure for a file carrying this form's code that goodall cannot read as a mistake."""
    return Failure(
        kind="mistake_file_unreadable",
        what_happened=f"Goodall could not read {mistake_file} as a marked mistake: {problem}. Nothing was marked.",
        why="The mistake form saves the mistake in a fixed layout, and goodall reads only that layout.",
        what_to_do_next=(
            "Copy your words from the mistake form, then mark the mistake with goodall mistake mark in Terminal. "
            "This is a mistake in goodall; please report it."
        ),
        commands_to_try=("pbpaste | goodall mistake mark",),
    )


def form_not_opened_warning(page: Path, problem: str) -> Failure:
    """The warning when `open` could not show the form."""
    return Failure(
        kind="mistake_form_not_opened",
        what_happened=f"Goodall could not open the mistake form in your browser: {problem}.",
        why="The form is written, and goodall is waiting for its mistake all the same.",
        what_to_do_next=f"Open this file in your browser yourself, by double-clicking it in Finder: {page}",
    )


def file_not_removed_warning(mistake_file: Path, remove_error: OSError) -> Failure:
    """The warning when the file the form saved could not be removed from the Downloads folder."""
    return Failure(
        kind="mistake_file_not_removed",
        what_happened=f"Goodall could not remove {mistake_file}: {remove_error.strerror}.",
        why="It holds your words about the mistake, which should be kept only in the record repo.",
        what_to_do_next="Delete that file yourself, in Finder or with rm.",
        # Quoted, because a browser names a second download `goodall-mistake (1).toml`.
        commands_to_try=(f"rm {shlex.quote(str(mistake_file))}",),
    )


def wait_ran_out_failure(downloads: Path) -> Failure:
    """The failure when no mistake from this form arrived in time."""
    return Failure(
        kind="mistake_form_wait_ran_out",
        what_happened=(
            f"Goodall waited {pages.wait_limit_minutes()} minutes and no mistake from the mistake form arrived in "
            f"{as_written_for_people(downloads)}. No mistake was marked."
        ),
        why=(
            "Goodall stops waiting after a while, so a mistake form left open does not keep goodall waiting "
            "forever. The form has no server behind it, so goodall can learn of your words only from the file "
            "your browser saves."
        ),
        what_to_do_next="Choose Mark mistake… again, or run goodall mistake mark in Terminal with your words.",
        commands_to_try=(
            "goodall mistake mark --page",
            'goodall mistake mark "The agent pushed to main without asking"',
        ),
    )

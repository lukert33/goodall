"""What the work block page does at a retrospective: marked mistakes, listed with their earlier versions, and edited.

Called by goodall.surfaces.work_block_page (`goodall summary`). At a
retrospective the person reads work block summaries and completes or marks
mistakes (ADR 0039): sets a mistake's impact, who made it and where it was
caught, points to its origin among the entries shown, writes its postmortem
summary, and sees and restores earlier versions. This week the person traces
and explains alone; nothing here suggests an origin.

How a page with no server saves (ADR 0012): the page's Save button makes the
browser save one small file, `goodall-mistake-edit.toml`, into `~/Downloads`,
and the command, which stays open for an hour as the mistake form's does,
finds it, checks its one-time code, and applies it with
goodall.capture.mistake_command's own `mark_mistake`, `change_mistake` and
`restore_mistake`, so an edit from the page meets exactly the checks and
makes exactly the commit of one typed with `goodall mistake`.

Decisions a reader would otherwise reverse-engineer:

- One file is one edit: `action` is "mark", "change" or "restore". A change
  names only what the person changed, so a field they left alone is never
  rewritten. An origin is sent whole (`set_mistake_origin` with the
  `[[mistake_origin]]` tables, which may be none to say untraced), as
  `goodall mistake change --origin` replaces the whole origin.
- A newly marked mistake is marked at the moment goodall picks the file up,
  not at the work block's moment: the person is marking it now, at the
  retrospective, and ADR 0039 keeps the moment they noticed.
- Every refusal says why in the terminal and in a notification, since the
  person is looking at the browser. The page stays open, so goodall keeps
  waiting. Only a refusal the person can put right on the page (FIXABLE_ON_THE_PAGE)
  says "change it and save again"; any other keeps its own next step, and a
  new mistake written but not committed says so, since saving again would
  mark a second one.
- The downloaded file holds the person's words, so goodall removes it once
  it has been applied or refused.
"""

import dataclasses
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from goodall.attribution import work_block_summary
from goodall.capture import records
from goodall.capture.annotate_command import MAXIMUM_TEXT_CHARACTERS
from goodall.capture.mistake_command import (
    MistakeChanges,
    MistakeResult,
    change_mistake,
    check_mistake_text,
    mark_mistake,
    mistake_as_json,
    mistake_relative_path,
    restore_mistake,
)
from goodall.capture.record_repo import file_text_at_version, file_versions
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.surfaces import notifications, pages, summary_request
from goodall.surfaces.pages import as_written_for_people

# The name the page asks the browser to save an edit under, and every name a
# browser may give it instead (goodall.surfaces.pages explains the endings).
EDIT_FILE_NAME = "goodall-mistake-edit.toml"
EDIT_FILE_NAMES = pages.SavedFileNames("goodall-mistake-edit", (".toml", ".toml.txt"))

# The newest layout of that file this goodall reads (work_block_page_edits.js writes it).
EDIT_FILE_SCHEMA_VERSION = 1

# How many of the latest marked mistakes the page holds, each with its versions, so the page stays small.
MAXIMUM_MISTAKES = 100

ACTIONS = ("mark", "change", "restore", "summarize")

# The kinds of failure the person can put right on the page, which is still open.
# What the person can put right on the page and save again. Any other refusal
# keeps its own next step: saving again cannot fix a record repo that is not
# git, a git identity that is missing, or a mistake or version that is gone.
FIXABLE_ON_THE_PAGE = [
    "record_refused",
    "mistake_text_empty",
    "mistake_text_too_long",
    "mistake_nothing_to_change",
]

FIX_ON_THE_PAGE = "Change it on the work blocks page, which is still open, and press Save again."


def mistake_documents(runner: Runner, record_repo: Path) -> list[dict[str, object]]:
    """The latest marked mistakes, newest first, each with every saved version, as the page's script reads them."""
    found = work_block_summary.read_mistakes(record_repo)
    found.sort(key=lambda mistake: (mistake.marked_at, mistake.id), reverse=True)
    documents: list[dict[str, object]] = []
    for mistake in found[:MAXIMUM_MISTAKES]:
        document = mistake_as_json(mistake)
        document["versions"] = version_documents(runner, record_repo, mistake.id)
        documents.append(document)
    return documents


def version_documents(runner: Runner, record_repo: Path, mistake_id: str) -> list[dict[str, object]]:
    """Each commit that saved the mistake, newest first, with what it said then (None when that cannot be read)."""
    relative_path = mistake_relative_path(mistake_id)
    documents: list[dict[str, object]] = []
    for saved in file_versions(runner, record_repo, relative_path):
        document: dict[str, object] = {
            "version": saved.version,
            "committed_at": saved.committed_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "description": saved.description,
            "mistake": None,
        }
        text = file_text_at_version(runner, record_repo, saved.version, relative_path)
        if text is not None:
            parsed = records.parse_mistake(text)
            if parsed.record is not None and not parsed.problems:
                document["mistake"] = mistake_as_json(parsed.record)
        documents.append(document)
    return documents


# ---------------------------------------------------------------------------
# Applying what the page saved
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class PageEdit:
    """One edit read from a saved file: what to do to which mistake."""

    action: str
    mistake_id: str | None
    text: str | None
    changes: MistakeChanges
    version: str | None


def apply_saved_files(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    watch: pages.DownloadsWatch,
    one_time_code: str,
    page_changed: Callable[[], None],
    summary_asked: Callable[[summary_request.SummaryAsked], None],
) -> None:
    """Apply each new saved file with this page's code; `page_changed` writes the page again after each success.

    A file that asks for a model-written summary hands `summary_asked` the
    request: it takes long, and writes the page again itself when it is done.
    """
    for saved_file in watch.new_files():
        reading = read_edit_file(saved_file, one_time_code)
        if reading is None:
            continue
        if isinstance(reading, Failure):
            refuse(terminal, runner, saved_file, [reading])
            continue
        if isinstance(reading, summary_request.SummaryAsked):
            # Removed first: it holds no words of the person's, and the wait for the model is long.
            remove_saved_file(terminal, saved_file, "the request is being carried out")
            summary_asked(reading)
            page_changed()
            continue
        result = apply_edit(runner, clock, reading)
        if result.exit_code == exit_codes.SUCCESS:
            terminal.show_paragraph(result.headline or "Saved your edit in the record repo.")
            remove_saved_file(terminal, saved_file, "your words are now in the record repo")
            page_changed()
            continue
        if edit_is_left_uncommitted(reading, result):
            terminal.show_failures(result.failures)
            warning = notifications.show(runner, notifications.mistake_not_committed())
            if warning is not None:
                terminal.show_warnings([warning])
            remove_saved_file(terminal, saved_file, "the record repo holds your words")
            continue
        refuse(terminal, runner, saved_file, result.failures)


def edit_is_left_uncommitted(edit: PageEdit, result: MistakeResult) -> bool:
    """True when a new mistake is in the record repo but git did not commit it.

    Saving again would mark a second mistake with a new id, so the person is
    told it is there and not to mark it twice (as the mistake form does).
    """
    return edit.action == "mark" and result.path is not None and result.path.exists()


def apply_edit(runner: Runner, clock: Callable[[], datetime], edit: PageEdit) -> MistakeResult:
    """Make one edit through the commands' own functions, so it meets their checks."""
    if edit.action == "mark":
        text = check_mistake_text(edit.text or "")
        if isinstance(text, Failure):
            return MistakeResult(exit_code=exit_codes.ERROR, failures=[text])
        marked_at = clock().astimezone(UTC).replace(microsecond=0)
        return mark_mistake(runner, text, marked_at)
    mistake_id = edit.mistake_id or ""
    if edit.action == "restore":
        return restore_mistake(runner, mistake_id, edit.version or "")
    changes = edit.changes
    if changes.text is not None:
        text = check_mistake_text(changes.text)
        if isinstance(text, Failure):
            return MistakeResult(exit_code=exit_codes.ERROR, failures=[text])
    summary = changes.postmortem_summary
    if summary is not None and len(summary) > MAXIMUM_TEXT_CHARACTERS:
        return MistakeResult(exit_code=exit_codes.ERROR, failures=[summary_too_long_failure()])
    if changes.is_empty():
        return MistakeResult(exit_code=exit_codes.ERROR, failures=[nothing_to_change_failure()])
    return change_mistake(runner, mistake_id, changes)


def refuse(terminal: Terminal, runner: Runner, saved_file: Path, failures: list[Failure]) -> None:
    """Say why nothing was saved, in the terminal and a notification, and remove the file. Goodall keeps waiting."""
    shown = []
    for failure in failures:
        if failure.kind in FIXABLE_ON_THE_PAGE:
            failure = dataclasses.replace(failure, what_to_do_next=FIX_ON_THE_PAGE, commands_to_try=())
        shown.append(failure)
    terminal.show_failures(shown)
    warning = notifications.show(runner, notifications.page_edit_not_saved(failures[0].kind))
    if warning is not None:
        terminal.show_warnings([warning])
    remove_saved_file(terminal, saved_file, "the page still holds your words")


def remove_saved_file(terminal: Terminal, saved_file: Path, because: str) -> None:
    """Remove the file the browser saved, since it holds the person's prose; warn when that fails."""
    try:
        saved_file.unlink(missing_ok=True)
    except OSError as remove_error:
        terminal.show_warnings([file_not_removed_warning(saved_file, remove_error)])
        return
    terminal.show_paragraph(f"Goodall removed {saved_file}, which the work blocks page saved: {because}.")


def read_edit_file(saved_file: Path, one_time_code: str) -> PageEdit | summary_request.SummaryAsked | Failure | None:
    """Read a file the page may have saved: the edit, why goodall cannot use it, or None when it is not this page's.

    None covers a file a browser is still writing (not yet whole TOML) and
    one carrying another code or none; goodall leaves those alone.
    """
    try:
        table = tomllib.loads(saved_file.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if table.get("one_time_code") != one_time_code:
        return None
    if table.get("schema_version") != EDIT_FILE_SCHEMA_VERSION:
        return edit_file_unreadable_failure(saved_file, "its schema_version is not 1")
    action = table.get("action")
    if action not in ACTIONS:
        return edit_file_unreadable_failure(saved_file, "its action is not mark, change, restore or summarize")
    if action == "summarize":
        return read_summary_request(saved_file, table)
    mistake_id = optional_text(table, "mistake_id")
    version = optional_text(table, "version")
    text = optional_text(table, "text")
    postmortem_summary = optional_text(table, "postmortem_summary")
    impact = optional_text(table, "impact")
    made_by = optional_text(table, "made_by")
    caught = optional_text(table, "caught")
    for given in [mistake_id, version, text, postmortem_summary, impact, made_by, caught]:
        if given is False:
            return edit_file_unreadable_failure(saved_file, "a value is not text")
    mistake_origin = read_origins(table)
    if isinstance(mistake_origin, str):
        return edit_file_unreadable_failure(saved_file, mistake_origin)
    for value, allowed, name in [(impact, records.IMPACTS, "impact"), (made_by, records.MADE_BY, "made_by")]:
        if isinstance(value, str) and value not in allowed:
            return edit_file_unreadable_failure(saved_file, f"{name} is not one of goodall's values")
    if isinstance(caught, str) and caught not in records.CAUGHT:
        return edit_file_unreadable_failure(saved_file, "caught is not one of goodall's values")
    if action != "mark" and not isinstance(mistake_id, str):
        return edit_file_unreadable_failure(saved_file, "it names no mistake")
    if action == "restore" and not isinstance(version, str):
        return edit_file_unreadable_failure(saved_file, "it names no version")
    changes = MistakeChanges(
        text=as_text(text),
        postmortem_summary=as_text(postmortem_summary),
        impact=as_text(impact),
        made_by=as_text(made_by),
        caught=as_text(caught),
        mistake_origin=tuple(mistake_origin) if mistake_origin else None,
        untraced=table.get("set_mistake_origin") is True and not mistake_origin,
    )
    return PageEdit(action, as_text(mistake_id), as_text(text), changes, as_text(version))


def read_summary_request(saved_file: Path, table: dict[str, object]) -> summary_request.SummaryAsked | Failure:
    """The request for a model-written summary: the work block, and the model to turn use of a provider on with."""
    work_block_id = table.get("work_block_id")
    if not isinstance(work_block_id, str) or not records.RECORD_ID_PATTERN.fullmatch(work_block_id):
        return edit_file_unreadable_failure(saved_file, "it names no work block")
    remote_model = table.get("remote_model")
    if remote_model is not None and not isinstance(remote_model, str):
        return edit_file_unreadable_failure(saved_file, "remote_model is not text")
    return summary_request.SummaryAsked(work_block_id, remote_model)


def optional_text(table: dict[str, object], key: str) -> str | None | bool:
    """The text under `key`, None when absent, False when it is something else."""
    value = table.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return False


def as_text(value: str | None | bool) -> str | None:
    """`value` when it is text, else None."""
    if isinstance(value, str):
        return value
    return None


def read_origins(table: dict[str, object]) -> list[records.MistakeOrigin] | str:
    """The `[[mistake_origin]]` tables as event addresses, or what is wrong with them."""
    tables = table.get("mistake_origin", [])
    if not isinstance(tables, list):
        return "mistake_origin is not a list of tables"
    origins: list[records.MistakeOrigin] = []
    for one in tables:
        if not isinstance(one, dict):
            return "a mistake_origin is not a table"
        kept_in = one.get("kept_in")
        path = one.get("path")
        if not isinstance(kept_in, str) or not isinstance(path, str):
            return "a mistake_origin has no kept_in and path"
        position = one.get("position")
        content_block = one.get("content_block")
        kind = one.get("kind")
        for number in (position, content_block):
            if number is not None and (not isinstance(number, int) or isinstance(number, bool)):
                return "a mistake_origin position is not a whole number"
        if kind is not None and not isinstance(kind, str):
            return "a mistake_origin kind is not text"
        origins.append(records.MistakeOrigin(kept_in, path, position, content_block, kind))
    return origins


# ---------------------------------------------------------------------------
# Waiting
# ---------------------------------------------------------------------------


def wait_for_edits(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    watch: pages.DownloadsWatch,
    one_time_code: str,
    page_changed: Callable[[], None],
    summary_asked: Callable[[summary_request.SummaryAsked], None],
) -> int:
    """Apply each edit the page saves until the wait runs out or the person presses Control-C; 0 either way."""

    waited_seconds = 0.0
    next_reminder = pages.REMINDER_SECONDS
    try:
        while waited_seconds < pages.WAIT_LIMIT_SECONDS:
            apply_saved_files(terminal, runner, clock, watch, one_time_code, page_changed, summary_asked)
            pages.pause(pages.POLL_SECONDS)
            waited_seconds += pages.POLL_SECONDS
            if next_reminder <= waited_seconds < pages.WAIT_LIMIT_SECONDS:
                minutes_left = round((pages.WAIT_LIMIT_SECONDS - waited_seconds) / 60)
                terminal.show_paragraph(
                    f"Still listening for edits from the work blocks page ({minutes_left} minutes left). "
                    "Press Control-C to stop."
                )
                next_reminder += pages.REMINDER_SECONDS
    except KeyboardInterrupt:
        terminal.show_paragraph("Stopped listening for edits. What you saved is in the record repo.")
        return exit_codes.SUCCESS
    terminal.show_paragraph(
        "Goodall stopped listening for edits after an hour. The page stays readable; run goodall summary again to "
        "edit mistakes."
    )
    return exit_codes.SUCCESS


# ---------------------------------------------------------------------------
# Failures and warnings. Each says what happened, why and what to do next.
# ---------------------------------------------------------------------------


def edit_file_unreadable_failure(saved_file: Path, problem: str) -> Failure:
    """The failure for a file carrying this page's code that goodall cannot read as an edit."""
    return Failure(
        kind="mistake_edit_file_unreadable",
        what_happened=(
            f"Goodall could not read {saved_file} as an edit of a marked mistake: {problem}. Nothing changed."
        ),
        why="The work blocks page saves an edit in a fixed layout, and goodall reads only that layout.",
        what_to_do_next=(
            "Make the change in Terminal with goodall mistake change instead. This is a mistake in goodall; "
            "please report it."
        ),
        commands_to_try=("goodall mistake list",),
    )


def summary_too_long_failure() -> Failure:
    """The failure for a postmortem summary longer than goodall keeps."""
    return Failure(
        kind="mistake_text_too_long",
        what_happened="The postmortem summary is longer than goodall keeps. Nothing changed.",
        why=f"Goodall keeps at most {MAXIMUM_TEXT_CHARACTERS} characters of one text.",
        what_to_do_next=FIX_ON_THE_PAGE,
    )


def nothing_to_change_failure() -> Failure:
    """The failure for an edit that changes nothing."""
    return Failure(
        kind="mistake_nothing_to_change",
        what_happened="The edit changed nothing. Nothing changed.",
        why="A change names at least one thing to change.",
        what_to_do_next=FIX_ON_THE_PAGE,
    )


def file_not_removed_warning(saved_file: Path, remove_error: OSError) -> Failure:
    """The warning when the file the page saved could not be removed from the Downloads folder."""
    return Failure(
        kind="mistake_edit_file_not_removed",
        what_happened=f"Goodall could not remove {saved_file}: {remove_error.strerror}.",
        why="It holds your words about a mistake, which should be kept only in the record repo.",
        what_to_do_next=f"Delete that file yourself, in Finder or in {as_written_for_people(saved_file.parent)}.",
    )

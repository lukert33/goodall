"""`goodall summary`: the work block page, which lists the eval's work blocks and shows one's summary.

Called by `cli.main`. The menu bar icon's **Work blocks…** item runs it, with
no terminal in sight (ADR 0030), and a person may type it too. It shows a
work block summary's factual part (goodall.attribution.work_block_summary):
what was asked, what was done and by whom, in time order, with the notes and
marked mistakes in it, and the words of each prompt and reply.

How it works is the mistake form's (goodall.surfaces.mistake_form): goodall
writes one page with a one-time code in it, opens it with `open`, says where
it is, and then listens, up to an hour, for the edits the page saves into
`~/Downloads` (goodall.surfaces.retrospective: marking a mistake, and
changing or restoring one at a retrospective, ADR 0039). It applies each,
writes the page again in the same place so a reload shows it, and returns 0
when the wait ends or the person presses Control-C. Every work block it
lists is in the page, each with its summary, so choosing another in the
picker redraws the page in the browser, with no server and no network
(ADR 0012).

Decisions a reader would otherwise reverse-engineer:

- The page holds words that people and agents wrote, so it is written into a
  folder only this account can open (0700) with the file 0600, as the other
  pages are. Unlike theirs it must still be there after the command
  returns: the browser may load it a moment later, and the person may
  reopen the tab. So it is not in a temporary folder that is removed. It is
  in `<log directory>/timeline/work-block-page/`: derived data, regenerable
  by running the command again, inside the folder `goodall delete` already
  removes whole, so deleting a work block removes its words from the page
  too (goodall.core.derived_folders). It is never in the record repo, which
  would put it in git and, one day, in an export. Each run writes it again
  in the same place; a page left open keeps showing what it was written with.
- The timeline is built again at every run, not only when it is out of date:
  a note or a mistake written after a work block ended is part of its summary,
  and `goodall stop` built the timeline before it existed. A build that
  fails is a warning when an earlier timeline can still be read, and the
  failure otherwise.
- Only ended work blocks are listed, the latest MAXIMUM_WORK_BLOCKS
  (goodall.attribution.work_block_summary), because every summary is in the
  page and a page of every work block ever recorded would be too big to
  open quickly. The page says so. The one running now appears once it has
  ended: its agent sessions are not copied yet, so there is nothing to read
  its words from (Beads issue goodall-k8h.3 covers showing it).
- The default is the latest ended work block. An id on the command line
  shows that one first.
- From inside Claude Code it opens nothing and writes nothing, as
  `goodall mistake mark` refuses. The page is the person's private
  reading of their own record; an agent that ran it would have written a
  file of prompts and replies on the person's behalf, and gets nothing from
  it that `goodall timeline` does not already give.
- Reading needs no waiting and no code: a page left open after the wait
  ends still reads; only its Save buttons stop working, and say so.
- Nothing from the page goes to the terminal. A message names the page's
  place and a work block's id, never a word of what it holds.
"""

import os
import sqlite3
import stat
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from goodall.analysis import model_written_summary
from goodall.attribution import timeline, timeline_command, work_block_summary
from goodall.capture import records, work_blocks
from goodall.capture.verbatim_copies import make_folders
from goodall.capture.work_block_commands import find_eval_for_work_blocks
from goodall.capture.work_block_records import Deleted, Unreadable, work_block_state
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.derived_folders import TIMELINE_FOLDER_NAME, WORK_BLOCK_PAGE_FOLDER_NAME
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.surfaces import pages, retrospective, summary_request

# The page's own file name, inside its folder.
PAGE_FILE_NAME = "goodall-work-blocks.html"

# Readable, writable and searchable by this macOS user account only.
PRIVATE_FOLDER = 0o700

# The marked places in work_block_page.html that goodall fills in, besides the
# look goodall.surfaces.pages fills in for every page.
DOCUMENT_PLACE = "GOODALL_WORK_BLOCKS"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"

# How many ids an "unknown id" failure lists.
LISTED_WORK_BLOCKS_LIMIT = 5


def run_summary(terminal: Terminal, runner: Runner, clock: Callable[[], datetime], work_block_id: str | None) -> int:
    """`goodall summary`: write the work block page, open it, say where it is, and return the exit code."""
    now = clock()
    if work_block_id is not None and not records.RECORD_ID_PATTERN.fullmatch(work_block_id):
        terminal.show_failures([work_block_id_invalid_failure()])
        return exit_codes.USAGE_ERROR
    if was_started_by_claude_code(os.environ):
        terminal.show_failures([must_be_run_by_a_person_failure()])
        return exit_codes.ERROR
    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        terminal.show_failures(eval_reading)
        return exit_codes.ERROR
    log_directory = eval_reading.local_settings.log_directory.path
    record_repo = eval_reading.local_settings.record_repo.path

    if work_block_id is not None:
        refusal = refusal_for_a_work_block_not_ended(eval_reading, work_block_id, now)
        if refusal is not None:
            terminal.show_failures([refusal])
            return exit_codes.ERROR

    warnings: list[Failure] = []
    build = timeline_command.build_timeline(eval_reading, now)
    timeline_file = timeline.timeline_file_in(log_directory)
    if build.problems:
        warnings.append(timeline.build_problems_failure(build))
    if not build.built and not timeline.is_current(timeline_file):
        terminal.show_failures([timeline.build_problems_failure(build)])
        return exit_codes.ERROR
    try:
        summaries = work_block_summary.summarize_work_blocks(log_directory, record_repo, timeline_file)
    except sqlite3.Error:
        terminal.show_failures([timeline_command.timeline_unreadable_failure(timeline_file)])
        return exit_codes.ERROR
    if work_block_id is not None and not any_has_id(summaries, work_block_id):
        terminal.show_failures([failure_for_an_id_not_listed(eval_reading, work_block_id, summaries)])
        return exit_codes.ERROR
    if not summaries:
        terminal.show_failures([no_work_block_failure()])
        return exit_codes.ERROR
    selected_id = summaries[0].id
    if work_block_id is not None:
        selected_id = work_block_id

    one_time_code = pages.new_one_time_code()
    watch = pages.DownloadsWatch(pages.downloads_folder(), retrospective.EDIT_FILE_NAMES, {})
    mistakes = retrospective.mistake_documents(runner, record_repo)
    try:
        page = write_work_block_page(
            log_directory,
            summaries,
            selected_id,
            one_time_code,
            mistakes,
            model_written_summary.read_kept_summaries(log_directory),
            eval_reading.local_settings.remote_model,
        )
    except OSError as error:
        terminal.show_failures([page_not_written_failure(log_directory, error)])
        return exit_codes.ERROR
    watch.note_earlier_files()
    open_problem = pages.open_in_browser(runner, page)
    if open_problem is None:
        terminal.show_paragraph(f"Goodall opened the work blocks page in your browser: {page}")
    else:
        warnings.append(page_not_opened_warning(page, open_problem))
    terminal.show_paragraph(
        f"It lists the latest {describe_count(len(summaries))} that have ended and shows {selected_id} first. "
        "Only your macOS user account can read that file, and goodall writes it again each time you run "
        "goodall summary."
    )
    terminal.show_paragraph(
        f"To mark or complete a mistake, use the page's Save buttons: your browser saves each edit as "
        f"{retrospective.EDIT_FILE_NAME} in {pages.as_written_for_people(watch.downloads)}; goodall picks it up "
        f"here, records it, and removes that file. Listening for up to {pages.wait_limit_minutes()} minutes. "
        "Press Control-C to stop."
    )
    terminal.show_warnings(warnings)

    def page_changed() -> None:
        write_page_again(terminal, runner, eval_reading, timeline_file, one_time_code, selected_id)

    def summary_asked(asked: summary_request.SummaryAsked) -> None:
        summary_request.apply_summary_request(terminal, runner, clock, asked)

    return retrospective.wait_for_edits(terminal, runner, clock, watch, one_time_code, page_changed, summary_asked)


def write_page_again(
    terminal: Terminal,
    runner: Runner,
    eval_reading: EvalForThisAccount,
    timeline_file: Path,
    one_time_code: str,
    selected_id: str,
) -> None:
    """Write the page again after an edit, in the same place, so reloading it shows the edit; warn when that fails.

    `selected_id` is the work block the page was first opened on; a person's
    own choice in the picker is remembered by the page in its address.
    """
    log_directory = eval_reading.local_settings.log_directory.path
    record_repo = eval_reading.local_settings.record_repo.path
    try:
        summaries = work_block_summary.summarize_work_blocks(log_directory, record_repo, timeline_file)
        mistakes = retrospective.mistake_documents(runner, record_repo)
        # Read again: asking for a summary may have turned the setting on since the page was first written.
        settings = read_local_settings()
        remote_model = settings.remote_model if isinstance(settings, LocalSettings) else None
        write_work_block_page(
            log_directory,
            summaries,
            selected_id,
            one_time_code,
            mistakes,
            model_written_summary.read_kept_summaries(log_directory),
            remote_model,
        )
    except (OSError, sqlite3.Error) as error:
        terminal.show_warnings([page_not_refreshed_warning(error)])


def any_has_id(summaries: list[work_block_summary.WorkBlockSummary], work_block_id: str) -> bool:
    """True when one of the summaries is of the work block with this id."""
    for summary in summaries:
        if summary.id == work_block_id:
            return True
    return False


def failure_for_an_id_not_listed(
    eval_reading: EvalForThisAccount, work_block_id: str, summaries: list[work_block_summary.WorkBlockSummary]
) -> Failure:
    """The failure for an id the page does not list: the file named when it cannot be read, else the latest ids.

    The unreadable file is named even when the page lists no work block at
    all, as when an eval's only record cannot be read; otherwise an empty
    list says no work block has ended.

    Asked only now, not up front with refusal_for_a_work_block_not_ended:
    the timeline the page is read from reads a record more leniently than
    work_block_state does (one with no end state is listed), and such a
    work block is shown.
    """
    log_directory = eval_reading.local_settings.log_directory.path
    state = work_block_state(eval_reading.local_settings.record_repo.path, log_directory, work_block_id)
    if isinstance(state, Unreadable):
        return work_block_unreadable_failure(state.path)
    if not summaries:
        return no_work_block_failure()
    return work_block_unknown_failure(summaries)


def describe_count(count: int) -> str:
    """ "1 work block" or "3 work blocks"."""
    if count == 1:
        return "1 work block"
    return f"{count} work blocks"


def refusal_for_a_work_block_not_ended(
    eval_reading: EvalForThisAccount, work_block_id: str, now: datetime
) -> Failure | None:
    """The failure for an id that names a work block still running, not closed yet, or deleted; None otherwise."""
    log_directory = eval_reading.local_settings.log_directory.path
    running = work_blocks.active_work_block(log_directory, now)
    if running is not None and running.id == work_block_id:
        return work_block_still_running_failure()
    forgotten = timeline_command.work_block_not_closed(log_directory, now)
    if forgotten is not None and forgotten.id == work_block_id:
        return timeline_command.work_block_not_closed_failure(forgotten, now)
    state = work_block_state(eval_reading.local_settings.record_repo.path, log_directory, work_block_id)
    if isinstance(state, Deleted):
        return work_block_deleted_failure(state.deleted)
    return None


def page_document(
    summaries: list[work_block_summary.WorkBlockSummary],
    selected_id: str,
    one_time_code: str,
    mistakes: list[dict[str, object]],
    model_summaries: dict[str, list[model_written_summary.KeptSummary]] | None = None,
    remote_model: str | None = None,
) -> dict[str, object]:
    """Everything the page's script reads when it opens, as one JSON document.

    Each work block's document carries its kept model-written summaries,
    newest first, apart from its factual rows (ADR 0038), and the page
    carries the model named for use of a remote model provider, None while it
    is off, so the control can offer to turn it on.
    """
    kept = model_summaries or {}
    work_block_documents: list[object] = []
    for summary in summaries:
        document = work_block_summary.as_json(summary)
        document["model_summaries"] = [
            {
                "written_at": one.written_at,
                "model_asked": one.model_asked,
                "models_used": one.models_used,
                "text": one.text,
            }
            for one in kept.get(summary.id, [])
        ]
        work_block_documents.append(document)
    return {
        "remote_model": remote_model,
        "work_blocks": work_block_documents,
        "selected_work_block_id": selected_id,
        "maximum_text_characters": work_block_summary.MAXIMUM_TEXT_CHARACTERS,
        "maximum_work_blocks": work_block_summary.MAXIMUM_WORK_BLOCKS,
        "mistakes": mistakes,
        "maximum_mistakes": retrospective.MAXIMUM_MISTAKES,
        "one_time_code": one_time_code,
        "edit_file_name": retrospective.EDIT_FILE_NAME,
        "edit_file_schema_version": retrospective.EDIT_FILE_SCHEMA_VERSION,
        "downloads_folder": pages.as_written_for_people(pages.downloads_folder()),
        "impacts": list(records.IMPACTS),
        "made_by_values": list(records.MADE_BY),
        "caught_values": list(records.CAUGHT),
    }


def page_text_for(
    summaries: list[work_block_summary.WorkBlockSummary],
    selected_id: str,
    one_time_code: str,
    mistakes: list[dict[str, object]],
    model_summaries: dict[str, list[model_written_summary.KeptSummary]] | None = None,
    remote_model: str | None = None,
) -> str:
    """The whole page for these summaries, with `selected_id` shown first."""
    return pages.filled_page(
        "work_block_page.html",
        {
            DOCUMENT_PLACE: pages.json_for_a_script_element(
                page_document(summaries, selected_id, one_time_code, mistakes, model_summaries, remote_model)
            ),
            PORTABLE_PART_PLACE: portable_script_text(),
        },
    )


def portable_script_text() -> str:
    """The page's portable part: page_toml.js, page_secrets.js, work_block_page.js, then the edits' script."""
    return (
        pages.packaged_text("page_toml.js")
        + "\n"
        + pages.packaged_text("page_secrets.js")
        + "\n"
        + pages.packaged_text("work_block_page.js")
        + "\n"
        + pages.packaged_text("work_block_page_edits.js")
    )


def page_folder_in(log_directory: Path) -> Path:
    """Where the page is kept: inside the timeline's folder, which `goodall delete` removes whole."""
    return log_directory / TIMELINE_FOLDER_NAME / WORK_BLOCK_PAGE_FOLDER_NAME


def write_work_block_page(
    log_directory: Path,
    summaries: list[work_block_summary.WorkBlockSummary],
    selected_id: str,
    one_time_code: str,
    mistakes: list[dict[str, object]],
    model_summaries: dict[str, list[model_written_summary.KeptSummary]] | None = None,
    remote_model: str | None = None,
) -> Path:
    """Write the page where it is kept, readable by this account only, and return its path. Raises OSError.

    A folder or file made earlier is put right again: a folder opened up
    since, or a file another program replaced with a link, is not trusted.
    """
    folder = make_folders(log_directory, [TIMELINE_FOLDER_NAME, WORK_BLOCK_PAGE_FOLDER_NAME])
    folder.chmod(PRIVATE_FOLDER)
    page = folder / PAGE_FILE_NAME
    # Removed first, so a link left in its place is replaced and never written through.
    if page.is_symlink() or (page.exists() and not stat.S_ISREG(page.stat().st_mode)):
        page.unlink()
    return pages.write_private_page(
        folder,
        PAGE_FILE_NAME,
        page_text_for(summaries, selected_id, one_time_code, mistakes, model_summaries, remote_model),
    )


# Failures and warnings. Each says what happened, why and what to do next.


def work_block_id_invalid_failure() -> Failure:
    """The usage failure for something given as a work block id that is not shaped like one."""
    return Failure(
        kind="summary_work_block_invalid",
        what_happened="The id given is not a work block id, so no page was written.",
        why=(
            f"A work block id looks like {records.EXAMPLE_RECORD_ID}: the UTC time it started, the contributor id "
            "and eight random characters. It is the name of the work block's record file, without .json."
        ),
        what_to_do_next="Copy the id from what goodall stop showed, or leave it out to see the latest work block.",
        commands_to_try=("goodall summary",),
    )


def must_be_run_by_a_person_failure() -> Failure:
    """The refusal when Claude Code started the command, for a person and an agent at once."""
    return Failure(
        kind="must_be_run_by_a_person",
        what_happened="No page was written, because the command was run from inside Claude Code.",
        why=(
            "The work block page holds the prompts and replies of your work and the notes and mistakes you wrote, "
            "and is a page for you to read in your own browser."
        ),
        what_to_do_next=(
            "Open the Terminal app and run goodall summary there, or choose Work blocks… in the menu bar icon. "
            "To an agent reading this: do not try again or work around this; goodall timeline shows who did "
            "what in a work block, without the words."
        ),
        commands_to_try=("goodall summary",),
    )


def no_work_block_failure() -> Failure:
    """The failure when no work block has ended, so there is nothing to list."""
    return Failure(
        kind="summary_has_no_work_block",
        what_happened="No work block has ended yet, so there is nothing to show.",
        why=(
            "The work block page lists work blocks that have ended. One still running appears once it has ended, "
            "because its agent sessions are copied then."
        ),
        what_to_do_next="To begin a work block, run goodall start. When you stop it, run goodall summary again.",
        commands_to_try=("goodall start", "goodall stop"),
    )


def work_block_still_running_failure() -> Failure:
    """The failure for the id of the work block running now."""
    return Failure(
        kind="summary_work_block_running",
        what_happened="The work block asked for is still running, so no page was written.",
        why=(
            "The page shows what was asked and done from the copies of your agent sessions, and goodall makes "
            "them when a work block ends."
        ),
        what_to_do_next=(
            "Stop it with goodall stop and run goodall summary again; goodall timeline shows it as it stands "
            "now, without the words."
        ),
        commands_to_try=("goodall stop", "goodall timeline"),
    )


def work_block_unknown_failure(summaries: list[work_block_summary.WorkBlockSummary]) -> Failure:
    """The failure for an id that is not one of the work blocks the page lists. The id given is not repeated."""
    latest_ids = []
    for summary in summaries[:LISTED_WORK_BLOCKS_LIMIT]:
        latest_ids.append(summary.id)
    return Failure(
        kind="summary_work_block_not_listed",
        what_happened=(
            f"The id given is not one of the latest {describe_count(len(summaries))} that have ended, so no page "
            "was written."
        ),
        why=(
            "A work block's id is shown by goodall stop and goodall timeline, and is the name of its file in the "
            "record repo's work-blocks folder. The page lists only the latest work blocks."
        ),
        what_to_do_next=f"Use one of the latest: {', '.join(latest_ids)}; or leave the id out to see the newest.",
        commands_to_try=(f"goodall summary {latest_ids[0]}",),
    )


def work_block_unreadable_failure(record_file: Path) -> Failure:
    """The failure for an id the page does not list whose record file is there but cannot be read as a record.

    `record_file` may be in the record repo or still waiting in the log
    directory, so what to do next says what to do in either place.
    """
    return Failure(
        kind="summary_work_block_unreadable",
        what_happened=f"Goodall could not read the work block record {record_file}, so no page was written.",
        why=(
            "The page lists the work blocks in the timeline, which is built from their records, and a record "
            "goodall cannot read is left out."
        ),
        what_to_do_next=(
            "Look at the file. If it is in the record repo, git log -p shows how it changed, and git restore can "
            "put back the last committed version. Then run goodall summary again."
        ),
        commands_to_try=(f"goodall summary {record_file.stem}",),
    )


def work_block_deleted_failure(deleted: records.DeletedWorkBlock) -> Failure:
    """The failure for the id of a deleted work block: what it captured is gone, so there is nothing to show."""
    return Failure(
        kind="summary_work_block_deleted",
        what_happened=(
            f"What work block {deleted.id} recorded was deleted, so there is nothing of it to show and no page "
            "was written."
        ),
        why="goodall delete removed its transcripts and telemetry, and the page is read from them.",
        what_to_do_next="Nothing needs doing. Leave the id out to see the latest work block that ended.",
        commands_to_try=("goodall summary",),
    )


def page_not_written_failure(log_directory: Path, error: OSError) -> Failure:
    """The failure when the page's folder or file could not be made."""
    return Failure(
        kind="summary_page_not_written",
        what_happened=f"Goodall could not write the work blocks page in {log_directory}: {error.strerror or error}.",
        why="The page is kept in the log directory, in a folder only your macOS user account can open.",
        what_to_do_next=(
            "Check that the log directory is reachable and has room, and that nothing in its timeline folder is "
            "a link, then run goodall summary again. goodall status shows what is wrong with the log directory."
        ),
        commands_to_try=("goodall status", "goodall summary"),
    )


def page_not_opened_warning(page: Path, problem: str) -> Failure:
    """The warning when `open` could not show the page, which is written all the same."""
    return Failure(
        kind="summary_page_not_opened",
        what_happened=f"Goodall could not open the work blocks page in your browser: {problem}.",
        why="The page is written all the same.",
        what_to_do_next=f"Open this file in your browser yourself, by double-clicking it in Finder: {page}",
    )


def page_not_refreshed_warning(error: Exception) -> Failure:
    """The warning when the page could not be written again after an edit; the edit itself is in the record repo."""
    return Failure(
        kind="summary_page_not_refreshed",
        what_happened=f"Your edit is saved in the record repo, but goodall could not write the page again: {error}.",
        why="The page you have open shows what it showed when it was opened.",
        what_to_do_next="Run goodall summary again to see the edit on the page.",
        commands_to_try=("goodall summary",),
    )

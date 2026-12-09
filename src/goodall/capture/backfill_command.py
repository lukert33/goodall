"""`goodall backfill --dry-run`: list the agent history on this Mac, copying nothing and writing nothing.

It lists Claude Code's sessions, then Codex's threads (Beads issue
goodall-1wj.10), each by repository.

Called by goodall.command_line.cli. It turns the flags into a Selection,
asks goodall.capture.backfill_inventory what is on this Mac, and prints it
by repository. Beads issue goodall-1wj.3; the flags and the JSON document
are described in docs/capture/backfill.md.

Decisions a reader would otherwise reverse-engineer:

- It needs no eval. It reads no eval config and no local settings, because
  a person runs it to see what they have before they set anything up.
- Only `--dry-run` is built. Without it the command says the copying
  backfill is not built yet and returns ERROR (1), as every stub does: the
  command line was valid and the feature is missing.
- It prints a folder only when the folder is a repository: the person's
  own folder, on their own screen. Sessions whose repository goodall could
  not name are a count, and with --include-unattributed one group, never a
  list of folders. No transcript's path, session id or text is printed,
  except the path of a file that could not be read, on standard error.
- Dates are days in this Mac's local time, and times are shown in it. In
  JSON, times are in UTC and `active_days` are local days.
- `selection_from_flags` is separate from `run_backfill` so that another
  command that takes the same flags chooses exactly the same sessions:
  `goodall report` calls it (goodall.analysis.report_command).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.capture import backfill_inventory
from goodall.capture.backfill_inventory import Inventory, RepositoryHistory, Selection, ThreadHistory
from goodall.capture.claude_family import claude_projects_folder
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

DRY_RUN_COMMAND = "goodall backfill --dry-run"
DATE_FORMAT = "%Y-%m-%d"


@dataclass(frozen=True)
class BackfillRequest:
    """What was typed after `goodall backfill`. The dates and folders are as typed."""

    dry_run: bool = False
    since: str | None = None
    until: str | None = None
    repos: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    include_unattributed: bool = False
    as_json: bool = False


def run_backfill(terminal: Terminal, runner: Runner, request: BackfillRequest) -> int:
    """List the history asked for, or say why not, and return the exit code."""
    if not request.dry_run:
        return stopped(terminal, request, not_built_failure(), exit_codes.ERROR)
    selection = selection_from_flags(request.since, request.until, request.repos, request.excludes)
    if isinstance(selection, Failure):
        return stopped(terminal, request, selection, exit_codes.USAGE_ERROR)

    inventory = backfill_inventory.find_history(
        selection, runner, claude_projects_folder(), backfill_inventory.desktop_sessions_folder()
    )
    if request.as_json:
        terminal.write_json(document(request, selection, inventory))
        return exit_codes.SUCCESS
    show_inventory(terminal, request, inventory)
    if inventory.problems:
        terminal.show_warnings([problems_warning(inventory.problems)])
    return exit_codes.SUCCESS


def stopped(terminal: Terminal, request: BackfillRequest, failure: Failure, exit_code: int) -> int:
    """Report what stopped the command and return `exit_code`."""
    if request.as_json:
        terminal.write_json({"dry_run": request.dry_run, "failures": [failure.as_json()]})
    else:
        terminal.show_failure(failure)
    return exit_code


def not_built_failure() -> Failure:
    return Failure(
        kind="not_built",
        what_happened="goodall backfill without --dry-run is not built yet. Nothing was copied or changed.",
        why=(
            "Today goodall can list the agent history on this Mac, and cannot yet copy it into an eval. "
            "That is planned for a later version of goodall."
        ),
        what_to_do_next=(
            "Add --dry-run to list the history that is here. To keep a record of work from now on, record it in "
            "a work block with goodall start."
        ),
        commands_to_try=(DRY_RUN_COMMAND,),
    )


# ---------------------------------------------------------------------------
# From flags to a Selection
# ---------------------------------------------------------------------------


def selection_from_flags(
    since: str | None, until: str | None, repos: Sequence[str], excludes: Sequence[str]
) -> Selection | Failure:
    """The history the flags ask for, or the usage failure when a date cannot be used.

    A date is a day in this Mac's local time: the range begins as `since`
    begins and ends as `until` ends. A folder is taken relative to where
    goodall runs, with `~` as the home folder, and resolved, because git and
    Claude Code both record a folder's resolved path.
    """
    started_at = None
    ended_before = None
    if since is not None:
        started_at = local_moment(day_typed(since), timedelta(0))
        if started_at is None:
            return date_failure("--since", since)
    if until is not None:
        # The whole of the last day is inside the range.
        ended_before = local_moment(day_typed(until), timedelta(days=1))
        if ended_before is None:
            return date_failure("--until", until)
    if started_at is not None and ended_before is not None and started_at >= ended_before:
        return Failure(
            kind="backfill_range_backward",
            what_happened=f"--since {since} is after --until {until}. Nothing was listed.",
            why="The range runs from the day given to --since to the end of the day given to --until.",
            what_to_do_next="Give --since the earlier day and --until the later one, or leave one of them out.",
        )
    return Selection(
        started_at=started_at,
        ended_before=ended_before,
        repos=tuple(folders_typed(repos)),
        excludes=tuple(folders_typed(excludes)),
    )


def day_typed(text: str) -> datetime | None:
    """Midnight at the start of the day typed as YYYY-MM-DD, with no time zone yet; None when it is not a day."""
    try:
        return datetime.strptime(text, DATE_FORMAT)
    except ValueError:
        return None


def local_moment(day: datetime | None, later_by: timedelta) -> datetime | None:
    """Midnight of `day`, moved on by `later_by`, in this Mac's local time; None when there is no such moment.

    None, too, for a day at the very edge of what Python can hold (year 1
    or 9999), which cannot be moved on or given a time zone.
    """
    if day is None:
        return None
    try:
        return (day + later_by).astimezone()
    except (OverflowError, ValueError, OSError):
        return None


def date_failure(flag: str, typed: str) -> Failure:
    return Failure(
        kind="backfill_date_invalid",
        what_happened=f"{flag} {typed} is not a day goodall can read. Nothing was listed.",
        why="A day is written as YYYY-MM-DD, such as 2026-12-01, and means that day in this Mac's local time.",
        what_to_do_next=f"Run the command again with {flag} followed by a day written that way.",
        commands_to_try=(f"{DRY_RUN_COMMAND} {flag} 2026-12-01",),
    )


def folders_typed(folders: Sequence[str]) -> list[Path]:
    """Each folder typed, as an absolute, resolved path."""
    resolved = []
    for folder in folders:
        try:
            path = Path(folder).expanduser()
        except RuntimeError:
            # `~someone` naming a user this Mac does not have: left as written, it matches nothing.
            path = Path(folder)
        resolved.append(path.resolve())
    return resolved


# ---------------------------------------------------------------------------
# What is printed
# ---------------------------------------------------------------------------


def show_inventory(terminal: Terminal, request: BackfillRequest, inventory: Inventory) -> None:
    """Print the inventory for a person: what this is, each repository, then the coverage."""
    listed = inventory.listed_histories(request.include_unattributed)
    terminal.show_paragraph(
        "Claude Code sessions on this Mac, by repository, read where Claude Code keeps them. "
        "Nothing was copied and nothing was written."
    )
    for history in listed:
        terminal.show_facts(facts_about(history))
    if not listed:
        terminal.show_paragraph("No Claude Code sessions were found for what was asked.")
    if inventory.unmatched_folders:
        terminal.show_paragraph(
            "No session or Codex thread in the range asked worked in: "
            + ", ".join(paths_as_text(inventory.unmatched_folders))
            + ". Goodall compares a folder's path as written, capital letters included."
        )
    unattributed_count = len(inventory.unattributed.sessions)
    if unattributed_count > 0 and not request.include_unattributed:
        terminal.show_paragraph(
            f"Not listed: {count_of(unattributed_count, 'session')} whose repository goodall could not name, "
            "because its folder is in no git repository, is gone, or could not be asked about, or because its "
            "records name no folder. "
            "Add --include-unattributed to list such sessions as one group."
        )
    terminal.show_paragraph(coverage_paragraph(request, listed))
    show_codex_threads(terminal, request, inventory)


def show_codex_threads(terminal: Terminal, request: BackfillRequest, inventory: Inventory) -> None:
    """Print the Codex threads, by repository, after the Claude Code sessions."""
    listed = inventory.listed_thread_histories(request.include_unattributed)
    terminal.show_paragraph("Codex threads on this Mac, by repository, read where Codex keeps them.")
    for history in listed:
        terminal.show_facts(thread_facts_about(history))
    if not listed:
        terminal.show_paragraph("No Codex threads were found for what was asked.")
    unattributed_count = len(inventory.codex_unattributed.threads)
    if unattributed_count > 0 and not request.include_unattributed:
        terminal.show_paragraph(
            f"Not listed: {count_of(unattributed_count, 'Codex thread')} whose repository goodall could not name, "
            "because its folder is in no git repository, is gone, or could not be asked about, or because its "
            "records name no folder. Add --include-unattributed to list such threads as one group."
        )
    if inventory.codex_unreadable_thread_count > 0:
        unreadable_count = inventory.codex_unreadable_thread_count
        if unreadable_count == 1:
            about = "it holds a record from the range asked, or which repository it worked in, so it is"
        else:
            about = "they hold a record from the range asked, or which repository each worked in, so they are"
        terminal.show_paragraph(
            f"{count_of(unreadable_count, 'Codex thread')} found that goodall cannot read: Codex compressed "
            f"the file, and goodall cannot read a compressed file. Goodall cannot tell whether {about} in no "
            "count above. Codex still holds the file."
        )


def thread_facts_about(history: ThreadHistory) -> list[tuple[str, str]]:
    """The labeled lines for one repository's Codex threads, or for the unattributed group."""
    if history.repository is None:
        facts = [("Unattributed", "Codex threads whose repository goodall could not name")]
    else:
        facts = [("Repository", str(history.repository))]
    facts.append(("Codex threads", str(len(history.threads))))
    first_record_at = history.first_record_at()
    last_record_at = history.last_record_at()
    if first_record_at is not None and last_record_at is not None:
        facts.append(("First record", local_minute(first_record_at)))
        facts.append(("Last record", local_minute(last_record_at)))
        days = []
        for day in history.active_days():
            days.append(day.isoformat())
        facts.append(("Days with activity", f"{len(days)} ({', '.join(days)})"))
    return facts


def facts_about(history: RepositoryHistory) -> list[tuple[str, str]]:
    """The labeled lines for one repository, or for the unattributed group."""
    if history.repository is None:
        facts = [("Unattributed", "sessions whose repository goodall could not name")]
    else:
        facts = [("Repository", str(history.repository))]
    kinds = f"{history.interactive_session_count()} interactive, {history.headless_session_count()} headless"
    if history.other_session_count() > 0:
        kinds = f"{kinds}, {history.other_session_count()} other"
    facts.append(("Sessions", f"{len(history.sessions)} ({kinds})"))
    first_record_at = history.first_record_at()
    last_record_at = history.last_record_at()
    if first_record_at is not None and last_record_at is not None:
        facts.append(("First record", local_minute(first_record_at)))
        facts.append(("Last record", local_minute(last_record_at)))
        days = []
        for day in history.active_days():
            days.append(day.isoformat())
        facts.append(("Days with activity", f"{len(days)} ({', '.join(days)})"))
    if history.gone_sessions:
        facts.append(
            (
                "Transcript gone",
                f"{count_of(len(history.gone_sessions), 'session')} the Claude desktop app lists, "
                "with no transcript in Claude Code's projects folder",
            )
        )
    return facts


def coverage_paragraph(request: BackfillRequest, listed: list[RepositoryHistory]) -> str:
    """The range asked against the range found, and why older sessions may be missing."""
    if request.since is None and request.until is None:
        asked = "any day (no --since or --until)"
    elif request.until is None:
        asked = f"{request.since} onward"
    elif request.since is None:
        asked = f"any day up to {request.until}"
    else:
        asked = f"{request.since} to {request.until}"

    session_count = 0
    first_moments = []
    last_moments = []
    for history in listed:
        session_count += len(history.sessions)
        first_record_at = history.first_record_at()
        last_record_at = history.last_record_at()
        if first_record_at is not None and last_record_at is not None:
            first_moments.append(first_record_at)
            last_moments.append(last_record_at)
    if first_moments:
        found = (
            f"records from {local_minute(min(first_moments))} to {local_minute(max(last_moments))}, "
            f"in {count_of(session_count, 'session')}"
        )
    else:
        found = "no records"
    return (
        f"Asked for: {asked}. Found: {found}. Claude Code deletes transcripts by its own retention settings, "
        "so a session older than it keeps is not here to list."
    )


def local_minute(moment: datetime) -> str:
    """A moment to the minute, in this Mac's local time."""
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def count_of(count: int, noun: str) -> str:
    """`1 session`, `2 sessions`."""
    if count == 1:
        return f"1 {noun}"
    return f"{count} {noun}s"


def problems_warning(problems: list[str]) -> Failure:
    return Failure(
        kind="backfill_history_not_all_read",
        what_happened="Some of the history could not be read, and is not in the list. " + " ".join(problems),
        why="Goodall lists a session or a thread from its own files, and reads only files this account may open.",
        what_to_do_next="Check who may read each file or folder named above, then run the command again.",
    )


# ---------------------------------------------------------------------------
# The JSON document
# ---------------------------------------------------------------------------


def document(request: BackfillRequest, selection: Selection, inventory: Inventory) -> dict[str, object]:
    """The inventory as the `--json` document (docs/capture/backfill.md)."""
    listed = inventory.listed_histories(request.include_unattributed)
    session_count = 0
    first_moments = []
    last_moments = []
    for history in listed:
        session_count += len(history.sessions)
        for session in history.sessions:
            first_moments.append(session.first_record_at)
            last_moments.append(session.last_record_at)

    repositories = []
    for history in inventory.repositories:
        repositories.append({"repository": str(history.repository), **counts_of(history)})
    unattributed = None
    if request.include_unattributed:
        unattributed = counts_of(inventory.unattributed)
    return {
        "dry_run": True,
        "asked": {
            "since": request.since,
            "until": request.until,
            "repos": paths_as_text(selection.repos),
            "excludes": paths_as_text(selection.excludes),
            "include_unattributed": request.include_unattributed,
        },
        "found": {
            "session_count": session_count,
            "first_record_at": utc_text(min(first_moments, default=None)),
            "last_record_at": utc_text(max(last_moments, default=None)),
        },
        "repositories": repositories,
        "unattributed": unattributed,
        "unattributed_session_count": len(inventory.unattributed.sessions),
        "unmatched_folders": paths_as_text(inventory.unmatched_folders),
        "codex": codex_document(request, inventory),
        "problems": list(inventory.problems),
        "failures": [],
    }


def codex_document(request: BackfillRequest, inventory: Inventory) -> dict[str, object]:
    """The Codex threads, as the `codex` object of the `--json` document."""
    thread_count = 0
    first_moments = []
    last_moments = []
    for history in inventory.listed_thread_histories(request.include_unattributed):
        thread_count += len(history.threads)
        for thread in history.threads:
            first_moments.append(thread.first_record_at)
            last_moments.append(thread.last_record_at)
    repositories = []
    for history in inventory.codex_repositories:
        repositories.append({"repository": str(history.repository), **thread_counts_of(history)})
    unattributed = None
    if request.include_unattributed:
        unattributed = thread_counts_of(inventory.codex_unattributed)
    return {
        "found": {
            "thread_count": thread_count,
            "first_record_at": utc_text(min(first_moments, default=None)),
            "last_record_at": utc_text(max(last_moments, default=None)),
        },
        "repositories": repositories,
        "unattributed": unattributed,
        "unattributed_thread_count": len(inventory.codex_unattributed.threads),
        "unreadable_thread_count": inventory.codex_unreadable_thread_count,
    }


def thread_counts_of(history: ThreadHistory) -> dict[str, object]:
    """What the document says about one repository's Codex threads, or about the unattributed group."""
    days = []
    for day in history.active_days():
        days.append(day.isoformat())
    return {
        "thread_count": len(history.threads),
        "first_record_at": utc_text(history.first_record_at()),
        "last_record_at": utc_text(history.last_record_at()),
        "active_days": days,
    }


def counts_of(history: RepositoryHistory) -> dict[str, object]:
    """What the document says about one repository, or about the unattributed group."""
    days = []
    for day in history.active_days():
        days.append(day.isoformat())
    return {
        "session_count": len(history.sessions),
        "interactive_session_count": history.interactive_session_count(),
        "headless_session_count": history.headless_session_count(),
        "other_session_count": history.other_session_count(),
        "first_record_at": utc_text(history.first_record_at()),
        "last_record_at": utc_text(history.last_record_at()),
        "active_days": days,
        "transcript_gone_session_count": len(history.gone_sessions),
    }


def paths_as_text(paths: Sequence[Path]) -> list[str]:
    texts = []
    for path in paths:
        texts.append(str(path))
    return texts


def utc_text(moment: datetime | None) -> str | None:
    """A moment as ISO 8601 in UTC; None stays None."""
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat()

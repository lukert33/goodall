"""`goodall insights`: provide the agent that asked the approved, redacted transcripts (ADR 0048).

Called by goodall.command_line.insights_command, which turns the flags into
an InsightsRequest. An agent runs this from its own shell when a person asks
it what their history shows for a range of days. Goodall finds the sessions
in those days, as `goodall report` does, opens its approval page, and only
after Approve prints the words: the person's prompts and the agent's
replies, each tool call named, redacted by the export's policy, cut to fit
what the agent's app shows of a command's output. It keeps a record of
which sessions it provided (goodall.export.sessions_given) and nothing else.

The order is the analysis seat's default for the owner (goodall-4ev6.12):

1. The flags: both days are needed, because the page's sentence names them.
2. An eval must be set up, since the record of what was given lives in its
   log directory (docs/analysis/insights-command-spike.md, Q5).
3. No work block may be running: any marker refuses, a damaged one too,
   since that is the stricter reading (ADR 0048).
4. The sandbox probe (spike, Q4): each agent app folder that is there must
   list, `~/Downloads` too, and a file must be made and removed in
   `<log directory>/insights/`. A folder that is not there is an app not
   installed, and is passed over without a word.
5. The sessions in the days. None found: say so, open no page. Only
   Antigravity found: refuse, since the page needs a project to approve.
6. The page. Cancel, Control-C while it waits, no answer in time, and a
   page that could not open each end the command with nothing given.
7. Read, keep the turns inside the days, redact, cut to the limit.
8. Check again that no work block is running: the page may have waited
   an hour, and one may have started meanwhile.
9. Write the record, then print. When the record cannot be written,
   nothing is printed: a session given and not recorded could reach a
   later export whole.

Decisions a reader would otherwise reverse-engineer:

- A session goodall could not place in a repository is never offered: the
  page lists projects, and such a session has none. It is counted under
  "left out". Antigravity has no projects at all, and the page handles it.
- The asking app and session come from the environment
  (goodall.analysis.insights_asking_app). The asking session is always left
  out. Nothing here refuses because an agent is running it: that is what
  the command is for (ADR 0048), unlike goodall.core.caller's commands.
- This is the first module in analysis/ to import surfaces/, for the page;
  tests/repository/test_layout.py allows it.
- Words go to standard output through the terminal module's write_bytes,
  so what is printed is exactly what was measured against the limit. The
  page is handed a terminal whose output is standard error, so its waiting
  reminders never land among the words or inside the JSON.
- What could not be read while finding sessions is counted, not listed:
  those problems name files of any project, ticked or not. The problems of
  the sessions approved, and of goodall's own records, are listed.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from goodall.analysis import insights_words
from goodall.analysis.insights_asking_app import AskingApp, asking_app_of
from goodall.analysis.insights_words import InsightsWords, SessionToGive
from goodall.attribution.session_words import (
    SessionWords,
    words_of_antigravity_conversation,
    words_of_claude_session,
    words_of_codex_thread,
)
from goodall.capture import antigravity_family, backfill_inventory, claude_family, codex_family
from goodall.capture.backfill_command import goodall_started_from_settings, selection_from_flags
from goodall.capture.backfill_inventory import Inventory, Selection
from goodall.capture.work_block_commands import Clock
from goodall.capture.work_blocks import read_marker
from goodall.core import exit_codes
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export.redaction import TERM_LIST_FILE_NAME, Redactor, read_term_list
from goodall.export.sessions_given import record_sessions_given, sessions_given_file
from goodall.surfaces import insights_approval_page
from goodall.surfaces.insights_approval_page import AppChoice, ApprovalRequest, ProjectChoice
from goodall.surfaces.pages import as_written_for_people, downloads_folder

# The apps as the page lists them, in this order.
CLAUDE_APP = AppChoice("claude", "Claude Code", 0, True)
CODEX_APP = AppChoice("codex", "Codex", 0, True)
ANTIGRAVITY_APP = AppChoice("antigravity", "Antigravity", 0, False)

# What `left_out` counts, besides session_words' own reasons.
NOT_IN_A_REPOSITORY = "sessions goodall could not place in a project"
GOODALL_STARTED = "sessions goodall started itself"
ASKING_SESSION = "the session that asked"
OUTSIDE_THE_DAYS = "turns outside the chosen days"
NOT_READ_WHILE_FINDING = "files goodall could not read while finding sessions"
CODEX_NOT_FOUND = "Codex threads whose folder goodall could not find"

PROBE_FILE_NAME = ".goodall-insights-probe"


@dataclass(frozen=True)
class InsightsRequest:
    """What the agent asked `goodall insights` for. The days and folders are as typed."""

    since: str | None
    until: str | None
    repos: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    wait_minutes: int = 60
    as_json: bool = False


@dataclass
class SessionFound:
    """One session in the days, before the page: which app, which project, and how to read its words."""

    app: AppChoice
    session_id: str
    project: str | None
    read_words: Callable[[], SessionWords]


class Stop(Exception):
    """Ends the command with nothing given: a failure to show, the exit code, and the JSON outcome."""

    def __init__(self, failure: Failure, exit_code: int = exit_codes.ERROR, outcome: str = "refused") -> None:
        super().__init__(failure.what_happened)
        self.failure = failure
        self.exit_code = exit_code
        self.outcome = outcome


def run_insights(
    terminal: Terminal,
    runner: Runner,
    clock: Clock,
    request: InsightsRequest,
    environment: Mapping[str, str] | None = None,
) -> int:
    """Run the command for `request` and return its exit code. `environment` is os.environ unless a test passes one."""
    if environment is None:
        environment = os.environ
    try:
        return give_words(terminal, runner, clock, request, environment)
    except Stop as stop:
        show_stop(terminal, request, stop)
        return stop.exit_code


def give_words(
    terminal: Terminal, runner: Runner, clock: Clock, request: InsightsRequest, environment: Mapping[str, str]
) -> int:
    """Each step in the order the module docstring gives; raises Stop wherever the command ends with nothing given."""
    selection, first_day, last_day = chosen_days(request)
    settings = eval_settings()
    log_directory = settings.log_directory.path
    if not log_directory.is_dir():
        raise Stop(log_directory_missing_failure(log_directory))
    if read_marker(log_directory) is not None:
        raise Stop(work_block_running_failure())
    check_not_sandboxed(log_directory)

    codex_folders, _ = codex_family.codex_homes_to_search()
    asking = asking_app_of(environment, claude_family.claude_projects_folder(), codex_folders)
    goodall_started, settings_problems = goodall_started_from_settings()
    inventory = backfill_inventory.find_history(
        selection,
        runner,
        claude_family.claude_projects_folder(),
        backfill_inventory.desktop_sessions_folder(),
        goodall_started,
    )
    left_out = {
        NOT_IN_A_REPOSITORY: unattributed_count(inventory),
        GOODALL_STARTED: inventory.goodall_started_session_count + inventory.codex_goodall_started_thread_count,
        ASKING_SESSION: 0,
        OUTSIDE_THE_DAYS: 0,
        NOT_READ_WHILE_FINDING: len(inventory.problems),
        CODEX_NOT_FOUND: 0,
    }
    found = sessions_found(inventory, asking, left_out)
    if not found:
        raise Stop(nothing_found_failure(first_day, last_day), exit_codes.SUCCESS, "nothing_found")
    approval_request = page_request(found, first_day, last_day, asking)
    if not approval_request.projects:
        raise Stop(only_antigravity_failure())

    page_terminal = Terminal(terminal.standard_error, terminal.standard_error)
    answer = insights_approval_page.ask(page_terminal, runner, approval_request, request.wait_minutes)
    if answer.outcome == "cancelled":
        raise Stop(cancelled_failure(), exit_codes.SUCCESS, "cancelled")
    if answer.outcome == "stopped":
        raise Stop(stopped_failure(), exit_codes.SUCCESS, "stopped")
    if answer.outcome == "page_not_opened":
        raise Stop(page_not_opened_failure())
    if answer.outcome != "approved":
        raise Stop(no_answer_failure(request.wait_minutes), outcome="no_answer")

    approved = []
    for session in found:
        if session.app.source not in answer.app_sources:
            continue
        if session.project is not None and session.project not in answer.folders:
            continue
        approved.append(session)
    redactor = Redactor(term_list_of(settings))
    problems = list(settings_problems)
    to_give = []
    for session in approved:
        words = session.read_words()
        turns, outside = insights_words.turns_inside(words, selection)
        left_out[OUTSIDE_THE_DAYS] += outside
        for reason, count in words.left_out.items():
            left_out[reason] = left_out.get(reason, 0) + count
        problems.extend(words.problems)
        given = SessionToGive(session.app.source, session.app.name, session.session_id, session.project, turns)
        to_give.append(insights_words.redacted(given, redactor))
    redacted_problems = []
    for problem in problems:
        redacted_problems.append(redactor.redact_text(problem))

    whole = InsightsWords(
        first_day=first_day,
        last_day=last_day,
        asking_app=asking.name,
        sessions=insights_words.newest_first(to_give),
        left_out=left_out,
        problems=redacted_problems,
    )
    if not whole.sessions:
        raise Stop(nothing_found_failure(first_day, last_day), exit_codes.SUCCESS, "nothing_found")
    render = insights_words.text_of
    if request.as_json:
        render = insights_words.json_text_of
    fitted = insights_words.cut_to_fit(whole, insights_words.limit_for(asking.source), render)
    if not fitted.sessions:
        raise Stop(nothing_fits_failure())

    # The page may have waited an hour. A work block that started meanwhile
    # stops the words here, before anything is recorded or printed (ADR 0048).
    if read_marker(log_directory) is not None:
        raise Stop(work_block_started_failure())
    given_pairs = []
    for given_session in fitted.sessions:
        given_pairs.append((given_session.app_family, given_session.session_id))
    try:
        record_sessions_given(log_directory, given_pairs, clock())
    except OSError as error:
        raise Stop(record_not_written_failure(sessions_given_file(log_directory), error)) from error
    terminal.write_bytes(insights_words.as_utf8(render(fitted)))
    return exit_codes.SUCCESS


# ---------------------------------------------------------------------------
# The checks before the page
# ---------------------------------------------------------------------------


def chosen_days(request: InsightsRequest) -> tuple[Selection, date, date]:
    """The selection the flags ask for, and its first and last day; Stop for a missing or unreadable day."""
    if request.since is None or request.until is None:
        raise Stop(days_missing_failure(), exit_codes.USAGE_ERROR, "usage_error")
    selection = selection_from_flags(request.since, request.until, request.repos, request.excludes)
    if isinstance(selection, Failure):
        raise Stop(selection, exit_codes.USAGE_ERROR, "usage_error")
    if selection.started_at is None or selection.ended_before is None:
        raise Stop(days_missing_failure(), exit_codes.USAGE_ERROR, "usage_error")
    # Both are local midnights: the first day's start, and the start of the day after the last.
    first_day = selection.started_at.date()
    last_day = (selection.ended_before - timedelta(days=1)).date()
    return selection, first_day, last_day


def eval_settings() -> LocalSettings:
    """This account's local settings; Stop when there is no eval, or its settings cannot be read."""
    settings = read_local_settings()
    if not isinstance(settings, list):
        return settings
    for failure in settings:
        if failure.kind == "local_settings_missing":
            raise Stop(no_eval_failure())
    raise Stop(settings[0])


def check_not_sandboxed(log_directory: Path) -> None:
    """Stop when an agent app's folder or Downloads is there and cannot be listed, or the log directory written."""
    places = [claude_family.claude_projects_folder(), codex_family.codex_home(), codex_family.default_codex_home()]
    places.append(antigravity_family.gemini_folder())
    places.append(downloads_folder())
    for place in places:
        try:
            if not place.exists():
                continue
            with os.scandir(place) as entries:
                next(entries, None)
        except OSError:
            raise Stop(sandboxed_failure(f"could not read {as_written_for_people(place)}")) from None
    probe = log_directory / "insights" / PROBE_FILE_NAME
    try:
        probe.parent.mkdir(exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        raise Stop(sandboxed_failure(f"could not write in {as_written_for_people(probe.parent)}")) from None


def term_list_of(settings: LocalSettings) -> list[str]:
    """The person's term list from the record repo, none when there is no file; Stop when it cannot be read."""
    term_list = settings.record_repo.path / TERM_LIST_FILE_NAME
    try:
        return read_term_list(term_list)
    except (OSError, UnicodeDecodeError):
        raise Stop(term_list_unreadable_failure(term_list)) from None


# ---------------------------------------------------------------------------
# The sessions found, and the page's request
# ---------------------------------------------------------------------------


def unattributed_count(inventory: Inventory) -> int:
    return len(inventory.unattributed.sessions) + len(inventory.codex_unattributed.threads)


def sessions_found(inventory: Inventory, asking: AskingApp, left_out: dict[str, int]) -> list[SessionFound]:
    """Every session in a repository, and every Antigravity conversation, but the asking session."""
    found: list[SessionFound] = []
    for history in inventory.repositories:
        for claude_session in history.sessions:
            project = project_of(claude_session.repository)
            reader = reader_of_claude(claude_session.transcript)
            found.append(SessionFound(CLAUDE_APP, claude_session.id, project, reader))
    for thread_history in inventory.codex_repositories:
        for thread in thread_history.threads:
            if thread.folder is None:
                left_out[CODEX_NOT_FOUND] += 1
                continue
            project = project_of(thread.repository)
            found.append(SessionFound(CODEX_APP, thread.id, project, reader_of_codex(thread.folder, thread.id)))
    for conversation in inventory.antigravity.conversations:
        reader = reader_of_antigravity(conversation.application_folder, conversation.id)
        found.append(SessionFound(ANTIGRAVITY_APP, conversation.id, None, reader))
    kept = []
    for session in found:
        if (session.app.source, session.session_id) in asking.sessions_left_out:
            left_out[ASKING_SESSION] += 1
            continue
        kept.append(session)
    return kept


def project_of(repository: Path | None) -> str | None:
    if repository is None:
        return None
    return as_written_for_people(repository)


def reader_of_claude(transcript: Path) -> Callable[[], SessionWords]:
    return lambda: words_of_claude_session(transcript)


def reader_of_codex(folder: Path, thread_id: str) -> Callable[[], SessionWords]:
    return lambda: words_of_codex_thread(folder, thread_id)


def reader_of_antigravity(application_folder: Path, conversation_id: str) -> Callable[[], SessionWords]:
    return lambda: words_of_antigravity_conversation(application_folder, conversation_id)


def page_request(found: list[SessionFound], first_day: date, last_day: date, asking: AskingApp) -> ApprovalRequest:
    """The page's request: each app with sessions, in a fixed order, and each project, by path, with its count."""
    apps = []
    for app in (CLAUDE_APP, CODEX_APP, ANTIGRAVITY_APP):
        count = 0
        for session in found:
            if session.app.source == app.source:
                count += 1
        if count:
            apps.append(AppChoice(app.source, app.name, count, app.arranged_in_folders))
    project_counts: dict[str, int] = {}
    for session in found:
        if session.project is not None:
            project_counts[session.project] = project_counts.get(session.project, 0) + 1
    projects = []
    for folder in sorted(project_counts):
        projects.append(ProjectChoice(folder, project_counts[folder]))
    return ApprovalRequest(first_day, last_day, asking.name, apps, projects)


# ---------------------------------------------------------------------------
# What the command says when it gives nothing
# ---------------------------------------------------------------------------


def show_stop(terminal: Terminal, request: InsightsRequest, stop: Stop) -> None:
    """Say why nothing was given: as one JSON document with `--json`, otherwise in words."""
    if request.as_json:
        terminal.write_json(
            {
                "insights_version": insights_words.INSIGHTS_VERSION,
                "outcome": stop.outcome,
                "failures": [stop.failure.as_json()],
            }
        )
        return
    if stop.exit_code == exit_codes.SUCCESS:
        terminal.show_paragraph(stop.failure.what_happened)
        terminal.show_paragraph(stop.failure.what_to_do_next)
        return
    terminal.show_failure(stop.failure)


def log_directory_missing_failure(log_directory: Path) -> Failure:
    return Failure(
        kind="insights_log_directory_missing",
        what_happened=f"The log directory, {log_directory}, is not there, so no transcript was provided.",
        why="Goodall keeps its list of which sessions' transcripts it provided in the log directory.",
        what_to_do_next="Connect the drive that holds it, or check it with goodall doctor, then ask again.",
    )


def nothing_fits_failure() -> Failure:
    return Failure(
        kind="insights_nothing_fits",
        what_happened="Nothing fit in what goodall provides at once, so no transcript was provided.",
        why="The notes on what was left out alone were larger than the limit.",
        what_to_do_next="Run goodall insights again for fewer days.",
    )


def days_missing_failure() -> Failure:
    return Failure(
        kind="insights_days_missing",
        what_happened="No transcript was provided, and no page was opened.",
        why="goodall insights needs both the first day and the last day, since its page names them.",
        what_to_do_next=(
            "Run it again with --since and --until, each a day as YYYY-MM-DD, such as "
            "goodall insights --since 2026-12-01 --until 2026-12-07."
        ),
    )


def no_eval_failure() -> Failure:
    return Failure(
        kind="insights_no_eval",
        what_happened="No transcript was provided, and no page was opened.",
        why=(
            "Goodall is not set up on this macOS user account. It keeps its list of which sessions' transcripts it "
            "provided in an eval's log directory, and there is none."
        ),
        what_to_do_next="Set goodall up with goodall onboard, then ask again.",
    )


def work_block_running_failure() -> Failure:
    return Failure(
        kind="insights_work_block_running",
        what_happened="No transcript was provided, and no page was opened, because a work block is running.",
        why="Goodall provides no transcript while it is recording a work block.",
        what_to_do_next="Pause or end the work block with goodall pause or goodall stop, then ask again.",
    )


def work_block_started_failure() -> Failure:
    return Failure(
        kind="insights_work_block_started",
        what_happened="No transcript was provided, because a work block started while goodall's page was waiting.",
        why="Goodall provides no transcript while it is recording a work block.",
        what_to_do_next="Pause or end the work block with goodall pause or goodall stop, then ask again.",
    )


def sandboxed_failure(problem: str) -> Failure:
    return Failure(
        kind="insights_sandboxed",
        what_happened=f"Goodall {problem}, so no transcript was provided and no page was opened.",
        why=(
            "Goodall must read each agent app's folder and Downloads, and write in its log directory. An agent "
            "app's sandbox prevents that."
        ),
        what_to_do_next="Run goodall insights again outside the agent app's sandbox.",
    )


def nothing_found_failure(first_day: date, last_day: date) -> Failure:
    return Failure(
        kind="insights_nothing_found",
        what_happened=(
            f"No agent app transcript from a project could be found on this Mac from {first_day.isoformat()} to "
            f"{last_day.isoformat()}, so none was provided."
        ),
        why="Goodall provides only transcripts from those days that are on this Mac.",
        what_to_do_next=(
            "A session that ran in the cloud may have its transcript only on the provider's servers. To read other "
            "days, run goodall insights again with a different --since and --until."
        ),
    )


def only_antigravity_failure() -> Failure:
    return Failure(
        kind="insights_only_antigravity",
        what_happened=(
            "Only Antigravity conversations are in these days, so no transcript was provided and no page was opened."
        ),
        why=(
            "Antigravity does not record which project a conversation belongs to, and goodall's page needs a "
            "project for the person to approve."
        ),
        what_to_do_next=(
            "Run goodall insights again for days that include a Claude Code session or a Codex thread in a project."
        ),
    )


def cancelled_failure() -> Failure:
    return Failure(
        kind="insights_cancelled",
        what_happened="The person pressed Cancel on goodall's page, so no transcript was provided.",
        why="Goodall provides a transcript only after the person approves.",
        what_to_do_next="To share other days, run goodall insights again with a different --since and --until.",
    )


def stopped_failure() -> Failure:
    return Failure(
        kind="insights_stopped",
        what_happened="No transcript was provided, because waiting for goodall's page was stopped with Control-C.",
        why="Goodall provides a transcript only after the person approves on its page.",
        what_to_do_next="To share these days, run goodall insights again, and answer on the page it opens.",
    )


def no_answer_failure(wait_minutes: int) -> Failure:
    return Failure(
        kind="insights_no_answer",
        what_happened=(
            f"No answer came from goodall's page within {wait_minutes} minutes, so no transcript was provided."
        ),
        why="Goodall provides a transcript only after the person approves on its page.",
        what_to_do_next="Run goodall insights again, and answer on the page it opens.",
    )


def page_not_opened_failure() -> Failure:
    return Failure(
        kind="insights_page_not_opened",
        what_happened="Goodall could not open its approval page in the browser, so no transcript was provided.",
        why=(
            "Goodall provides a transcript only after the person approves on its page. An agent app's sandbox stops "
            "it opening."
        ),
        what_to_do_next="Run goodall insights again outside the agent app's sandbox.",
    )


def term_list_unreadable_failure(term_list: Path) -> Failure:
    return Failure(
        kind="insights_term_list_unreadable",
        what_happened=f"Goodall could not read the term list, {term_list}, as text, so no transcript was provided.",
        why="Providing a transcript without it would leave in the terms listed there to be replaced.",
        what_to_do_next=(
            "Save the file as plain text (UTF-8) with one term per line, and make sure this macOS user account "
            "can read it. Then run goodall insights again."
        ),
    )


def record_not_written_failure(record_file: Path, error: OSError) -> Failure:
    return Failure(
        kind="insights_record_not_written",
        what_happened=(
            f"Goodall could not add to its list of transcripts provided, {record_file} ({type(error).__name__}), so no "
            "transcript was provided."
        ),
        why=(
            "Goodall keeps that list so that a later export leaves those transcripts' words out, and provides "
            "nothing it cannot list."
        ),
        what_to_do_next="Check that the log directory is there and this account can write in it, then ask again.",
    )

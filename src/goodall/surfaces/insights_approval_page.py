"""The insights approval page: where a person approves or cancels giving an agent the words of their sessions.

Called by the insights command (ADR 0048) before it gives any words. It
passes what it found for the request (the days, the agent apps, the
project folders, and the name of the app that asked, or None) and gets
back what the person decided: Approved with what stayed ticked,
Cancelled, or no answer in time; or that the page could not be opened. The page and its words are the owner's
(Beads goodall-4ev6.11.3); a change to them is the owner's.

The terminal never asks (ADR 0030), so this is a page like the teardown
steps page, built from what goodall's pages share (goodall.surfaces.pages):
goodall writes it with a one-time code, opens it, and waits for the file
that Approve or Cancel makes the browser save into `~/Downloads`. What the
command says in the terminal is the caller's: this module prints only what
went wrong with the page (it did not open, or the file could not be used).

Decisions a reader would otherwise reverse-engineer:

- Every request opens a new page with a new code, and the page keeps
  nothing between requests: no storage, and the saved file is read once.
  Goodall never reuses an earlier approval.
- Days have no tick boxes (the owner's decision, 2026-12-16): the sentence
  says the range, and a person who wants other days cancels and asks again.
- An app that keeps no folder for its work (`arranged_in_folders` false:
  Antigravity today) cannot be told apart by project. When any project is
  unticked the page leaves it out and cannot tick it, and goodall checks
  that again here: a file that approves such an app with a project
  unticked is refused, so a page edited by hand cannot send what the
  person left out.
- The same goes for everything else the file says. Goodall accepts only
  apps and folders it listed, and an approval needs at least one of each:
  a file that breaks that is refused with a failure, and goodall keeps
  waiting, since the page is still open to correct.
- When `open` cannot show the page, ask() stops at once and returns
  "page_not_opened", printing nothing: the caller says why and what to do.
  A command run inside an agent's sandbox meets this (macOS `open` is
  refused there; docs/analysis/insights-command-spike.md, Q4), and that
  command could not read the answer in `~/Downloads` either, so waiting
  would only hold the agent for an hour. The page's folder is removed as
  ask() returns, so there is no file left to open by hand.
- With no project to tick, nothing could go, so the page opens with its
  "nothing to share" line. The caller refuses a request with no project
  before it gets here.
- The first sentence and the rows are written here, in Python, so the page
  reads correctly without its script. insights_approval_page.js writes the
  same sentence again as ticks change, and
  tests/surfaces/test_insights_approval_page_script.py checks they agree.
- The saved file holds only app names in goodall's records, folder names
  as listed and the outcome, so goodall leaves it where the browser saved
  it, as it leaves the teardown steps file.
"""

import html
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.surfaces import pages
from goodall.surfaces.pages import downloads_folder

FILE_NAME = "goodall-insights-approval.toml"
FILE_NAMES = pages.SavedFileNames("goodall-insights-approval", (".toml", ".toml.txt"))

# The newest layout of that file this goodall reads (insights_approval_page.js writes it).
FILE_SCHEMA_VERSION = 1

PAGE_FILE_NAME = "goodall-insights-approval-page.html"

# The marked places in insights_approval_page.html that goodall fills in.
DOCUMENT_PLACE = "GOODALL_INSIGHTS_APPROVAL"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"
TITLE_PLACE = "<!--GOODALL_TITLE-->"
APP_ROWS_PLACE = "<!--GOODALL_APP_ROWS-->"
PROJECT_ROWS_PLACE = "<!--GOODALL_PROJECT_ROWS-->"
SENTENCE_PLACE = "<!--GOODALL_SENTENCE-->"

MONTH_NAMES = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

NOTHING_TO_SHARE = "Tick at least one agent app and one project, or there is nothing to share."


@dataclass(frozen=True)
class AppChoice:
    """One agent app the request found sessions of.

    `source` is its name in goodall's records (the saved file uses it) and
    `name` the name a person reads. `arranged_in_folders` is false for an
    app that records no project folder for its work.
    """

    source: str
    name: str
    sessions: int
    arranged_in_folders: bool


@dataclass(frozen=True)
class ProjectChoice:
    """One project folder the request found sessions in, written as the person reads it (~/code/garden)."""

    folder: str
    sessions: int


@dataclass(frozen=True)
class ApprovalRequest:
    """What the insights command found for one request, and who asked."""

    first_day: date
    last_day: date
    asking_app_name: str | None
    apps: list[AppChoice]
    projects: list[ProjectChoice]


@dataclass(frozen=True)
class ApprovalAnswer:
    """What the person decided: "approved", "cancelled", "stopped" (Control-C), "no_answer" or "page_not_opened".

    Only an approval holds anything: the sources of the apps that stayed
    ticked, in the request's order, and the folders that stayed ticked.
    """

    outcome: str
    app_sources: tuple[str, ...]
    folders: tuple[str, ...]


NO_ANSWER = ApprovalAnswer("no_answer", (), ())
PAGE_NOT_OPENED = ApprovalAnswer("page_not_opened", (), ())
STOPPED = ApprovalAnswer("stopped", (), ())


def ask(terminal: Terminal, runner: Runner, request: ApprovalRequest, wait_minutes: int = 60) -> ApprovalAnswer:
    """Open the page, wait up to `wait_minutes` for the person's answer, and return it.

    "no_answer" when no usable file arrived in time, and "stopped" when the
    person pressed Control-C while it waited. "page_not_opened" at once, with nothing printed, when the
    browser could not be asked to show the page. Nothing is given to anyone by this module: the caller gives
    words only for "approved".
    """
    one_time_code = pages.new_one_time_code()
    watch = pages.DownloadsWatch(downloads_folder(), FILE_NAMES, {})
    answers: list[ApprovalAnswer] = []

    def use_file(saved_file: Path) -> int | None:
        reading = read_file(saved_file, one_time_code, request)
        if reading is None:
            return None
        if isinstance(reading, list):
            terminal.show_failures(reading)
            return None
        answers.append(reading)
        return exit_codes.SUCCESS

    def reminder(minutes_left: int) -> str:
        return (
            f"Still waiting for your answer on the page goodall opened ({minutes_left} minutes left). "
            "Press Control-C to stop."
        )

    try:
        with pages.private_page_folder("goodall-insights-approval-") as page_folder:
            page = write_page(page_folder, one_time_code, request)
            watch.note_earlier_files()
            if pages.open_in_browser(runner, page) is not None:
                return PAGE_NOT_OPENED
            pages.wait_for_saved_file(terminal, watch, use_file, reminder, limit_seconds=wait_minutes * 60.0)
    except KeyboardInterrupt:
        return STOPPED
    if not answers:
        return NO_ANSWER
    return answers[0]


def day_in_words(day: date, with_year: bool) -> str:
    """A day as "December 1" or "December 1, 2026", written by hand so it reads the same in any language."""
    words = f"{MONTH_NAMES[day.month - 1]} {day.day}"
    if with_year:
        words += f", {day.year}"
    return words


def days_in_words(first_day: date, last_day: date) -> str:
    """The days as the sentence says them: "on December 1" or "from December 1 to December 14"."""
    if first_day == last_day:
        return f"on {day_in_words(first_day, False)}"
    across_years = first_day.year != last_day.year
    return f"from {day_in_words(first_day, across_years)} to {day_in_words(last_day, across_years)}"


def names_as_words(names: list[str]) -> str:
    """Names as a person says them: "Claude Code, Codex and Antigravity"."""
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def sessions_in_words(count: int) -> str:
    """ "1 session" or "12 sessions"."""
    if count == 1:
        return "1 session"
    return f"{count} sessions"


def request_sentence(app_names: list[str], first_day: date, last_day: date) -> str:
    """The owner's sentence (ADR 0048), naming the apps that will go. The page's script writes the same one."""
    return (
        f"If you approve, goodall will give the agent that asked the words of your {names_as_words(app_names)} "
        f"sessions {days_in_words(first_day, last_day)}. Do you agree to send this request?"
    )


def title_for(request: ApprovalRequest) -> str:
    """The page's heading: the app that asked, or "your agent" when goodall cannot tell."""
    receiver = request.asking_app_name if request.asking_app_name is not None else "your agent"
    return f"Share these sessions with {receiver}?"


def app_row(index: int, app: AppChoice) -> str:
    """One ticked box for an app, named for a screen reader by its name and its count."""
    return (
        f'      <li><label for="app-{index}"><input type="checkbox" id="app-{index}" data-app="{index}" checked>'
        f'<span>{html.escape(app.name)}<span class="found" id="found-app-{index}">'
        f"{sessions_in_words(app.sessions)}</span></span></label></li>"
    )


def project_row(index: int, project: ProjectChoice) -> str:
    """One ticked box for a project folder, named by the folder and its count."""
    return (
        f'      <li><label for="project-{index}"><input type="checkbox" id="project-{index}" data-project="{index}" '
        f'checked><span><span class="folder">{html.escape(project.folder)}</span>'
        f'<span class="found">{sessions_in_words(project.sessions)}</span></span></label></li>'
    )


def page_document(one_time_code: str, request: ApprovalRequest) -> dict[str, object]:
    """Everything the page's script reads when it opens, as one JSON document."""
    apps: list[object] = []
    for app in request.apps:
        apps.append(
            {
                "source": app.source,
                "name": app.name,
                "found": sessions_in_words(app.sessions),
                "arranged_in_folders": app.arranged_in_folders,
            }
        )
    projects: list[object] = []
    for project in request.projects:
        projects.append({"folder": project.folder, "found": sessions_in_words(project.sessions)})
    return {
        "one_time_code": one_time_code,
        "file_name": FILE_NAME,
        "file_schema_version": FILE_SCHEMA_VERSION,
        "first_day": request.first_day.isoformat(),
        "last_day": request.last_day.isoformat(),
        "apps": apps,
        "projects": projects,
    }


def portable_script_text() -> str:
    """The page's portable part, page_toml.js then insights_approval_page.js, as shipped inside goodall."""
    return pages.packaged_text("page_toml.js") + "\n" + pages.packaged_text("insights_approval_page.js")


def write_page_text(one_time_code: str, request: ApprovalRequest) -> str:
    """The whole page for `request`, every ticked."""
    app_rows = []
    for index, app in enumerate(request.apps):
        app_rows.append(app_row(index, app))
    project_rows = []
    for index, project in enumerate(request.projects):
        project_rows.append(project_row(index, project))
    if request.projects:
        sentence = html.escape(
            request_sentence([app.name for app in request.apps], request.first_day, request.last_day)
        )
    else:
        sentence = html.escape(NOTHING_TO_SHARE)
    return pages.filled_page(
        "insights_approval_page.html",
        {
            TITLE_PLACE: html.escape(title_for(request)),
            APP_ROWS_PLACE: "\n".join(app_rows),
            PROJECT_ROWS_PLACE: "\n".join(project_rows),
            SENTENCE_PLACE: sentence,
            DOCUMENT_PLACE: pages.json_for_a_script_element(page_document(one_time_code, request)),
            PORTABLE_PART_PLACE: portable_script_text(),
        },
    )


def write_page(folder: Path, one_time_code: str, request: ApprovalRequest) -> Path:
    """Write the page into `folder`, readable by this account only, and return its path."""
    return pages.write_private_page(folder, PAGE_FILE_NAME, write_page_text(one_time_code, request))


def read_file(saved_file: Path, one_time_code: str, request: ApprovalRequest) -> ApprovalAnswer | list[Failure] | None:
    """Read a file the page may have saved: the answer, why goodall refuses it, or None if it is not this page's.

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
        return [file_unreadable_failure(saved_file, problem)]
    outcome = table.get("outcome")
    if outcome == "cancelled":
        return ApprovalAnswer("cancelled", (), ())
    if outcome != "approved":
        return [file_unreadable_failure(saved_file, f"its outcome is {outcome!r}")]
    return approval_in(table, saved_file, request)


def approval_in(table: dict[str, object], saved_file: Path, request: ApprovalRequest) -> ApprovalAnswer | list[Failure]:
    """Check an approval against what the page offered; return the apps and folders it keeps, in the page's order."""
    ticked_sources = strings_in(table.get("apps"))
    ticked_folders = strings_in(table.get("folders"))
    if ticked_sources is None or ticked_folders is None:
        return [file_unreadable_failure(saved_file, "its apps or folders are not lists of names")]
    offered_sources = [app.source for app in request.apps]
    offered_folders = [project.folder for project in request.projects]
    not_offered = [name for name in ticked_sources if name not in offered_sources]
    not_offered += [name for name in ticked_folders if name not in offered_folders]
    if not_offered:
        return [not_offered_failure(not_offered)]
    if not ticked_sources or not ticked_folders:
        return [nothing_to_share_failure()]
    if len(set(ticked_folders)) < len(offered_folders):
        for app in request.apps:
            if not app.arranged_in_folders and app.source in ticked_sources:
                return [left_out_app_failure(app)]
    kept_sources = tuple(source for source in offered_sources if source in ticked_sources)
    kept_folders = tuple(folder for folder in offered_folders if folder in ticked_folders)
    return ApprovalAnswer("approved", kept_sources, kept_folders)


def strings_in(value: object) -> list[str] | None:
    """`value` as a list of strings, or None when it is anything else."""
    if not isinstance(value, list):
        return None
    strings: list[str] = []
    for item in value:
        if not isinstance(item, str):
            return None
        strings.append(item)
    return strings


# Failures and warnings. Each says what happened, why and what to do next.


def not_offered_failure(names: list[str]) -> Failure:
    """The failure for a file that keeps an app or folder the page never listed."""
    return Failure(
        kind="insights_approval_not_offered",
        what_happened=(
            f"The file the page saved names {', '.join(names)}, which this request did not offer. Nothing was shared."
        ),
        why="Goodall gives words only from the apps and folders it listed on the page for this request.",
        what_to_do_next="Press Approve or Cancel again on the approval page, which is still open.",
    )


def nothing_to_share_failure() -> Failure:
    """The failure for an approval that keeps no app or no folder."""
    return Failure(
        kind="insights_approval_nothing_to_share",
        what_happened=f"The file the page saved approves nothing: {NOTHING_TO_SHARE[:-1].lower()}. Nothing was shared.",
        why="An approval needs at least one agent app and one project.",
        what_to_do_next="Tick at least one of each on the approval page, which is still open, and press Approve again.",
    )


def left_out_app_failure(app: AppChoice) -> Failure:
    """The failure for an approval that keeps an app with no folders while a project is unticked."""
    return Failure(
        kind="insights_approval_app_not_by_project",
        what_happened=(f"The file the page saved keeps {app.name} while a project is unticked. Nothing was shared."),
        why=(
            f"{app.name} does not record which project a conversation belongs to, "
            "so goodall leaves it out when any project is unticked."
        ),
        what_to_do_next=(
            "Press Approve again on the approval page, which is still open, "
            f"or tick every project to include {app.name}."
        ),
    )


def file_unreadable_failure(saved_file: Path, problem: str) -> Failure:
    """The failure for a file carrying this page's code that goodall cannot read."""
    return Failure(
        kind="insights_approval_file_unreadable",
        what_happened=(
            f"Goodall could not read {saved_file} as an answer from the approval page: {problem}. Nothing was shared."
        ),
        why="The page saves its answer in a fixed layout, and goodall reads only that layout.",
        what_to_do_next="This is a mistake in goodall; please report it. Nothing was shared, so you can ask again.",
    )

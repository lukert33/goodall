"""Plain `goodall onboard`: ask the setup questions on a page in the browser, then set up from the answers.

ADR 0012 is the design: goodall writes a single self-contained setup page
with a one-time code in it, opens it, and waits. The person answers on the
page and presses its one button, Finish setup; the page hands the browser an
answers file to save; this module finds that file, accepts it only if it
carries the same code, and passes it to goodall.setup.onboard, which shows the
plan, makes the changes and reports, exactly as `goodall onboard --answers`
does. The terminal only prints; it never asks.

cli.main calls `run_setup_page_onboarding` when `goodall onboard` has no
`--answers`; goodall.surfaces.settings_command calls `ask_on_setup_page(...)` with
`starting_answers_from_this_account()` and its own `page_title`.

What the setup page shares with goodall's other page, the note form, is in
goodall.surfaces.pages: the one-time code, the private folder the page is written
into, the look, and the wait on the Downloads folder, with the reasons for
each. What is the setup page's own:

- The answers file's names. The page asks the browser to save
  `goodall-answers.toml`; goodall also takes what a browser makes of a
  second download (`goodall-answers (1).toml`, `goodall-answers-2.toml`),
  and `.toml.txt` from a browser that adds its own ending to text. What is
  not robust: a browser set to save somewhere else. The page and the
  terminal both say to move the file into Downloads, or to run `goodall
  onboard --answers` with its path, which needs no code.
- Which file counts. Only one carrying this run's one-time code. A file a
  browser is still writing, and an answers file left from an earlier run,
  carry no code or another one and are passed over; files that were
  already there when the page opened are mentioned once, so a person is
  not puzzled by them.
- What happens when the answers are refused. If the file breaks a rule, or
  the machine says no (a record repo folder that is not empty, say), goodall
  shows why and keeps waiting: the page is still open with every answer in
  it, so the person changes the one answer and presses Finish setup again,
  which saves a second file with the same code. Once a run has made changes,
  or found nothing to change, or stopped part way, it ends.
- How long it waits. Up to goodall.surfaces.pages.WAIT_LIMIT_SECONDS, an hour,
  with a reminder every ten minutes.
- Control-C stops it cleanly: the page is removed, nothing is left half
  written by this module, and it says whether onboarding had started making
  changes (each change is made in one step and running again is safe).
- What goodall does with the answers file. Nothing: it is the person's,
  saved by their browser. It holds no secret values (goodall refuses a file
  that does), and goodall says where it is, that it can be used again with
  `goodall onboard --answers`, and that it can be deleted. Goodall removes
  only what it wrote itself: the page and its folder.
- Running it again. The page opens with the answers already on this Mac
  (`starting_answers_from_this_account`): local settings, the env file's
  references, the eval config's workstreams and the program the hooks run.
  An account already set up starts on "use the eval already on this Mac",
  so pressing Finish setup without changing anything leaves every file
  unchanged.
- Creating the eval account. On a new eval in an eval account the page asks
  whether goodall creates the account; "Create it for me" adds
  `[eval_account] create = true` to the answers file, and this module hands
  such answers to goodall.setup.administrator_install, as `goodall onboard
  --answers` does, instead of setting up the account the page is open in.
  The page then treats every other answer as the new account's: folders
  must start with `~/`, and this account's goodall is left out of the
  hooks. The page lists no files: the plan in the terminal is the one a
  person agrees to. An install refused before it changes anything
  keeps the page waiting, like any refused answers.
- `--json` needs `--answers`. The setup page is for a person at a browser;
  an agent or a script writes the answers file itself. Waiting would
  otherwise print one JSON document per refused attempt.

The page's script has a portable part, page_toml.js and
setup_page_answers.js, with no page code in it, which
tests/surfaces/test_setup_page_script.py runs with the JavaScript macOS comes with.
The page decides nothing goodall does not check again: every answers file
goes through goodall.setup.answers_file and goodall.setup.onboard.
"""

import shlex
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from goodall.core import exit_codes
from goodall.core.eval_config import read_eval_config
from goodall.core.local_settings import (
    DEDICATED_ACCOUNT_MODE,
    LocalSettings,
    RelativeConfigDirectoryError,
    find_local_settings_location,
    read_local_settings_file,
)
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup import administrator_install, system_places
from goodall.setup.administrator_install import InstallReport, account_kind
from goodall.setup.answers_file import FORMAT_DOCUMENT, NEW_EVAL, read_answers_file
from goodall.setup.claude_code_checks import (
    claude_user_settings_file,
    goodall_hook_commands_by_event,
    is_full_path,
    read_claude_settings,
)
from goodall.setup.env_files import EnvFileReading, read_env_file
from goodall.setup.onboard import OnboardingReport, onboarding_report_from_answers, report_exit_code, show_report
from goodall.setup.secrets_checks import ENV_FILE_NAME
from goodall.setup.secrets_manager import is_well_formed_secret_reference
from goodall.surfaces import history_reading, history_share, history_summary_page, pages
from goodall.surfaces.pages import as_written_for_people, downloads_folder
from goodall.surfaces.settings_activitywatch import apply_activitywatch_choice

# The name the page asks the browser to save the answers file under.
ANSWERS_FILE_NAME = "goodall-answers.toml"

# Every name a browser may give that file (see the module docstring).
ANSWERS_FILE_NAMES = pages.SavedFileNames("goodall-answers", (".toml", ".toml.txt"))

# The largest answers file goodall reads. A real one is a few hundred bytes.
LARGEST_ANSWERS_FILE_BYTES = 1_000_000

# The page's own file name, inside the folder made for it.
PAGE_FILE_NAME = "goodall-setup.html"

# The marked places in setup_page.html that goodall fills in, besides the
# look goodall.surfaces.pages fills in for every page.
STARTING_ANSWERS_PLACE = "GOODALL_STARTING_ANSWERS"
PORTABLE_PART_PLACE = "/*GOODALL_PORTABLE_PART*/"
HISTORY_WIZARD_PLACE = "/*GOODALL_HISTORY_WIZARD*/"

# The page's heading when goodall onboard opens it.
ONBOARD_PAGE_TITLE = "Setting up a recorded project"

# What a new eval starts with, as the prototype had it.
DEFAULT_WORKSTREAMS = ["engineering", "research", "go-to-market"]

# The kind of failure for an answers file carrying another page's code.
ONE_TIME_CODE_MISMATCH = "answers_one_time_code_mismatch"


@dataclass(frozen=True)
class StartingAnswers:
    """The answers the setup page shows when it opens, before the person changes anything.

    Folders are as a person would write them (`~/evals/...`), since the page
    shows them. `known_workstreams` are the existing eval's workstreams, for
    the page to offer as the main workstream; empty when there is no
    readable eval config. `goodall_program` is the goodall the hooks already
    run, carried through so a run with unchanged answers leaves the hooks
    unchanged; None means the one found on the PATH.
    """

    account_mode: str = DEDICATED_ACCOUNT_MODE
    eval_choice: str = NEW_EVAL
    eval_name: str = ""
    description: str = ""
    workstreams: list[str] = field(default_factory=lambda: list(DEFAULT_WORKSTREAMS))
    construct: str = ""
    activitywatch: bool = False
    contributor_id: str = ""
    display_name: str = ""
    # The first default workstream is preselected, so a new eval does not open
    # with "Your main workstream" unanswered and counted as a problem
    # (goodall-ayy.28). An existing eval's own main workstream replaces it.
    main_workstream: str = DEFAULT_WORKSTREAMS[0]
    record_repo: str = ""
    log_directory: str = ""
    secret_references: dict[str, str] = field(default_factory=dict)
    goodall_program: str | None = None
    known_workstreams: list[str] = field(default_factory=list)
    # The model named for use of a remote model provider (ADR 0038), or None
    # while it is off, which is what a page for a new setup starts as.
    remote_model: str | None = None
    # The work block time limit's length in minutes as local settings writes it (0 is off), or None
    # when local settings leave it out, which the page shows as an empty field.
    work_block_time_limit_minutes: int | None = None
    # True for `goodall settings`: the page then lets the person add
    # workstreams to the eval already on this Mac, and says how it ends
    # without a terminal in view (goodall.surfaces.settings_command).
    settings_run: bool = False
    # "administrator", "standard" or "unknown": which kind of account the page is opened from, so it can
    # start on the choice that fits (goodall-ayy.26). "unknown", the default, leaves the question open.
    account_kind: str = "unknown"
    # What the history path of the first screen lists (goodall.surfaces.history_share.history_for_page), or
    # None when the page has no first screen, as goodall settings has none.
    history: dict[str, object] | None = None


# Where the page's Content-Security-Policy names the script files it may load. The page loads nothing, with one
# exception: a page that is still waiting for its history (goodall.surfaces.history_reading) loads two script files
# from its own folder. A browser matches `file:` by scheme alone, so the policy then allows script files from disk,
# and still no request to a network (default-src stays 'none', and no connect-src, img-src or frame-src is added).
# Trap: `'unsafe-inline'` already lets any script in the page run, so an injected one gains nothing from `file:`.
SCRIPT_FILES_PLACE = "GOODALL_SCRIPT_FILES"

# What `StartingAnswers.history` holds while the page is open and the history is still being read: the page
# draws a progress bar for it, and replaces it with the history when it arrives.
HISTORY_STILL_BEING_READ: dict[str, object] = {"reading": True}


def starting_answers_from_this_account() -> StartingAnswers:
    """The answers already on this Mac, for the page to start from; fresh defaults when there are none.

    Reads local settings, the env file, the eval config and Claude Code's
    settings, and changes nothing. Anything that cannot be read is simply
    not filled in: goodall checks every answer again when the page's file
    comes back, and says there what is wrong.
    """
    try:
        location = find_local_settings_location()
    except RelativeConfigDirectoryError:
        return StartingAnswers()
    settings = read_local_settings_file(location)
    if not isinstance(settings, LocalSettings):
        return StartingAnswers()

    known_workstreams: list[str] = []
    eval_name = ""
    includes_activitywatch = False
    eval_config = read_eval_config(settings.record_repo.path, settings.settings_file)
    if not isinstance(eval_config, list):
        known_workstreams = list(eval_config.workstreams)
        eval_name = eval_config.name
        includes_activitywatch = eval_config.activitywatch

    return StartingAnswers(
        account_mode=settings.account_mode,
        eval_choice="existing",
        eval_name=eval_name,
        workstreams=list(known_workstreams),
        activitywatch=includes_activitywatch,
        contributor_id=settings.contributor,
        main_workstream=settings.main_workstream,
        record_repo=settings.record_repo.as_written,
        log_directory=settings.log_directory.as_written,
        secret_references=references_in_env_file(location.config_directory / ENV_FILE_NAME, settings.secrets_manager),
        goodall_program=program_the_hooks_run(),
        known_workstreams=known_workstreams,
        remote_model=settings.remote_model,
        work_block_time_limit_minutes=settings.work_block_time_limit_minutes,
    )


def references_in_env_file(env_file: Path, secrets_manager: str) -> dict[str, str]:
    """Every well-formed secret reference in the env file, by variable; nothing else from it is used."""
    reading = read_env_file(env_file)
    references: dict[str, str] = {}
    if not isinstance(reading, EnvFileReading):
        return references
    for entry in reading.entries:
        if is_well_formed_secret_reference(secrets_manager, entry.value):
            references[entry.name] = entry.value
    return references


def program_the_hooks_run() -> str | None:
    """The one goodall, by full path, that every goodall hook in Claude Code's settings runs; else None."""
    claude_settings = read_claude_settings(claude_user_settings_file())
    if isinstance(claude_settings, Failure):
        return None
    programs = set()
    for hook_commands in goodall_hook_commands_by_event(claude_settings.get("hooks")).values():
        for hook_command in hook_commands:
            programs.add(hook_command.program)
    if len(programs) != 1:
        return None
    program = programs.pop()
    if not is_full_path(program):
        return None
    return program


def portable_script_text() -> str:
    """The page's portable part as shipped inside goodall: the shared files, the answers, then the history path."""
    names = ["page_toml.js", "page_agent_apps.js", "setup_page_answers.js", "setup_page_history.js"]
    texts = []
    for name in names:
        texts.append(pages.packaged_text(name))
    return "\n".join(texts)


def page_template_text() -> str:
    """The setup page with its places still to fill in, setup_page.html."""
    return pages.packaged_text("setup_page.html")


def time_limit_as_typed(minutes: int | None) -> str:
    """The time limit as the page's field holds it: the minutes as text, or empty when none is set."""
    if minutes is None:
        return ""
    return str(minutes)


def page_document(starting: StartingAnswers, one_time_code: str, page_title: str) -> dict[str, object]:
    """Everything the page's script reads when it opens, as one JSON document."""
    secret_references = []
    for name, reference in starting.secret_references.items():
        secret_references.append({"name": name, "reference": reference})
    return {
        "one_time_code": one_time_code,
        "page_title": page_title,
        "answers_file_name": ANSWERS_FILE_NAME,
        "downloads_folder": as_written_for_people(downloads_folder()),
        "this_account_name": system_places.current_account_name(),
        "known_workstreams": list(starting.known_workstreams),
        "settings_run": starting.settings_run,
        "account_kind": starting.account_kind,
        "history": starting.history,
        "answers": {
            "account_mode": starting.account_mode,
            "eval": starting.eval_choice,
            "new_eval": {
                "name": starting.eval_name,
                "description": starting.description,
                "workstreams": list(starting.workstreams),
                "construct": starting.construct,
                "activitywatch": starting.activitywatch,
            },
            "contributor": {
                "id": starting.contributor_id,
                "display_name": starting.display_name,
                "main_workstream": starting.main_workstream,
            },
            "folders": {"record_repo": starting.record_repo, "log_directory": starting.log_directory},
            "secret_references": secret_references,
            "goodall_program": starting.goodall_program,
            "remote_model": {"use": starting.remote_model is not None, "model": starting.remote_model or ""},
            # Text, because the field is: empty means left out of the answers file.
            "work_block": {"time_limit_minutes": time_limit_as_typed(starting.work_block_time_limit_minutes)},
        },
    }


def write_setup_page(
    folder: Path, starting: StartingAnswers, one_time_code: str, page_title: str = ONBOARD_PAGE_TITLE
) -> Path:
    """Write the setup page into `folder`, readable by this account only, and return its path."""
    page_text = pages.filled_page(
        "setup_page.html",
        {
            STARTING_ANSWERS_PLACE: pages.json_for_a_script_element(page_document(starting, one_time_code, page_title)),
            PORTABLE_PART_PLACE: portable_script_text(),
            HISTORY_WIZARD_PLACE: pages.packaged_text("setup_page_wizard.js"),
            history_summary_page.WIZARD_STYLE_PLACE: pages.packaged_text("history_wizard_style.css"),
            SCRIPT_FILES_PLACE: " file:" if starting.history == HISTORY_STILL_BEING_READ else "",
        },
    )
    return pages.write_private_page(folder, PAGE_FILE_NAME, page_text)


# How long goodall stays after saying the export is made, for the open page to load that word before its folder goes.
SECONDS_FOR_THE_PAGE_TO_HEAR = 3.0


@dataclass
class Waiting:
    """Where one run of the setup page has got to. Mutable on purpose: the waiting loop updates it.

    `watch` is what the wait has seen in the Downloads folder.
    `changes_started` is True once goodall.setup.onboard has been handed answers,
    so Control-C can say whether anything may have changed.
    """

    one_time_code: str
    watch: pages.DownloadsWatch
    plan_only: bool
    # The command that is waiting, as a person typed it or the menu bar
    # icon ran it: "onboard" or "settings". It only changes what is said.
    command_name: str = "onboard"
    changes_started: bool = False
    # The answers file goodall is making changes from, once it has begun, so Control-C can name it.
    answers_file: Path | None = None
    # The ActivityWatch choice in the answers file goodall used, for a settings run to apply afterwards
    # (goodall.surfaces.settings_activitywatch); None when the file does not say.
    existing_activitywatch: bool | None = None
    # The reading of the history beside the page, when there is one: goodall tells the page through it when the
    # export is being made and when it is made (goodall.surfaces.history_reading).
    reading: history_reading.HistoryReading | None = None

    @property
    def downloads(self) -> Path:
        """The Downloads folder the wait looks in."""
        return self.watch.downloads


def run_setup_page_onboarding(
    terminal: Terminal, runner: Runner, clock: Callable[[], datetime], plan_only: bool, as_json: bool
) -> int:
    """Plain `goodall onboard`, as goodall.setup.onboard.run_onboard calls it."""
    if as_json:
        terminal.show_failures([json_needs_answers_failure()])
        return exit_codes.USAGE_ERROR
    starting = replace(
        starting_answers_from_this_account(),
        account_kind=account_kind(runner),
        # The history is read after the page opens, and the page shows how far the reading has got
        # (goodall.surfaces.history_reading), so the page starts with only this mark that it is coming.
        history=HISTORY_STILL_BEING_READ,
    )

    def read_history(report_progress: history_reading.ReportProgress) -> dict[str, object]:
        return history_share.history_for_page(runner, clock(), report_progress)

    return ask_on_setup_page(terminal, runner, clock, starting, plan_only=plan_only, read_history=read_history)


def ask_on_setup_page(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    starting: StartingAnswers,
    *,
    plan_only: bool = False,
    page_title: str = ONBOARD_PAGE_TITLE,
    command_name: str = "onboard",
    read_history: Callable[[history_reading.ReportProgress], dict[str, object]] | None = None,
) -> int:
    """Open the setup page with `starting` filled in, wait for its answers file, and set up from it.

    `read_history`, when given, reads the history on this Mac on a thread
    once the page is written, and the page shows its progress and then its
    result (goodall.surfaces.history_reading). `starting.history` is then
    HISTORY_STILL_BEING_READ.

    Returns the exit code. The page and its folder are removed whatever
    happens; the answers file is left where the browser saved it.
    """
    waiting = Waiting(
        one_time_code=pages.new_one_time_code(),
        watch=pages.DownloadsWatch(downloads_folder(), ANSWERS_FILE_NAMES, {}),
        plan_only=plan_only,
        command_name=command_name,
    )
    try:
        with pages.private_page_folder("goodall-setup-page-") as page_folder:
            page = write_setup_page(page_folder, starting, waiting.one_time_code, page_title)
            if read_history is not None:
                waiting.reading = history_reading.HistoryReading(page_folder, read_history)
                waiting.reading.start()
            earlier_files = waiting.watch.note_earlier_files()
            open_problem = pages.open_in_browser(runner, page)
            show_opening(terminal, page, open_problem, earlier_files, waiting)
            return wait_for_answers(terminal, runner, clock, waiting)
    except KeyboardInterrupt:
        terminal.show_paragraph(stopped_words(waiting))
        if waiting.changes_started and waiting.answers_file is not None and waiting.command_name == "onboard":
            show_carry_on_command(terminal, waiting.answers_file)
        return exit_codes.ERROR


def show_opening(
    terminal: Terminal, page: Path, open_problem: str | None, earlier_files: list[Path], waiting: Waiting
) -> None:
    """Say what goodall did, what the person does now, and how to stop."""
    downloads = as_written_for_people(waiting.downloads)
    if open_problem is None:
        terminal.show_paragraph(f"Goodall opened the setup page in your browser: {page}")
    else:
        terminal.show_warnings([page_not_opened_warning(page, open_problem)])
    terminal.show_paragraph(
        "Answer its questions there. When you press its last button (Finish setup, or Make the export when you "
        "share history), your browser saves your answers as "
        f"{ANSWERS_FILE_NAME} in {downloads}, and goodall picks the file up here and shows what it does with "
        "them. If your browser asks where to save, choose that folder."
    )
    if earlier_files:
        names = []
        for earlier_file in earlier_files:
            names.append(earlier_file.name)
        terminal.show_paragraph(
            f"Goodall leaves alone the answers files already in {downloads} ({', '.join(names)}): they came from "
            "an earlier setup page."
        )
    terminal.show_paragraph(
        f"Waiting up to {pages.wait_limit_minutes()} minutes. Press Control-C to stop without changing anything."
    )


def wait_for_answers(terminal: Terminal, runner: Runner, clock: Callable[[], datetime], waiting: Waiting) -> int:
    """Look for this page's answers file until one is used, or the wait runs out."""

    def use_answers_file(candidate: Path) -> int | None:
        history = history_share.read_history_file(candidate, waiting.one_time_code)
        if isinstance(history, list):
            terminal.show_failures(history)
            return None
        if history is not None:
            # The file the browser saved is only the request: the page says so until the export is made.
            if waiting.reading is not None:
                waiting.reading.write_progress("making", 0, 0)
            history_exit_code = history_share.run_history_answers(terminal, runner, clock, history)
            if waiting.reading is not None:
                made = history_exit_code == exit_codes.SUCCESS
                waiting.reading.write_progress("made" if made else "not_made", 0, 0)
                if history.sharing_level != "redacted":
                    # The page's folder is removed as soon as this run ends, and the page looks for the file every
                    # 700 milliseconds or so: stay long enough for it to hear, or its bar moves forever
                    # (goodall-pkjl). A redacted request keeps the page open, so there is no hurry there.
                    pages.pause(SECONDS_FOR_THE_PAGE_TO_HEAR)
            if history.sharing_level == "redacted":
                # Nothing was shared, and the page is still open to choose the other level.
                return None
            return history_exit_code
        report = try_answers_file(terminal, runner, clock, waiting, candidate)
        if report is None:
            return None
        if report.outcome == "rejected":
            show_keep_waiting(terminal)
            return None
        show_answers_file_left(terminal, candidate, report.outcome, waiting.command_name)
        exit_code = report_exit_code(report)
        if waiting.command_name == "settings" and report.outcome != "stopped":
            activitywatch_exit_code = apply_activitywatch_choice(
                terminal, runner, clock, waiting.existing_activitywatch, waiting.plan_only
            )
            exit_code = max(exit_code, activitywatch_exit_code)
        return exit_code

    def reminder(minutes_left: int) -> str:
        return (
            f"Still waiting for {ANSWERS_FILE_NAME} in {as_written_for_people(waiting.downloads)} "
            f"({minutes_left} minutes left). Press Control-C to stop."
        )

    exit_code = pages.wait_for_saved_file(terminal, waiting.watch, use_answers_file, reminder)
    if exit_code is not None:
        return exit_code
    terminal.show_failures([wait_ran_out_failure(waiting.downloads, waiting.command_name)])
    return exit_codes.ERROR


def try_answers_file(
    terminal: Terminal, runner: Runner, clock: Callable[[], datetime], waiting: Waiting, candidate: Path
) -> OnboardingReport | InstallReport | None:
    """Use `candidate` if it carries this page's code; return the report, or None when it is not this page's.

    Answers that ask goodall to create the eval account go to the
    administrator install, exactly as `goodall onboard --answers` sends
    them (goodall.setup.onboard.onboard_from_answers).
    """
    reading = read_answers_file(candidate, waiting.one_time_code)
    if isinstance(reading, list):
        if len(reading) == 1 and reading[0].kind == ONE_TIME_CODE_MISMATCH:
            return None
        report = OnboardingReport(
            answers_file=candidate, plan_only=waiting.plan_only, outcome="rejected", failures=reading
        )
        show_report(terminal, report, as_json=False)
        return report
    waiting.changes_started = True
    waiting.answers_file = candidate
    waiting.existing_activitywatch = reading.existing_activitywatch
    if administrator_install.applies_to(reading):
        install_report = administrator_install.administrator_install_report(
            terminal, runner, reading, plan_only=waiting.plan_only, as_json=False
        )
        waiting.changes_started = False
        return install_report
    onboarding_report = onboarding_report_from_answers(terminal, runner, clock, reading, plan_only=waiting.plan_only)
    waiting.changes_started = False
    return onboarding_report


def show_keep_waiting(terminal: Terminal) -> None:
    """After refused answers: the page is still open, so say how to try again."""
    terminal.show_paragraph(
        "Nothing was changed. Change that answer on the setup page, which is still open, and press Finish setup "
        "again; goodall keeps waiting. Press Control-C to stop."
    )


def show_answers_file_left(terminal: Terminal, answers_file: Path, outcome: str, command_name: str) -> None:
    """Say where the answers file is and that goodall leaves it there.

    After a run that stopped part way, also give the command that carries
    on from that file. "Run the same command again" would be wrong here:
    plain `goodall onboard` opens a new page, and when the answers were
    for an eval account that does not exist yet, an empty one.
    """
    if outcome == "stopped" and command_name == "onboard":
        show_carry_on_command(terminal, answers_file)
        return
    terminal.show_paragraph(
        f"Your answers are in {answers_file}, which goodall leaves where your browser saved it. It holds no "
        "secrets. Keep it to set up the same way again with goodall onboard --answers, or delete it."
    )


def show_carry_on_command(terminal: Terminal, answers_file: Path) -> None:
    """Give the command that carries on from the answers the browser saved, after a run that stopped part way.

    The file's path is shown with any control character in it replaced
    (a folder name can hold one, and a terminal would act on it). A
    command cannot be shown that way and still work, so for such a path
    goodall says how to give the file instead of printing a command.
    """
    shown_path = without_control_characters(str(answers_file))
    words = (
        f"Your answers are saved in {shown_path}. The file holds no secrets. Fix the problem named above. Then "
        "run this command to carry on without filling in the setup page again:"
    )
    if shown_path != str(answers_file):
        terminal.show_paragraph(
            words + " goodall onboard --answers, followed by that file. Its path has characters that cannot be "
            "shown here, so drag the file from Finder into the Terminal window to give its path."
        )
        return
    terminal.show_paragraph(words)
    terminal.show_commands((f"goodall onboard --answers {shlex.quote(str(answers_file))}",))


def without_control_characters(text: str) -> str:
    """`text` with each character a terminal would act on, such as Escape or a line break, shown as `?`."""
    shown = ""
    for character in text:
        if character.isprintable():
            shown += character
        else:
            shown += "?"
    return shown


def stopped_words(waiting: Waiting) -> str:
    """What Control-C ends with, depending on whether onboarding had begun to make changes."""
    if waiting.changes_started and waiting.command_name == "onboard":
        return (
            "Stopped while goodall onboard was making changes. Each change is made in one step, so nothing is "
            "half written, and the changes already made stay in place."
        )
    if waiting.changes_started:
        return (
            f"Stopped while goodall {waiting.command_name} was making changes. Each change is made in one step, so "
            f"nothing is half written; run goodall {waiting.command_name} again, which is safe, to finish."
        )
    return f"Stopped. Nothing was changed. Run goodall {waiting.command_name} again when you are ready."


# Failures and warnings. Each says what happened, why and what to do next.


def json_needs_answers_failure() -> Failure:
    """The failure for `goodall onboard --json` without an answers file."""
    return Failure(
        kind="onboard_json_needs_answers",
        what_happened="goodall onboard --json needs --answers. Nothing was changed.",
        why=(
            "Without --answers, goodall onboard opens the setup page for a person to answer in a browser, which an "
            "agent or a script cannot do."
        ),
        what_to_do_next=f"Write an answers file as {FORMAT_DOCUMENT} shows, and pass it with --answers.",
        commands_to_try=("goodall onboard --answers ~/goodall-answers.toml --plan --json",),
    )


def page_not_opened_warning(page: Path, problem: str) -> Failure:
    """The warning when `open` could not show the page."""
    return Failure(
        kind="setup_page_not_opened",
        what_happened=f"Goodall could not open the setup page in your browser: {problem}.",
        why="The page is written, and goodall is waiting for its answers all the same.",
        what_to_do_next=f"Open this file in your browser yourself, by double-clicking it in Finder: {page}",
    )


def wait_ran_out_failure(downloads: Path, command_name: str) -> Failure:
    """The failure when no answers file from this page arrived in time."""
    minutes = pages.wait_limit_minutes()
    return Failure(
        kind="setup_page_wait_ran_out",
        what_happened=(
            f"Goodall waited {minutes} minutes and no answers file from the setup page arrived in "
            f"{as_written_for_people(downloads)}. Nothing was changed."
        ),
        why=(
            f"Goodall stops waiting after a while, so a forgotten goodall {command_name} does not wait forever. "
            "The page has no server behind it, so goodall can learn of your answers only from the file your "
            "browser saves."
        ),
        what_to_do_next=(
            f"Run goodall {command_name} again. If your browser saved the answers file somewhere else, run goodall "
            "onboard --answers with that file's path instead: it is applied from that file without the page."
        ),
        commands_to_try=(f"goodall {command_name}", "goodall onboard --answers ~/Desktop/goodall-answers.toml"),
    )

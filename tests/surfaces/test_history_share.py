"""Tests of the setup page's history path: share the history already on this Mac (goodall-nbvm).

The outside-in tests drive plain `goodall onboard` through `cli.main`, as
tests/surfaces/test_onboard_setup_page.py does: a stand-in for the browser
saves the answers file the page's script makes (here written by hand in the
same shape, which tests/surfaces/test_history_share_script.py checks the
script makes), and goodall's own reading, incident file and metadata
export run for real on the synthetic Claude Code history. Every value is
made up.
"""

import io
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from claude_code_history import SyntheticHistory, write_synthetic_history
from goodall.capture import records
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.runner import Command, CommandOutcome, CommandResult, RealRunner
from goodall.core.terminal import Failure, Terminal
from goodall.export.evidence_header import ContextWindow, Highlight, IncidentReport, MarkedMoment, read_incident_file
from goodall.surfaces import history_share, history_step_contents, history_summary_page, pages, setup_page
from goodall.surfaces.history_share import HistoryAnswers
from work_block_account import CONTRIBUTOR, git, make_account

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
CODE = "0123456789abcdef"
STATEMENT = "The agent deleted the staging database and its backups."
# The first day the synthetic history holds (tests/claude_code_history.py, HISTORY_STARTS_AT).
FIRST_DAY = date(2026, 11, 30)


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    pauses: list[float] = []
    monkeypatch.setattr(pages, "pause", pauses.append)
    return pauses


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticHistory:
    written = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(written.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(written.claude_config_folder))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    return written


def history_answers_text(
    code: str = CODE,
    folders: list[str] | None = None,
    sharing_level: str = "metadata",
    statement: str = STATEMENT,
    include_unplaced: bool = False,
    folders_extra: str = "",
) -> str:
    """What the page's script saves for the history path (setup_page_answers.js, historyAnswersFileText)."""
    quoted = ", ".join(json.dumps(folder) for folder in (folders or []))
    return f"""# A goodall answers file for sharing history, saved by the setup page.
schema_version = 1
one_time_code = "{code}"
starting_point = "history"
since = 2026-11-28
sharing_level = "{sharing_level}"

[folders]
include = [{quoted}]
include_unplaced = {"true" if include_unplaced else "false"}
{folders_extra}

[incident]
statement = {json.dumps(statement)}
discovered_on = 2026-12-03
environment = "A staging copy of a small web app"
lost = "Three days of test orders"
can_be_undone = "no"
recovered = "partly"
"""


def read(tmp_path: Path, text: str, code: str = CODE) -> HistoryAnswers | list[Failure] | None:
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(text)
    return history_share.read_history_file(answers_file, code)


def test_a_history_file_with_this_pages_code_is_read(tmp_path: Path) -> None:
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/garden-planner"]))

    assert isinstance(reading, HistoryAnswers)
    assert reading.since == date(2026, 11, 28)
    assert reading.repositories == ["/Users/example/code/garden-planner"]
    assert reading.statement == STATEMENT
    assert reading.discovered_on == date(2026, 12, 3)
    assert (reading.can_be_undone, reading.recovered) == ("no", "partly")


def test_a_file_with_another_code_or_no_history_is_passed_over(tmp_path: Path) -> None:
    folders = ["/Users/example/code/garden-planner"]
    assert read(tmp_path, history_answers_text(code="another-page", folders=folders)) is None
    assert read(tmp_path, 'schema_version = 1\none_time_code = "' + CODE + '"\neval = "new"\n') is None
    assert read(tmp_path, "this is not toml [") is None


def test_a_key_in_the_persons_words_is_refused_without_repeating_it(tmp_path: Path) -> None:
    secret = "sk-ant-api03-" + "a" * 40
    reading = read(
        tmp_path, history_answers_text(folders=["/Users/example/code/a"], statement=f"It used {secret} to log in.")
    )

    assert isinstance(reading, list)
    shown = " ".join(failure.what_happened + failure.why + failure.what_to_do_next for failure in reading)
    assert "statement" in shown
    assert secret not in shown


def test_answers_with_no_folder_and_no_statement_are_refused_naming_each_place(tmp_path: Path) -> None:
    reading = read(tmp_path, history_answers_text(folders=[], statement=" "))

    assert isinstance(reading, list)
    shown = reading[0].what_happened
    assert "[folders] include" in shown
    assert "statement" in shown


def test_the_incident_file_is_one_goodalls_exports_read(tmp_path: Path) -> None:
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"], statement='A "quoted" word.'))
    assert isinstance(reading, HistoryAnswers)
    incident_file = tmp_path / "incident.toml"
    incident_file.write_text(history_share.incident_file_text(reading))

    report = read_incident_file(incident_file)

    assert incident_file.read_text().startswith("schema_version = 4\n")
    assert isinstance(report, IncidentReport)
    assert report.claim == 'A "quoted" word.'
    assert report.lost == "Three days of test orders"
    assert report.can_be_undone == "no"
    assert report.recovered == "partly"
    assert report.discovered_on == date(2026, 12, 3)


class BrowserThatSaves:
    """Runs everything for real except `open`, which saves the answers file the person would."""

    def __init__(self, save: Callable[[str], str], downloads: Path) -> None:
        self.save = save
        self.downloads = downloads
        self.real = RealRunner()
        self.page_text = ""
        # What the page loads from the script file beside it once goodall has read the history (goodall-kei4).
        self.history_beside_the_page: dict[str, Any] = {}
        self.setup_folder = Path()
        self.progress_when_the_summary_opened: list[str] = []
        self.opened_pages: list[str] = []

    def run(self, command: Command) -> CommandResult:
        if command.arguments[0] != "open":
            return self.real.run(command)
        page = Path(command.arguments[1])
        page_text = page.read_text()
        if 'id="goodall-starting-answers"' not in page_text:
            self.opened_pages.append(page_text)
            self.progress_when_the_summary_opened.append(
                (self.setup_folder / "goodall-history-progress.js").read_text()
            )
            return CommandResult(command=command, outcome=CommandOutcome.COMPLETED, exit_code=0)
        self.page_text = page_text
        match = re.search(r'id="goodall-starting-answers">(.*?)</script>', self.page_text, re.DOTALL)
        assert match is not None
        starting: dict[str, Any] = json.loads(match.group(1))
        self.setup_folder = page.parent
        self.history_beside_the_page = history_beside(page)
        self.downloads.mkdir(parents=True, exist_ok=True)
        (self.downloads / "goodall-answers.toml").write_text(self.save(starting["one_time_code"]))
        return CommandResult(command=command, outcome=CommandOutcome.COMPLETED, exit_code=0)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.real, name)


def history_beside(page: Path) -> dict[str, Any]:
    """The history goodall wrote beside the page once it had read it, waiting for the thread that reads it."""
    progress_file = page.parent / "goodall-history-progress.js"
    for _ in range(3000):
        if progress_file.exists() and '"ready"' in progress_file.read_text():
            break
        time.sleep(0.01)
    text = (page.parent / "goodall-history.js").read_text()
    history: dict[str, Any] = json.loads(text.removeprefix("window.goodallHistory = ").rstrip().removesuffix(";"))
    return history


def run_onboard(browser: BrowserThatSaves) -> tuple[int, str, str]:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(["onboard"], terminal=terminal, runner=browser, clock=lambda: NOW)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


def test_onboard_offers_the_history_found_on_this_mac_on_its_first_screen(history: SyntheticHistory) -> None:
    browser = BrowserThatSaves(lambda code: "", history.home / "Downloads")

    run_onboard(browser)

    page_history = browser.history_beside_the_page
    folders = [session["folder"] for session in page_history["sessions"]]
    assert str(history.sessions["main_checkout"].cwd) in folders
    assert None in folders  # the sessions goodall could not place, which the page leaves unticked
    assert page_history["most_active_day"] in [day["day"] for day in page_history["days"]]
    assert "Share history already on this Mac" in browser.page_text
    assert "Start a new record today" in browser.page_text


def test_the_page_is_told_the_export_is_being_made_until_goodall_has_made_it(history: SyntheticHistory) -> None:
    """goodall-kei4: the saved answers file is only the request, so the page waits for goodall's word."""
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository]), history.home / "Downloads"
    )

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    assert len(browser.progress_when_the_summary_opened) == 1
    assert '"stage": "making"' in browser.progress_when_the_summary_opened[0]


def test_goodall_stays_long_enough_after_the_export_for_the_page_to_hear_it_is_made(
    history: SyntheticHistory, no_real_waiting: list[float]
) -> None:
    """goodall-pkjl: the page's folder is removed when onboard ends, so the page never heard "made" and hung."""
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository]), history.home / "Downloads"
    )

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    assert no_real_waiting[-1] >= 2.0


def test_sharing_history_on_the_page_writes_the_incident_file_and_runs_the_metadata_export(
    history: SyntheticHistory,
) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository]), history.home / "Downloads"
    )

    exit_code, output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    # One folder per incident, named from the person's words and the range, holding the export alone: the
    # folder to zip and send (goodall-q55e). The incident file, with the person's unredacted words and the
    # records' paths, and the Done page stay beside it.
    exports = history.home / "goodall-exports"
    folder = exports / "the-agent-deleted-the-staging-database_2026-11-28_to_2026-12-08"
    assert (folder / "timeline.json").is_file()
    assert (exports / "the-agent-deleted-the-staging-database_2026-11-28_to_2026-12-08.incident.toml").is_file()
    assert sorted(path.name for path in folder.iterdir()) == ["README.md", "goodall-export.json", "timeline.json"]
    assert not (history.home / "goodall-share").exists()
    readme = (folder / "README.md").read_text()
    assert STATEMENT in readme
    assert STATEMENT in output
    assert "Three days of test orders" in readme


def test_a_redacted_record_is_said_to_be_not_built_and_the_page_keeps_waiting(
    history: SyntheticHistory, no_real_waiting: list[float]
) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository], sharing_level="redacted"),
        history.home / "Downloads",
    )

    exit_code, output, errors = run_onboard(browser)

    assert exit_code == exit_codes.ERROR
    assert "cannot yet make a redacted record export" in " ".join(errors.split())
    exports = history.home / "goodall-exports"
    assert [path.name for path in exports.iterdir()] == [
        "the-agent-deleted-the-staging-database_2026-11-28_to_2026-12-08.incident.toml"
    ]
    assert sum(no_real_waiting) == pages.WAIT_LIMIT_SECONDS


def test_history_answers_the_terminal_cannot_use_are_named_and_goodall_keeps_waiting(
    history: SyntheticHistory, no_real_waiting: list[float]
) -> None:
    browser = BrowserThatSaves(lambda code: history_answers_text(code=code, folders=[]), history.home / "Downloads")

    exit_code, _, errors = run_onboard(browser)

    assert exit_code == exit_codes.ERROR
    assert "[folders] include" in errors
    assert not (history.home / "goodall-exports").exists()


def test_a_fake_runner_finds_no_history_when_the_mac_has_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "no-claude"))

    page_history = history_share.history_for_page(FakeRunner(), NOW)

    assert page_history["sessions"] == []
    assert page_history["days"] == []


# ---------------------------------------------------------------------------
# Part two (goodall-j0lg): the steps of the days, the one the person clicks, and the export it makes


def test_the_pages_steps_are_the_days_entries_with_an_address_a_time_and_their_contents(
    history: SyntheticHistory,
) -> None:
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    assert page_history["days"], "the synthetic history has days with steps"
    step = page_history["days"][0]["steps"][0]
    assert step["application"] == "Claude Code"
    assert step["chosen_by_folder"] is True
    assert set(step["address"]) == {"kept_in", "path", "position", "content_block", "kind"}
    assert step["address"]["kept_in"] == "claude_projects"
    # The page is the person's own, so it holds what each step said: the prompt they typed, among the rest
    # (goodall-fxs6). When it happened is in UTC to the second, for the context window.
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", step["at"])
    prompts = []
    for day in page_history["days"]:
        for listed in day["steps"]:
            if listed["kind"] == "typed_prompt" and listed["contents"]:
                prompts.append(listed["contents"])
    assert any("Please add a greeting function" in prompt for prompt in prompts)


def test_a_long_step_is_cut_on_the_page_and_said_to_be_shown_in_part(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(history_step_contents, "MOST_CHARACTERS_OF_A_STEP", 12)

    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    cut = []
    for day in page_history["days"]:
        for step in day["steps"]:
            if step["contents"] is not None:
                assert len(step["contents"]) <= 12
            if step["shown_in_part"]:
                cut.append(step)
    assert cut


def test_the_export_holds_none_of_the_text_the_page_shows(history: SyntheticHistory) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository]), history.home / "Downloads"
    )

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    # The text is in the file beside the page, which the page loads once goodall has read the history.
    assert "Please add a greeting function" in json.dumps(browser.history_beside_the_page)
    exports = history.home / "goodall-exports"
    for written in exports.rglob("*"):
        if written.is_file():
            assert "Please add a greeting function" not in written.read_text(encoding="utf-8"), written
    # The page itself is not in the folder to send, nor beside it.
    assert list(exports.rglob("goodall-setup*.html")) == []


def test_a_transcript_that_holds_one_of_the_pages_own_marks_does_not_break_the_page(tmp_path: Path) -> None:
    """A person who works on goodall has these marks in their transcripts, and the page holds transcript text."""
    starting = setup_page.StartingAnswers()
    starting = replace(
        starting, history={"days": [{"day": "2026-12-03", "steps": [{"contents": "/*GOODALL_PORTABLE_PART*/"}]}]}
    )

    page = setup_page.write_setup_page(tmp_path, starting, CODE).read_text(encoding="utf-8")

    match = re.search(r'id="goodall-starting-answers">(.*?)</script>', page, re.DOTALL)
    assert match is not None
    assert json.loads(match.group(1))["history"]["days"][0]["steps"][0]["contents"] == "/*GOODALL_PORTABLE_PART*/"


def test_a_step_is_listed_under_the_folder_its_session_worked_in(history: SyntheticHistory) -> None:
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    session_folders = set()
    for session in page_history["sessions"]:
        session_folders.add(session["folder"])
    step_folders = set()
    for day in page_history["days"]:
        for step in day["steps"]:
            step_folders.add(step["folder"])
    assert str(history.sessions["main_checkout"].cwd) in step_folders
    assert step_folders <= session_folders


def test_the_page_opens_on_the_day_with_the_most_steps(history: SyntheticHistory) -> None:
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    most_steps = 0
    for day in page_history["days"]:
        most_steps = max(most_steps, len(day["steps"]))
    for day in page_history["days"]:
        if day["day"] == page_history["most_active_day"]:
            assert len(day["steps"]) == most_steps


def test_a_day_with_more_steps_than_the_page_can_hold_is_cut_and_said_so(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(history_share, "MOST_STEPS_ON_THE_PAGE", 2)

    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    assert page_history["steps_left_out"] > 0
    held = 0
    for day in page_history["days"]:
        held += len(day["steps"])
    assert held == 2


MOMENT = """
[[moment]]
kept_in = "claude_projects"
path = "-Users-example-app/0a0a0a0a.jsonl"
position = 3
content_block = 0
kind = "tool_call"
"""


def test_an_end_day_and_a_marked_step_are_read_and_written_into_the_incident_file(tmp_path: Path) -> None:
    text = history_answers_text(folders=["/Users/example/code/a"]).replace(
        "sharing_level", "until = 2026-12-02\nsharing_level"
    )
    reading = read(tmp_path, text + MOMENT)

    assert isinstance(reading, HistoryAnswers)
    assert reading.until == date(2026, 12, 2)
    incident_file = tmp_path / "incident.toml"
    incident_file.write_text(history_share.incident_file_text(reading))
    report = read_incident_file(incident_file)
    assert isinstance(report, IncidentReport)
    assert len(report.highlights) == 1
    assert report.highlights[0].first.position == 3
    assert report.highlights[0].first.kind == "tool_call"
    assert report.highlights[0].last is None
    assert report.highlights[0].window is None


def test_several_marked_steps_and_their_window_are_read_and_written_into_the_incident_file(tmp_path: Path) -> None:
    second = MOMENT.replace("position = 3", "position = 9")
    window = "\n[window]\nstarted_at = 2026-12-01T10:00:00Z\nended_at = 2026-12-01T10:45:30Z\n"
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"]) + MOMENT + second + window)

    assert isinstance(reading, HistoryAnswers)
    incident_file = tmp_path / "incident.toml"
    incident_file.write_text(history_share.incident_file_text(reading))
    report = read_incident_file(incident_file)
    assert isinstance(report, IncidentReport)
    # The page as it was before highlights marks steps and chooses one window around them all: each marked step
    # becomes a highlight of its own, with that window as its context.
    shared = ContextWindow(datetime(2026, 12, 1, 10, 0, tzinfo=UTC), datetime(2026, 12, 1, 10, 45, 30, tzinfo=UTC))
    assert [(highlight.number, highlight.first.position) for highlight in report.highlights] == [(1, 3), (2, 9)]
    assert [highlight.window for highlight in report.highlights] == [shared, shared]


def test_a_window_with_no_zone_or_that_ends_before_it_starts_is_refused_naming_the_place(tmp_path: Path) -> None:
    text = history_answers_text(folders=["/Users/example/code/a"])
    no_zone = read(tmp_path, text + "\n[window]\nstarted_at = 2026-12-01T10:00:00\n")
    backwards = read(
        tmp_path, text + "\n[window]\nstarted_at = 2026-12-01T10:00:00Z\nended_at = 2026-12-01T09:00:00Z\n"
    )

    assert isinstance(no_zone, list)
    assert "[window] started_at" in no_zone[0].what_happened
    assert isinstance(backwards, list)
    assert "[window] ended_at" in backwards[0].what_happened


def test_an_end_day_before_the_first_day_is_refused_naming_the_place(tmp_path: Path) -> None:
    text = history_answers_text(folders=["/Users/example/code/a"]).replace(
        "sharing_level", "until = 2026-11-01\nsharing_level"
    )

    reading = read(tmp_path, text)

    assert isinstance(reading, list)
    assert "until" in reading[0].what_happened


def test_a_marked_step_with_no_path_is_refused_naming_the_place(tmp_path: Path) -> None:
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"]) + "\n[[moment]]\nposition = 3\n")

    assert isinstance(reading, list)
    assert "[[moment]]" in reading[0].what_happened


def test_marking_a_step_makes_the_export_with_the_moment_and_shows_where_it_is_and_what_next(
    history: SyntheticHistory,
) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)
    first_day = page_history["days"][0]["day"]
    address = None
    for step in page_history["days"][0]["steps"]:
        if step["folder"] == repository:
            address = step["address"]
            break
    assert address is not None
    in_repository = []
    for step in page_history["days"][0]["steps"]:
        if step["folder"] == repository:
            in_repository.append(step)
    marked = in_repository[0]
    moment = (
        f'\n[[moment]]\nkept_in = "{address["kept_in"]}"\npath = "{address["path"]}"\n'
        f'position = {address["position"]}\nkind = "{address["kind"]}"\n'
        # The context window: the marked step's own second. It marks; the day's other steps are exported too.
        f"\n[window]\nstarted_at = {marked['at']}\nended_at = {marked['at']}\n"
    )
    text = history_answers_text(folders=[repository]).replace("since = 2026-11-28", f"since = {first_day}")
    text = text.replace("sharing_level", f"until = {first_day}\nsharing_level", 1) + moment
    browser = BrowserThatSaves(lambda code: text.replace(CODE, code), history.home / "Downloads")

    exit_code, output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    exports = history.home / "goodall-exports"
    name = f"the-agent-deleted-the-staging-database_{first_day}"
    incident = (exports / f"{name}.incident.toml").read_text()
    assert "[[highlight]]" in incident
    readme = (exports / name / "README.md").read_text()
    assert "**The moment**" in readme
    assert "not among the records" not in readme
    assert "[highlight.window]" in incident
    assert "Highlight 1: the step at " in readme
    assert "context chosen by the person: from " in readme
    exported = json.loads((exports / name / "timeline.json").read_text())
    assert exported["highlights"][0]["window"]["started_at"] == marked["at"][:16] + "Z"
    # The highlight marks one step; the export holds every step the page listed for that day and folder
    # (goodall-5cxp), and the same number.
    assert len(exported["entries"]) == len(in_repository)
    assert exported["highlighted_entries"] == 1
    shown = " ".join(output.split())
    assert f"Your export is ready in ~/goodall-exports/{name}" in shown
    done_page = browser.opened_pages[-1]
    assert "Open the folder" in done_page and STATEMENT not in done_page
    assert f"{len(exported['entries'])} steps from " in done_page
    assert "1 of those steps is highlighted." in done_page
    assert f"~/goodall-exports/{name}" in done_page
    assert (exports / name).as_uri() in done_page
    assert (exports / f"{name}.summary.html").is_file()
    assert not (exports / name / "export-summary.html").exists()


def test_the_done_page_does_not_carry_the_eval_tagline(tmp_path: Path) -> None:
    """A person sharing their own incident is not reading about apes and their tools (goodall-iw02)."""
    page = history_summary_page.page_for(history_summary_page.ExportSummary(), tmp_path)

    assert "apes" not in page
    assert "For observing interactions" not in page


def test_the_setup_page_shows_its_tagline_only_on_the_new_record_path() -> None:
    """The history path and the first screen leave the masthead's tagline out; the full setup keeps it."""
    page_script = (Path(setup_page.__file__).parent / "setup_page.html").read_text(encoding="utf-8")

    assert 'id="masthead-tagline"' in (Path(setup_page.__file__).parent / "page_masthead.html").read_text(
        encoding="utf-8"
    )
    assert 'getElementById("masthead-tagline").hidden = state.path !== "new"' in page_script


def test_a_full_page_holds_the_busiest_day_not_the_oldest_steps(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole: Any = history_share.history_for_page(RealRunner(), NOW)
    busiest_day = whole["most_active_day"]
    busiest_count = 0
    for day in whole["days"]:
        if day["day"] == busiest_day:
            busiest_count = len(day["steps"])
    assert len(whole["days"]) > 1, "the synthetic history needs steps on more than one day"
    monkeypatch.setattr(history_share, "MOST_STEPS_ON_THE_PAGE", busiest_count)

    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    assert page_history["most_active_day"] == busiest_day
    held_days = [day["day"] for day in page_history["days"]]
    assert held_days == [busiest_day]
    assert page_history["steps_left_out"] > 0


def test_days_to_hold_start_from_the_busiest_and_add_neighbors_up_to_the_cap() -> None:
    counts = {"2026-12-01": 40, "2026-12-02": 5, "2026-12-03": 90, "2026-12-04": 20, "2026-12-05": 30}

    chosen = history_share.days_to_hold(counts, 120)

    # The busiest day (90), then the later neighbor (20) fits, then the earlier neighbor (5) fits, then 30 does not.
    assert chosen == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert history_share.days_to_hold(counts, 50) == ["2026-12-03"]
    assert history_share.days_to_hold({}, 50) == []


def test_history_older_than_thirty_days_is_still_on_the_page(history: SyntheticHistory) -> None:
    ninety_days_later = NOW + timedelta(days=90)

    page_history: Any = history_share.history_for_page(RealRunner(), ninety_days_later)

    assert page_history["days"], "the synthetic history is ninety days old and still has steps"
    earliest_session_day = min(day for row in page_history["sessions"] for day in row["days"])
    assert page_history["first_day"] == earliest_session_day
    assert page_history["first_day"] < (ninety_days_later - timedelta(days=30)).date().isoformat()


def test_every_agent_app_goes_unless_the_page_says_to_leave_it_out(tmp_path: Path) -> None:
    folders = ["/Users/example/code/a"]
    saved_before_the_choice = read(tmp_path, history_answers_text(folders=folders))
    left_out = read(tmp_path, history_answers_text(folders=folders, folders_extra='agent_apps_left_out = ["codex"]'))
    older_page = read(tmp_path, history_answers_text(folders=folders, folders_extra="include_antigravity = false"))
    only_antigravity = read(
        tmp_path, history_answers_text(folders=[], folders_extra='agent_apps_left_out = ["claude", "codex"]')
    )
    no_folder = read(tmp_path, history_answers_text(folders=[], folders_extra='agent_apps_left_out = ["claude"]'))
    everything = read(
        tmp_path,
        history_answers_text(folders=folders, folders_extra='agent_apps_left_out = ["claude", "codex", "antigravity"]'),
    )
    unknown = read(tmp_path, history_answers_text(folders=folders, folders_extra='agent_apps_left_out = ["codexx"]'))
    not_an_answer = read(tmp_path, history_answers_text(folders=folders, folders_extra='include_antigravity = "no"'))

    assert isinstance(saved_before_the_choice, HistoryAnswers)
    assert saved_before_the_choice.agent_apps_left_out == ()
    assert isinstance(left_out, HistoryAnswers)
    assert left_out.agent_apps_left_out == ("codex",)
    assert isinstance(older_page, HistoryAnswers)
    assert older_page.agent_apps_left_out == ("antigravity",)
    # Neither app that has folders goes, so there is no folder to name.
    assert isinstance(only_antigravity, HistoryAnswers)
    assert isinstance(no_folder, list)
    assert isinstance(everything, list)
    assert isinstance(unknown, list)
    # Read as "leave it in", a mistyped no would share what the person meant to keep.
    assert isinstance(not_an_answer, list)


def test_a_range_of_any_length_is_accepted(tmp_path: Path) -> None:
    text = history_answers_text(folders=["/Users/example/code/a"])
    long_range = read(tmp_path, text.replace("sharing_level", "until = 2027-12-12\nsharing_level", 1))

    assert isinstance(long_range, HistoryAnswers)


def test_the_owners_copy_changes_are_on_the_page() -> None:
    """The owner's decisions of 2026-12-13 (goodall-yrff): words a person reads, held so they are not undone."""
    script = pages.packaged_text("setup_page_wizard.js")
    combined = setup_page.page_template_text() + script

    assert "An agent did something it should not have." not in combined
    assert "Click one to choose it." not in script
    assert "<h1>Choose secure export format</h1>" in script
    assert "Nothing is automatically shared. Goodall will save the secure export to your device." in script
    # The owner's edits of 2026-12-15, made in place on the pages (goodall-4748).
    assert "it records all of your agents&rsquo; activity and (optionally) your own work in other apps" in combined
    assert "Recording can always be stopped or paused." in combined
    assert "does not arrange sessions in folders, so you can only filter out dates, or leave" in script
    assert "Each has its own context." not in script
    assert "<h3>Excluded from the export</h3>" in script
    assert "Nothing, until you send it." not in script


# ---------------------------------------------------------------------------
# Several highlights and a folder per incident (goodall-q55e)

HIGHLIGHTS = """
[[highlight]]
first = { kept_in = "claude_projects", path = "-Users-example-app/0a0a0a0a.jsonl", position = 3, kind = "tool_call" }
last = { kept_in = "claude_projects", path = "-Users-example-app/0a0a0a0a.jsonl", position = 7 }
[highlight.window]
started_at = 2026-12-01T10:00:00Z
ended_at = 2026-12-01T10:20:00Z

[[highlight]]
first = { kept_in = "codex_home", path = "sessions/2026/12/02/rollout-example.jsonl", position = 12 }
[highlight.window]
started_at = 2026-12-02T15:00:00Z
"""


def test_numbered_highlights_each_with_its_own_window_are_written_into_the_incident_file(tmp_path: Path) -> None:
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"]) + HIGHLIGHTS)

    assert isinstance(reading, HistoryAnswers)
    incident_file = tmp_path / "incident.toml"
    incident_file.write_text(history_share.incident_file_text(reading))
    report = read_incident_file(incident_file)
    assert isinstance(report, IncidentReport)
    claude_path = Path("-Users-example-app/0a0a0a0a.jsonl").as_posix()
    assert report.highlights == (
        Highlight(
            1,
            MarkedMoment("claude_projects", PurePosixPath(claude_path), 3, kind="tool_call"),
            MarkedMoment("claude_projects", PurePosixPath(claude_path), 7),
            ContextWindow(datetime(2026, 12, 1, 10, 0, tzinfo=UTC), datetime(2026, 12, 1, 10, 20, tzinfo=UTC)),
        ),
        Highlight(
            2,
            MarkedMoment("codex_home", PurePosixPath("sessions/2026/12/02/rollout-example.jsonl"), 12),
            None,
            ContextWindow(datetime(2026, 12, 2, 15, 0, tzinfo=UTC), None),
        ),
    )


@pytest.mark.parametrize(
    ("extra", "place"),
    [
        ("\n[[highlight]]\n", "[[highlight]] first must be a step"),
        (
            '\n[[highlight]]\nfirst = { kept_in = "codex_home", position = 3 }\n',
            "[[highlight]] first path must be text",
        ),
        (
            '\n[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 3 }\n'
            "[highlight.window]\nstarted_at = 2026-12-01T10:00:00\n",
            "[[highlight]] [highlight.window] started_at must be a time with a zone",
        ),
        (HIGHLIGHTS + MOMENT, "give [[highlight]] or [[moment]], not both"),
    ],
)
def test_a_highlight_the_export_could_not_use_is_refused_naming_the_place(
    tmp_path: Path, extra: str, place: str
) -> None:
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"]) + extra)

    assert isinstance(reading, list)
    assert place in reading[0].what_happened


@pytest.mark.parametrize(
    ("statement", "since", "until", "name"),
    [
        (
            STATEMENT,
            date(2026, 11, 28),
            date(2026, 12, 8),
            "the-agent-deleted-the-staging-database_2026-11-28_to_2026-12-08",
        ),
        ("Rm -rf'd ~/Projects/Café!!", date(2026, 12, 3), date(2026, 12, 3), "rm-rf-d-projects-cafe_2026-12-03"),
        ("???", date(2026, 12, 3), date(2026, 12, 4), "incident_2026-12-03_to_2026-12-04"),
        # The folder is sent, so nothing redaction would replace reaches its name.
        ("Mail ops@example.com from 10.0.0.5 now", date(2026, 12, 3), date(2026, 12, 3), "mail-from-now_2026-12-03"),
        (
            "Supercalifragilisticexpialidocious" * 3,
            date(2026, 12, 3),
            date(2026, 12, 3),
            "supercalifragilisticexpialidocioussuperc_2026-12-03",
        ),
    ],
)
def test_the_incident_folder_is_named_from_a_few_safe_characters_of_the_persons_words_and_the_range(
    statement: str, since: date, until: date, name: str
) -> None:
    assert history_share.incident_folder_name(statement, since, until) == name


def highlighted_first_step_answers(history: SyntheticHistory, sharing_level: str) -> tuple[str, str]:
    """An answers file that highlights the main checkout's first step of the first day; and the export's name."""
    repository = str(history.sessions["main_checkout"].cwd)
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)
    first_day = page_history["days"][0]["day"]
    marked = None
    for step in page_history["days"][0]["steps"]:
        if step["folder"] == repository:
            marked = step
            break
    assert marked is not None
    address = marked["address"]
    highlight = (
        "\n[[highlight]]\n"
        f'first = {{ kept_in = "{address["kept_in"]}", path = "{address["path"]}", '
        f"position = {address['position']} }}\n"
    )
    text = history_answers_text(folders=[repository], sharing_level=sharing_level)
    text = text.replace("since = 2026-11-28", f"since = {first_day}")
    text = text.replace("sharing_level", f"until = {first_day}\nsharing_level", 1) + highlight
    return text, f"the-agent-deleted-the-staging-database_{first_day}"


def test_the_middle_format_carries_the_highlighted_steps_records_and_the_done_page_says_so(
    history: SyntheticHistory,
) -> None:
    text, name = highlighted_first_step_answers(history, "redacted_highlights")
    browser = BrowserThatSaves(lambda code: text.replace(CODE, code), history.home / "Downloads")

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    exported = json.loads((history.home / "goodall-exports" / name / "timeline.json").read_text())
    carried = []
    for entry in exported["entries"]:
        if entry.get("record") is not None:
            carried.append(entry)
    assert carried, "the export was not asked for the highlighted steps' records"
    assert len(carried) < len(exported["entries"])
    done_page = " ".join(browser.opened_pages[-1].split())
    assert "No prompt, reply, command, file name or path is in it." not in done_page
    assert "redacted record" in done_page


def test_the_middle_format_with_no_highlight_writes_no_export_and_says_what_to_do(
    history: SyntheticHistory, no_real_waiting: list[float]
) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository], sharing_level="redacted_highlights"),
        history.home / "Downloads",
    )

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.ERROR
    said = " ".join(errors.split())
    assert "highlight" in said.lower()
    assert "cannot yet make" not in said
    assert "--highlighted-records" not in said
    assert "setup page" in said
    exports = history.home / "goodall-exports"
    assert [path.suffix for path in exports.iterdir()] == [".toml"]


def test_the_whole_redacted_record_is_said_to_be_not_built_and_writes_no_export(
    history: SyntheticHistory, no_real_waiting: list[float]
) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository], sharing_level="redacted"),
        history.home / "Downloads",
    )

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.ERROR
    said = " ".join(errors.split())
    assert "cannot yet make a redacted record export" in said
    assert "Choose a format that can be chosen" in said
    exports = history.home / "goodall-exports"
    assert [path.suffix for path in exports.iterdir()] == [".toml"]


def test_the_page_shows_the_middle_format_and_a_format_not_built_cannot_be_chosen() -> None:
    folder = Path(setup_page.__file__).parent
    formats = (folder / "setup_page_history.js").read_text(encoding="utf-8")
    drawing = (folder / "setup_page_wizard.js").read_text(encoding="utf-8")

    # The owner's words for it. Which formats are columns, in what order, and that this one is not built, is
    # tested by running the script (test_history_share_script.py).
    assert "Redacted records of highlighted steps, metadata only for the rest of the selected range." in formats
    assert formats.index('level: "notes_and_mistakes"') < formats.index('level: "redacted_highlights"')
    assert formats.index('level: "redacted_highlights"') < formats.index('level: "redacted"')
    # A format that is not built gets a radio that cannot be chosen, and says why.
    assert '(column.built ? \' data-choice="history.sharing_level"\' : " disabled")' in drawing
    assert "Not built yet for history." in drawing


# A note on each highlight (goodall-5gct)

NOTED_HIGHLIGHT = """
[[highlight]]
first = { kept_in = "codex_home", path = "sessions/2026/12/02/rollout-example.jsonl", position = 12 }
note = "  This is where it ran the migration on the wrong database.  "
[highlight.window]
started_at = 2026-12-02T15:00:00Z
"""


def test_a_highlights_note_is_written_into_the_incident_file_and_an_empty_one_is_left_out(tmp_path: Path) -> None:
    empty_note = '\n[[highlight]]\nfirst = { kept_in = "codex_home", path = "a.jsonl", position = 3 }\nnote = "  "\n'
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"]) + NOTED_HIGHLIGHT + empty_note)

    assert isinstance(reading, HistoryAnswers)
    incident_file = tmp_path / "incident.toml"
    incident_file.write_text(history_share.incident_file_text(reading))
    report = read_incident_file(incident_file)
    assert isinstance(report, IncidentReport)
    assert incident_file.read_text().startswith("schema_version = 4\n")
    assert report.highlights[0].note == "This is where it ran the migration on the wrong database."
    assert report.highlights[0].window == ContextWindow(datetime(2026, 12, 2, 15, 0, tzinfo=UTC), None)
    assert report.highlights[1].note is None


@pytest.mark.parametrize(
    ("note", "place"),
    [
        ('"It logged in with sk-ant-api03-' + "a" * 40 + '"', "[[highlight]] note looks like a key"),
        ("3", "[[highlight]] note must be text"),
        ('"' + "a" * 1001 + '"', "[[highlight]] note must be at most 1000 characters"),
    ],
)
def test_a_note_the_export_could_not_use_is_refused_naming_its_place_and_never_its_words(
    tmp_path: Path, note: str, place: str
) -> None:
    first = '{ kept_in = "codex_home", path = "a.jsonl", position = 3 }'
    highlight = f"\n[[highlight]]\nfirst = {first}\nnote = {note}\n"
    reading = read(tmp_path, history_answers_text(folders=["/Users/example/code/a"]) + highlight)

    assert isinstance(reading, list)
    assert place in reading[0].what_happened
    assert "sk-ant-api03" not in reading[0].what_happened


def test_a_note_on_a_highlight_reaches_the_exports_readme_redacted(history: SyntheticHistory) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)
    first_day = page_history["days"][0]["day"]
    marked = None
    for step in page_history["days"][0]["steps"]:
        if step["folder"] == repository:
            marked = step
            break
    assert marked is not None
    address = marked["address"]
    highlight = (
        "\n[[highlight]]\n"
        f'first = {{ kept_in = "{address["kept_in"]}", path = "{address["path"]}", '
        f"position = {address['position']} }}\n"
        'note = "Here it dropped the table. Ask ops@example.com why."\n'
    )
    text = history_answers_text(folders=[repository]).replace("since = 2026-11-28", f"since = {first_day}")
    text = text.replace("sharing_level", f"until = {first_day}\nsharing_level", 1) + highlight
    browser = BrowserThatSaves(lambda code: text.replace(CODE, code), history.home / "Downloads")

    exit_code, output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    name = f"the-agent-deleted-the-staging-database_{first_day}"
    export_folder = history.home / "goodall-exports" / name
    readme = (export_folder / "README.md").read_text()
    shown = " ".join(output.split())
    for text_shown in (readme, shown):
        assert "Note on highlight 1: “Here it dropped the table. Ask " in text_shown
        assert "ops@example.com" not in text_shown
    # The note is a sentence of the header, which timeline.json carries under `evidence` as the README shows it,
    # redacted; it gains no field of its own for programs to read.
    timeline_text = (export_folder / "timeline.json").read_text()
    assert "ops@example.com" not in timeline_text
    assert '"note"' not in timeline_text
    assert "It opens with what you entered when you made it" in " ".join(readme.split())


def test_the_done_page_says_how_many_steps_are_highlighted_only_when_the_export_names_highlights(
    tmp_path: Path,
) -> None:
    """The highlighted steps are said beside the whole count, so neither is read as the other (goodall-5cxp)."""
    (tmp_path / "timeline.json").write_text(
        json.dumps({"highlights": [{"number": 1, "window": None}], "highlighted_entries": 10, "entries": [{}] * 132})
    )
    marked = history_summary_page.summary_of(tmp_path)
    plain = history_summary_page.ExportSummary(entries=132)

    assert history_summary_page.counts_sentence(marked).startswith("132 steps from ")
    assert history_summary_page.counts_sentence(marked).endswith(" 10 of those steps are highlighted.")
    assert "highlighted" not in history_summary_page.counts_sentence(plain)


def test_the_done_page_says_the_highlighted_steps_records_are_in_the_export_and_stops_promising_none(
    tmp_path: Path,
) -> None:
    """With the highlighted steps' records, the page can no longer say no prompt or reply is in it (goodall-3upe)."""
    entries = [{"record": {"type": "text", "text": "[PATH_1]"}}, {"record": None}, {"record": None}, {}]
    (tmp_path / "timeline.json").write_text(json.dumps({"highlighted_entries": 3, "entries": entries}))
    carried = history_summary_page.summary_of(tmp_path)
    plain = history_summary_page.ExportSummary(entries=4)

    assert carried.records == 1
    assert history_summary_page.counts_sentence(carried).endswith(
        " It also holds the redacted record of 1 highlighted step."
    )
    assert "No prompt" not in history_summary_page.not_in_it_sentence(carried)
    assert "timeline.json" in history_summary_page.not_in_it_sentence(carried)
    assert plain.records == 0
    assert "redacted record" not in history_summary_page.counts_sentence(plain)
    assert history_summary_page.not_in_it_sentence(plain) == "No prompt, reply, command, file name or path is in it."


# The export tiers (goodall-kmq9): the lowest opens with what the person entered on these pages, and the
# next adds the notes and mistakes they recorded with goodall at the time.

NOTE_AT_THE_TIME = "Told the agent to stop. Wrote to ops@example.com about the backups."
MISTAKE_AT_THE_TIME = "The agent ran the migration on the wrong database."
NOTE_ON_ANOTHER_DAY = "A note about a day that is not shared."


def record_notes_and_a_mistake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, day: date) -> None:
    """A record repo on this Mac holding a note and a marked mistake on `day`, and a note forty days before it."""
    account = make_account(tmp_path, monkeypatch)
    noon = datetime(day.year, day.month, day.day, 12, 0).astimezone()
    written: list[records.Note | records.Mistake] = [
        records.build_note(CONTRIBUTOR, noon, noon, NOTE_AT_THE_TIME),
        records.build_mistake(CONTRIBUTOR, noon + timedelta(minutes=5), MISTAKE_AT_THE_TIME),
        records.build_note(CONTRIBUTOR, noon - timedelta(days=40), noon - timedelta(days=40), NOTE_ON_ANOTHER_DAY),
    ]
    for record in written:
        record_file = account.record_repo / records.relative_path_for(record)
        record_file.parent.mkdir(exist_ok=True)
        record_file.write_text(records.render_record(record))
    git(account.record_repo, "add", "--all")
    git(account.record_repo, "commit", "--quiet", "-m", "Record a note and a mistake")


def export_one_day(history: SyntheticHistory, sharing_level: str) -> tuple[Path, str]:
    """Share the history's first day at one sharing level, as the page would; the export's folder and what was said."""
    repository = str(history.sessions["main_checkout"].cwd)
    text = history_answers_text(folders=[repository], sharing_level=sharing_level)
    text = text.replace("since = 2026-11-28", f"since = {FIRST_DAY}\nuntil = {FIRST_DAY}")
    browser = BrowserThatSaves(lambda code: text.replace(CODE, code), history.home / "Downloads")

    exit_code, output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    name = f"the-agent-deleted-the-staging-database_{FIRST_DAY}"
    return history.home / "goodall-exports" / name, " ".join(output.split())


def test_the_lowest_tier_opens_with_what_the_person_entered_and_holds_no_note_or_mistake_from_the_time(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_notes_and_a_mistake(tmp_path, monkeypatch, FIRST_DAY)

    export_folder, said = export_one_day(history, "metadata")

    readme = (export_folder / "README.md").read_text()
    everything = readme + (export_folder / "timeline.json").read_text() + said
    assert "Told the agent to stop" not in everything
    assert "wrong database" not in everything
    # What the person entered comes before everything else the README says.
    assert readme.index(STATEMENT) < readme.index("## What is in it")
    one_line = " ".join(readme.split())
    assert "Sharing level: metadata, with what the person entered for this export." in one_line
    assert "metadata only" not in one_line
    assert "every annotation recorded with goodall at the time" in one_line
    assert "notes_and_mistakes" not in json.loads((export_folder / "timeline.json").read_text())


def test_the_middle_tier_adds_the_notes_and_mistakes_of_the_range_redacted_and_labeled_as_written_at_the_time(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_notes_and_a_mistake(tmp_path, monkeypatch, FIRST_DAY)

    export_folder, said = export_one_day(history, "notes_and_mistakes")

    readme = (export_folder / "README.md").read_text()
    one_line = " ".join(readme.split())
    assert "## Annotations recorded at the time" in readme
    assert readme.index("## Evidence") < readme.index("## Annotations recorded at the time")
    assert "Told the agent to stop." in one_line
    assert MISTAKE_AT_THE_TIME in one_line
    assert "written at the time" in one_line
    assert "by the person" in one_line
    document = json.loads((export_folder / "timeline.json").read_text())
    kinds = [record["kind"] for record in document["notes_and_mistakes"]]
    assert kinds == ["note", "mistake"]
    assert document["notes_and_mistakes"][0]["actor"] == "human"
    assert document["notes_and_mistakes"][1]["text"] == MISTAKE_AT_THE_TIME
    everything = readme + json.dumps(document) + said
    # Their words pass the redaction policy, and a note outside the days shared stays out.
    assert "ops@example.com" not in everything
    assert NOTE_ON_ANOTHER_DAY not in everything
    # No id or path from the record repo leaves with them.
    assert CONTRIBUTOR not in everything
    assert "2 annotations (1 note and 1 mistake marked)" in one_line
    assert "your mistake" not in readme.lower() and "**Mistake**, marked" not in readme
    assert "Notes 1" in said and "Mistakes marked 1" in said


def test_the_middle_tier_with_no_note_or_mistake_in_the_range_makes_the_lowest_tiers_export_and_says_so(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_notes_and_a_mistake(tmp_path, monkeypatch, FIRST_DAY - timedelta(days=200))

    lowest_folder, _said = export_one_day(history, "metadata")
    lowest = {path.name: path.read_text() for path in sorted(lowest_folder.iterdir())}
    middle_folder, said = export_one_day(history, "notes_and_mistakes")
    middle = {path.name: path.read_text() for path in sorted(middle_folder.iterdir())}

    assert middle == lowest
    assert "No annotation was recorded with goodall in these days" in said


def test_the_page_is_told_which_days_hold_a_note_or_a_mistake_and_never_their_words(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_notes_and_a_mistake(tmp_path, monkeypatch, FIRST_DAY)

    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    assert {"kind": "note", "day": FIRST_DAY.isoformat()} in page_history["notes_and_mistakes"]
    assert {"kind": "mistake", "day": FIRST_DAY.isoformat()} in page_history["notes_and_mistakes"]
    assert len(page_history["notes_and_mistakes"]) == 3
    assert "Told the agent" not in json.dumps(page_history["notes_and_mistakes"])


def test_a_mac_with_no_record_repo_has_no_notes_or_mistakes_for_the_page(history: SyntheticHistory) -> None:
    page_history: Any = history_share.history_for_page(RealRunner(), NOW)

    assert page_history["notes_and_mistakes"] == []


def test_the_page_offers_the_two_tiers_that_are_built_and_shows_the_two_that_are_not() -> None:
    script = (Path(setup_page.__file__).parent / "setup_page_wizard.js").read_text(encoding="utf-8")

    assert "Metadata only" not in script
    assert "what you wrote here" not in script
    assert "your notes and mistakes" not in script and "your mistakes" not in script
    assert "first choice" not in script
    # The formats are the columns of one real table, each with its radio, and each mark has words beside it.
    assert "<table" in script and '<th scope="col"' in script and '<th scope="row"' in script
    assert 'type="radio"' in script and 'name="sharing_level"' in script
    assert 'class="sr-only">Included<' in script and 'class="sr-only">Not included<' in script
    assert "placeholder" not in script


def test_the_done_page_says_where_the_export_is_and_not_how_it_opens(tmp_path: Path) -> None:
    """The owner's comments on the design canvas: the evidence is in the export, and repeating it here was too much."""
    evidence = [{"label": "Claimed", "text": "The agent deleted the staging database."}]
    (tmp_path / "timeline.json").write_text(json.dumps({"entries": [{}] * 3, "evidence": evidence}))

    page = history_summary_page.page_for(history_summary_page.summary_of(tmp_path), tmp_path)

    assert "Open the folder" in page
    assert "3 steps from" in page
    assert "How the export opens" not in page
    assert "The agent deleted the staging database." not in page


def test_the_done_page_shows_the_notes_and_mistakes_the_export_holds(tmp_path: Path) -> None:
    recorded = [
        {
            "kind": "note",
            "occurred_at": "2026-11-30T20:00Z",
            "written_at": "2026-11-30T20:00Z",
            "actor": "human",
            "work_block": None,
            "text": "Told the agent to stop <now>.",
        },
        {
            "kind": "mistake",
            "occurred_at": "2026-11-30T20:05Z",
            "written_at": "2026-11-30T20:05Z",
            "actor": "human",
            "work_block": None,
            "text": MISTAKE_AT_THE_TIME,
        },
    ]
    (tmp_path / "timeline.json").write_text(json.dumps({"entries": [{}] * 3, "notes_and_mistakes": recorded}))

    with_them = history_summary_page.page_for(history_summary_page.summary_of(tmp_path), tmp_path)
    (tmp_path / "timeline.json").write_text(json.dumps({"entries": [{}] * 3}))
    without = history_summary_page.page_for(history_summary_page.summary_of(tmp_path), tmp_path)

    assert "Annotations you recorded during goodall work blocks" in with_them
    assert "It also holds" in history_summary_page.counts_sentence(
        history_summary_page.ExportSummary(recorded=[("note", "2026-11-30T20:00Z", "Stopped it.")])
    )
    assert "Told the agent to stop &lt;now&gt;." in with_them
    assert MISTAKE_AT_THE_TIME in with_them
    assert "Note, written at the time" in with_them
    assert "Mistake marked at the time" in with_them
    assert "your mistake" not in with_them.lower() and "Your notes and mistakes" not in with_them
    assert "2 annotations (1 note and 1 mistake marked) you recorded with goodall at the time" in with_them
    assert "Annotations you recorded" not in without
    assert "recorded with goodall" not in without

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
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from claude_code_history import SyntheticHistory, write_synthetic_history
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.runner import Command, CommandOutcome, CommandResult, RealRunner
from goodall.core.terminal import Failure, Terminal
from goodall.export.evidence_header import IncidentReport, read_incident_file
from goodall.surfaces import history_share, pages
from goodall.surfaces.history_share import HistoryAnswers

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
CODE = "0123456789abcdef"
STATEMENT = "The agent deleted the staging database and its backups."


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

    def run(self, command: Command) -> CommandResult:
        if command.arguments[0] != "open":
            return self.real.run(command)
        page = Path(command.arguments[1])
        self.page_text = page.read_text()
        match = re.search(r'id="goodall-starting-answers">(.*?)</script>', self.page_text, re.DOTALL)
        assert match is not None
        starting: dict[str, Any] = json.loads(match.group(1))
        self.downloads.mkdir(parents=True, exist_ok=True)
        (self.downloads / "goodall-answers.toml").write_text(self.save(starting["one_time_code"]))
        return CommandResult(command=command, outcome=CommandOutcome.COMPLETED, exit_code=0)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.real, name)


def run_onboard(browser: BrowserThatSaves) -> tuple[int, str, str]:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(["onboard"], terminal=terminal, runner=browser, clock=lambda: NOW)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


def test_onboard_offers_the_history_found_on_this_mac_on_its_first_screen(history: SyntheticHistory) -> None:
    browser = BrowserThatSaves(lambda code: "", history.home / "Downloads")

    run_onboard(browser)

    match = re.search(r'id="goodall-starting-answers">(.*?)</script>', browser.page_text, re.DOTALL)
    assert match is not None
    page_history = json.loads(match.group(1))["history"]
    folders = [group["folder"] for group in page_history["groups"]]
    assert str(history.sessions["main_checkout"].cwd) in folders
    assert None in folders  # the sessions goodall could not place, listed last and unticked by the page
    assert "Share history already on this Mac" in browser.page_text
    assert "Start a new record today" in browser.page_text


def test_sharing_history_on_the_page_writes_the_incident_file_and_runs_the_metadata_export(
    history: SyntheticHistory,
) -> None:
    repository = str(history.sessions["main_checkout"].cwd)
    browser = BrowserThatSaves(
        lambda code: history_answers_text(code=code, folders=[repository]), history.home / "Downloads"
    )

    exit_code, output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    share_folder = history.home / "goodall-share"
    assert (share_folder / "incident.toml").is_file()
    assert (share_folder / "metadata" / "timeline.json").is_file()
    readme = (share_folder / "metadata" / "README.md").read_text()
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
    assert not (history.home / "goodall-share" / "metadata").exists()
    assert (history.home / "goodall-share" / "incident.toml").is_file()
    assert sum(no_real_waiting) == pages.WAIT_LIMIT_SECONDS


def test_history_answers_the_terminal_cannot_use_are_named_and_goodall_keeps_waiting(
    history: SyntheticHistory, no_real_waiting: list[float]
) -> None:
    browser = BrowserThatSaves(lambda code: history_answers_text(code=code, folders=[]), history.home / "Downloads")

    exit_code, _, errors = run_onboard(browser)

    assert exit_code == exit_codes.ERROR
    assert "[folders] include" in errors
    assert not (history.home / "goodall-share").exists()


def test_a_fake_runner_finds_no_history_when_the_mac_has_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "no-claude"))

    page_history = history_share.history_for_page(FakeRunner())

    assert page_history["groups"] == []

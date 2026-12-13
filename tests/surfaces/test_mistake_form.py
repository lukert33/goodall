"""Outside-in tests for `goodall mistake mark --page`: the mistake form, driven through `cli.main`.

`goodall mistake mark --page` is what the menu bar icon's "Mark mistake…"
item runs (ADR 0030, ADR 0039). It writes the mistake form with a one-time
code in it, opens it with `open`, waits for the file the form's Save
mistake button makes the browser save into the Downloads folder, marks the
mistake exactly as `goodall mistake mark` does, at the moment the command
started, and removes the downloaded file once the mistake is committed.

As in tests/surfaces/test_note_form.py, the fake runner stands in for
`open` and for the person at the browser: when goodall "opens" the form,
the test reads the one-time code out of the page goodall wrote and saves a
mistake file into the Downloads folder, as pressing Save mistake would. No
real browser is opened, the Downloads folder is inside the temporary home
folder, and git runs for real in a record repo built in tmp_path. The
form's own JavaScript is tested in tests/surfaces/test_mistake_form_script.py.
"""

import io
import json
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import menu_bar_icon, pages

NOW = datetime(2026, 12, 1, 14, 5, 37, tzinfo=UTC)
MISTAKE_TEXT = "The agent pushed to main without asking, and I approved the prompt without reading it."

# A made-up key in the shape goodall refuses everywhere, a mistake's prose included.
FAKE_KEY = "sk-ant-api03-" + "x" * 40

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "Building a SaaS product to first recurring revenue with AI."
workstreams = ["engineering", "research"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""


class NoKeyboard(io.StringIO):
    """Standard input that fails the test if goodall ever tries to read from it."""

    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall mistake mark --page tried to read from the terminal; the terminal never asks")


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Make every pause between looks at the Downloads folder instant, and keep how long each would have been."""
    pauses: list[float] = []
    monkeypatch.setattr(pages, "pause", pauses.append)
    return pauses


def git(working_directory: Path, *arguments: str) -> str:
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=working_directory, env=environment, capture_output=True, text=True, check=True
    )
    return completed.stdout


@pytest.fixture
def record_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An account where goodall is set up: local settings, a record repo with its eval config, a log directory."""
    home_folder = Path(os.environ["HOME"])
    config_directory = Path(os.environ["GOODALL_CONFIG_DIR"])
    repository = home_folder / "evals" / "goodall-pilot-records"
    log_directory = tmp_path / "EvalLogs" / "goodall-pilot"
    for folder in [repository, log_directory]:
        folder.mkdir(parents=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home_folder / ".config"))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        'record_repo = "~/evals/goodall-pilot-records"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    git(repository, "init", "--quiet", "--initial-branch=main")
    git(repository, "config", "user.name", "Ada Lovelace")
    git(repository, "config", "user.email", "ada.lovelace@example.org")
    (repository / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    git(repository, "add", "eval.toml")
    git(repository, "commit", "--quiet", "-m", "Start the record repo")
    return repository


def downloads_folder() -> Path:
    return Path(os.environ["HOME"]) / "Downloads"


def one_line(text: str) -> str:
    return " ".join(text.split())


def form_document(page_text: str) -> dict[str, Any]:
    """What goodall wrote into the form for its script to read."""
    match = re.search(r'<script type="application/json" id="goodall-mistake-form">(.*?)</script>', page_text, re.DOTALL)
    assert match is not None, "the form has no document for its script"
    document: dict[str, Any] = json.loads(match.group(1))
    return document


def mistake_file_text(one_time_code: str, text: str) -> str:
    """What the form's Save mistake button makes the browser save (src/goodall/surfaces/mistake_form_mistake.js)."""
    return (
        "# A marked mistake from goodall's mistake form.\n"
        "schema_version = 1\n"
        f'one_time_code = "{one_time_code}"\n'
        f'text = """\n{text}\n"""\n'
    )


class PersonAtTheBrowser:
    """Stands in for `open` and for the person: saves a mistake file when goodall opens the form.

    `save` is given the form's document and returns the file name and the
    text to save into the Downloads folder, or None to save nothing.
    """

    def __init__(self, save: Callable[[dict[str, Any]], tuple[str, str] | None]) -> None:
        self.save = save
        self.opened_pages: list[Path] = []
        self.documents: list[dict[str, Any]] = []
        self.page_modes: list[int] = []

    def open(self, command: Command) -> ScriptedAnswer:
        page = Path(command.arguments[1])
        self.opened_pages.append(page)
        self.page_modes.append(page.stat().st_mode & 0o777)
        document = form_document(page.read_text())
        self.documents.append(document)
        saved = self.save(document)
        if saved is not None:
            file_name, text = saved
            downloads_folder().mkdir(parents=True, exist_ok=True)
            (downloads_folder() / file_name).write_text(text)
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)


def press_save_mistake(text: str = MISTAKE_TEXT) -> PersonAtTheBrowser:
    def save(document: dict[str, Any]) -> tuple[str, str]:
        return "goodall-mistake.toml", mistake_file_text(document["one_time_code"], text)

    return PersonAtTheBrowser(save)


@dataclass
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str
    notifications: list[tuple[str, str]]


def run_goodall(arguments: list[str], person: PersonAtTheBrowser | None = None) -> GoodallRun:
    """Run goodall with the menu bar icon's helper installed, so notifications it asks for can be counted.

    The clock moves on a minute between the command's start and anything
    later it asks, so a test can tell the moment the person chose the item
    from the moment the mistake was saved.
    """
    applications_folder = menu_bar_icon.APPLICATIONS_FOLDER
    (applications_folder / "goodall.app").mkdir(exist_ok=True)
    helper_program = str(applications_folder / "goodall.app" / "Contents" / "MacOS" / "goodall-menu-bar-icon")
    notifications: list[tuple[str, str]] = []

    def show_notification(command: Command) -> ScriptedAnswer:
        notifications.append((command.arguments[2], command.arguments[3]))
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

    moments = [NOW]

    def clock() -> datetime:
        moment = moments[-1]
        moments.append(moment + timedelta(minutes=1))
        return moment

    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    runner = FakeRunner()
    runner.answer_with(helper_program, show_notification)
    if person is not None:
        runner.answer_with("open", person.open)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=clock)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), notifications)


def mistake_files(record_repo: Path) -> list[Path]:
    return sorted((record_repo / "mistakes").glob("*.md"))


def header_value(record_file: Path, key: str) -> str:
    for line in record_file.read_text().splitlines():
        if line.startswith(f"{key} = "):
            return line.removeprefix(f"{key} = ")
    raise AssertionError(f"{key} is not in {record_file}")


# ---------------------------------------------------------------------------
# A mistake saved on the form
# ---------------------------------------------------------------------------


def test_a_mistake_saved_on_the_form_is_marked_and_committed_and_the_downloaded_file_removed(
    record_repo: Path,
) -> None:
    person = press_save_mistake()

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [mistake_file] = mistake_files(record_repo)
    assert MISTAKE_TEXT in mistake_file.read_text()
    assert header_value(mistake_file, "impact") == '"unknown"'
    assert git(record_repo, "status", "--porcelain") == ""
    assert git(record_repo, "log", "-1", "--format=%s").strip() != "Start the record repo"
    # The record repo holds the only copy of the person's words (ADR 0030).
    assert list(downloads_folder().iterdir()) == []
    screen = one_line(run.standard_output)
    assert "Marked the mistake" in screen
    assert "removed" in screen
    assert run.notifications == []


def test_the_mistake_is_marked_at_the_moment_the_person_chose_the_item(record_repo: Path) -> None:
    person = press_save_mistake()

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert person.documents[0]["opened_at"] == "2026-12-01T14:05:37Z"
    [mistake_file] = mistake_files(record_repo)
    assert header_value(mistake_file, "marked_at") == "2026-12-01T14:05:37Z"


def test_the_form_is_private_to_this_account_and_removed_when_the_command_ends(record_repo: Path) -> None:
    person = press_save_mistake()

    run_goodall(["mistake", "mark", "--page"], person)

    assert person.page_modes == [0o600]
    assert not person.opened_pages[0].exists()
    assert not person.opened_pages[0].parent.exists()


def test_a_mistake_with_an_email_address_is_marked_as_written(record_repo: Path) -> None:
    # ADR 0031: a marked mistake's prose may hold an email address, as a note's may.
    person = press_save_mistake(text="I sent the draft to ada@example.org before the agent had checked it.")

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [mistake_file] = mistake_files(record_repo)
    assert "ada@example.org" in mistake_file.read_text()


# ---------------------------------------------------------------------------
# A mistake goodall refuses
# ---------------------------------------------------------------------------


def test_a_refused_mistake_says_why_in_a_notification_and_goodall_waits_for_a_corrected_one(
    record_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The form checks for a secret too; this file stands for one that got
    # past it. Goodall refuses it with mark_mistake's own check, says why in
    # a notification, because from the menu bar nobody sees the terminal,
    # and keeps waiting for the corrected mistake.
    codes: list[str] = []

    def save_with_a_key(document: dict[str, Any]) -> tuple[str, str]:
        codes.append(document["one_time_code"])
        return "goodall-mistake.toml", mistake_file_text(codes[0], f"The agent printed {FAKE_KEY} in the log.")

    def press_again_after_a_moment(seconds: float) -> None:
        if not (downloads_folder() / "goodall-mistake (1).toml").exists() and not mistake_files(record_repo):
            corrected = mistake_file_text(codes[0], MISTAKE_TEXT)
            (downloads_folder() / "goodall-mistake (1).toml").write_text(corrected)

    monkeypatch.setattr(pages, "pause", press_again_after_a_moment)

    run = run_goodall(["mistake", "mark", "--page"], PersonAtTheBrowser(save_with_a_key))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [mistake_file] = mistake_files(record_repo)
    assert FAKE_KEY not in mistake_file.read_text()
    assert header_value(mistake_file, "marked_at") == "2026-12-01T14:05:37Z"
    assert list(downloads_folder().iterdir()) == []
    errors = one_line(run.standard_error)
    assert "secret" in errors
    assert "press Save mistake again" in errors
    assert "run the command again" not in errors
    assert FAKE_KEY not in run.standard_error + run.standard_output
    [(title, body)] = run.notifications
    assert title == "Mistake not saved"
    assert "secret" in body
    assert "Save mistake again" in body
    assert "eval" not in (title + body).lower()


def test_an_empty_mistake_is_refused(record_repo: Path) -> None:
    person = press_save_mistake(text="   ")

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.ERROR
    assert mistake_files(record_repo) == []
    [(title, body)] = run.notifications
    assert title == "Mistake not saved"
    assert "no text" in body


def test_a_record_repo_goodall_cannot_commit_in_shows_mistake_not_saved_and_ends(record_repo: Path) -> None:
    def save_after_git_loses_its_identity(document: dict[str, Any]) -> tuple[str, str]:
        git(record_repo, "config", "--unset", "user.name")
        git(record_repo, "config", "--unset", "user.email")
        return "goodall-mistake.toml", mistake_file_text(document["one_time_code"], MISTAKE_TEXT)

    run = run_goodall(["mistake", "mark", "--page"], PersonAtTheBrowser(save_after_git_loses_its_identity))

    assert run.exit_code == exit_codes.ERROR
    assert mistake_files(record_repo) == []
    assert list(downloads_folder().iterdir()) == []
    [(title, body)] = run.notifications
    assert title == "Mistake not saved"
    assert "record repo" in body
    assert "~/Library/Logs/goodall/menu-bar-icon.log" in body
    assert "goodall mistake mark --page" in body
    assert "eval" not in (title + body).lower()


def test_a_file_goodall_cannot_read_as_a_mistake_shows_mistake_not_saved_and_ends(record_repo: Path) -> None:
    def save_a_layout_goodall_does_not_read(document: dict[str, Any]) -> tuple[str, str]:
        text = mistake_file_text(document["one_time_code"], MISTAKE_TEXT)
        return "goodall-mistake.toml", text.replace("schema_version = 1", "schema_version = 7")

    run = run_goodall(["mistake", "mark", "--page"], PersonAtTheBrowser(save_a_layout_goodall_does_not_read))

    assert run.exit_code == exit_codes.ERROR
    assert mistake_files(record_repo) == []
    [(title, body)] = run.notifications
    assert title == "Mistake not saved"
    assert "could not read" in body


def test_a_mistake_file_from_another_form_is_left_alone(record_repo: Path, no_real_waiting: list[float]) -> None:
    downloads_folder().mkdir()
    earlier_file = downloads_folder() / "goodall-mistake.toml"
    earlier_text = mistake_file_text("an-earlier-code", "An earlier mistake.")
    earlier_file.write_text(earlier_text)
    person = PersonAtTheBrowser(
        lambda document: ("goodall-mistake (1).toml", mistake_file_text("another-code", MISTAKE_TEXT))
    )

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.ERROR
    assert mistake_files(record_repo) == []
    assert earlier_file.read_text() == earlier_text
    assert "earlier mistake form" in one_line(run.standard_output)
    assert sum(no_real_waiting) == pages.WAIT_LIMIT_SECONDS


# ---------------------------------------------------------------------------
# Waiting, and when the form does not open
# ---------------------------------------------------------------------------


def test_when_the_wait_runs_out_nothing_is_marked_and_goodall_says_so(record_repo: Path) -> None:
    run = run_goodall(["mistake", "mark", "--page"], PersonAtTheBrowser(lambda document: None))

    assert run.exit_code == exit_codes.ERROR
    assert mistake_files(record_repo) == []
    assert "No mistake was marked" in one_line(run.standard_error)
    assert "Still waiting" in one_line(run.standard_output)


def test_marking_again_while_a_form_waits_opens_a_new_form_and_ends_the_earlier_wait(
    record_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The page is a file with no server, so goodall cannot tell a person closed
    # the first form without saving (goodall-8ulb). Choosing Mark mistake… again
    # must work at once: the new form is the one that counts, and the earlier
    # command, which would otherwise wait up to an hour, ends by itself.
    second_runs: list[GoodallRun] = []

    def choose_mark_mistake_again(seconds: float) -> None:
        if not second_runs:
            second_runs.append(run_goodall(["mistake", "mark", "--page"], press_save_mistake()))

    monkeypatch.setattr(pages, "pause", choose_mark_mistake_again)

    first_run = run_goodall(["mistake", "mark", "--page"], PersonAtTheBrowser(lambda document: None))

    [second_run] = second_runs
    assert second_run.exit_code == exit_codes.SUCCESS, second_run.standard_error
    assert len(mistake_files(record_repo)) == 1
    assert first_run.exit_code == exit_codes.SUCCESS, first_run.standard_error
    assert "newer mistake form" in one_line(first_run.standard_output)
    assert "Still waiting" not in one_line(first_run.standard_output)


def test_control_c_while_waiting_stops_cleanly_and_marks_nothing(
    record_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def control_c(seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(pages, "pause", control_c)
    person = PersonAtTheBrowser(lambda document: None)

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.ERROR
    assert "No mistake was marked" in one_line(run.standard_output)
    assert not person.opened_pages[0].exists()


def test_before_goodall_is_set_up_the_form_does_not_open() -> None:
    person = PersonAtTheBrowser(lambda document: None)

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.ERROR
    assert person.opened_pages == []


def test_from_inside_claude_code_the_form_does_not_open(record_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")
    person = PersonAtTheBrowser(lambda document: None)

    run = run_goodall(["mistake", "mark", "--page"], person)

    assert run.exit_code == exit_codes.ERROR
    assert person.opened_pages == []
    assert mistake_files(record_repo) == []


@pytest.mark.parametrize("extra_arguments", [["Some text"], ["--json"]])
def test_page_takes_nothing_else_and_opens_nothing(record_repo: Path, extra_arguments: list[str]) -> None:
    person = PersonAtTheBrowser(lambda document: None)

    run = run_goodall(["mistake", "mark", "--page", *extra_arguments], person)

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert person.opened_pages == []
    assert "--page" in run.standard_error

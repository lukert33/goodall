"""Outside-in tests for `goodall check-time-limit`, which the menu bar icon's helper runs every minute.

The command ends a work block that has ended itself (at its time limit's
deadline, or left idle past the idle limit) as soon as the next minute's
poll comes, instead of waiting for the person's next goodall command
(goodall-fs9.30.2, goodall-5wt). A few minutes before a deadline it shows
one warning notification. Otherwise it does nothing, quickly.

`goodall keep-recording` is tested here too: it is what the person runs
after that warning, adding the time limit again (goodall-fs9.30.1).

Each test drives goodall through `cli.main` in a pretend account inside
tmp_path, with the fake runner, as tests/surfaces/test_background_notifications.py
does: the notification is shown by the helper's program inside a pretend
installed goodall.app, scripted with `answer_with`, so every notification
goodall asks for is in `runner.calls`. A test that expects none leaves the
helper unscripted, so asking for one fails it loudly.
"""

import io
import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import hook_problems, work_blocks
from goodall.capture.in_process_telemetry_receiver import InProcessTelemetryReceiver
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeBackgroundPrograms, FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import menu_bar_icon

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["engineering", "research"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""

MONDAY_MORNING = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)

RECEIVER_COMMAND_START = [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"]


def git(working_directory: Path, *arguments: str) -> None:
    """Run git for the test's own setup."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    subprocess.run(["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True)


@dataclass
class Account:
    """A pretend macOS user account set up for goodall, with the time goodall will see."""

    applications_folder: Path
    config_directory: Path
    record_repo: Path
    log_directory: Path
    now: datetime = MONDAY_MORNING
    background: FakeBackgroundPrograms = field(default_factory=FakeBackgroundPrograms)

    @property
    def helper_program(self) -> Path:
        """The program inside the installed goodall.app that goodall runs to show a notification."""
        return self.applications_folder / "goodall.app" / "Contents" / "MacOS" / "goodall-menu-bar-icon"

    def set_time_limit(self, minutes: int) -> None:
        with (self.config_directory / "local-settings.toml").open("a") as settings_file:
            settings_file.write(f"work_block_time_limit_minutes = {minutes}\n")

    def marker_file(self) -> Path:
        return self.log_directory / "work-blocks" / "active-work-block.json"

    def work_block_records(self) -> list[dict[str, object]]:
        found = []
        for record_file in sorted((self.record_repo / "work-blocks").glob("*.json")):
            found.append(json.loads(record_file.read_text()))
        return found

    def heartbeat_every_ten_minutes(self, until: datetime) -> None:
        """Someone works in the active work block, leaving a heartbeat every ten minutes up to `until`."""
        moment = self.now
        while moment <= until:
            work_blocks.record_heartbeat(self.log_directory, moment)
            moment += timedelta(minutes=10)
        self.now = until


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Account]:
    home_folder = tmp_path / "home"
    config_directory = home_folder / "goodall-config"
    record_repo = home_folder / "records"
    log_directory = tmp_path / "logs"
    for folder in [config_directory, record_repo, log_directory]:
        folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home_folder))
    applications_folder = tmp_path / "Applications"
    helper_program = applications_folder / "goodall.app" / "Contents" / "MacOS" / "goodall-menu-bar-icon"
    helper_program.parent.mkdir(parents=True)
    helper_program.write_text("")
    monkeypatch.setattr(menu_bar_icon, "APPLICATIONS_FOLDER", applications_folder)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.setenv("TZ", "Europe/London")
    time.tzset()
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    (record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
    account = Account(applications_folder, config_directory, record_repo, log_directory)
    yield account
    account.background.stop_all()
    monkeypatch.undo()
    time.tzset()


@dataclass
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str
    runner: FakeRunner
    helper_program: Path

    @property
    def everything_printed(self) -> str:
        return " ".join((self.standard_output + "\n" + self.standard_error).split())

    def notifications(self) -> list[list[str]]:
        """The arguments after `--notify` each time goodall asked the helper to show a notification."""
        found = []
        for command in self.runner.calls:
            if command.arguments[0] == str(self.helper_program):
                assert command.arguments[1] == "--notify"
                found.append(command.arguments[2:])
        return found


def run_goodall(account: Account, arguments: list[str], helper_exit_code: int | None = None) -> GoodallRun:
    """Run goodall in the account. The helper exits with `helper_exit_code`; None leaves it unscripted."""
    runner = FakeRunner(real_programs=["git"], background=account.background)
    runner.answer(["claude", "--version"], standard_output="2.3.4 (Claude Code)\n")
    runner.answer_background(RECEIVER_COMMAND_START, InProcessTelemetryReceiver)
    runner.answer_with("open", lambda command: ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0))
    if helper_exit_code is not None:
        answer = ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=helper_exit_code)

        def helper(command: Command) -> ScriptedAnswer:
            return answer

        runner.answer_with(str(account.helper_program), helper)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: account.now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), runner, account.helper_program)


# ---------------------------------------------------------------------------
# Ending a work block that has ended itself, on the next minute's poll
# ---------------------------------------------------------------------------


def test_past_its_deadline_the_work_block_is_ended_and_recorded_on_the_next_poll(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.heartbeat_every_ten_minutes(MONDAY_MORNING + timedelta(minutes=50))
    account.now = MONDAY_MORNING + timedelta(minutes=61)

    check = run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert check.notifications() == [
        [
            "Recording stopped",
            "On research. The work block reached its time limit of 1 hour, so goodall stopped recording at "
            "Mon 16 Nov 2026, 10:30 GMT. Start a new work block to keep recording.",
        ]
    ]
    [record] = account.work_block_records()
    assert record["end_state"] == "timed_out"
    assert record["ended_at"] == "2026-11-16T10:30:00Z"
    assert not account.marker_file().exists()


def test_a_work_block_left_idle_is_ended_and_recorded_on_the_next_poll_not_at_the_next_command(
    account: Account,
) -> None:
    # goodall-5wt: a forgotten work block waited for the next sign-in to reach the record repo.
    run_goodall(account, ["start"])
    last_heartbeat = datetime(2026, 11, 16, 17, 2, tzinfo=UTC)
    # A heartbeat is kept only while the work block is not yet idle, so the day has one every two hours.
    for hour in [11, 13, 15]:
        work_blocks.record_heartbeat(account.log_directory, datetime(2026, 11, 16, hour, 0, tzinfo=UTC))
    assert work_blocks.record_heartbeat(account.log_directory, last_heartbeat) is not None
    account.now = last_heartbeat + work_blocks.IDLE_LIMIT + timedelta(minutes=1)

    check = run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert check.notifications() == [
        [
            "Recording stopped",
            "On research. Nothing happened for more than 3 hours, so goodall stopped recording at the last activity, "
            "Mon 16 Nov 2026, 17:02 GMT.",
        ]
    ]
    [record] = account.work_block_records()
    assert record["end_state"] == "inferred"
    assert record["ended_at"] == "2026-11-16T17:02:00Z"


def test_the_poll_leaves_hook_problems_for_the_next_command_a_person_reads(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    hook_problems.record_hook_problem(
        account.log_directory, MONDAY_MORNING + timedelta(minutes=5), "UserPromptSubmit", None, "not_json"
    )
    account.now = MONDAY_MORNING + timedelta(minutes=61)

    run_goodall(account, ["check-time-limit"], helper_exit_code=0)
    status = run_goodall(account, ["status"])

    assert "could not read what Claude Code sent" in status.everything_printed


# ---------------------------------------------------------------------------
# The warning before the deadline
# ---------------------------------------------------------------------------


def test_five_minutes_before_the_deadline_the_poll_warns_once(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    first = run_goodall(account, ["check-time-limit"], helper_exit_code=0)
    account.now = MONDAY_MORNING + timedelta(minutes=56)
    second = run_goodall(account, ["check-time-limit"])

    assert first.exit_code == exit_codes.SUCCESS, first.everything_printed
    assert first.notifications() == [
        [
            "Recording stops soon",
            "On research. The work block reaches its time limit of 1 hour at Mon 16 Nov 2026, 10:30 GMT, and goodall "
            "stops recording then. To keep recording past it, choose Keep recording, or run goodall keep-recording.",
            "keep-recording",
        ]
    ]
    assert second.exit_code == exit_codes.SUCCESS, second.everything_printed
    assert second.notifications() == []
    # Still recording: the warning ends nothing.
    assert account.marker_file().exists()
    assert account.work_block_records() == []


def test_a_new_deadline_after_keeping_recording_is_warned_of_again(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    running = work_blocks.read_marker(account.log_directory)
    assert isinstance(running, work_blocks.RunningWorkBlock)
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    run_goodall(account, ["check-time-limit"], helper_exit_code=0)
    account.now = MONDAY_MORNING + timedelta(minutes=56)
    run_goodall(account, ["keep-recording"])
    account.now = MONDAY_MORNING + timedelta(minutes=116)

    check = run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    [[title, body, _button]] = check.notifications()
    assert title == "Recording stops soon"
    assert "at Mon 16 Nov 2026, 11:30 GMT" in body


def test_a_warning_that_cannot_be_shown_is_not_tried_again_every_minute(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    first = run_goodall(account, ["check-time-limit"], helper_exit_code=3)
    account.now = MONDAY_MORNING + timedelta(minutes=56)
    second = run_goodall(account, ["check-time-limit"])

    assert first.exit_code == exit_codes.SUCCESS
    assert "could not show a notification that recording stops soon" in first.everything_printed
    assert second.notifications() == []


# ---------------------------------------------------------------------------
# Otherwise, nothing
# ---------------------------------------------------------------------------


def test_well_before_the_deadline_the_poll_does_nothing(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=30)

    check = run_goodall(account, ["check-time-limit"])

    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert check.notifications() == []
    assert account.marker_file().exists()
    assert not (account.log_directory / "work-blocks" / "time-limit-warning.json").exists()


def test_with_no_work_block_the_poll_does_nothing(account: Account) -> None:
    check = run_goodall(account, ["check-time-limit"])

    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert check.notifications() == []
    assert check.runner.calls == []


def test_a_work_block_with_no_time_limit_is_never_warned_of(account: Account) -> None:
    run_goodall(account, ["start"])
    account.heartbeat_every_ten_minutes(MONDAY_MORNING + timedelta(hours=8))

    check = run_goodall(account, ["check-time-limit"])

    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert check.notifications() == []
    assert account.marker_file().exists()


# ---------------------------------------------------------------------------
# Keeping recording past the time limit (goodall keep-recording)
# ---------------------------------------------------------------------------


def keep_recording(account: Account) -> tuple[GoodallRun, dict[str, object]]:
    """Run `goodall keep-recording --json`, and return the run and its JSON document."""
    run = run_goodall(account, ["keep-recording", "--json"])
    return run, json.loads(run.standard_output)


KEEP_RECORDING_KEYS = [
    "deadline",
    "extended",
    "extended_at",
    "failures",
    "stopped_at",
    "time_limit_minutes",
    "until_stopped",
    "work_block_id",
]


def test_keep_recording_adds_the_time_limit_again_and_the_work_block_ends_at_the_new_deadline(
    account: Account,
) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    running = work_blocks.read_marker(account.log_directory)
    assert isinstance(running, work_blocks.RunningWorkBlock)
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    kept, document = keep_recording(account)
    account.heartbeat_every_ten_minutes(MONDAY_MORNING + timedelta(minutes=110))
    account.now = MONDAY_MORNING + timedelta(minutes=121)
    check = run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert sorted(document) == KEEP_RECORDING_KEYS
    assert document["extended"] is True
    assert document["work_block_id"] == running.id
    assert document["time_limit_minutes"] == 60
    assert document["deadline"] == "2026-11-16T11:30:00Z"
    assert document["extended_at"] == ["2026-11-16T10:25:00Z"]
    assert document["failures"] == []
    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    [record] = account.work_block_records()
    assert record["end_state"] == "timed_out"
    assert record["ended_at"] == "2026-11-16T11:30:00Z"
    assert record["time_limit_extended_at"] == ["2026-11-16T10:25:00Z"]


def test_keep_recording_says_when_recording_now_stops_and_how_to_stop_sooner(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    kept = run_goodall(account, ["keep-recording"])

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert "Mon 16 Nov 2026, 11:30 GMT" in kept.everything_printed
    assert "its time limit of 1 hour added again" in kept.everything_printed
    assert "goodall stop" in kept.everything_printed
    assert kept.notifications() == []


def test_keep_recording_can_be_run_again_each_time_adding_the_limit_once_more(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    keep_recording(account)
    account.now = MONDAY_MORNING + timedelta(minutes=115)

    kept, document = keep_recording(account)

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert document["deadline"] == "2026-11-16T12:30:00Z"
    assert document["extended_at"] == ["2026-11-16T10:25:00Z", "2026-11-16T11:25:00Z"]


def test_a_damaged_line_in_the_extensions_file_is_not_counted_when_keeping_recording(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    running = work_blocks.read_marker(account.log_directory)
    assert isinstance(running, work_blocks.RunningWorkBlock)
    extensions_file = work_blocks.WorkBlockFiles(account.log_directory).time_limit_extensions_file(running.id)
    extensions_file.parent.mkdir(parents=True, exist_ok=True)
    extensions_file.write_text('{"at": "not a moment"}\n{"at": "2026-11-16T10:2')
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    kept, document = keep_recording(account)

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert document["deadline"] == "2026-11-16T11:30:00Z"
    assert document["extended_at"] == ["2026-11-16T10:25:00Z"]


def test_keep_recording_after_the_deadline_ends_the_work_block_and_says_how_to_start_again(account: Account) -> None:
    # The warning's button was clicked too late: the click must not look as if it worked.
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=61)

    kept = run_goodall(account, ["keep-recording"], helper_exit_code=0)

    assert kept.exit_code == exit_codes.ERROR
    assert "reached its time limit" in kept.everything_printed
    assert "goodall start" in kept.everything_printed
    [record] = account.work_block_records()
    assert record["end_state"] == "timed_out"
    assert record["ended_at"] == "2026-11-16T10:30:00Z"
    assert "time_limit_extended_at" not in record
    assert not account.marker_file().exists()


def test_keep_recording_after_the_poll_ended_the_work_block_says_how_to_start_again(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=61)
    run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    kept, document = keep_recording(account)

    assert kept.exit_code == exit_codes.ERROR
    assert sorted(document) == KEEP_RECORDING_KEYS
    assert document["extended"] is False
    assert document["work_block_id"] is None
    assert document["stopped_at"] is None
    failures = document["failures"]
    assert isinstance(failures, list)
    assert len(failures) == 1
    assert "goodall start" in json.dumps(failures[0])
    assert len(account.work_block_records()) == 1


def test_keep_recording_with_no_work_block_fails_and_says_how_to_start_one(account: Account) -> None:
    kept = run_goodall(account, ["keep-recording"])

    assert kept.exit_code == exit_codes.ERROR
    assert "goodall start" in kept.everything_printed
    assert not (account.log_directory / "work-blocks" / "time-limit-extensions").exists()


def test_keep_recording_a_work_block_with_no_time_limit_changes_nothing_and_says_it_keeps_recording(
    account: Account,
) -> None:
    run_goodall(account, ["start"])
    running = work_blocks.read_marker(account.log_directory)
    assert isinstance(running, work_blocks.RunningWorkBlock)
    account.now = MONDAY_MORNING + timedelta(hours=3)

    kept, document = keep_recording(account)

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert document["extended"] is False
    assert document["work_block_id"] == running.id
    assert document["time_limit_minutes"] is None
    assert document["deadline"] is None
    assert document["extended_at"] == []
    assert not (account.log_directory / "work-blocks" / "time-limit-extensions").exists()
    assert "no time limit" in run_goodall(account, ["keep-recording"]).everything_printed


def test_keep_recording_inside_claude_code_is_refused_and_extends_nothing(
    account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Keeping recording is the person's renewed consent to be recorded, so an agent may not give it.
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    monkeypatch.setenv("CLAUDECODE", "1")

    kept, document = keep_recording(account)

    assert kept.exit_code == exit_codes.ERROR
    assert document["extended"] is False
    assert "Terminal app" in json.dumps(document["failures"])
    assert not (account.log_directory / "work-blocks" / "time-limit-extensions").exists()


def test_keeping_recording_counts_as_activity_so_the_work_block_is_not_then_ended_as_idle(account: Account) -> None:
    # A four-hour limit, last activity at 1 h: without a heartbeat the block would be idle at 4 h and end at 1 h.
    account.set_time_limit(240)
    run_goodall(account, ["start"])
    work_blocks.record_heartbeat(account.log_directory, MONDAY_MORNING + timedelta(hours=1))
    account.now = MONDAY_MORNING + timedelta(hours=3, minutes=55)

    kept, _ = keep_recording(account)
    account.now = MONDAY_MORNING + timedelta(hours=4, minutes=5)
    check = run_goodall(account, ["check-time-limit"])

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert account.marker_file().exists()
    assert account.work_block_records() == []


def test_keep_recording_after_the_deadline_names_in_json_the_work_block_and_when_it_stopped(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    running = work_blocks.read_marker(account.log_directory)
    assert isinstance(running, work_blocks.RunningWorkBlock)
    account.now = MONDAY_MORNING + timedelta(minutes=61)

    run = run_goodall(account, ["keep-recording", "--json"], helper_exit_code=0)
    document = json.loads(run.standard_output)

    assert run.exit_code == exit_codes.ERROR
    assert sorted(document) == KEEP_RECORDING_KEYS
    assert document["extended"] is False
    assert document["work_block_id"] == running.id
    assert document["stopped_at"] == "2026-11-16T10:30:00Z"


def test_keep_recording_a_work_block_left_idle_ends_it_at_its_last_activity_even_with_no_time_limit(
    account: Account,
) -> None:
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + work_blocks.IDLE_LIMIT + timedelta(minutes=1)

    kept = run_goodall(account, ["keep-recording", "--json"], helper_exit_code=0)
    document = json.loads(kept.standard_output)

    assert kept.exit_code == exit_codes.ERROR
    assert document["stopped_at"] == "2026-11-16T09:30:00Z"
    [record] = account.work_block_records()
    assert record["end_state"] == "inferred"


def test_an_extension_written_but_not_counted_says_so_rather_than_blaming_the_folder(
    account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    # The line lands, but reads back as a moment before the work block started (a clock set back, say).
    monkeypatch.setattr(work_blocks, "read_time_limit_extensions", lambda extensions_file, started_at: ())

    kept, document = keep_recording(account)

    assert kept.exit_code == exit_codes.ERROR
    failures = document["failures"]
    assert isinstance(failures, list)
    assert failures[0]["kind"] == "extension_not_counted"


# ---------------------------------------------------------------------------
# Keeping recording until the person stops (goodall keep-recording --until-stopped)
# ---------------------------------------------------------------------------


def test_until_stopped_removes_the_deadline_so_the_work_block_is_not_ended_at_the_time_limit(
    account: Account,
) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    kept = run_goodall(account, ["keep-recording", "--until-stopped", "--json"])
    document = json.loads(kept.standard_output)
    account.heartbeat_every_ten_minutes(MONDAY_MORNING + timedelta(minutes=170))
    account.now = MONDAY_MORNING + timedelta(minutes=175)
    check = run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert sorted(document) == KEEP_RECORDING_KEYS
    assert document["extended"] is True
    assert document["until_stopped"] is True
    assert document["deadline"] is None
    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    assert check.notifications() == []
    assert account.work_block_records() == []
    assert isinstance(work_blocks.read_marker(account.log_directory), work_blocks.RunningWorkBlock)


def test_until_stopped_is_recorded_in_the_work_block_record_when_it_ends(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    run_goodall(account, ["keep-recording", "--until-stopped"])
    account.now = MONDAY_MORNING + timedelta(minutes=100)

    stopped = run_goodall(account, ["stop"])

    assert stopped.exit_code == exit_codes.SUCCESS, stopped.everything_printed
    [record] = account.work_block_records()
    assert record["end_state"] == "clean"
    assert record["time_limit_lifted_at"] == "2026-11-16T10:25:00Z"


def test_until_stopped_still_ends_the_work_block_left_idle(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    run_goodall(account, ["keep-recording", "--until-stopped"])
    account.now = MONDAY_MORNING + timedelta(hours=5)

    check = run_goodall(account, ["check-time-limit"], helper_exit_code=0)

    assert check.exit_code == exit_codes.SUCCESS, check.everything_printed
    [record] = account.work_block_records()
    assert record["end_state"] == "inferred"


def test_until_stopped_says_recording_goes_on_until_the_person_stops_and_that_idle_still_ends_it(
    account: Account,
) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)

    kept = run_goodall(account, ["keep-recording", "--until-stopped"])

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert "until you stop it" in kept.everything_printed
    assert "goodall stop" in kept.everything_printed
    assert "no activity for 3 hours still ends by itself" in kept.everything_printed


def test_until_stopped_run_twice_notes_it_once_and_still_succeeds(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    run_goodall(account, ["keep-recording", "--until-stopped"])
    account.now = MONDAY_MORNING + timedelta(minutes=60)

    again = run_goodall(account, ["keep-recording", "--until-stopped", "--json"])

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert json.loads(again.standard_output)["until_stopped"] is True
    running = work_blocks.read_marker(account.log_directory)
    assert isinstance(running, work_blocks.RunningWorkBlock)
    assert running.time_limit_lifted_at == MONDAY_MORNING + timedelta(minutes=55)


def test_keep_recording_for_another_period_after_until_stopped_changes_nothing(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=55)
    run_goodall(account, ["keep-recording", "--until-stopped"])

    kept = run_goodall(account, ["keep-recording"])

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert "until you stop it" in kept.everything_printed


def test_until_stopped_on_a_work_block_without_a_time_limit_changes_nothing(account: Account) -> None:
    run_goodall(account, ["start"])

    kept = run_goodall(account, ["keep-recording", "--until-stopped"])

    assert kept.exit_code == exit_codes.SUCCESS, kept.everything_printed
    assert "no time limit" in kept.everything_printed
    assert not (account.log_directory / "work-blocks" / "time-limit-extensions").exists()


def test_until_stopped_after_the_deadline_does_not_extend(account: Account) -> None:
    account.set_time_limit(60)
    run_goodall(account, ["start"])
    account.now = MONDAY_MORNING + timedelta(minutes=61)

    kept = run_goodall(account, ["keep-recording", "--until-stopped"], helper_exit_code=0)

    assert kept.exit_code == exit_codes.ERROR
    assert "goodall start" in kept.everything_printed

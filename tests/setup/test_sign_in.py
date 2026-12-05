"""Outside-in tests for `goodall sign-in`, which the first-run script runs at every sign-in to every account.

The administrator install (tests/setup/test_administrator_install.py) stages an
answers file naming the eval account, a first-run script and a LaunchAgent
that runs it (ADR 0022). These tests start where that leaves off: the
staged answers file is in the isolated staging folder of tests/conftest.py,
and each test runs `goodall sign-in` through `cli.main` as launchd would,
in a pretend account whose name the test chooses. Nothing real is set up:
HOME, local settings and Claude Code's settings are temporary folders, git
runs for real only inside them, and every other program is the fake
runner's.

The terminal never asks: standard input fails the test if goodall reads
from it.
"""

import io
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from access_control_lists import script_listing
from activitywatch_simulation import DEVICE_ID, SimulatedActivityWatch
from goodall.capture.in_process_telemetry_receiver import InProcessTelemetryReceiver
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeBackgroundPrograms, FakeRunner, ScriptedAnswer
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.setup import system_places
from goodall.setup.claude_code_checks import goodall_hook_commands_by_event

EVAL_ACCOUNT_NAME = "goodall-eval"
OTHER_ACCOUNT_NAME = "goodall-someone-else"
MONDAY_MORNING = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
RECEIVER_COMMAND_START = [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"]


class NoKeyboard(io.StringIO):
    """Standard input that fails the test if goodall ever tries to read an answer from it."""

    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall tried to read from the terminal; the terminal never asks")


def answers_text(tmp_path: Path) -> str:
    return f"""schema_version = 1
account_mode = "dedicated"
eval = "new"

[new_eval]
name = "goodall-pilot"
description = "Building a product to first recurring revenue with AI agents."
workstreams = ["engineering", "research"]

[[new_eval.scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]

[contributor]
id = "ada-lovelace"
display_name = "Ada Lovelace"
main_workstream = "research"

[folders]
record_repo = "~/evals/goodall-pilot-records"
log_directory = "~/evals/goodall-pilot-logs.noindex"

[eval_account]
create = true
name = "{EVAL_ACCOUNT_NAME}"
"""


@dataclass
class Mac:
    """The pretend Mac after the administrator install, and the account that is signing in."""

    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch
    background: FakeBackgroundPrograms
    now: datetime = MONDAY_MORNING

    def sign_in_as(self, account_name: str) -> None:
        self.monkeypatch.setattr(system_places, "current_account_name", lambda: account_name)

    @property
    def home(self) -> Path:
        return Path(os.environ["HOME"])

    @property
    def log_directory(self) -> Path:
        return self.home / "evals" / "goodall-pilot-logs.noindex"

    @property
    def sign_in_log(self) -> Path:
        return self.home / "Library" / "Logs" / "goodall" / "sign-in.log"

    def marker_file(self) -> Path:
        return self.log_directory / "work-blocks" / "active-work-block.json"

    def give_git_an_identity(self) -> None:
        """Give the eval account a git identity of its own, as a person may have set one."""
        (self.home / ".gitconfig").write_text("[user]\n\tname = Ada Lovelace\n\temail = ada@example.org\n")


@pytest.fixture
def mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Mac]:
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(system_places, "ROOT_USER_ID", os.getuid())
    staging_folder = system_places.STAGING_FOLDER
    staging_folder.mkdir(parents=True)
    staged_answers = system_places.staged_answers_file()
    staged_answers.write_text(answers_text(tmp_path))
    staged_answers.chmod(0o644)
    helper = system_places.menu_bar_icon_program()
    helper.parent.mkdir(parents=True)
    helper.write_text("")
    pretend = Mac(tmp_path, monkeypatch, FakeBackgroundPrograms())
    pretend.give_git_an_identity()
    yield pretend
    pretend.background.stop_all()


@dataclass
class GoodallRun:
    exit_code: int
    output: str
    errors: str
    runner: FakeRunner

    @property
    def screen(self) -> str:
        return " ".join((self.output + "\n" + self.errors).split())

    def notifications(self) -> list[list[str]]:
        found = []
        for command in self.runner.calls:
            if command.arguments[0] == str(system_places.menu_bar_icon_program()):
                found.append(command.arguments[2:])
        return found

    def opened(self) -> list[list[str]]:
        found = []
        for command in self.runner.calls:
            if command.arguments[0] == "/usr/bin/open":
                found.append(command.arguments)
        return found


def run_goodall(mac: Mac, arguments: list[str], activitywatch: SimulatedActivityWatch | None = None) -> GoodallRun:
    """Run goodall as launchd would; with `activitywatch`, every curl, open, launchctl and pgrep reaches it."""
    runner = FakeRunner(real_programs=["git"], background=mac.background)
    script_listing(runner)
    runner.answer(["claude", "--version"], standard_output="2.3.4 (Claude Code)\n")
    runner.answer_background(RECEIVER_COMMAND_START, InProcessTelemetryReceiver)

    def works(command: Command) -> ScriptedAnswer:
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

    if activitywatch is None:
        runner.answer_with("open", works)
    else:
        activitywatch.script(runner)
    runner.answer_with("/usr/bin/open", works)
    runner.answer_with(str(system_places.menu_bar_icon_program()), works)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: mac.now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), runner)


def snapshot(folder: Path) -> dict[Path, bytes | None]:
    """Every file and folder under `folder`, with each file's bytes."""
    found: dict[Path, bytes | None] = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found[path] = path.read_bytes()
        else:
            found[path] = None
    return found


def test_in_any_other_account_sign_in_exits_having_changed_nothing(mac: Mac) -> None:
    mac.sign_in_as(OTHER_ACCOUNT_NAME)
    before = snapshot(mac.tmp_path)
    home_before = snapshot(mac.home)
    config_before = snapshot(Path(os.environ["GOODALL_CONFIG_DIR"]))

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.runner.calls == []
    assert snapshot(mac.tmp_path) == before
    assert snapshot(mac.home) == home_before
    assert snapshot(Path(os.environ["GOODALL_CONFIG_DIR"])) == config_before
    assert "not the eval account" in run.screen


def test_with_no_first_sign_in_setup_staged_sign_in_does_nothing(mac: Mac) -> None:
    system_places.staged_answers_file().unlink()
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    home_before = snapshot(mac.home)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.runner.calls == []
    assert snapshot(mac.home) == home_before


def test_the_first_sign_in_sets_up_the_eval_account_and_starts_recording_with_a_notification(mac: Mac) -> None:
    mac.sign_in_as(EVAL_ACCOUNT_NAME)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    settings = read_local_settings()
    assert isinstance(settings, LocalSettings), settings
    assert settings.account_mode == "dedicated"
    # The hooks run the goodall installed for every account, never one in a home folder.
    hooks = json.loads((Path(os.environ["CLAUDE_CONFIG_DIR"]) / "settings.json").read_text())["hooks"]
    for commands in goodall_hook_commands_by_event(hooks).values():
        assert commands[0].program == str(system_places.installed_goodall())
    assert mac.marker_file().exists()
    marker = json.loads(mac.marker_file().read_text())
    assert marker["workstream"] == "research"
    assert run.notifications() == [["Recording started", "On research, because you signed in."]]


def test_a_first_sign_in_for_an_eval_with_activitywatch_gives_it_its_own_port_and_starts_recording_with_it(
    mac: Mac,
) -> None:
    # The administrator install staged these answers before the account existed, so they
    # cannot carry ActivityWatch's identifier: the first sign-in has to find it.
    staged_answers = system_places.staged_answers_file()
    staged_answers.write_text(
        staged_answers.read_text().replace(
            'workstreams = ["engineering", "research"]\n',
            'workstreams = ["engineering", "research"]\nactivitywatch = true\n',
        )
    )
    activitywatch_folder = mac.home / "Library" / "Application Support" / "activitywatch"
    activitywatch = SimulatedActivityWatch(port=5600, answering=False, data_folder=activitywatch_folder)
    mac.sign_in_as(EVAL_ACCOUNT_NAME)

    run = run_goodall(mac, ["sign-in"], activitywatch)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    settings = read_local_settings()
    assert isinstance(settings, LocalSettings), settings
    assert settings.activitywatch_port == 5610
    assert settings.activitywatch_device_id == DEVICE_ID
    # Started once, by launchd, when onboarding loaded the LaunchAgent it wrote, on its own port;
    # the work block's start then found it answering.
    assert activitywatch.times_started_by_launchd == 1
    assert activitywatch.times_opened == 0
    assert activitywatch.running_under_launchd
    assert activitywatch.port == 5610
    assert (mac.home / "Library" / "LaunchAgents" / "io.github.lukert33.goodall.activitywatch.plist").exists()
    assert mac.marker_file().exists()
    assert run.notifications() == [["Recording started", "On research, because you signed in."]]
    assert "WARN" not in run.screen


def include_activitywatch_in_staged_answers() -> None:
    """Make the staged eval one that includes ActivityWatch, as the administrator install would have staged it."""
    staged_answers = system_places.staged_answers_file()
    staged_answers.write_text(
        staged_answers.read_text().replace(
            'workstreams = ["engineering", "research"]\n',
            'workstreams = ["engineering", "research"]\nactivitywatch = true\n',
        )
    )


def test_a_later_sign_in_gives_activitywatch_its_port_when_the_first_sign_in_could_not(mac: Mac) -> None:
    # ActivityWatch was not installed yet at the first sign-in: setup finished with a warning
    # and left the port and identifier out. The person installs it; the next sign-in finishes the job.
    include_activitywatch_in_staged_answers()
    activitywatch_folder = mac.home / "Library" / "Application Support" / "activitywatch"
    activitywatch = SimulatedActivityWatch(
        port=5600, answering=False, data_folder=activitywatch_folder, installed=False
    )
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    first = run_goodall(mac, ["sign-in"], activitywatch)
    assert first.exit_code == exit_codes.SUCCESS, first.screen
    before = read_local_settings()
    assert isinstance(before, LocalSettings), before
    assert before.activitywatch_device_id is None
    mac.now = MONDAY_MORNING + timedelta(hours=1)
    run_goodall(mac, ["stop", "--background", "sign-out"], activitywatch)
    activitywatch.set_installed(True)
    activitywatch.sign_out_and_in()
    mac.now = MONDAY_MORNING + timedelta(days=1)

    second = run_goodall(mac, ["sign-in"], activitywatch)

    assert second.exit_code == exit_codes.SUCCESS, second.screen
    settings = read_local_settings()
    assert isinstance(settings, LocalSettings), settings
    assert settings.activitywatch_port == 5610
    assert settings.activitywatch_device_id == DEVICE_ID
    assert activitywatch.port == 5610
    assert activitywatch.running_under_launchd
    assert activitywatch.competing_copies == 0
    assert mac.marker_file().exists()
    assert second.notifications() == [["Recording started", "On research, because you signed in."]]
    log = " ".join(mac.sign_in_log.read_text().split())
    assert "ActivityWatch" in log


def test_a_later_sign_in_that_still_cannot_set_up_activitywatch_starts_recording_and_tries_again_next_time(
    mac: Mac,
) -> None:
    include_activitywatch_in_staged_answers()
    activitywatch_folder = mac.home / "Library" / "Application Support" / "activitywatch"
    activitywatch = SimulatedActivityWatch(
        port=5600, answering=False, data_folder=activitywatch_folder, installed=False
    )
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"], activitywatch)
    mac.now = MONDAY_MORNING + timedelta(hours=1)
    run_goodall(mac, ["stop", "--background", "sign-out"], activitywatch)
    mac.now = MONDAY_MORNING + timedelta(days=1)

    second = run_goodall(mac, ["sign-in"], activitywatch)

    assert second.exit_code == exit_codes.SUCCESS, second.screen
    assert mac.marker_file().exists()
    assert "tries again the next time you sign in" in " ".join(second.screen.split())
    settings = read_local_settings()
    assert isinstance(settings, LocalSettings), settings
    assert settings.activitywatch_device_id is None


def test_a_later_sign_in_with_activitywatch_already_set_up_changes_nothing(mac: Mac) -> None:
    include_activitywatch_in_staged_answers()
    activitywatch_folder = mac.home / "Library" / "Application Support" / "activitywatch"
    activitywatch = SimulatedActivityWatch(port=5600, answering=False, data_folder=activitywatch_folder)
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"], activitywatch)
    mac.now = MONDAY_MORNING + timedelta(hours=1)
    run_goodall(mac, ["stop", "--background", "sign-out"], activitywatch)
    settings_file = Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"
    before = snapshot(activitywatch_folder)
    launch_agents_before = snapshot(mac.home / "Library" / "LaunchAgents")
    settings_before = settings_file.read_bytes()
    activitywatch.sign_out_and_in()
    activitywatch.launchctl_calls.clear()
    mac.now = MONDAY_MORNING + timedelta(days=1)

    second = run_goodall(mac, ["sign-in"], activitywatch)

    assert second.exit_code == exit_codes.SUCCESS, second.screen
    assert settings_file.read_bytes() == settings_before
    assert snapshot(activitywatch_folder) == before
    assert snapshot(mac.home / "Library" / "LaunchAgents") == launch_agents_before
    assert "Setting up this macOS user account" not in second.screen
    # launchd started it at sign-in, and the work block's start found it answering.
    assert activitywatch.launchctl_calls == []
    assert activitywatch.competing_copies == 0
    assert "WARN" not in second.screen


def test_a_later_sign_in_writes_the_launch_agent_in_an_eval_account_set_up_before_goodall_wrote_one(
    mac: Mac,
) -> None:
    # An eval account set up by an earlier goodall: port and identifier recorded, no LaunchAgent,
    # and ActivityWatch's own start-at-login turned on by hand, as the setup checklist then said.
    include_activitywatch_in_staged_answers()
    activitywatch_folder = mac.home / "Library" / "Application Support" / "activitywatch"
    activitywatch = SimulatedActivityWatch(port=5600, answering=False, data_folder=activitywatch_folder)
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"], activitywatch)
    mac.now = MONDAY_MORNING + timedelta(hours=1)
    run_goodall(mac, ["stop", "--background", "sign-out"], activitywatch)
    agent_file = mac.home / "Library" / "LaunchAgents" / "io.github.lukert33.goodall.activitywatch.plist"
    own_agent_file = mac.home / "Library" / "LaunchAgents" / "net.activitywatch.aw-qt.plist"
    agent_file.unlink()
    own_agent_file.write_text("ActivityWatch's own LaunchAgent, which goodall leaves alone\n")
    activitywatch.sign_out_and_in()
    mac.now = MONDAY_MORNING + timedelta(days=1)

    second = run_goodall(mac, ["sign-in"], activitywatch)

    assert second.exit_code == exit_codes.SUCCESS, second.screen
    assert agent_file.exists()
    assert own_agent_file.read_text() == "ActivityWatch's own LaunchAgent, which goodall leaves alone\n"
    # ActivityWatch's own LaunchAgent already started it, so goodall's is loaded at the next sign-in.
    assert activitywatch.competing_copies == 0
    assert "WARN" in second.screen
    assert "start at login" in second.screen.lower()
    assert mac.marker_file().exists()


def test_the_first_sign_in_says_what_it_does_at_each_step_and_shows_it_to_the_person(mac: Mac) -> None:
    mac.sign_in_as(EVAL_ACCOUNT_NAME)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    log = " ".join(mac.sign_in_log.read_text().split())
    assert "First sign-in" in log
    assert "Local settings" in log
    assert "Claude Code hooks" in log
    assert "Started a work block on research" in log
    assert run.opened() == [["/usr/bin/open", "-t", str(mac.sign_in_log)]]


def test_a_second_sign_in_repeats_no_setup_step(mac: Mac) -> None:
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    first = run_goodall(mac, ["sign-in"])
    assert first.exit_code == exit_codes.SUCCESS, first.screen
    mac.now = MONDAY_MORNING + timedelta(hours=1)
    run_goodall(mac, ["stop", "--background", "sign-out"])
    settings_file = Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"
    claude_settings = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "settings.json"
    setup_before = {settings_file: settings_file.read_bytes(), claude_settings: claude_settings.read_bytes()}
    mac.now = MONDAY_MORNING + timedelta(days=1)

    second = run_goodall(mac, ["sign-in"])

    assert second.exit_code == exit_codes.SUCCESS, second.screen
    assert "Setting up this macOS user account" not in second.screen
    for path, contents in setup_before.items():
        assert path.read_bytes() == contents
    assert second.opened() == []
    assert mac.marker_file().exists()
    assert second.notifications() == [["Recording started", "On research, because you signed in."]]


def test_a_sign_in_with_a_work_block_already_active_starts_nothing(mac: Mac) -> None:
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"])
    work_block_before = json.loads(mac.marker_file().read_text())["id"]
    mac.now = MONDAY_MORNING + timedelta(minutes=30)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert json.loads(mac.marker_file().read_text())["id"] == work_block_before
    assert run.notifications() == []
    assert "already active" in run.screen


def test_starting_a_work_block_at_sign_in_can_be_turned_off_in_local_settings(mac: Mac) -> None:
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"])
    run_goodall(mac, ["stop"])
    settings_file = Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"
    settings_file.write_text(settings_file.read_text() + "start_at_sign_in = false\n")
    mac.now = MONDAY_MORNING + timedelta(days=1)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert not mac.marker_file().exists()
    assert run.notifications() == []
    assert "start_at_sign_in" in run.screen


def test_a_sign_out_stop_after_a_sign_in_start_says_so(mac: Mac) -> None:
    # The stop half of ADR 0021's sign-in and sign-out. What triggers it at
    # sign-out is not built: it waits for the hand test (goodall-ayy.11).
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"])
    mac.now = MONDAY_MORNING + timedelta(hours=1)

    stop = run_goodall(mac, ["stop", "--background", "sign-out"])

    assert stop.exit_code == exit_codes.SUCCESS, stop.screen
    assert not mac.marker_file().exists()
    assert stop.notifications() == [["Recording stopped", "On research, because you signed out."]]


def test_first_sign_in_finishes_in_a_new_account_with_no_git_identity(mac: Mac) -> None:
    # A new eval account has no git settings at all. The record repo goodall
    # makes gets an identity of its own; the account's global settings stay untouched.
    (mac.home / ".gitconfig").unlink()
    mac.sign_in_as(EVAL_ACCOUNT_NAME)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert mac.marker_file().exists()
    record_repo = mac.home / "evals" / "goodall-pilot-records"
    author = subprocess.run(
        ["git", "log", "-1", "--format=%an <%ae>"], cwd=record_repo, capture_output=True, text=True, check=True
    )
    assert author.stdout.strip() == "Ada Lovelace <ada-lovelace@goodall.invalid>"
    assert not (mac.home / ".gitconfig").exists()


def test_first_sign_in_setup_that_fails_says_what_to_do_and_is_tried_again_at_the_next_sign_in(mac: Mac) -> None:
    # A record repo folder that already holds files is refused, so setup stops.
    in_the_way = mac.home / "evals" / "goodall-pilot-records" / "notes.txt"
    in_the_way.parent.mkdir(parents=True)
    in_the_way.write_text("Someone's notes.\n")
    mac.sign_in_as(EVAL_ACCOUNT_NAME)

    failed = run_goodall(mac, ["sign-in"])

    assert failed.exit_code == exit_codes.ERROR
    assert not mac.marker_file().exists()
    log = " ".join(mac.sign_in_log.read_text().split())
    assert "already holds files" in log
    assert "next time you sign in" in log
    assert failed.opened() == [["/usr/bin/open", "-t", str(mac.sign_in_log)]]

    in_the_way.unlink()
    retried = run_goodall(mac, ["sign-in"])

    assert retried.exit_code == exit_codes.SUCCESS, retried.screen
    assert mac.marker_file().exists()


def test_a_staged_answers_file_another_account_could_change_is_not_used(mac: Mac) -> None:
    system_places.staged_answers_file().chmod(0o666)
    mac.sign_in_as(EVAL_ACCOUNT_NAME)

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.ERROR
    assert isinstance(read_local_settings(), list)
    assert not mac.marker_file().exists()
    assert "administrator" in run.screen


def test_a_start_at_sign_in_setting_that_is_not_true_or_false_is_refused_with_a_correct_line(mac: Mac) -> None:
    mac.sign_in_as(EVAL_ACCOUNT_NAME)
    run_goodall(mac, ["sign-in"])
    run_goodall(mac, ["stop"])
    settings_file = Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"
    settings_file.write_text(settings_file.read_text() + 'start_at_sign_in = "no"\n')

    run = run_goodall(mac, ["sign-in"])

    assert run.exit_code == exit_codes.ERROR
    assert not mac.marker_file().exists()
    assert "start_at_sign_in = false" in run.screen

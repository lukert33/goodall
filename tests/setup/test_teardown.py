"""Outside-in tests for `goodall teardown`: remove what goodall installed or added, never the records.

Each test sets an account up the way a person would, with `goodall onboard
--answers`, and then runs `goodall teardown` through `cli.main`, with a
captured terminal, the fake runner and a clock the test sets. Nothing is
written outside tmp_path: the conftest fixtures point HOME,
GOODALL_CONFIG_DIR, CLAUDE_CONFIG_DIR and every place the administrator
install uses (goodall.setup.system_places) at empty temporary folders. Every
privileged command exists only as arguments handed to the fake runner,
whose pretend `sudo` does to those folders what the real command would do
to the Mac, so a test can look at the result. No test runs real `sudo`,
`launchctl`, `pgrep` or `pkill`.

git runs for real, because what the record repo holds afterwards is what
these tests verify.

The terminal never asks: standard input fails the test if goodall reads
from it.
"""

import io
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import records
from goodall.capture.claude_telemetry_settings import telemetry_environment
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome, OutputMode
from goodall.core.terminal import Terminal
from goodall.setup import system_places, teardown
from goodall.surfaces import menu_bar_icon

GOODALL_PROGRAM = "/Users/ada/.local/bin/goodall"
REFERENCE = "op://goodall-eval/anthropic-research/credential"
ONBOARDED_AT = datetime(2026, 11, 27, 9, 0, 0, tzinfo=UTC)
NOW = datetime(2026, 11, 30, 17, 0, 0, tzinfo=UTC)
SUDO = "/usr/bin/sudo"
GROUPS_COMMAND = ["/usr/bin/id", "-Gn"]
PGREP = "/usr/bin/pgrep"
PKILL = "/usr/bin/pkill"
LAUNCHCTL = "/bin/launchctl"

# What the person had in Claude Code's settings and Antigravity's hooks file
# before goodall: teardown must leave exactly this behind.
CLAUDE_SETTINGS_BEFORE: dict[str, object] = {
    "model": "opus",
    "permissions": {"allow": ["Bash(npm test)"]},
    "hooks": {
        "Stop": [{"hooks": [{"type": "command", "command": "afplay /System/Library/Sounds/Glass.aiff"}]}],
        "PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "npx prettier --write"}]}],
    },
}
ANTIGRAVITY_HOOKS_BEFORE: dict[str, object] = {
    "formatter": {"PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "npx prettier"}]}]},
}


class NoKeyboard(io.StringIO):
    """Standard input that fails the test if goodall ever tries to read an answer from it."""

    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall tried to read from the terminal; the terminal never asks")


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give git a name and email in the temporary home folder, as a person may have done in their own account."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    home = Path(os.environ["HOME"])
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    (home / ".gitconfig").write_text("[user]\n\tname = Ada Lovelace\n\temail = ada@example.org\n")


@pytest.fixture(autouse=True)
def files_made_by_this_test_count_as_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test cannot make a file owned by root, so the files it makes stand for root's."""
    monkeypatch.setattr(system_places, "ROOT_USER_ID", os.getuid())


def claude_settings_file() -> Path:
    return Path(os.environ["CLAUDE_CONFIG_DIR"]) / "settings.json"


def antigravity_hooks_file() -> Path:
    return Path(os.environ["HOME"]) / ".gemini" / "config" / "hooks.json"


def config_folder() -> Path:
    return Path(os.environ["GOODALL_CONFIG_DIR"])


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
record_repo = "{tmp_path / "evals" / "goodall-pilot-records"}"
log_directory = "{tmp_path / "evals" / "goodall-pilot-logs.noindex"}"

[secrets]
manager = "1password"

[secrets.references]
ANTHROPIC_API_KEY_RESEARCH = "{REFERENCE}"

[claude_code]
goodall_program = "{GOODALL_PROGRAM}"
"""


@dataclass(frozen=True)
class EvalAccount:
    """The folders of an account `goodall onboard` set up, all inside tmp_path."""

    record_repo: Path
    log_directory: Path


def write_json(path: Path, document: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n")


def onboard_this_account(tmp_path: Path) -> EvalAccount:
    """Set this account up as a person would: their own settings first, then goodall onboard, then a first sign-in."""
    write_json(claude_settings_file(), CLAUDE_SETTINGS_BEFORE)
    write_json(antigravity_hooks_file(), ANTIGRAVITY_HOOKS_BEFORE)
    answers_file = tmp_path / "answers.toml"
    answers_file.write_text(answers_text(tmp_path))
    terminal = Terminal(io.StringIO(), io.StringIO(), standard_input=NoKeyboard())
    exit_code = cli.main(
        ["onboard", "--answers", str(answers_file)], terminal=terminal, runner=FakeRunner(), clock=lambda: ONBOARDED_AT
    )
    assert exit_code == exit_codes.SUCCESS
    # What `goodall sign-in` notes once first sign-in setup has finished.
    (config_folder() / "first-sign-in-done").write_text("First sign-in setup finished.\n")
    return EvalAccount(
        record_repo=tmp_path / "evals" / "goodall-pilot-records",
        log_directory=tmp_path / "evals" / "goodall-pilot-logs.noindex",
    )


def stage_administrator_install() -> list[Path]:
    """Pretend the administrator install staged first sign-in setup and put goodall on every account's PATH."""
    system_places.STAGING_FOLDER.mkdir(parents=True)
    staged = [
        (system_places.staged_answers_file(), '[eval_account]\nname = "goodall-eval"\n'),
        (system_places.first_run_script(), system_places.first_run_script_text()),
        (system_places.first_run_agent_file(), system_places.first_run_agent_text()),
        (system_places.menu_bar_icon_agent_file(), system_places.menu_bar_icon_agent_text()),
        (system_places.paths_entry_file(), system_places.paths_entry_text()),
    ]
    paths = []
    for path, text in staged:
        path.write_text(text)
        path.chmod(0o644)
        paths.append(path)
    return paths


def install_goodall_and_the_menu_bar_icon() -> tuple[Path, Path]:
    """Pretend an administrator installed goodall for every account, and the menu bar icon in Applications."""
    goodall = system_places.installed_goodall()
    goodall.parent.mkdir(parents=True)
    goodall.write_text("#!/bin/sh\n")
    goodall.chmod(0o755)
    program = system_places.menu_bar_icon_program()
    program.parent.mkdir(parents=True)
    program.write_text("")
    return system_places.GOODALL_INSTALL_FOLDER, menu_bar_icon.APPLICATIONS_FOLDER / menu_bar_icon.APPLICATION_NAME


@dataclass
class Mac:
    """The pretend Mac: what `id`, `pgrep` and `launchctl` say, and what its pretend `sudo` does."""

    groups: str = "staff everyone"
    icon_running: bool = False
    icon_started_at_sign_in: bool = False
    activitywatch_agent_loaded: bool = False
    update_check_agent_loaded: bool = False
    update_check_bootout_fails: bool = False
    activitywatch_bootout_fails: bool = False
    failing_path: Path | None = None

    def runner(self) -> FakeRunner:
        runner = FakeRunner()
        runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
        runner.answer_background(
            [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
            lambda: PretendProgram(ready_line='{"port": 4318}'),
        )
        runner.answer(GROUPS_COMMAND, standard_output=self.groups + "\n")
        runner.answer_with(PGREP, self.pretend_pgrep)
        runner.answer_with(PKILL, self.pretend_pkill)
        runner.answer_with(LAUNCHCTL, self.pretend_launchctl)
        runner.answer_with(SUDO, self.pretend_sudo)
        return runner

    def pretend_pgrep(self, command: Command) -> ScriptedAnswer:
        assert command.arguments[1:4] == ["-U", str(os.getuid()), "-f"], command.as_typed
        assert command.arguments[4] == str(system_places.menu_bar_icon_program()), command.as_typed
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0 if self.icon_running else 1)

    def pretend_pkill(self, command: Command) -> ScriptedAnswer:
        assert command.arguments[1:] == ["-U", str(os.getuid()), "-f", str(system_places.menu_bar_icon_program())]
        assert self.icon_running and not self.icon_started_at_sign_in
        self.icon_running = False
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)

    def pretend_launchctl(self, command: Command) -> ScriptedAnswer:
        activitywatch_service = f"gui/{os.getuid()}/{system_places.ACTIVITYWATCH_LABEL}"
        if command.arguments[1:] == ["print", activitywatch_service]:
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0 if self.activitywatch_agent_loaded else 113)
        if command.arguments[1:] == ["bootout", activitywatch_service]:
            assert self.activitywatch_agent_loaded
            if self.activitywatch_bootout_fails:
                return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=5, standard_error="Boot-out failed: 5")
            self.activitywatch_agent_loaded = False
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        update_check_service = f"gui/{os.getuid()}/{system_places.UPDATE_CHECK_LABEL}"
        if command.arguments[1:] == ["print", update_check_service]:
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0 if self.update_check_agent_loaded else 113)
        if command.arguments[1:] == ["bootout", update_check_service]:
            assert self.update_check_agent_loaded
            if self.update_check_bootout_fails:
                return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=5, standard_error="Boot-out failed: 5")
            self.update_check_agent_loaded = False
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        service = f"gui/{os.getuid()}/{system_places.MENU_BAR_ICON_LABEL}"
        if command.arguments[1:] == ["print", service]:
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0 if self.icon_started_at_sign_in else 113)
        if command.arguments[1:] == ["bootout", service]:
            assert self.icon_started_at_sign_in
            self.icon_started_at_sign_in = False
            self.icon_running = False
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        raise AssertionError(f"The test's pretend launchctl does not know {command.as_typed}")

    def pretend_sudo(self, command: Command) -> ScriptedAnswer:
        """Do to the isolated folders what the real privileged command would do to the Mac."""
        arguments = command.arguments[1:]
        target = Path(arguments[-1])
        if target == self.failing_path:
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=1)
        if arguments[:2] == ["/bin/rm", "-f"]:
            target.unlink(missing_ok=True)
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[:2] == ["/bin/rm", "-rf"]:
            shutil.rmtree(target, ignore_errors=True)
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[0] == "/bin/rmdir":
            target.rmdir()
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        raise AssertionError(f"The test's pretend sudo does not know {command.as_typed}")


ADMINISTRATOR = "staff everyone admin"


@dataclass
class GoodallRun:
    exit_code: int
    output: str
    errors: str
    runner: FakeRunner = field(repr=False)

    @property
    def screen(self) -> str:
        """Both streams, with each run of spaces and line breaks made one space, for phrase checks."""
        return " ".join((self.output + "\n" + self.errors).split())

    @property
    def privileged_commands(self) -> list[Command]:
        found = []
        for command in self.runner.calls:
            if command.arguments[0] == SUDO:
                found.append(command)
        return found

    def ran(self, program: str) -> list[list[str]]:
        found = []
        for command in self.runner.calls:
            if command.arguments[0] == program:
                found.append(command.arguments)
        return found


def run_goodall(arguments: list[str], mac: Mac | None = None, now: datetime = NOW) -> GoodallRun:
    if mac is None:
        mac = Mac()
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    runner = mac.runner()
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), runner)


def git(folder: Path, *arguments: str) -> str:
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=folder, env=environment, capture_output=True, text=True, check=True
    )
    return completed.stdout


def every_file_under(folder: Path) -> dict[str, bytes]:
    """Every file under `folder` and its bytes, by path relative to `folder`, leaving out git's own folder."""
    found: dict[str, bytes] = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if relative.parts[0] == ".git" or not path.is_file():
            continue
        found[str(relative)] = path.read_bytes()
    return found


def teardown_records(record_repo: Path) -> list[Path]:
    return sorted((record_repo / "teardowns").glob("*.json"))


# ---------------------------------------------------------------------------
# Without the flag: the plan only


def test_teardown_without_the_flag_shows_what_it_would_remove_and_changes_nothing(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    settings_before = claude_settings_file().read_bytes()
    antigravity_before = antigravity_hooks_file().read_bytes()
    config_before = every_file_under(config_folder())
    commits_before = git(eval_account.record_repo, "rev-list", "--all")

    run = run_goodall(["teardown"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "Nothing has been removed" in run.screen
    for path in [
        claude_settings_file(),
        antigravity_hooks_file(),
        config_folder() / "local-settings.toml",
        config_folder() / ".env",
        config_folder() / "first-sign-in-done",
    ]:
        assert str(path) in run.screen
    assert "goodall teardown --remove-setup" in run.screen
    assert claude_settings_file().read_bytes() == settings_before
    assert antigravity_hooks_file().read_bytes() == antigravity_before
    assert every_file_under(config_folder()) == config_before
    assert git(eval_account.record_repo, "rev-list", "--all") == commits_before


def test_the_plan_says_the_records_are_kept_and_lists_what_stays_by_hand(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)

    run = run_goodall(["teardown"])

    assert str(eval_account.record_repo) in run.screen
    assert str(eval_account.log_directory) in run.screen
    assert "never removes" in run.screen
    # The account steps goodall does not do: each named, none done.
    assert "export" in run.screen
    assert "Revoke" in run.screen
    assert "ANTHROPIC_API_KEY_RESEARCH" in run.screen
    assert REFERENCE not in run.screen
    assert "Delete the eval account" in run.screen


# ---------------------------------------------------------------------------
# With the flag: in the account it runs in


def test_teardown_removes_goodalls_hooks_and_leaves_every_other_setting_as_it_was(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    assert json.loads(claude_settings_file().read_text()) != CLAUDE_SETTINGS_BEFORE

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert json.loads(claude_settings_file().read_text()) == CLAUDE_SETTINGS_BEFORE
    assert json.loads(antigravity_hooks_file().read_text()) == ANTIGRAVITY_HOOKS_BEFORE


def test_teardown_removes_local_settings_the_env_file_and_the_first_sign_in_marker(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert not (config_folder() / "local-settings.toml").exists()
    assert not (config_folder() / ".env").exists()
    assert not (config_folder() / "first-sign-in-done").exists()


def test_teardown_never_touches_the_record_repo_or_the_log_directory_but_adds_its_own_record(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    records_before = every_file_under(eval_account.record_repo)
    logs_before = every_file_under(eval_account.log_directory)

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    records_after = every_file_under(eval_account.record_repo)
    [teardown_record] = teardown_records(eval_account.record_repo)
    del records_after[str(teardown_record.relative_to(eval_account.record_repo))]
    assert records_after == records_before
    assert every_file_under(eval_account.log_directory) == logs_before
    assert str(eval_account.record_repo) in run.screen
    assert str(eval_account.log_directory) in run.screen


def test_teardown_commits_a_record_of_what_it_removed_and_when(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    [record_file] = teardown_records(eval_account.record_repo)
    parsed = records.parse_teardown(record_file.read_text())
    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.contributor_id == "ada-lovelace"
    assert parsed.record.removed_at == NOW
    assert parsed.record.removed == (
        "claude_code_hooks",
        "antigravity_hooks",
        "first_sign_in_marker",
        "env_file",
        "local_settings",
    )
    assert parsed.record.left_in_place == ()
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert "teardown" in git(eval_account.record_repo, "log", "-1", "--format=%s")
    assert str(record_file) in run.screen


def test_teardown_run_again_says_there_is_nothing_to_remove(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    first = run_goodall(["teardown", "--remove-setup"])
    assert first.exit_code == exit_codes.SUCCESS, first.screen

    again = run_goodall(["teardown", "--remove-setup"])

    assert again.exit_code == exit_codes.SUCCESS, again.screen
    assert "Nothing to remove" in again.screen
    assert len(teardown_records(eval_account.record_repo)) == 1


def test_teardown_in_an_account_goodall_never_set_up_has_nothing_to_remove() -> None:
    run = run_goodall(["teardown"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "Nothing to remove" in run.screen


def test_teardown_stops_the_active_work_block_first_so_nothing_is_left_recording(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    started_at = NOW - timedelta(minutes=30)
    start = run_goodall(["start"], now=started_at)
    assert start.exit_code == exit_codes.SUCCESS, start.screen

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    [work_block_file] = sorted((eval_account.record_repo / "work-blocks").glob("*.json"))
    work_block = records.parse_work_block_record(work_block_file.read_text()).record
    assert work_block is not None
    assert work_block.end_state == "clean"
    assert work_block.ended_at == NOW
    assert not (eval_account.log_directory / "work-blocks" / "active-work-block.json").exists()
    assert not (config_folder() / "local-settings.toml").exists()


def test_the_plan_says_it_would_stop_the_active_work_block_and_stops_nothing(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    run_goodall(["start"], now=NOW - timedelta(minutes=30))

    run = run_goodall(["teardown"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "goodall stop" in run.screen
    assert list((eval_account.record_repo / "work-blocks").glob("*.json")) == []


def test_teardown_quits_a_menu_bar_icon_started_at_sign_in_through_launchd(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    mac = Mac(icon_running=True, icon_started_at_sign_in=True)

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert [LAUNCHCTL, "bootout", f"gui/{os.getuid()}/{system_places.MENU_BAR_ICON_LABEL}"] in run.ran(LAUNCHCTL)
    assert run.ran(PKILL) == []
    assert not mac.icon_running


def test_teardown_quits_a_menu_bar_icon_that_goodall_start_opened(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    mac = Mac(icon_running=True)

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert len(run.ran(PKILL)) == 1
    assert not mac.icon_running


def test_the_plan_names_the_command_that_would_quit_the_menu_bar_icon_and_runs_it_not(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    mac = Mac(icon_running=True, icon_started_at_sign_in=True)

    run = run_goodall(["teardown"], mac)

    assert f"launchctl bootout gui/{os.getuid()}/{system_places.MENU_BAR_ICON_LABEL}" in run.screen
    assert mac.icon_running


def write_activitywatch_launch_agent() -> Path:
    """The per-account LaunchAgent onboarding writes for ActivityWatch (goodall-ayy.14), as a file to remove."""
    agent_file = system_places.activitywatch_agent_file()
    agent_file.parent.mkdir(parents=True, exist_ok=True)
    agent_file.write_text("<plist/>\n")
    return agent_file


def test_teardown_unloads_and_removes_goodalls_activitywatch_launch_agent_and_keeps_activitywatchs_data(
    tmp_path: Path,
) -> None:
    onboard_this_account(tmp_path)
    agent_file = write_activitywatch_launch_agent()
    activitywatch_data = Path.home() / "Library" / "Application Support" / "activitywatch" / "aw-server" / "device_id"
    activitywatch_data.parent.mkdir(parents=True, exist_ok=True)
    activitywatch_data.write_text("8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f")
    mac = Mac(activitywatch_agent_loaded=True)

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert [LAUNCHCTL, "bootout", f"gui/{os.getuid()}/{system_places.ACTIVITYWATCH_LABEL}"] in run.ran(LAUNCHCTL)
    assert not mac.activitywatch_agent_loaded
    assert not agent_file.exists()
    assert activitywatch_data.exists()


def test_teardown_removes_an_activitywatch_launch_agent_launchd_has_not_loaded_without_unloading_it(
    tmp_path: Path,
) -> None:
    onboard_this_account(tmp_path)
    agent_file = write_activitywatch_launch_agent()

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert [LAUNCHCTL, "bootout", f"gui/{os.getuid()}/{system_places.ACTIVITYWATCH_LABEL}"] not in run.ran(LAUNCHCTL)
    assert not agent_file.exists()


def test_the_plan_names_the_activitywatch_launch_agent_and_removes_nothing(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    agent_file = write_activitywatch_launch_agent()
    mac = Mac(activitywatch_agent_loaded=True)

    run = run_goodall(["teardown"], mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert str(agent_file) in run.screen
    assert f"launchctl bootout gui/{os.getuid()}/{system_places.ACTIVITYWATCH_LABEL}" in run.screen
    assert agent_file.exists()
    assert mac.activitywatch_agent_loaded


def test_teardown_refuses_a_claude_settings_file_it_cannot_read_before_changing_anything(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    claude_settings_file().write_text("{ not json")

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.ERROR
    assert str(claude_settings_file()) in run.screen
    assert (config_folder() / "local-settings.toml").exists()
    assert json.loads(antigravity_hooks_file().read_text()) != ANTIGRAVITY_HOOKS_BEFORE


def test_teardown_carries_on_when_the_record_repo_is_already_gone(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    shutil.rmtree(eval_account.record_repo)

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "record repo" in run.screen
    assert str(eval_account.record_repo) in run.screen
    assert not (config_folder() / "local-settings.toml").exists()
    assert json.loads(claude_settings_file().read_text()) == CLAUDE_SETTINGS_BEFORE


# ---------------------------------------------------------------------------
# What the administrator install put on the Mac


def test_in_a_standard_account_teardown_leaves_the_administrator_installs_files_and_says_who_can_remove_them(
    tmp_path: Path,
) -> None:
    onboard_this_account(tmp_path)
    staged = stage_administrator_install()

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.privileged_commands == []
    for path in staged:
        assert path.exists()
    assert "administrator account" in run.screen
    assert str(system_places.first_run_agent_file()) in run.screen
    [record_file] = teardown_records(tmp_path / "evals" / "goodall-pilot-records")
    record = records.parse_teardown(record_file.read_text()).record
    assert record is not None
    assert "first_run_agent" in record.left_in_place


def test_teardown_keeps_the_first_sign_in_marker_while_first_sign_in_setup_is_still_staged(tmp_path: Path) -> None:
    # Without the marker, the eval account's next sign-in would set goodall up again from the staged answers.
    onboard_this_account(tmp_path)
    stage_administrator_install()

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert (config_folder() / "first-sign-in-done").exists()
    assert not (config_folder() / "local-settings.toml").exists()
    [record_file] = teardown_records(tmp_path / "evals" / "goodall-pilot-records")
    record = records.parse_teardown(record_file.read_text()).record
    assert record is not None
    assert "first_sign_in_marker" in record.left_in_place

    # Once an administrator has removed what the install staged, teardown in the account removes the marker too.
    shutil.rmtree(system_places.STAGING_FOLDER)
    again = run_goodall(["teardown", "--remove-setup"])
    assert again.exit_code == exit_codes.SUCCESS, again.screen
    assert not (config_folder() / "first-sign-in-done").exists()


def test_from_an_administrator_account_teardown_removes_what_the_install_staged_with_sudo(tmp_path: Path) -> None:
    staged = stage_administrator_install()
    installed_goodall, application = install_goodall_and_the_menu_bar_icon()

    run = run_goodall(["teardown", "--remove-setup"], Mac(groups=ADMINISTRATOR))

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    for path in staged:
        assert not path.exists(), path
    assert not system_places.STAGING_FOLDER.exists()
    # goodall itself and the menu bar icon stay unless the administrator asks.
    assert installed_goodall.exists()
    assert application.exists()
    assert "--include-installed-goodall" in run.screen
    for command in run.privileged_commands:
        assert command.output == OutputMode.HAND_OVER, command.as_typed
    removed_paths = []
    for command in run.privileged_commands:
        removed_paths.append(command.arguments[-1])
    assert removed_paths == [
        str(system_places.first_run_agent_file()),
        str(system_places.menu_bar_icon_agent_file()),
        str(system_places.paths_entry_file()),
        str(system_places.staged_answers_file()),
        str(system_places.first_run_script()),
        str(system_places.STAGING_FOLDER),
    ]


def test_the_administrator_plan_shows_every_sudo_command_and_runs_none(tmp_path: Path) -> None:
    staged = stage_administrator_install()

    run = run_goodall(["teardown"], Mac(groups=ADMINISTRATOR))

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.privileged_commands == []
    assert f"sudo /bin/rm -f {system_places.first_run_agent_file()}" in run.screen
    for path in staged:
        assert path.exists()


def test_teardown_removes_goodall_itself_and_the_menu_bar_icon_only_when_asked(tmp_path: Path) -> None:
    stage_administrator_install()
    installed_goodall, application = install_goodall_and_the_menu_bar_icon()

    run = run_goodall(["teardown", "--remove-setup", "--include-installed-goodall"], Mac(groups=ADMINISTRATOR))

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert not installed_goodall.exists()
    assert not application.exists()
    last_two = []
    for command in run.privileged_commands[-2:]:
        last_two.append(command.arguments[1:])
    assert last_two == [["/bin/rm", "-rf", str(installed_goodall)], ["/bin/rm", "-rf", str(application)]]


def test_teardown_leaves_a_staging_folder_holding_files_goodall_did_not_put_there(tmp_path: Path) -> None:
    stage_administrator_install()
    stranger = system_places.STAGING_FOLDER / "notes.txt"
    stranger.write_text("not goodall's\n")

    run = run_goodall(["teardown", "--remove-setup"], Mac(groups=ADMINISTRATOR))

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert stranger.exists()
    assert not system_places.first_run_script().exists()
    assert str(system_places.STAGING_FOLDER) in run.errors


def test_a_privileged_command_that_fails_stops_teardown_and_says_to_run_it_again(tmp_path: Path) -> None:
    stage_administrator_install()
    mac = Mac(groups=ADMINISTRATOR, failing_path=system_places.paths_entry_file())

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.ERROR
    assert not system_places.first_run_agent_file().exists()
    assert system_places.paths_entry_file().exists()
    assert system_places.first_run_script().exists()
    assert "again" in run.errors

    mac.failing_path = None
    again = run_goodall(["teardown", "--remove-setup"], mac)
    assert again.exit_code == exit_codes.SUCCESS, again.screen
    assert not system_places.STAGING_FOLDER.exists()


# ---------------------------------------------------------------------------
# --json


def test_teardown_json_has_the_same_keys_for_a_plan_and_a_removal(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)

    plan = run_goodall(["teardown", "--json"])
    removal = run_goodall(["teardown", "--remove-setup", "--json"])

    plan_document = json.loads(plan.output)
    removal_document = json.loads(removal.output)
    assert sorted(plan_document) == sorted(removal_document)
    assert sorted(plan_document) == [
        "account_steps",
        "by_hand",
        "changes",
        "confirm_command",
        "failures",
        "kept",
        "left_in_place",
        "outcome",
        "plan_only",
        "record",
        "warnings",
    ]
    assert plan_document["plan_only"] is True
    assert plan_document["outcome"] == "planned"
    assert plan_document["record"] is None
    assert removal_document["outcome"] == "removed"
    change_ids = []
    for change in removal_document["changes"]:
        assert change["done"] is True
        change_ids.append(change["id"])
    assert change_ids == [
        "update_check_agent",
        "claude_code_hooks",
        "antigravity_hooks",
        "first_sign_in_marker",
        "env_file",
        "local_settings",
    ]
    assert removal_document["record"]["committed"] is True


# ---------------------------------------------------------------------------
# Taking goodall's hooks out of Claude Code's settings, piece by piece


def test_a_hook_sharing_a_matcher_group_with_goodalls_stays_when_goodalls_goes() -> None:
    other_hook = {"type": "command", "command": "npx prettier --write"}
    goodall_hook = {"type": "command", "command": "/opt/old/goodall hook PostToolUse"}
    write_json(
        claude_settings_file(),
        {"hooks": {"PostToolUse": [{"matcher": "*", "hooks": [other_hook, goodall_hook]}]}},
    )

    removal = teardown.plan_claude_code_hooks()

    assert isinstance(removal, teardown.Removal)
    [step] = removal.steps
    assert isinstance(step, teardown.WriteFile)
    assert json.loads(step.text) == {"hooks": {"PostToolUse": [{"matcher": "*", "hooks": [other_hook]}]}}


def test_teardown_removes_the_telemetry_environment_goodall_wrote_and_keeps_the_persons_own() -> None:
    env = {"SOME_SETTING": "kept", **telemetry_environment(), "OTEL_LOGS_EXPORTER": "console"}
    write_json(claude_settings_file(), {"env": env, "model": "opus"})

    removal = teardown.plan_claude_code_hooks()

    assert isinstance(removal, teardown.Removal)
    [step] = removal.steps
    assert isinstance(step, teardown.WriteFile)
    # OTEL_LOGS_EXPORTER no longer holds goodall's value, so it is the person's now.
    assert json.loads(step.text) == {"env": {"SOME_SETTING": "kept", "OTEL_LOGS_EXPORTER": "console"}, "model": "opus"}


def test_settings_with_no_goodall_hook_need_no_removal() -> None:
    write_json(claude_settings_file(), CLAUDE_SETTINGS_BEFORE)

    assert teardown.plan_claude_code_hooks() is None


def test_once_goodalls_hooks_were_the_only_ones_the_hooks_table_goes_with_them() -> None:
    write_json(
        claude_settings_file(),
        {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "goodall hook Stop"}]}]}},
    )

    removal = teardown.plan_claude_code_hooks()

    assert isinstance(removal, teardown.Removal)
    [step] = removal.steps
    assert isinstance(step, teardown.WriteFile)
    assert json.loads(step.text) == {"model": "opus"}


def test_teardown_removes_the_hooks_off_file_and_says_so_but_leaves_it_out_of_the_record(tmp_path: Path) -> None:
    # A later goodall onboard must not start with goodall's hooks turned off (goodall-wpiq).
    eval_account = onboard_this_account(tmp_path)
    hooks_off = config_folder() / "hooks-off"
    hooks_off.touch()

    plan = run_goodall(["teardown"])
    assert hooks_off.exists()
    assert "Hooks-off file" in plan.screen
    assert "turns goodall's hooks off" in " ".join(plan.screen.split())

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert not hooks_off.exists()
    # Goodall did not install it: the switch is not one of the teardown record's items.
    [record_file] = teardown_records(eval_account.record_repo)
    parsed = records.parse_teardown(record_file.read_text())
    assert parsed.record is not None
    assert "hooks_off_file" not in parsed.record.removed


def test_teardown_that_stops_names_the_step_with_its_product_names_capitalized(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    write_activitywatch_launch_agent()
    mac = Mac(activitywatch_agent_loaded=True, activitywatch_bootout_fails=True)

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.ERROR
    errors = " ".join(run.errors.split())
    assert "Teardown stopped at ActivityWatch LaunchAgent" in errors
    assert "activitywatch launchagent" not in errors


# ---------------------------------------------------------------------------
# The daily update check's LaunchAgent (goodall-oxkk.5)


def test_teardown_unloads_and_removes_the_update_check_launch_agent_and_its_last_answer(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    agent_file = system_places.update_check_agent_file()
    assert agent_file.exists()
    answer_file = config_folder() / "update-check.json"
    answer_file.write_text('{"schema_version": 1}\n')
    mac = Mac(update_check_agent_loaded=True)

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert [LAUNCHCTL, "bootout", f"gui/{os.getuid()}/{system_places.UPDATE_CHECK_LABEL}"] in run.ran(LAUNCHCTL)
    assert not mac.update_check_agent_loaded
    assert not agent_file.exists()
    assert not answer_file.exists()
    # Nothing else was in goodall's settings folder, so it goes too.
    assert not config_folder().exists()


def test_teardown_removes_the_update_page_so_the_settings_folder_can_go(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    page_file = config_folder() / "update-page.html"
    page_file.write_text("<html></html>\n")

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert not page_file.exists()
    assert not config_folder().exists()


def test_teardown_removes_an_update_check_launch_agent_launchd_has_not_loaded_without_unloading_it(
    tmp_path: Path,
) -> None:
    onboard_this_account(tmp_path)

    run = run_goodall(["teardown", "--remove-setup"])

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert [LAUNCHCTL, "bootout", f"gui/{os.getuid()}/{system_places.UPDATE_CHECK_LABEL}"] not in run.ran(LAUNCHCTL)
    assert not system_places.update_check_agent_file().exists()


def test_the_plan_names_the_update_check_launch_agent_and_removes_nothing(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    agent_file = system_places.update_check_agent_file()
    mac = Mac(update_check_agent_loaded=True)

    run = run_goodall(["teardown"], mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "Update check LaunchAgent" in run.screen
    assert str(agent_file) in run.screen
    assert f"launchctl bootout gui/{os.getuid()}/{system_places.UPDATE_CHECK_LABEL}" in run.screen
    assert agent_file.exists()
    assert mac.update_check_agent_loaded


def test_teardown_that_cannot_unload_the_update_check_launch_agent_keeps_it_and_says_to_run_it_again(
    tmp_path: Path,
) -> None:
    onboard_this_account(tmp_path)
    agent_file = system_places.update_check_agent_file()
    mac = Mac(update_check_agent_loaded=True, update_check_bootout_fails=True)

    run = run_goodall(["teardown", "--remove-setup"], mac)

    assert run.exit_code == exit_codes.ERROR
    # The file stays, so the next run finds the LaunchAgent and unloads it again.
    assert agent_file.exists()
    assert mac.update_check_agent_loaded
    assert "update check launchagent" in run.errors.lower()
    assert "again" in run.errors

    mac.update_check_bootout_fails = False
    again = run_goodall(["teardown", "--remove-setup"], mac)
    assert again.exit_code == exit_codes.SUCCESS, again.screen
    assert not agent_file.exists()
    assert not mac.update_check_agent_loaded

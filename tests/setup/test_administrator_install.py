"""Outside-in tests for the administrator install: `goodall onboard --answers` with `[eval_account] create = true`.

Run in an administrator account, the answers file asks goodall to create
the eval account and stage its first sign-in setup (ADR 0022). Each test
drives goodall through `cli.main` with the fake runner. No real account is
created and nothing is written outside tmp_path: every privileged command
exists only as arguments handed to the fake runner, whose pretend `sudo`
does to the isolated folders of tests/conftest.py what the real command
would do to the Mac, so a test can look at the result.

The terminal never asks: standard input fails the test if goodall reads
from it.
"""

import io
import json
import os
import plistlib
import shutil
import stat
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from access_control_lists import script_listing
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome, OutputMode
from goodall.core.terminal import Terminal
from goodall.setup import every_account_install, system_places
from goodall.setup.administrator_install import plan_changes
from goodall.setup.answers_file import read_answers_file
from goodall.surfaces import menu_bar_icon

NOW = datetime(2026, 11, 27, 9, 30, 0, tzinfo=UTC)
EVAL_ACCOUNT_NAME = "goodall-eval"
ADMINISTRATOR_ACCOUNT_NAME = "goodall-administrator"
SUDO = "/usr/bin/sudo"
SYSADMINCTL = "/usr/sbin/sysadminctl"
INSTALL = "/usr/bin/install"
ENV = "/usr/bin/env"
REMOVE = "/bin/rm"
COPY = "/bin/cp"
ACCOUNT_LIST_COMMAND = ["/usr/bin/dscl", ".", "-list", "/Users"]
GROUPS_COMMAND = ["/usr/bin/id", "-Gn"]

# Accounts every Mac has, and one other person's, by made-up name.
OTHER_ACCOUNTS = "_www\ndaemon\nnobody\nroot\ngoodall-someone-else\n"


class NoKeyboard(io.StringIO):
    """Standard input that fails the test if goodall ever tries to read an answer from it."""

    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall tried to read from the terminal; the terminal never asks")


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give git a name and email in the temporary home folder, for the tests that onboard this account."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    home = Path(os.environ["HOME"])
    (home / ".gitconfig").write_text("[user]\n\tname = Ada Lovelace\n\temail = ada@example.org\n")


@pytest.fixture(autouse=True)
def administrator_account(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as a made-up administrator account, so no real account name reaches a command line here."""
    monkeypatch.setattr(system_places, "current_account_name", lambda: ADMINISTRATOR_ACCOUNT_NAME)


@pytest.fixture(autouse=True)
def files_made_by_this_test_count_as_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test cannot make a file owned by root, so the files it makes stand for root's."""
    monkeypatch.setattr(system_places, "ROOT_USER_ID", os.getuid())


def answers_text(tmp_path: Path, eval_account: str) -> str:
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

[claude_code]
goodall_program = "{system_places.installed_goodall()}"
{eval_account}"""


CREATE_EVAL_ACCOUNT = f"""
[eval_account]
create = true
name = "{EVAL_ACCOUNT_NAME}"
"""


def write_answers(tmp_path: Path, eval_account: str = CREATE_EVAL_ACCOUNT) -> Path:
    answers_file = tmp_path / "answers.toml"
    answers_file.write_text(answers_text(tmp_path, eval_account))
    return answers_file


def install_goodall_for_every_account() -> Path:
    """Pretend an administrator installed goodall where every account can run it."""
    goodall = system_places.installed_goodall()
    goodall.parent.mkdir(parents=True)
    goodall.write_text("#!/bin/sh\n")
    goodall.chmod(0o755)
    return goodall


def install_menu_bar_icon() -> None:
    """Pretend the menu bar icon's helper is in the Applications folder."""
    program = system_places.menu_bar_icon_program()
    program.parent.mkdir(parents=True)
    program.write_text("")


@dataclass
class Mac:
    """The pretend Mac: what its accounts and the administrator's terminal look like to the fake runner."""

    accounts: str = OTHER_ACCOUNTS
    groups: str = "staff everyone admin"
    failing_program: str | None = None
    # False for a pretend uv that finishes without an error and installs nothing.
    uv_leaves_goodall: bool = True
    screen: io.StringIO = field(default_factory=io.StringIO)
    # What the screen said when the first privileged command ran.
    screen_before_first_privileged_command: str | None = None
    # What the screen said when each privileged command ran, in order, beside the program it ran.
    screens_at_privileged_commands: list[tuple[str, str]] = field(default_factory=list)

    def runner(self) -> FakeRunner:
        runner = FakeRunner()
        script_listing(runner)
        runner.answer(GROUPS_COMMAND, standard_output=self.groups + "\n")
        runner.answer(ACCOUNT_LIST_COMMAND, standard_output=self.accounts)
        runner.answer_with(SUDO, self.pretend_sudo)
        return runner

    def pretend_sudo(self, command: Command) -> ScriptedAnswer:
        """Do to the isolated folders what the real privileged command would do to the Mac."""
        if self.screen_before_first_privileged_command is None:
            self.screen_before_first_privileged_command = self.screen.getvalue()
        arguments = command.arguments[1:]
        self.screens_at_privileged_commands.append((arguments[0], " ".join(self.screen.getvalue().split())))
        if arguments[0] == self.failing_program:
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=1)
        if arguments[0] == SYSADMINCTL:
            name = arguments[arguments.index("-addUser") + 1]
            (system_places.USERS_FOLDER / name).mkdir()
            self.accounts += name + "\n"
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[0] == INSTALL and "-d" in arguments:
            folder = Path(arguments[-1])
            folder.mkdir(parents=True, exist_ok=True)
            folder.chmod(int(arguments[arguments.index("-m") + 1], 8))
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[0] == INSTALL:
            source, destination = Path(arguments[-2]), Path(arguments[-1])
            shutil.copyfile(source, destination)
            destination.chmod(int(arguments[arguments.index("-m") + 1], 8))
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[0] == ENV and "tool" in arguments:
            # uv installing goodall for every account: what matters to goodall is its command, owned by root.
            if self.uv_leaves_goodall:
                install_goodall_for_every_account()
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[0] == REMOVE:
            shutil.rmtree(arguments[-1], ignore_errors=True)
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        if arguments[0] == COPY:
            shutil.copytree(arguments[-2], arguments[-1])
            return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)
        raise AssertionError(f"The test's pretend sudo does not know {command.as_typed}")


@dataclass
class GoodallRun:
    exit_code: int
    output: str
    errors: str
    runner: FakeRunner

    @property
    def privileged_commands(self) -> list[Command]:
        found = []
        for command in self.runner.calls:
            if command.arguments[0] == SUDO:
                found.append(command)
        return found

    @property
    def screen(self) -> str:
        return " ".join((self.output + self.errors).split())


def run_goodall(arguments: list[str], mac: Mac | None = None) -> GoodallRun:
    if mac is None:
        mac = Mac()
    mac.screen = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(mac.screen, standard_error, standard_input=NoKeyboard())
    runner = mac.runner()
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    return GoodallRun(exit_code, mac.screen.getvalue(), standard_error.getvalue(), runner)


@pytest.fixture
def ready_mac() -> Mac:
    """A Mac where an administrator has installed goodall and the menu bar icon for every account."""
    install_goodall_for_every_account()
    install_menu_bar_icon()
    return Mac()


def staged_files() -> list[Path]:
    return [
        system_places.staged_answers_file(),
        system_places.first_run_script(),
        system_places.first_run_agent_file(),
        system_places.menu_bar_icon_agent_file(),
        system_places.paths_entry_file(),
    ]


def permissions(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_the_administrator_install_creates_a_standard_eval_account_with_sysadminctl(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    account_creations = []
    for command in run.privileged_commands:
        if command.arguments[1] == SYSADMINCTL:
            account_creations.append(command.arguments)
    assert account_creations == [
        [
            SUDO,
            SYSADMINCTL,
            "-addUser",
            EVAL_ACCOUNT_NAME,
            "-password",
            "-",
            "-adminUser",
            ADMINISTRATOR_ACCOUNT_NAME,
            "-adminPassword",
            "-",
        ]
    ]
    # A standard account: sysadminctl makes an administrator only when asked with -admin.
    assert "-admin" not in account_creations[0]
    assert (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).is_dir()


def test_no_password_ever_appears_on_a_command_line_and_every_privileged_command_gets_the_terminal(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.privileged_commands != []
    for command in run.privileged_commands:
        assert command.output == OutputMode.HAND_OVER, command.as_typed
        for position, argument in enumerate(command.arguments):
            if argument.lower().endswith("password"):
                # "-" makes sysadminctl ask for the password itself.
                assert command.arguments[position + 1] == "-", command.as_typed


def test_the_install_stages_first_sign_in_setup_where_only_root_can_change_it(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert system_places.staged_answers_file().read_bytes() == answers_file.read_bytes()
    assert permissions(system_places.staged_answers_file()) == 0o644
    script = system_places.first_run_script()
    assert permissions(script) == 0o755
    assert f'exec "{system_places.installed_goodall()}" sign-in' in script.read_text()

    first_run_agent = plistlib.loads(system_places.first_run_agent_file().read_bytes())
    assert first_run_agent["ProgramArguments"] == [str(script)]
    assert first_run_agent["RunAtLoad"] is True
    icon_agent = plistlib.loads(system_places.menu_bar_icon_agent_file().read_bytes())
    assert icon_agent["ProgramArguments"] == [str(system_places.menu_bar_icon_program())]
    assert icon_agent["EnvironmentVariables"] == {"GOODALL_COMMAND": str(system_places.installed_goodall())}
    assert icon_agent["KeepAlive"] == {"SuccessfulExit": False}
    for agent_file in [system_places.first_run_agent_file(), system_places.menu_bar_icon_agent_file()]:
        assert permissions(agent_file) == 0o644

    # Every staged file is installed owned by root, in root's group.
    for command in run.privileged_commands:
        if command.arguments[1] == INSTALL:
            assert command.arguments[2:7] in [["-o", "root", "-g", "wheel", "-m"], ["-d", "-o", "root", "-g", "wheel"]]


def test_the_staged_answers_are_the_text_that_was_checked_not_a_second_reading_of_the_file(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)
    checked_text = answers_file.read_text(encoding="utf-8")
    answers = read_answers_file(answers_file)
    assert not isinstance(answers, list), answers
    # The file changes after it was checked and before the plan is made.
    answers_file.write_text(checked_text + '\n[claude_code]\nunchecked = "text"\n', encoding="utf-8")
    source_folder = tmp_path / "source"
    source_folder.mkdir()

    plan_changes(FakeRunner(), answers, source_folder, account_exists=False)

    staged_copy = source_folder / system_places.staged_answers_file().name
    assert staged_copy.read_text(encoding="utf-8") == checked_text


def test_the_install_puts_goodall_on_every_accounts_path_before_creating_the_account(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    paths_entry = system_places.paths_entry_file()
    assert paths_entry.name == "goodall"
    assert paths_entry.parent == system_places.PATHS_FOLDER
    assert paths_entry.read_text() == f"{system_places.installed_goodall().parent}\n"
    assert permissions(paths_entry) == 0o644
    install_commands = []
    for command in run.privileged_commands:
        if str(paths_entry) in command.arguments:
            install_commands.append(command.arguments)
    assert len(install_commands) == 1
    assert install_commands[0][:7] == [SUDO, INSTALL, "-o", "root", "-g", "wheel", "-m"]
    assert install_commands[0][7] == "0644"
    assert install_commands[0][-1] == str(paths_entry)
    # The account is created last, so it is the final privileged command.
    assert run.privileged_commands[-1].arguments[1] == SYSADMINCTL
    assert install_commands[0] in [command.arguments for command in run.privileged_commands[:-1]]


def test_nothing_is_ever_staged_in_the_folder_every_account_can_write(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    for command in run.privileged_commands:
        assert "/Users/Shared" not in command.as_typed


def test_every_planned_change_and_command_is_shown_before_the_first_privileged_command(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    shown_first = ready_mac.screen_before_first_privileged_command
    assert shown_first is not None
    for command in run.privileged_commands:
        assert command.as_typed in shown_first
    assert "Goodall sees neither" in " ".join(shown_first.split())


def test_the_plan_shows_every_privileged_command_and_runs_none(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.privileged_commands == []
    assert f"{SUDO} {SYSADMINCTL} -addUser {EVAL_ACCOUNT_NAME}" in run.output
    assert "Nothing was changed" in run.screen
    for staged_file in staged_files():
        assert not staged_file.exists()
    assert not (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).exists()


def test_the_plan_says_the_install_is_untried_and_the_done_message_does_not(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    plan_run = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], ready_mac)
    applied_run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert "not yet been tried on a real Mac" in " ".join(plan_run.screen.split())
    assert "Done." in applied_run.screen
    done_words = applied_run.screen[applied_run.screen.index("Done.") :]
    assert "real Mac" not in done_words


def test_an_existing_account_name_is_refused_with_a_next_step_and_nothing_is_run(
    tmp_path: Path, ready_mac: Mac
) -> None:
    ready_mac.accounts += EVAL_ACCOUNT_NAME + "\n"
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "already has an account" in run.screen
    assert "[eval_account] name" in run.screen
    for staged_file in staged_files():
        assert not staged_file.exists()


def test_a_home_folder_left_by_a_deleted_account_of_that_name_is_refused_too(tmp_path: Path, ready_mac: Mac) -> None:
    (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).mkdir()
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert str(system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME) in run.screen


def test_declining_to_create_an_eval_account_creates_nothing_and_stages_nothing(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path, eval_account="\n[eval_account]\ncreate = false\n")

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    # Declining means this account is set up as answered, as without the table.
    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert run.privileged_commands == []
    assert list(system_places.USERS_FOLDER.iterdir()) == []
    for staged_file in staged_files():
        assert not staged_file.exists()


def test_a_standard_account_is_told_to_run_the_install_from_an_administrator_account(
    tmp_path: Path, ready_mac: Mac
) -> None:
    ready_mac.groups = "staff everyone"
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "administrator account" in run.screen


def test_goodall_installed_where_others_can_change_it_is_refused(tmp_path: Path, ready_mac: Mac) -> None:
    system_places.installed_goodall().chmod(0o777)
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "can be changed" in run.screen


def test_goodall_in_a_folder_others_can_change_is_refused(tmp_path: Path, ready_mac: Mac) -> None:
    """The file itself is root's alone, but an account that can write its folder could replace it."""
    system_places.installed_goodall().parent.chmod(0o777)
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "replace" in run.screen


def test_a_privileged_command_that_fails_stops_the_install_and_says_how_to_go_on(
    tmp_path: Path, ready_mac: Mac
) -> None:
    ready_mac.failing_program = INSTALL
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert len(run.privileged_commands) == 1
    for staged_file in staged_files():
        assert not staged_file.exists()
    assert not (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).exists()
    assert "Stopped" in run.screen
    assert "again" in run.screen


def test_when_creating_the_account_fails_running_again_creates_it(tmp_path: Path, ready_mac: Mac) -> None:
    # For example a mistyped password: the staged files are in place, the account is not.
    ready_mac.failing_program = SYSADMINCTL
    answers_file = write_answers(tmp_path)
    failed_run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)
    assert failed_run.exit_code == exit_codes.ERROR
    ready_mac.failing_program = None

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert len(run.privileged_commands) == 1
    assert run.privileged_commands[0].arguments[1] == SYSADMINCTL
    assert (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).is_dir()


def test_running_the_install_again_changes_nothing_and_runs_no_privileged_command(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)
    first_run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)
    assert first_run.exit_code == exit_codes.SUCCESS, first_run.screen

    second_run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert second_run.exit_code == exit_codes.SUCCESS, second_run.screen
    assert second_run.privileged_commands == []
    assert "Nothing to change" in second_run.screen


def test_hooks_that_would_run_a_goodall_other_than_the_one_for_every_account_are_refused(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)
    answers_file.write_text(
        answers_file.read_text().replace(str(system_places.installed_goodall()), "/Users/ada/.local/bin/goodall")
    )

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "[claude_code] goodall_program" in run.screen
    assert str(system_places.installed_goodall()) in run.screen


def test_the_install_as_json_lists_each_change_with_its_command(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan", "--json"], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    document = json.loads(run.output)
    assert document["outcome"] == "planned"
    ids = []
    for change in document["changes"]:
        ids.append(change["id"])
        assert change["done"] is False
        if change["id"] in ["goodall_for_every_account", "menu_bar_icon_application"]:
            # Already installed on this Mac, so there is nothing to run for them.
            assert change["action"] == "unchanged"
            assert change["commands"] == []
        else:
            assert change["action"] == "create"
            assert change["commands"] != []
    # The account comes last, so a failed creation can be run again (goodall.setup.administrator_install).
    assert ids == [
        "goodall_for_every_account",
        "menu_bar_icon_application",
        "staging_folder",
        "staged_answers",
        "first_run_script",
        "first_run_agent",
        "menu_bar_icon_agent",
        "paths_entry",
        "eval_account",
    ]


# The ActivityWatch step (goodall-ayy.21). When the answers say the eval
# includes ActivityWatch and it is not in the Applications folder, the
# install has Homebrew install it: `brew install --cask activitywatch`,
# shown in the plan with every other command and run first, without `sudo`.
# Without Homebrew it warns, with where to download ActivityWatch, and goes
# on. The pretend `brew` puts a made-up ActivityWatch in the isolated
# Applications folder, so no real Homebrew runs and nothing is downloaded.

BREW_INSTALL = ["install", "--cask", "activitywatch"]


def write_answers_with_activitywatch(tmp_path: Path) -> Path:
    """The usual answers, for an eval that includes ActivityWatch."""
    text = answers_text(tmp_path, CREATE_EVAL_ACCOUNT)
    workstreams_line = 'workstreams = ["engineering", "research"]\n'
    text = text.replace(workstreams_line, workstreams_line + "activitywatch = true\n")
    assert "activitywatch = true" in text
    answers_file = tmp_path / "answers.toml"
    answers_file.write_text(text)
    return answers_file


def put_activitywatch_in_applications(version: str = system_places.ACTIVITYWATCH_TESTED_VERSION) -> None:
    """Pretend ActivityWatch is in the Applications folder, saying it is `version`."""
    program = system_places.activitywatch_program()
    program.parent.mkdir(parents=True)
    program.write_text("")
    with system_places.activitywatch_information_file().open("wb") as information_file:
        plistlib.dump({"CFBundleShortVersionString": version}, information_file)


def install_homebrew() -> Path:
    """Pretend Homebrew is on this Mac, and return where its `brew` is."""
    brew = system_places.HOMEBREW_PROGRAMS[0]
    brew.parent.mkdir(parents=True)
    brew.write_text("#!/bin/sh\n")
    brew.chmod(0o755)
    return brew


class MacWithHomebrew(Mac):
    """A pretend Mac whose `brew install --cask activitywatch` puts ActivityWatch in the Applications folder."""

    brew_exit_code = 0
    brew_installs_version: str | None = system_places.ACTIVITYWATCH_TESTED_VERSION
    staged_when_brew_ran: list[Path] | None = None

    def runner(self) -> FakeRunner:
        runner = super().runner()
        runner.answer_with(str(system_places.HOMEBREW_PROGRAMS[0]), self.pretend_brew)
        return runner

    def pretend_brew(self, command: Command) -> ScriptedAnswer:
        assert command.arguments[1:] == BREW_INSTALL, command.as_typed
        self.staged_when_brew_ran = []
        for staged_file in staged_files():
            if staged_file.exists():
                self.staged_when_brew_ran.append(staged_file)
        if self.brew_exit_code == 0 and self.brew_installs_version is not None:
            put_activitywatch_in_applications(self.brew_installs_version)
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=self.brew_exit_code)


@pytest.fixture
def mac_with_homebrew() -> MacWithHomebrew:
    """A Mac ready for the administrator install, with Homebrew and without ActivityWatch."""
    install_goodall_for_every_account()
    install_menu_bar_icon()
    install_homebrew()
    return MacWithHomebrew()


@pytest.fixture
def mac_without_homebrew() -> Mac:
    """A Mac ready for the administrator install, with neither Homebrew nor ActivityWatch."""
    install_goodall_for_every_account()
    install_menu_bar_icon()
    return Mac()


def brew_commands(runner: FakeRunner) -> list[Command]:
    found = []
    for command in runner.calls:
        if command.arguments[0] == str(system_places.HOMEBREW_PROGRAMS[0]):
            found.append(command)
    return found


def test_an_eval_with_activitywatch_has_homebrew_install_it_before_anything_is_staged(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    commands = brew_commands(run.runner)
    assert len(commands) == 1
    assert commands[0].arguments == [str(system_places.HOMEBREW_PROGRAMS[0]), *BREW_INSTALL]
    # Homebrew prints its progress and may ask for a password itself, so it gets the terminal.
    assert commands[0].output == OutputMode.HAND_OVER
    # First, so a Homebrew that fails leaves nothing staged and no account made.
    assert mac_with_homebrew.staged_when_brew_ran == []
    assert system_places.activitywatch_program().is_file()
    assert (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).is_dir()


def test_homebrew_is_never_run_with_sudo(tmp_path: Path, mac_with_homebrew: MacWithHomebrew) -> None:
    # Homebrew refuses to run as root.
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    for command in run.privileged_commands:
        assert "brew" not in command.as_typed
    assert brew_commands(run.runner)[0].arguments[0] != SUDO


def test_the_homebrew_command_is_shown_before_it_runs_and_the_plan_runs_none(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], mac_with_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert brew_commands(run.runner) == []
    assert f"{system_places.HOMEBREW_PROGRAMS[0]} install --cask activitywatch" in run.output
    assert "downloads" in run.screen
    assert not system_places.activitywatch_program().exists()


def test_an_activitywatch_already_in_applications_is_left_alone(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    put_activitywatch_in_applications()
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--json"], mac_with_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert brew_commands(run.runner) == []
    document = json.loads(run.output)
    # After goodall and the menu bar icon, which this Mac also has already.
    activitywatch_change = document["changes"][2]
    assert activitywatch_change["id"] == "activitywatch_application"
    assert activitywatch_change["action"] == "unchanged"
    assert activitywatch_change["commands"] == []
    assert document["warnings"] == []


def test_an_eval_without_activitywatch_plans_nothing_about_it(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    answers_file = tmp_path / "answers.toml"
    answers_file.write_text(answers_text(tmp_path, CREATE_EVAL_ACCOUNT))

    run = run_goodall(["onboard", "--answers", str(answers_file), "--json"], mac_with_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert brew_commands(run.runner) == []
    for change in json.loads(run.output)["changes"]:
        assert change["id"] != "activitywatch_application"


def test_without_homebrew_the_install_goes_on_and_warns_where_to_download_activitywatch(
    tmp_path: Path, mac_without_homebrew: Mac
) -> None:
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_without_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "WARN" in run.errors
    assert "Homebrew is not on this Mac" in run.screen
    assert system_places.ACTIVITYWATCH_DOWNLOADS_ADDRESS in run.screen
    # goodall does not install Homebrew, and the rest of the install is still made.
    assert not system_places.activitywatch_program().exists()
    assert (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).is_dir()


def test_without_homebrew_the_warning_is_in_the_json_and_no_change_is_planned_for_activitywatch(
    tmp_path: Path, mac_without_homebrew: Mac
) -> None:
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan", "--json"], mac_without_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    document = json.loads(run.output)
    kinds = []
    for warning in document["warnings"]:
        kinds.append(warning["kind"])
    assert kinds == ["activitywatch_not_installed_and_no_homebrew"]
    for change in document["changes"]:
        assert change["id"] != "activitywatch_application"


def test_a_homebrew_that_fails_stops_the_install_before_anything_is_staged_and_says_how_to_go_on(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    mac_with_homebrew.brew_exit_code = 1
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    for staged_file in staged_files():
        assert not staged_file.exists()
    assert not (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).exists()
    assert "ActivityWatch was not installed" in run.screen
    # The way round a Homebrew that keeps failing: install it by hand, and the same command goes on.
    assert system_places.ACTIVITYWATCH_DOWNLOADS_ADDRESS in run.screen
    assert "again" in run.screen


def test_a_homebrew_that_succeeds_and_leaves_no_activitywatch_stops_the_install(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    mac_with_homebrew.brew_installs_version = None
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert str(system_places.activitywatch_program()) in run.screen


def test_a_version_goodall_was_not_tested_with_is_a_warning_naming_both_versions(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    mac_with_homebrew.brew_installs_version = "0.15.0"
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "WARN" in run.errors
    assert "0.15.0" in run.screen
    assert system_places.ACTIVITYWATCH_TESTED_VERSION in run.screen
    assert (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).is_dir()


def test_an_untested_version_already_installed_is_warned_about_in_the_plan(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    put_activitywatch_in_applications("0.13.2")
    answers_file = write_answers_with_activitywatch(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan", "--json"], mac_with_homebrew)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    document = json.loads(run.output)
    assert len(document["warnings"]) == 1
    assert document["warnings"][0]["kind"] == "activitywatch_version_not_tested"
    assert "0.13.2" in document["warnings"][0]["what_happened"]


def test_running_again_after_homebrew_installed_it_runs_homebrew_no_second_time(
    tmp_path: Path, mac_with_homebrew: MacWithHomebrew
) -> None:
    answers_file = write_answers_with_activitywatch(tmp_path)
    run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    again = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_homebrew)

    assert again.exit_code == exit_codes.SUCCESS, again.screen
    assert brew_commands(again.runner) == []
    assert again.privileged_commands == []


# Installing goodall for every account (goodall-ayy.22). A person following
# the README has only a goodall of their own, from `uv tool install`, and the
# clone it came from. The administrator install then starts by installing
# goodall where every account can run it and by building the menu bar icon
# and copying it to the Applications folder, shown in the plan with every
# other command. The pretend uv and the pretend build script do to the
# isolated folders what the real ones do to the Mac; nothing is downloaded
# or compiled.

UV_VERSION_NEW_ENOUGH = "uv 0.13.4 (abc123 2026-01-01)\n"
COMMAND_LINE_TOOLS_COMMAND = ["/usr/bin/xcode-select", "-p"]


def make_clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A made-up clone of goodall, which goodall is told it was installed from."""
    clone = tmp_path / "goodall-clone"
    (clone / "menu-bar-icon").mkdir(parents=True)
    (clone / "pyproject.toml").write_text('[project]\nname = "goodall"\n')
    (clone / "menu-bar-icon" / "build.sh").write_text("#!/bin/bash\n")
    monkeypatch.setattr(every_account_install, "folder_goodall_was_installed_from", lambda: clone)
    return clone


@dataclass
class MacWithOnlyAClone(Mac):
    """A pretend Mac as the README leaves it: uv, Apple's Command Line Tools, and a clone of goodall."""

    clone: Path = Path()
    uv_installed: bool = True
    uv_version: str = UV_VERSION_NEW_ENOUGH
    command_line_tools_installed: bool = True
    build_exit_code: int = 0

    def runner(self) -> FakeRunner:
        runner = super().runner()
        if self.uv_installed:
            runner.installed_programs.append("uv")
            runner.answer([str(self.uv_program()), "--version"], standard_output=self.uv_version)
        if self.command_line_tools_installed:
            runner.answer(COMMAND_LINE_TOOLS_COMMAND, standard_output="/Library/Developer/CommandLineTools\n")
        else:
            runner.answer(COMMAND_LINE_TOOLS_COMMAND, exit_code=2)
        runner.answer_with(str(self.build_script()), self.pretend_build)
        return runner

    def uv_program(self) -> Path:
        found = FakeRunner(installed_programs=["uv"]).find_program("uv")
        assert found is not None
        return found

    def build_script(self) -> Path:
        return self.clone / "menu-bar-icon" / "build.sh"

    def pretend_build(self, command: Command) -> ScriptedAnswer:
        """Put a made-up goodall.app in the folder the build script is told to build into."""
        if self.build_exit_code == 0:
            program = Path(command.arguments[1]) / "goodall.app" / "Contents" / "MacOS" / "goodall-menu-bar-icon"
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_text("")
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=self.build_exit_code)


@pytest.fixture
def mac_with_only_a_clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MacWithOnlyAClone:
    return MacWithOnlyAClone(clone=make_clone(tmp_path, monkeypatch))


def commands_that_ran(run: GoodallRun, program: str) -> list[Command]:
    """Every command, with sudo or without, whose program is `program`."""
    found = []
    for command in run.runner.calls:
        arguments = command.arguments
        if arguments[0] == SUDO:
            arguments = arguments[1:]
        if arguments[0] == program:
            found.append(command)
    return found


def test_from_a_goodall_of_ones_own_the_install_installs_goodall_for_every_account_first(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    install_folder = system_places.GOODALL_INSTALL_FOLDER
    assert run.privileged_commands[0].arguments == [
        SUDO,
        ENV,
        f"UV_TOOL_DIR={install_folder / 'tools'}",
        f"UV_TOOL_BIN_DIR={install_folder / 'bin'}",
        f"UV_PYTHON_INSTALL_DIR={install_folder / 'python'}",
        str(mac_with_only_a_clone.uv_program()),
        "tool",
        "install",
        "--managed-python",
        "--reinstall",
        str(mac_with_only_a_clone.clone),
    ]
    assert system_places.installed_goodall().is_file()
    # Then the rest of the install, as on a Mac where goodall was already there.
    for staged_file in staged_files():
        assert staged_file.is_file(), staged_file
    assert (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).is_dir()


def test_the_menu_bar_icon_is_built_as_this_account_and_copied_to_applications_with_sudo(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    clone = mac_with_only_a_clone.clone
    build_folder = clone / "menu-bar-icon" / "build"
    application = menu_bar_icon.APPLICATIONS_FOLDER / "goodall.app"
    # Run without sudo: nothing compiled is ever made by root inside the clone. (With sudo, the program
    # run would be sudo, which the pretend sudo refuses for a build script.)
    builds = commands_that_ran(run, str(mac_with_only_a_clone.build_script()))
    assert [build.arguments for build in builds] == [[str(clone / "menu-bar-icon" / "build.sh"), str(build_folder)]]
    assert builds[0].output == OutputMode.HAND_OVER
    assert [copy.arguments for copy in commands_that_ran(run, COPY)] == [
        [SUDO, COPY, "-R", str(build_folder / "goodall.app"), str(application)]
    ]
    assert menu_bar_icon.installed_helper() == application


def test_the_commands_that_install_goodall_are_shown_before_the_first_runs_and_the_plan_runs_none(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    answers_file = write_answers(tmp_path)

    planned = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], mac_with_only_a_clone)

    assert planned.exit_code == exit_codes.SUCCESS, planned.screen
    assert planned.privileged_commands == []
    assert commands_that_ran(planned, str(mac_with_only_a_clone.build_script())) == []
    assert not system_places.installed_goodall().exists()
    assert "tool install --managed-python --reinstall" in planned.screen
    assert "menu-bar-icon/build.sh" in planned.screen

    applied = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    shown_first = mac_with_only_a_clone.screen_before_first_privileged_command
    assert shown_first is not None
    shown_first = " ".join(shown_first.split())
    assert "tool install --managed-python --reinstall" in shown_first
    assert "menu-bar-icon/build.sh" in shown_first
    assert applied.exit_code == exit_codes.SUCCESS, applied.screen


def test_the_plan_says_that_installing_goodall_uses_the_network(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], mac_with_only_a_clone)

    assert "uv downloads" in run.screen


def test_a_goodall_already_installed_for_every_account_is_left_alone_and_only_the_icon_is_installed(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    install_goodall_for_every_account()
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert commands_that_ran(run, ENV) == []
    assert len(commands_that_ran(run, COPY)) == 1


def test_running_again_after_goodall_was_installed_installs_it_no_second_time(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    answers_file = write_answers(tmp_path)
    first_run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)
    assert first_run.exit_code == exit_codes.SUCCESS, first_run.screen

    second_run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert second_run.exit_code == exit_codes.SUCCESS, second_run.screen
    assert second_run.privileged_commands == []
    assert commands_that_ran(second_run, str(mac_with_only_a_clone.build_script())) == []
    assert "Nothing to change" in second_run.screen


def test_a_goodall_that_cannot_tell_where_it_was_installed_from_is_refused_with_the_install_commands(
    tmp_path: Path,
) -> None:
    # No clone: tests/conftest.py has goodall find none.
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--json"])

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    document = json.loads(run.output)
    assert document["outcome"] == "rejected"
    assert [failure["kind"] for failure in document["failures"]] == ["goodall_clone_not_found"]
    assert "uv tool install --reinstall ./goodall" in document["failures"][0]["what_to_do_next"]


def test_a_mac_without_the_menu_bar_icon_and_without_a_clone_is_refused_because_it_is_the_recording_indicator(
    tmp_path: Path,
) -> None:
    install_goodall_for_every_account()
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)])

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert str(menu_bar_icon.APPLICATIONS_FOLDER / "goodall.app") in run.screen


def test_without_uv_the_install_is_refused_before_anything_runs(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    mac_with_only_a_clone.uv_installed = False
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--json"], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert [failure["kind"] for failure in json.loads(run.output)["failures"]] == ["uv_not_found"]


def test_a_uv_older_than_goodall_needs_is_refused_naming_both_versions(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    mac_with_only_a_clone.uv_version = "uv 0.9.30 (abc123 2025-01-01)\n"
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "0.9.30" in run.screen
    assert "0.13.4" in run.screen


def test_a_newer_uv_is_compared_part_by_part_as_numbers(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    # As text, "0.100.0" sorts before "0.13.4".
    mac_with_only_a_clone.uv_version = "uv 0.100.0\n"
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.SUCCESS, run.screen


def test_without_apples_command_line_tools_the_install_is_refused_with_the_command_that_installs_them(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    mac_with_only_a_clone.command_line_tools_installed = False
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.ERROR
    assert run.privileged_commands == []
    assert "xcode-select --install" in run.screen


def test_a_uv_that_fails_stops_the_install_before_anything_is_staged(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    mac_with_only_a_clone.failing_program = ENV
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.ERROR
    assert len(run.privileged_commands) == 1
    for staged_file in staged_files():
        assert not staged_file.exists(), staged_file
    assert not (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).exists()
    assert "run the same goodall onboard command again" in run.screen


def test_a_uv_that_succeeds_and_leaves_no_goodall_stops_the_install(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    mac_with_only_a_clone.uv_leaves_goodall = False
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--json"], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.output)
    assert document["outcome"] == "stopped"
    assert [failure["kind"] for failure in document["failures"]] == ["goodall_install_left_nothing"]
    assert not (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).exists()


def test_a_build_that_fails_stops_the_install_with_goodall_installed_and_no_account(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    mac_with_only_a_clone.build_exit_code = 1
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.ERROR
    assert system_places.installed_goodall().is_file()
    assert menu_bar_icon.installed_helper() is None
    assert not (system_places.USERS_FOLDER / EVAL_ACCOUNT_NAME).exists()
    assert "Stopped after 1 changes" in run.screen


def test_goodall_reads_the_clone_from_the_record_uv_leaves_of_where_it_was_installed_from(tmp_path: Path) -> None:
    clone = tmp_path / "a clone"
    (clone / "menu-bar-icon").mkdir(parents=True)
    (clone / "pyproject.toml").write_text("")
    (clone / "menu-bar-icon" / "build.sh").write_text("")
    record = json.dumps({"url": clone.as_uri(), "dir_info": {}})

    assert every_account_install.clone_named_by(record) == clone


def test_a_record_that_names_no_clone_of_goodall_gives_none(tmp_path: Path) -> None:
    empty_folder = tmp_path / "not-a-clone"
    empty_folder.mkdir()

    assert every_account_install.clone_named_by(None) is None
    assert every_account_install.clone_named_by("not json") is None
    assert every_account_install.clone_named_by(json.dumps({"url": "https://example.org/goodall.whl"})) is None
    assert every_account_install.clone_named_by(json.dumps({"url": empty_folder.as_uri()})) is None


def test_before_the_first_command_the_screen_says_nothing_has_changed_yet_and_how_to_stop(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert ready_mac.screen_before_first_privileged_command is not None
    before = " ".join(ready_mac.screen_before_first_privileged_command.split())
    assert "Nothing has changed yet" in before
    assert "the password you sign in to this Mac with" in before
    assert "goodall does not see it" in before
    assert "press Control-C at that prompt. Nothing will have changed." in before
    # sudo asks nothing for a few minutes after a password was typed in the same window.
    assert "If macOS does not ask" in before


def test_when_the_first_command_runs_without_a_password_the_screen_does_not_promise_that_stopping_changes_nothing(
    tmp_path: Path, mac_with_only_a_clone: MacWithOnlyAClone
) -> None:
    # Goodall is there for every account and the menu bar icon is not: the first command builds it, as this
    # account, before any password prompt (review of 2026-12-04).
    install_goodall_for_every_account()
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], mac_with_only_a_clone)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert mac_with_only_a_clone.screen_before_first_privileged_command is not None
    before = " ".join(mac_with_only_a_clone.screen_before_first_privileged_command.split())
    assert "The first step, Menu bar icon, starts without a password" in before
    assert "Nothing will have changed" not in before
    assert "The changes made by then stay in place" in before


def test_each_change_is_named_on_the_screen_as_a_numbered_step_before_its_command_runs(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    program, screen_then = ready_mac.screens_at_privileged_commands[0]
    assert program == INSTALL
    assert screen_then.endswith("Step 1 of 7: Staging folder.")
    program, screen_then = ready_mac.screens_at_privileged_commands[-1]
    assert program == SYSADMINCTL
    assert "Step 7 of 7: Eval account goodall-eval." in screen_then
    # The last thing on the screen when sysadminctl starts asking says which two passwords are asked for,
    # and what to do about the new one, including if it is lost.
    last_words = screen_then.split("Step 7 of 7:")[1]
    assert "two passwords" in last_words
    assert "SIGN-IN password: the one you sign in to this Mac with" in last_words
    assert f"NEW password: a new one that you choose for {EVAL_ACCOUNT_NAME}" in last_words
    assert "Never type your sign-in password as the new one" in last_words
    assert "one you can type" in last_words
    assert "you can set a new one from this account" in last_words


def test_json_output_has_no_step_lines(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--json"], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert json.loads(run.output)["outcome"] == "applied"
    assert "Step 1 of" not in run.screen


def test_account_kind_tells_an_administrator_from_a_standard_account() -> None:
    from goodall.setup.administrator_install import account_kind

    administrator = FakeRunner()
    administrator.answer(GROUPS_COMMAND, standard_output="staff everyone admin\n")
    standard = FakeRunner()
    standard.answer(GROUPS_COMMAND, standard_output="staff everyone\n")
    cannot_tell = FakeRunner()
    cannot_tell.answer(GROUPS_COMMAND, exit_code=1)

    assert account_kind(administrator) == "administrator"
    assert account_kind(standard) == "standard"
    assert account_kind(cannot_tell) == "unknown"

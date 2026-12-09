"""Tests for `goodall activitywatch add` and `goodall activitywatch remove` (goodall-ayy.25).

Each test sets up an eval account the way `goodall onboard` does, through
`cli.main` with the fake runner, then drives the new commands the way a
person or an agent would. ActivityWatch is the simulation in
tests/activitywatch_simulation.py, keeping its files in the test's own home
folder; every identifier is made up.
"""

import io
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from test_onboard_activitywatch import (
    NOW,
    activitywatch_folder,
    agent_file,
    answers_text,
    client_settings_file,
    git_identity,  # noqa: F401  (a fixture: it gives git a name and email in the temporary home folder)
    port_in,
    run_onboard,
    server_settings_file,
    settings_after,
    this_accounts_activitywatch,
)

from activitywatch_simulation import DEVICE_ID, SimulatedActivityWatch
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.local_settings import LocalSettings
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.setup import system_places


@dataclass(frozen=True)
class CommandRun:
    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        return " ".join((self.standard_output + "\n" + self.standard_error).split())

    @property
    def document(self) -> dict[str, object]:
        loaded = json.loads(self.standard_output)
        assert isinstance(loaded, dict)
        return loaded


def run_goodall(
    arguments: list[str], server: SimulatedActivityWatch | None, runner: FakeRunner | None = None
) -> CommandRun:
    """Run `goodall <arguments>` in this account; with no server, any curl, open or launchctl fails."""
    if runner is None:
        runner = FakeRunner()
    if server is not None:
        server.script(runner)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    return CommandRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def eval_account_without_activitywatch(tmp_path: Path) -> SimulatedActivityWatch:
    """Onboard an eval account whose eval leaves ActivityWatch out; ActivityWatch is installed and not running."""
    server = this_accounts_activitywatch()
    onboarding = run_onboard(tmp_path, answers_text(tmp_path, includes_activitywatch=False), server)
    assert onboarding.exit_code == exit_codes.SUCCESS, onboarding.everything_printed
    assert not agent_file().exists()
    return server


def record_repo_of(settings: LocalSettings) -> Path:
    return settings.record_repo.path


def git_in(folder: Path, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, text=True, check=True)
    return done.stdout


def eval_config_text() -> str:
    return (record_repo_of(settings_after()) / "eval.toml").read_text()


def commit_count() -> int:
    return len(git_in(record_repo_of(settings_after()), "log", "--format=%H").split())


# ---------------------------------------------------------------------------
# goodall activitywatch add


def test_add_gives_an_eval_without_activitywatch_its_port_agent_and_identifier(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = true" in eval_config_text()
    assert "activitywatch = false" not in eval_config_text()
    # The choice is committed on its own, and eval.toml is clean afterwards.
    repo = record_repo_of(settings_after())
    assert git_in(repo, "status", "--porcelain").strip() == ""
    assert "ActivityWatch" in git_in(repo, "log", "-1", "--format=%s")
    assert port_in(server_settings_file()) == "5610"
    assert port_in(client_settings_file()) == "5610"
    assert agent_file().exists()
    assert server.port == 5610
    assert server.competing_copies == 0
    settings = settings_after()
    assert settings.activitywatch_port == 5610
    assert settings.activitywatch_device_id == DEVICE_ID
    assert "WARN" not in run.everything_printed
    assert DEVICE_ID not in run.standard_output + run.standard_error


def test_add_with_json_reports_each_change_by_a_stable_id(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)

    run = run_goodall(["activitywatch", "add", "--json"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    document = run.document
    assert document["action"] == "add"
    assert document["outcome"] == "applied"
    changes = document["changes"]
    assert isinstance(changes, list)
    done_ids = [change["id"] for change in changes if change["done"]]
    assert "eval_config" in done_ids
    assert "record_repo_commit" in done_ids
    assert "activitywatch_launch_agent" in done_ids
    assert "activitywatch_identifier" in done_ids
    assert document["failures"] == []
    assert DEVICE_ID not in run.standard_output


def test_add_again_changes_nothing_and_commits_nothing(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    run_goodall(["activitywatch", "add"], server)
    commits_before = commit_count()
    agent_text = agent_file().read_bytes()

    again = run_goodall(["activitywatch", "add", "--json"], server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert again.document["outcome"] == "nothing_to_change"
    assert commit_count() == commits_before
    assert agent_file().read_bytes() == agent_text
    assert server.times_started_by_launchd == 1


def test_add_puts_the_line_in_an_eval_config_that_has_none(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    config_file = record_repo_of(settings_after()) / "eval.toml"
    without_line = config_file.read_text().replace("activitywatch = false\n", "")
    assert "activitywatch" not in without_line
    config_file.write_text(without_line)
    git_in(config_file.parent, "commit", "--quiet", "-am", "Leave out the activitywatch line")

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert eval_config_text().count("activitywatch = true") == 1
    # Only that line was added.
    assert eval_config_text().replace("activitywatch = true\n", "") == without_line


def test_add_installs_activitywatch_with_homebrew_when_it_is_missing(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    server.set_installed(False)
    brew = system_places.HOMEBREW_PROGRAMS[0]
    brew.parent.mkdir(parents=True)
    brew.write_text("#!/bin/sh\n")
    brew.chmod(0o755)
    brew_commands: list[list[str]] = []

    def pretend_brew(command: Command) -> ScriptedAnswer:
        brew_commands.append(command.arguments)
        server.set_installed(True)
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0)

    runner = FakeRunner()
    runner.answer_with(str(brew), pretend_brew)

    run = run_goodall(["activitywatch", "add"], server, runner)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert brew_commands == [[str(brew), "install", "--cask", "activitywatch"]]
    assert agent_file().exists()
    assert settings_after().activitywatch_device_id == DEVICE_ID


def test_add_without_activitywatch_or_homebrew_records_the_choice_and_says_how_to_finish(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    server.set_installed(False)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = true" in eval_config_text()
    assert "WARN" in run.everything_printed
    assert "goodall activitywatch add again" in run.everything_printed
    assert settings_after().activitywatch_device_id is None

    server.set_installed(True)
    finished = run_goodall(["activitywatch", "add"], server)

    assert finished.exit_code == exit_codes.SUCCESS, finished.everything_printed
    assert settings_after().activitywatch_device_id == DEVICE_ID
    assert agent_file().exists()


def test_add_in_mixed_account_mode_changes_nothing_and_says_what_to_do(tmp_path: Path) -> None:
    server = this_accounts_activitywatch()
    onboarding = run_onboard(
        tmp_path, answers_text(tmp_path, includes_activitywatch=False, account_mode="mixed"), server
    )
    assert onboarding.exit_code == exit_codes.SUCCESS, onboarding.everything_printed
    commits_before = commit_count()

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "mixed" in run.everything_printed
    assert "activitywatch = false" in eval_config_text()
    assert commit_count() == commits_before
    assert not agent_file().exists()


def test_add_refuses_when_eval_toml_has_uncommitted_changes(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    config_file = record_repo_of(settings_after()) / "eval.toml"
    config_file.write_text(config_file.read_text() + "\n# a note I have not committed\n")

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "commit your changes to eval.toml" in run.everything_printed
    assert "activitywatch = false" in eval_config_text()
    assert not agent_file().exists()
    assert not port_in_exists()


def port_in_exists() -> bool:
    return server_settings_file().exists() and port_in(server_settings_file()) is not None


def test_add_before_setup_says_to_run_onboard(tmp_path: Path) -> None:
    run = run_goodall(["activitywatch", "add"], None)

    assert run.exit_code == exit_codes.ERROR
    assert "goodall onboard" in run.everything_printed


# ---------------------------------------------------------------------------
# goodall activitywatch remove


def eval_account_with_activitywatch(tmp_path: Path) -> SimulatedActivityWatch:
    server = eval_account_without_activitywatch(tmp_path)
    added = run_goodall(["activitywatch", "add"], server)
    assert added.exit_code == exit_codes.SUCCESS, added.everything_printed
    assert server.is_running()
    return server


def test_remove_stops_activitywatch_takes_it_out_of_the_config_and_keeps_its_data(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    data_before = {}
    for path in sorted(activitywatch_folder().rglob("*")):
        if path.is_file():
            data_before[path] = path.read_bytes()
    assert data_before

    run = run_goodall(["activitywatch", "remove"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert not server.is_running()
    assert not agent_file().exists()
    assert not server.agent_loaded
    assert "activitywatch = false" in eval_config_text()
    repo = record_repo_of(settings_after())
    assert git_in(repo, "status", "--porcelain").strip() == ""
    # Invariant 2: nothing ActivityWatch recorded or configured is touched.
    for path, content in data_before.items():
        assert path.read_bytes() == content
    assert "keeps" in run.everything_printed


def test_remove_again_changes_nothing(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    run_goodall(["activitywatch", "remove"], server)
    commits_before = commit_count()
    quits_before = server.times_asked_to_quit

    again = run_goodall(["activitywatch", "remove", "--json"], server)

    assert again.exit_code == exit_codes.SUCCESS, again.everything_printed
    assert again.document["outcome"] == "nothing_to_change"
    assert commit_count() == commits_before
    assert server.times_asked_to_quit == quits_before


def test_remove_then_add_brings_it_back_on_the_same_port(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    run_goodall(["activitywatch", "remove"], server)

    run = run_goodall(["activitywatch", "add"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert "activitywatch = true" in eval_config_text()
    assert agent_file().exists()
    assert server.is_running()
    assert server.port == 5610
    assert os.path.exists(server_settings_file())


def test_remove_in_an_eval_that_never_had_activitywatch_changes_nothing(tmp_path: Path) -> None:
    server = eval_account_without_activitywatch(tmp_path)
    commits_before = commit_count()

    run = run_goodall(["activitywatch", "remove", "--json"], server)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert run.document["outcome"] == "nothing_to_change"
    assert commit_count() == commits_before
    assert server.times_asked_to_quit == 0


def test_remove_that_cannot_quit_activitywatch_stops_before_changing_the_config(tmp_path: Path) -> None:
    server = eval_account_with_activitywatch(tmp_path)
    server.pkill_exit_code = 2

    run = run_goodall(["activitywatch", "remove"], server)

    assert run.exit_code == exit_codes.ERROR
    assert "activitywatch = true" in eval_config_text()
    assert agent_file().exists()
    assert "goodall activitywatch remove again" in run.everything_printed

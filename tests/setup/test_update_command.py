"""Tests for `goodall update` (goodall-oxkk.4).

Each test drives `goodall update` through `cli.main` with the fake runner. git runs for real, in a made-up
"upstream" repository and a clone of it in the test's temporary folder; uv is scripted, so nothing is installed.
"""

import io
import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from goodall import __version__
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.runner import RealRunner
from goodall.core.terminal import Terminal
from goodall.setup import every_account_install, system_places, update_command
from goodall.surfaces import menu_bar_icon

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
UV = "/nonexistent-goodall-test/bin/uv"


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


def git(folder: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=Test", "-c", "user.email=t@example.com", *arguments],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def release(upstream: Path, tag: str) -> None:
    """Commit once in the upstream repository and tag it."""
    (upstream / "notes.txt").write_text(tag + "\n")
    git(upstream, "add", "-A")
    git(upstream, "commit", "-m", f"Release {tag}")
    git(upstream, "tag", tag)


@dataclass
class Setup:
    upstream: Path
    clone: Path
    runner: FakeRunner


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    """An upstream with tags v0.1.0 and v0.2.0, a clone of it at v0.1.0, and goodall installed from that clone."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init", "-b", "main")
    (upstream / "pyproject.toml").write_text("[project]\nname = 'goodall'\n")
    (upstream / "menu-bar-icon").mkdir()
    (upstream / "menu-bar-icon" / "build.sh").write_text("#!/bin/bash\n")
    release(upstream, "v0.1.0")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", str(upstream), str(clone)], capture_output=True, check=True)
    git(clone, "checkout", "v0.1.0")
    release(upstream, "v0.2.0")
    release(upstream, "v0.10.0")
    release(upstream, "v0.9.0")
    monkeypatch.setattr(every_account_install, "folder_goodall_was_installed_from", lambda: clone)
    monkeypatch.setattr(update_command, "running_from_every_account_install", lambda: False)
    monkeypatch.setattr(update_command, "active_work_block_now", lambda now: None)
    monkeypatch.setattr(menu_bar_icon, "installed_helper", lambda: None)
    monkeypatch.setattr(update_command, "UV_FIXED_PLACES", ())
    runner = FakeRunner(installed_programs=["uv"])
    runner.answer([UV, "tool", "install", "--reinstall", str(clone)], standard_output="Installed goodall\n")
    return Setup(upstream, clone, runner)


def run_update(setup: Setup, *extra: str) -> CommandRun:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(["update", *extra], terminal=terminal, runner=setup.runner, clock=lambda: NOW)
    return CommandRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def head_tag(clone: Path) -> str:
    return git(clone, "describe", "--tags", "--exact-match", "HEAD").strip()


def test_update_moves_the_clone_to_the_newest_tag_by_version_number_and_reinstalls(setup: Setup) -> None:
    run = run_update(setup)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert head_tag(setup.clone) == "v0.10.0"
    assert [UV, "tool", "install", "--reinstall", str(setup.clone)] in [call.arguments for call in setup.runner.calls]
    assert __version__ in run.standard_output
    assert "0.10.0" in run.standard_output


def test_update_json_reports_old_and_new_version_and_outcome(setup: Setup) -> None:
    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.SUCCESS
    assert run.document["old_version"] == __version__
    assert run.document["new_version"] == "0.10.0"
    assert run.document["outcome"] == "updated"


def test_update_changes_nothing_when_already_on_the_newest_tag_and_version(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(setup.clone, "fetch", "--tags")
    git(setup.clone, "checkout", "v0.10.0")
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.10.0")

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.SUCCESS
    assert run.document["outcome"] == "already_newest"
    assert [UV, "tool", "install", "--reinstall", str(setup.clone)] not in [
        call.arguments for call in setup.runner.calls
    ]


def test_update_refuses_while_a_work_block_is_open_and_changes_nothing(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "active_work_block_now", lambda now: object())

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.ERROR
    assert run.document["outcome"] == "refused"
    assert "goodall stop" in json.dumps(run.document)
    assert head_tag(setup.clone) == "v0.1.0"
    assert all(call.arguments[0] != UV for call in setup.runner.calls)


def test_update_refuses_a_clone_with_changes_of_the_persons_own(setup: Setup) -> None:
    (setup.clone / "pyproject.toml").write_text("[project]\nname = 'goodall'\n# mine\n")

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "changes of your own" in run.everything_printed
    assert head_tag(setup.clone) == "v0.1.0"
    assert "# mine" in (setup.clone / "pyproject.toml").read_text()


def test_update_refuses_a_branch_of_the_persons_own(setup: Setup) -> None:
    git(setup.clone, "checkout", "-b", "my-work")

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "my-work" in run.everything_printed
    assert git(setup.clone, "branch", "--show-current").strip() == "my-work"


def test_update_moves_a_clone_left_on_main_when_it_has_no_commit_of_the_persons_own(setup: Setup) -> None:
    git(setup.clone, "checkout", "main")

    run = run_update(setup)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert head_tag(setup.clone) == "v0.10.0"


def test_update_refuses_main_with_a_commit_that_is_not_upstream(setup: Setup) -> None:
    git(setup.clone, "checkout", "main")
    (setup.clone / "mine.txt").write_text("mine\n")
    git(setup.clone, "add", "-A")
    git(setup.clone, "commit", "-m", "My own change")

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "commits of your own" in run.everything_printed
    assert git(setup.clone, "branch", "--show-current").strip() == "main"


def test_update_says_when_the_clone_is_gone(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(every_account_install, "folder_goodall_was_installed_from", lambda: None)

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "clone" in run.everything_printed
    assert "uv tool install" in run.everything_printed


def test_update_in_the_every_account_install_changes_nothing_and_names_the_administrators_command(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "running_from_every_account_install", lambda: True)

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.SUCCESS
    assert run.document["outcome"] == "administrator_needed"
    assert "scripts/install-for-every-account.sh" in json.dumps(run.document)
    assert head_tag(setup.clone) == "v0.1.0"
    assert setup.runner.calls == []


def test_update_says_once_that_an_administrator_updates_the_menu_bar_icon(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(menu_bar_icon, "installed_helper", lambda: Path("/Applications/goodall.app"))

    run = run_update(setup)

    assert run.exit_code == exit_codes.SUCCESS
    assert "menu bar icon" in run.everything_printed
    assert "scripts/install-for-every-account.sh" in run.everything_printed


def test_update_says_what_to_do_when_the_reinstall_fails(setup: Setup) -> None:
    setup.runner.answer([UV, "tool", "install", "--reinstall", str(setup.clone)], exit_code=1, standard_error="boom")

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "goodall update" in run.everything_printed
    assert "boom" in run.everything_printed


def test_update_without_uv_says_how_to_install_it(setup: Setup) -> None:
    setup.runner.installed_programs = []

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "uv" in run.everything_printed
    assert head_tag(setup.clone) == "v0.1.0"


def test_find_uv_looks_in_the_usual_places_when_the_path_is_the_menu_bar_icons_almost_empty_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home_folder = tmp_path / "home"
    uv_program = home_folder / ".local" / "bin" / "uv"
    uv_program.parent.mkdir(parents=True)
    uv_program.write_text("#!/bin/sh\n")
    uv_program.chmod(0o755)
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(update_command, "UV_FIXED_PLACES", ())

    assert update_command.find_uv(RealRunner()) == uv_program


def test_find_uv_says_none_when_uv_is_in_none_of_the_places(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/nonexistent-goodall-test")
    monkeypatch.setattr(update_command, "UV_FIXED_PLACES", ())

    assert update_command.find_uv(RealRunner()) is None


def test_the_every_account_folder_is_recognized_by_where_goodall_runs() -> None:
    assert update_command.is_under_every_account_install(system_places.GOODALL_INSTALL_FOLDER / "bin" / "python")
    assert not update_command.is_under_every_account_install(Path("/Users/someone/.local/share/uv/tools/goodall"))


def test_update_does_not_move_a_clone_on_main_that_is_ahead_of_the_newest_tag(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.10.0")
    git(setup.clone, "checkout", "main")
    git(setup.clone, "pull", "--ff-only")
    git(setup.upstream, "commit", "--allow-empty", "-m", "Work after the newest tag")
    git(setup.clone, "pull", "--ff-only")
    head_before = git(setup.clone, "rev-parse", "HEAD")

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert run.document["outcome"] == "already_newest"
    assert git(setup.clone, "rev-parse", "HEAD") == head_before
    assert git(setup.clone, "branch", "--show-current").strip() == "main"
    assert all(call.arguments[0] != UV for call in setup.runner.calls)


def test_update_says_in_words_that_a_clone_ahead_of_the_newest_tag_is_past_it(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.10.0")
    git(setup.clone, "checkout", "main")
    git(setup.clone, "pull", "--ff-only")

    run = run_update(setup)

    assert run.exit_code == exit_codes.SUCCESS
    assert "at or past the newest version" in run.everything_printed


def test_update_reinstalls_from_a_clone_past_the_newest_tag_when_the_installed_version_is_older(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Someone pulled main and did not reinstall: the menu offers 0.10.0, and choosing it has to do something.
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.2.0")
    git(setup.clone, "checkout", "main")
    git(setup.clone, "pull", "--ff-only")
    git(setup.upstream, "commit", "--allow-empty", "-m", "Work after the newest tag")
    git(setup.clone, "pull", "--ff-only")
    head_before = git(setup.clone, "rev-parse", "HEAD")

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert run.document["outcome"] == "updated"
    assert git(setup.clone, "rev-parse", "HEAD") == head_before
    assert git(setup.clone, "branch", "--show-current").strip() == "main"
    assert [UV, "tool", "install", "--reinstall", str(setup.clone)] in [call.arguments for call in setup.runner.calls]


def test_update_says_it_failed_when_the_reinstall_from_a_clone_past_the_newest_tag_fails(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.2.0")
    git(setup.clone, "checkout", "main")
    git(setup.clone, "pull", "--ff-only")
    setup.runner.answer(
        [UV, "tool", "install", "--reinstall", str(setup.clone)], exit_code=1, standard_error="build failed"
    )

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.ERROR
    assert run.document["outcome"] == "failed"
    assert git(setup.clone, "branch", "--show-current").strip() == "main"


def test_update_retries_the_reinstall_when_the_clone_is_at_the_newest_tag_but_the_installed_version_is_older(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(setup.clone, "fetch", "--tags")
    git(setup.clone, "checkout", "v0.10.0")
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.2.0")

    run = run_update(setup, "--json")

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert run.document["outcome"] == "updated"
    assert [UV, "tool", "install", "--reinstall", str(setup.clone)] in [call.arguments for call in setup.runner.calls]


def test_update_refuses_a_detached_head_with_commits_that_are_on_no_branch_or_release(setup: Setup) -> None:
    (setup.clone / "mine.txt").write_text("mine\n")
    git(setup.clone, "add", "-A")
    git(setup.clone, "commit", "-m", "My own change on a detached head")
    head_before = git(setup.clone, "rev-parse", "HEAD")

    run = run_update(setup)

    assert run.exit_code == exit_codes.ERROR
    assert "commits of your own" in run.everything_printed
    assert git(setup.clone, "rev-parse", "HEAD") == head_before
    assert all(call.arguments[0] != UV for call in setup.runner.calls)


def test_update_moves_a_detached_head_that_is_inside_a_release(setup: Setup) -> None:
    git(setup.clone, "fetch", "--tags")
    git(setup.clone, "checkout", "v0.2.0")

    run = run_update(setup)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert head_tag(setup.clone) == "v0.10.0"

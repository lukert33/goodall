"""Tests for `goodall update --check` (goodall-oxkk.3), driven through `cli.main` with the fake runner."""

import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.setup import every_account_install, update_check, update_command

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
LISTING = "aaa\trefs/tags/v0.9.0\nbbb\trefs/tags/v0.10.0\nccc\trefs/tags/v0.10.0^{}\nddd\trefs/tags/not-a-release\n"


@dataclass
class Setup:
    runner: FakeRunner
    config: Path
    ls_remote_calls: list[Command]
    origin: list[str]
    tags: list[ScriptedAnswer]


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    config = tmp_path / "config"
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config))
    monkeypatch.setattr(every_account_install, "folder_goodall_was_installed_from", lambda: tmp_path / "clone")
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.1.0")
    ls_remote_calls: list[Command] = []
    origin = ["git@github.com:lukert33/goodall.git"]
    tags = [ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0, standard_output=LISTING)]
    runner = FakeRunner(real_programs=[])

    def respond(command: Command) -> ScriptedAnswer:
        if "ls-remote" in command.arguments:
            ls_remote_calls.append(command)
            return tags[0]
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0, standard_output=origin[0] + "\n")

    runner.answer_with("git", respond)
    return Setup(runner, config, ls_remote_calls, origin, tags)


def check(setup: Setup, *extra: str) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    code = cli.main(["update", "--check", *extra], terminal=Terminal(out, err), runner=setup.runner, clock=lambda: NOW)
    return code, out.getvalue(), err.getvalue()


def test_check_asks_without_a_prompt_or_credentials_and_with_a_short_timeout(setup: Setup) -> None:
    check(setup)

    command = setup.ls_remote_calls[0]
    assert command.extra_environment["GIT_TERMINAL_PROMPT"] == "0"
    assert "credential.helper=" in command.arguments
    assert "https://github.com/lukert33/goodall.git" in command.arguments
    assert command.timeout_seconds <= 30


def test_check_compares_the_newest_tag_by_version_number_and_writes_the_answer(setup: Setup) -> None:
    code, out, _ = check(setup, "--json")

    assert code == exit_codes.SUCCESS
    document = json.loads(out)
    assert document["outcome"] == "checked"
    assert document["newest_version"] == "0.10.0"
    assert document["installed_version"] == "0.1.0"
    assert document["update_available"] is True
    written = json.loads((setup.config / update_check.ANSWER_FILE_NAME).read_text())
    assert written["newest_version"] == "0.10.0"
    assert written["checked_at"] == NOW.isoformat()
    assert not list(setup.config.glob("*.tmp"))


def test_check_says_goodall_is_up_to_date_when_the_installed_version_is_newest(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "installed_version", lambda: "0.10.0")

    code, out, _ = check(setup)

    assert code == exit_codes.SUCCESS
    assert "newest version" in out


def test_check_names_the_newer_version_and_the_command_in_text(setup: Setup) -> None:
    _, out, _ = check(setup)

    assert "0.10.0" in out
    assert "goodall update" in out


def test_check_offline_exits_zero_says_so_and_keeps_the_last_answer(setup: Setup) -> None:
    check(setup)
    before = (setup.config / update_check.ANSWER_FILE_NAME).read_text()
    setup.tags[0] = ScriptedAnswer(outcome=CommandOutcome.TIMED_OUT)

    code, out, _ = check(setup)

    assert code == exit_codes.SUCCESS
    assert "could not look" in out
    assert "0.10.0" in out
    assert (setup.config / update_check.ANSWER_FILE_NAME).read_text() == before


def test_check_offline_json_has_its_own_outcome(setup: Setup) -> None:
    setup.tags[0] = ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=128, standard_error="no network")

    code, out, _ = check(setup, "--json")

    assert code == exit_codes.SUCCESS
    assert json.loads(out)["outcome"] == "could_not_check"
    assert not (setup.config / update_check.ANSWER_FILE_NAME).exists()


def test_check_makes_no_request_for_a_fork(setup: Setup) -> None:
    setup.origin[0] = "https://github.com/someone-else/goodall.git"

    code, out, _ = check(setup, "--json")

    assert code == exit_codes.SUCCESS
    assert json.loads(out)["outcome"] == "not_asked"
    assert setup.ls_remote_calls == []
    assert not (setup.config / update_check.ANSWER_FILE_NAME).exists()


def test_check_makes_no_request_when_the_clone_is_gone(setup: Setup, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(every_account_install, "folder_goodall_was_installed_from", lambda: None)

    code, out, _ = check(setup, "--json")

    assert code == exit_codes.SUCCESS
    assert json.loads(out)["outcome"] == "not_asked"
    assert setup.ls_remote_calls == []


def test_check_installs_nothing(setup: Setup) -> None:
    check(setup)

    for call in setup.runner.calls:
        assert call.arguments[0] == "git"
        assert "ls-remote" in call.arguments or "get-url" in call.arguments


def test_check_ignores_the_persons_git_settings_so_no_rewrite_can_send_it_over_ssh(setup: Setup) -> None:
    check(setup)

    command = setup.ls_remote_calls[0]
    assert command.extra_environment["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert command.extra_environment["GIT_CONFIG_NOSYSTEM"] == "1"
    assert command.working_directory == Path("/")


def test_check_points_home_at_an_empty_folder_so_git_cannot_send_a_netrc_login(setup: Setup) -> None:
    # goodall-ebe3: with credential helpers emptied, git's HTTP layer still reads $HOME/.netrc and sends a
    # matching login when the server answers 401.
    check(setup)

    command = setup.ls_remote_calls[0]
    assert command.extra_environment["HOME"] == "/var/empty"


def test_check_warns_and_still_exits_zero_when_the_answer_file_cannot_be_written(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup.config.parent.mkdir(parents=True, exist_ok=True)
    setup.config.write_text("a file where the folder should be")

    code, out, err = check(setup)

    assert code == exit_codes.SUCCESS
    assert "0.10.0" in out
    assert "could not save" in err


def test_check_offline_shows_the_last_check_time_as_a_person_reads_it(setup: Setup) -> None:
    check(setup)
    setup.tags[0] = ScriptedAnswer(outcome=CommandOutcome.TIMED_OUT)

    _, out, _ = check(setup)

    assert "T12:00" not in out
    assert "+00:00" not in out
    assert "Goodall could not look" in out


# The local setting that turns the check off (goodall-oxkk.5).


def write_settings_line(setup: Setup, line: str) -> None:
    setup.config.mkdir(parents=True, exist_ok=True)
    (setup.config / "local-settings.toml").write_text("schema_version = 1\n" + line + "\n")


def test_check_turned_off_in_local_settings_makes_no_request_writes_nothing_and_exits_zero(setup: Setup) -> None:
    write_settings_line(setup, "check_for_updates = false")

    code, out, err = check(setup)

    assert code == exit_codes.SUCCESS
    assert setup.runner.calls == []
    assert sorted(path.name for path in setup.config.iterdir()) == ["local-settings.toml"]
    assert "check_for_updates" in out
    assert err == ""


def test_check_turned_off_has_its_own_json_outcome(setup: Setup) -> None:
    write_settings_line(setup, "check_for_updates = false")

    code, out, _ = check(setup, "--json")

    assert code == exit_codes.SUCCESS
    assert json.loads(out) == {"outcome": "turned_off", "installed_version": "0.1.0"}


def test_check_turned_on_in_local_settings_asks(setup: Setup) -> None:
    write_settings_line(setup, "check_for_updates = true")

    check(setup)

    assert len(setup.ls_remote_calls) == 1


def test_check_asks_when_local_settings_say_nothing_about_it(setup: Setup) -> None:
    write_settings_line(setup, 'contributor = "ada-lovelace"')

    check(setup)

    assert len(setup.ls_remote_calls) == 1


def test_check_asks_nothing_when_the_setting_is_neither_true_nor_false_and_says_how_to_write_it(setup: Setup) -> None:
    write_settings_line(setup, 'check_for_updates = "no"')

    code, _, err = check(setup)

    assert code == exit_codes.SUCCESS
    assert setup.ls_remote_calls == []
    assert "check_for_updates = true" in " ".join(err.split())


@pytest.mark.parametrize(
    "line",
    ["check_for_updates = off", "check_for_updates = False", "check_for_updates = false\nrecord_repo = /Users/ada"],
    ids=["bare word", "capitalized", "syntax error on another line"],
)
def test_check_asks_nothing_when_local_settings_cannot_be_parsed(setup: Setup, line: str) -> None:
    write_settings_line(setup, line)

    code, out, err = check(setup)

    assert code == exit_codes.SUCCESS
    assert setup.runner.calls == []
    assert sorted(path.name for path in setup.config.iterdir()) == ["local-settings.toml"]
    assert out == ""
    assert "did not look for a newer version" in err
    assert "not valid TOML" in err
    assert "goodall doctor" in err


def test_check_asks_nothing_when_local_settings_cannot_be_read(setup: Setup) -> None:
    write_settings_line(setup, "check_for_updates = true")
    settings_file = setup.config / "local-settings.toml"
    settings_file.chmod(0)

    try:
        code, _, err = check(setup)
    finally:
        settings_file.chmod(0o600)

    assert code == exit_codes.SUCCESS
    assert setup.runner.calls == []
    assert "could not read" in err


def test_check_with_unreadable_settings_has_its_own_json_outcome(setup: Setup) -> None:
    write_settings_line(setup, "check_for_updates = off")

    code, out, _ = check(setup, "--json")

    assert code == exit_codes.SUCCESS
    document = json.loads(out)
    assert document["outcome"] == "settings_unreadable"
    assert document["installed_version"] == "0.1.0"
    [failure] = document["failures"]
    assert failure["kind"] == "update_check_settings_unreadable"

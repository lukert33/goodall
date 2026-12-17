"""Tests that `goodall onboard` writes the LaunchAgent that looks for a newer goodall once a day (goodall-oxkk.5).

Driven through `cli.main` with the fake runner, as test_onboard.py is. The
conftest fixtures point HOME at an empty temporary folder, so the
LaunchAgent is written there and never into the real
`~/Library/LaunchAgents`, and nothing here asks launchd for anything.
"""

import os
import plistlib
import stat
from pathlib import Path

from test_onboard import GOODALL_PROGRAM, answers_text, git_identity, one_line, run_goodall, write_answers  # noqa: F401

from goodall.core import exit_codes

AGENT_NAME = "io.github.lukert33.goodall.update-check.plist"


def agent_file() -> Path:
    return Path(os.environ["HOME"]) / "Library" / "LaunchAgents" / AGENT_NAME


def test_onboarding_writes_a_launch_agent_that_runs_the_update_check_once_a_day(tmp_path: Path) -> None:
    answers_file = write_answers(tmp_path, answers_text(tmp_path))

    exit_code, _, errors = run_goodall(["onboard", "--answers", str(answers_file)])

    assert exit_code == exit_codes.SUCCESS, errors
    agent = plistlib.loads(agent_file().read_bytes())
    assert agent["Label"] == "io.github.lukert33.goodall.update-check"
    assert agent["ProgramArguments"] == [GOODALL_PROGRAM, "update", "--check"]
    assert set(agent["StartCalendarInterval"]) == {"Hour", "Minute"}
    assert "RunAtLoad" not in agent
    assert "KeepAlive" not in agent
    assert agent["StandardOutPath"] == "/dev/null"
    assert agent["StandardErrorPath"] == "/dev/null"
    # launchd refuses a LaunchAgent that the group or other accounts can change.
    assert stat.S_IMODE(agent_file().stat().st_mode) == 0o644


def test_onboarding_in_mixed_account_mode_writes_it_too(tmp_path: Path) -> None:
    mixed = answers_text(tmp_path).replace('account_mode = "dedicated"', 'account_mode = "mixed"')

    exit_code, _, errors = run_goodall(["onboard", "--answers", str(write_answers(tmp_path, mixed))])

    assert exit_code == exit_codes.SUCCESS, errors
    assert agent_file().is_file()


def test_the_plan_names_the_launch_agent_and_the_setting_that_turns_the_check_off_and_writes_nothing(
    tmp_path: Path,
) -> None:
    answers_file = write_answers(tmp_path, answers_text(tmp_path))

    exit_code, output, _ = run_goodall(["onboard", "--answers", str(answers_file), "--plan"])

    assert exit_code == exit_codes.SUCCESS
    shown = one_line(output)
    assert "Update check LaunchAgent" in shown
    assert f"{GOODALL_PROGRAM} update --check once a day" in shown
    assert "check_for_updates = false" in shown
    assert "next sign-in" in shown
    assert not agent_file().exists()


def test_a_second_run_leaves_the_launch_agent_unchanged(tmp_path: Path) -> None:
    answers_file = write_answers(tmp_path, answers_text(tmp_path))
    run_goodall(["onboard", "--answers", str(answers_file)])
    written = agent_file().read_bytes()

    exit_code, output, _ = run_goodall(["onboard", "--answers", str(answers_file), "--plan"])

    assert exit_code == exit_codes.SUCCESS
    assert "create" not in output.split()
    assert "change" not in output.split()
    assert agent_file().read_bytes() == written


def test_a_launch_agent_naming_another_goodall_is_written_again(tmp_path: Path) -> None:
    answers_file = write_answers(tmp_path, answers_text(tmp_path))
    run_goodall(["onboard", "--answers", str(answers_file)])
    agent = plistlib.loads(agent_file().read_bytes())
    agent["ProgramArguments"] = ["/old/goodall", "update", "--check"]
    agent_file().write_bytes(plistlib.dumps(agent))

    exit_code, _, errors = run_goodall(["onboard", "--answers", str(answers_file)])

    assert exit_code == exit_codes.SUCCESS, errors
    assert plistlib.loads(agent_file().read_bytes())["ProgramArguments"][0] == GOODALL_PROGRAM

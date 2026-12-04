"""Outside-in tests for `goodall doctor`'s checks of first sign-in setup (ADR 0022).

The administrator install stages a first-run script, an answers file and
two LaunchAgents where only root can change them (goodall.setup.system_places).
`goodall doctor` checks, and only checks, that they are still so. Each test
lays the files out in the isolated system folders of tests/conftest.py, as
the administrator install would, and runs `goodall doctor --json` through
`cli.main`. A test cannot make a file owned by root, so files the test
makes stand for root's (`ROOT_USER_ID`), except in the test about an owner
that is not root.
"""

import io
import json
import os
import plistlib
import shlex
from pathlib import Path

import pytest

from access_control_lists import script_listing
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.local_settings import find_local_settings_location
from goodall.core.terminal import Terminal
from goodall.setup import system_places

CHECK_IDS = [
    "first_sign_in.goodall_for_every_account",
    "first_sign_in.staged_files_protected",
    "first_sign_in.launch_agents_in_place",
    "first_sign_in.goodall_on_every_path",
]


@pytest.fixture(autouse=True)
def files_made_by_this_test_count_as_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_places, "ROOT_USER_ID", os.getuid())


def write(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


def stage_first_sign_in_setup() -> None:
    """Lay out every file as the administrator install leaves it."""
    write(system_places.installed_goodall(), "#!/bin/sh\n", 0o755)
    system_places.STAGING_FOLDER.mkdir(parents=True)
    system_places.STAGING_FOLDER.chmod(0o755)
    write(system_places.staged_answers_file(), '[eval_account]\ncreate = true\nname = "goodall-eval"\n', 0o644)
    write(system_places.first_run_script(), system_places.first_run_script_text(), 0o755)
    write(system_places.first_run_agent_file(), system_places.first_run_agent_text(), 0o644)
    write(system_places.menu_bar_icon_agent_file(), system_places.menu_bar_icon_agent_text(), 0o644)
    write(system_places.paths_entry_file(), system_places.paths_entry_text(), 0o644)


def doctor() -> tuple[int, dict[str, dict[str, object]], str]:
    """Run `goodall doctor --json`; return its exit code, this module's checks by id, and every word they say."""
    standard_output = io.StringIO()
    terminal = Terminal(standard_output, io.StringIO())
    runner = FakeRunner()
    script_listing(runner)
    runner.answer(["/usr/bin/id", "-Gn"], standard_output="staff\n")
    exit_code = cli.main(["doctor", "--json"], terminal=terminal, runner=runner)
    document = json.loads(standard_output.getvalue())
    checks = {}
    words = ""
    for check in document["checks"]:
        if check["id"] in CHECK_IDS:
            checks[check["id"]] = check
            words += json.dumps(check) + " "
    return exit_code, checks, words


def status_of(checks: dict[str, dict[str, object]]) -> dict[str, object]:
    found = {}
    for check_id, check in checks.items():
        found[check_id] = check["status"]
    return found


def test_a_mac_with_no_first_sign_in_setup_passes_and_says_so() -> None:
    _, checks, words = doctor()

    assert status_of(checks) == dict.fromkeys(CHECK_IDS, "pass")
    assert "set up by hand" in words


def test_first_sign_in_setup_as_the_administrator_install_leaves_it_passes() -> None:
    stage_first_sign_in_setup()

    _, checks, _ = doctor()

    assert status_of(checks) == dict.fromkeys(CHECK_IDS, "pass")


def test_a_first_run_script_another_account_can_change_fails_with_a_next_step() -> None:
    stage_first_sign_in_setup()
    system_places.first_run_script().chmod(0o777)

    exit_code, checks, words = doctor()

    assert exit_code == exit_codes.ERROR
    assert checks["first_sign_in.staged_files_protected"]["status"] == "fail"
    assert str(system_places.first_run_script()) in words
    assert f"sudo chmod 755 '{system_places.first_run_script()}'" in words


def test_a_first_run_script_not_owned_by_root_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    stage_first_sign_in_setup()
    monkeypatch.setattr(system_places, "ROOT_USER_ID", 0)

    exit_code, checks, words = doctor()

    assert exit_code == exit_codes.ERROR
    assert checks["first_sign_in.staged_files_protected"]["status"] == "fail"
    assert "not owned by root" in words
    assert "sudo chown root:wheel" in words


def test_a_staged_answers_file_others_can_change_fails() -> None:
    stage_first_sign_in_setup()
    system_places.staged_answers_file().chmod(0o666)

    _, checks, words = doctor()

    assert checks["first_sign_in.staged_files_protected"]["status"] == "fail"
    assert str(system_places.staged_answers_file()) in words


def test_a_missing_first_run_launch_agent_fails() -> None:
    stage_first_sign_in_setup()
    system_places.first_run_agent_file().unlink()

    exit_code, checks, words = doctor()

    assert exit_code == exit_codes.ERROR
    assert checks["first_sign_in.launch_agents_in_place"]["status"] == "fail"
    assert str(system_places.first_run_agent_file()) in words


def test_a_launch_agent_that_runs_something_else_fails() -> None:
    stage_first_sign_in_setup()
    agent = plistlib.loads(system_places.first_run_agent_file().read_bytes())
    agent["ProgramArguments"] = ["/tmp/goodall-something-else"]
    system_places.first_run_agent_file().write_bytes(plistlib.dumps(agent))

    _, checks, words = doctor()

    assert checks["first_sign_in.launch_agents_in_place"]["status"] == "fail"
    assert str(system_places.first_run_script()) in words


def test_a_menu_bar_icon_agent_that_would_undo_quit_goodall_fails() -> None:
    stage_first_sign_in_setup()
    agent = plistlib.loads(system_places.menu_bar_icon_agent_file().read_bytes())
    agent["KeepAlive"] = True
    system_places.menu_bar_icon_agent_file().write_bytes(plistlib.dumps(agent))

    _, checks, words = doctor()

    assert checks["first_sign_in.launch_agents_in_place"]["status"] == "fail"
    assert "Quit goodall" in words


def test_a_launch_agent_others_can_change_fails() -> None:
    stage_first_sign_in_setup()
    system_places.menu_bar_icon_agent_file().chmod(0o666)

    _, checks, _ = doctor()

    assert checks["first_sign_in.launch_agents_in_place"]["status"] == "fail"


def test_a_missing_paths_entry_fails_with_the_fix() -> None:
    stage_first_sign_in_setup()
    system_places.paths_entry_file().unlink()

    exit_code, checks, words = doctor()

    assert exit_code == exit_codes.ERROR
    assert checks["first_sign_in.goodall_on_every_path"]["status"] == "fail"
    assert str(system_places.paths_entry_file()) in words
    assert "administrator install again" in words


def test_a_paths_entry_others_can_change_fails_with_the_commands_to_fix_it() -> None:
    stage_first_sign_in_setup()
    system_places.paths_entry_file().chmod(0o666)

    _, checks, words = doctor()

    assert checks["first_sign_in.goodall_on_every_path"]["status"] == "fail"
    assert f"sudo chmod 644 {shlex.quote(str(system_places.paths_entry_file()))}" in words


def test_a_paths_entry_not_owned_by_root_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    stage_first_sign_in_setup()
    monkeypatch.setattr(system_places, "ROOT_USER_ID", 0)

    _, checks, words = doctor()

    assert checks["first_sign_in.goodall_on_every_path"]["status"] == "fail"
    assert "sudo chown root:wheel" in words


def test_a_paths_entry_naming_another_folder_fails() -> None:
    stage_first_sign_in_setup()
    write(system_places.paths_entry_file(), "/Users/someone/bin\n", 0o644)

    _, checks, words = doctor()

    assert checks["first_sign_in.goodall_on_every_path"]["status"] == "fail"
    assert str(system_places.installed_goodall().parent) in words


def test_staged_setup_without_goodall_installed_for_every_account_fails_with_where_to_install_it() -> None:
    stage_first_sign_in_setup()
    system_places.installed_goodall().unlink()

    _, checks, words = doctor()

    assert checks["first_sign_in.goodall_for_every_account"]["status"] == "fail"
    assert str(system_places.installed_goodall()) in words
    assert "docs/setup/administrator-install.md" in words


def test_doctor_changes_nothing_in_the_first_sign_in_setup() -> None:
    stage_first_sign_in_setup()
    system_places.first_run_script().chmod(0o777)
    before = {}
    for folder in [system_places.STAGING_FOLDER, system_places.LAUNCH_AGENTS_FOLDER, system_places.PATHS_FOLDER]:
        for path in folder.iterdir():
            before[path] = (path.stat().st_mode, path.read_bytes())

    doctor()

    after = {}
    for folder in [system_places.STAGING_FOLDER, system_places.LAUNCH_AGENTS_FOLDER, system_places.PATHS_FOLDER]:
        for path in folder.iterdir():
            after[path] = (path.stat().st_mode, path.read_bytes())
    assert after == before


# In the administrator account, after the administrator install (walk-through of 2026-12-03): nothing is
# set up in that account, on purpose, so the checks of an eval account's own setup have nothing to check.


def doctor_document_and_screen(
    arguments: list[str], groups: str = "staff admin", accounts: str = "root\ngoodall-administrator\ngoodall-eval\n"
) -> tuple[int, str]:
    standard_output = io.StringIO()
    terminal = Terminal(standard_output, io.StringIO())
    runner = FakeRunner()
    script_listing(runner)
    runner.answer(["/usr/bin/id", "-Gn"], standard_output=groups + "\n")
    runner.answer(["/usr/bin/dscl", ".", "-list", "/Users"], standard_output=accounts)
    exit_code = cli.main(["doctor", *arguments], terminal=terminal, runner=runner)
    return exit_code, standard_output.getvalue()


def test_in_the_account_that_ran_the_administrator_install_doctor_checks_only_what_the_install_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(system_places, "current_account_name", lambda: "goodall-administrator")
    stage_first_sign_in_setup()

    exit_code, output = doctor_document_and_screen(["--json"])

    document = json.loads(output)
    assert exit_code == exit_codes.SUCCESS, output
    assert [check["id"] for check in document["checks"]] == CHECK_IDS
    assert document["summary"]["failed"] == 0
    assert document["eval_account_checked_elsewhere"] == "goodall-eval"


def test_there_the_report_says_which_account_is_the_eval_account_and_where_to_check_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(system_places, "current_account_name", lambda: "goodall-administrator")
    stage_first_sign_in_setup()

    exit_code, output = doctor_document_and_screen([])

    screen = " ".join(output.split())
    assert exit_code == exit_codes.SUCCESS, output
    assert "The eval account on this Mac is goodall-eval, not this account" in screen
    assert "sign in to goodall-eval and run goodall doctor there" in screen
    assert "Local settings are found" not in screen
    assert "4 passed" in screen


def test_in_the_eval_account_itself_doctor_still_runs_every_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_places, "current_account_name", lambda: "goodall-eval")
    stage_first_sign_in_setup()

    exit_code, output = doctor_document_and_screen(["--json"])

    document = json.loads(output)
    assert exit_code == exit_codes.ERROR
    assert "settings.local_settings_found" in [check["id"] for check in document["checks"]]
    assert "eval_account_checked_elsewhere" not in document


def test_another_account_with_goodall_settings_of_its_own_still_runs_every_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Try it out in the administrator's own account, beside an eval account: its own setup is checked.
    monkeypatch.setattr(system_places, "current_account_name", lambda: "goodall-administrator")
    stage_first_sign_in_setup()
    settings_file = find_local_settings_location().settings_file
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text("schema_version = 1\n")

    exit_code, output = doctor_document_and_screen(["--json"])

    document = json.loads(output)
    assert len(document["checks"]) > len(CHECK_IDS)
    assert "eval_account_checked_elsewhere" not in document


def test_a_standard_account_that_is_not_set_up_yet_still_runs_every_check(monkeypatch: pytest.MonkeyPatch) -> None:
    # A second standard account made by hand and not yet onboarded must not be told all is well (review of 2026-12-04).
    monkeypatch.setattr(system_places, "current_account_name", lambda: "second-eval")
    stage_first_sign_in_setup()

    exit_code, output = doctor_document_and_screen(["--json"], groups="staff")

    document = json.loads(output)
    assert exit_code == exit_codes.ERROR
    assert "settings.local_settings_found" in [check["id"] for check in document["checks"]]
    assert "eval_account_checked_elsewhere" not in document


def test_staged_files_that_name_an_account_no_longer_on_this_mac_do_not_shorten_the_checks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(system_places, "current_account_name", lambda: "goodall-administrator")
    stage_first_sign_in_setup()

    exit_code, output = doctor_document_and_screen(["--json"], accounts="root\ngoodall-administrator\n")

    document = json.loads(output)
    assert exit_code == exit_codes.ERROR
    assert len(document["checks"]) > len(CHECK_IDS)
    assert "eval_account_checked_elsewhere" not in document

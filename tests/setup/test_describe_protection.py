"""describe_protection: a file is root's alone only when nothing above it lets another account replace it.

A file root owns that nobody else can write is still replaceable when an
account can write the folder it is in, or any folder above that: that
account renames the folder or deletes the file and puts its own there. An
access control list can grant the same write where the permission bits do
not (`ls -le` shows it). The checks guard goodall's own command and every
staged file, for the install and for `goodall doctor`.
"""

import os
from pathlib import Path

import pytest

from access_control_lists import GROUP_MAY_WRITE_ENTRY, HARMLESS_ENTRY, USER_MAY_WRITE_ENTRY, script_listing
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import CommandOutcome
from goodall.setup import administrator_install, system_places


@pytest.fixture(autouse=True)
def files_made_by_this_test_count_as_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test cannot make a file owned by root, so the files it makes stand for root's."""
    monkeypatch.setattr(system_places, "ROOT_USER_ID", os.getuid())


@pytest.fixture
def staged_file(tmp_path: Path) -> Path:
    folder = tmp_path / "staging"
    folder.mkdir()
    folder.chmod(0o755)
    staged_file = folder / "first-run"
    staged_file.write_text("#!/bin/sh\n")
    staged_file.chmod(0o644)
    return staged_file


def test_a_file_in_folders_only_root_can_change_is_protected(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file): [HARMLESS_ENTRY]})

    assert administrator_install.describe_protection(runner, staged_file) is None


def test_a_file_in_a_folder_others_can_write_is_not_protected(staged_file: Path) -> None:
    staged_file.parent.chmod(0o777)
    runner = FakeRunner()
    script_listing(runner)

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert str(staged_file.parent) in problem
    assert "replace" in problem


def test_a_file_whose_folder_is_group_writable_is_not_protected(staged_file: Path) -> None:
    staged_file.parent.chmod(0o775)
    runner = FakeRunner()
    script_listing(runner)

    assert administrator_install.describe_protection(runner, staged_file) is not None


def test_a_folder_further_up_that_others_can_write_is_not_protected(staged_file: Path) -> None:
    grandparent = staged_file.parent.parent
    grandparent.chmod(0o777)
    try:
        runner = FakeRunner()
        script_listing(runner)

        problem = administrator_install.describe_protection(runner, staged_file)
    finally:
        grandparent.chmod(0o755)

    assert problem is not None
    assert str(grandparent) in problem


def test_a_sticky_world_writable_folder_above_does_not_count_against_a_file(staged_file: Path) -> None:
    """Like /tmp: others may add files there but may not rename or delete another account's."""
    grandparent = staged_file.parent.parent
    grandparent.chmod(0o1777)
    try:
        runner = FakeRunner()
        script_listing(runner)

        problem = administrator_install.describe_protection(runner, staged_file)
    finally:
        grandparent.chmod(0o755)

    assert problem is None


def test_an_access_control_list_that_lets_another_account_write_the_file_is_not_protected(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file): [GROUP_MAY_WRITE_ENTRY]})

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert "access control list" in problem
    assert "group:staff" in problem


def test_an_access_control_list_on_a_folder_above_is_not_protected(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file.parent): [USER_MAY_WRITE_ENTRY]})

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert "user:ada" in problem


def test_an_access_control_list_that_only_reads_or_denies_is_harmless(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(
        runner,
        {str(staged_file): [HARMLESS_ENTRY, " 1: group:staff allow read,readattr"]},
    )

    assert administrator_install.describe_protection(runner, staged_file) is None


def test_an_inherited_access_control_list_entry_that_lets_another_account_write_is_not_protected(
    staged_file: Path,
) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file): [" 0: group:staff inherited allow write"]})

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert "group:staff" in problem
    assert "write" in problem


def test_an_entry_naming_a_principal_with_a_space_is_read_whole(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file): [" 0: group:Domain Users inherited allow read,write,append"]})

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert "group:Domain Users" in problem


def test_an_inherited_deny_entry_is_harmless(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file): [" 0: group:Domain Users inherited deny write,delete"]})

    assert administrator_install.describe_protection(runner, staged_file) is None


def test_an_entry_that_cannot_be_read_is_not_protected_and_says_what_to_do(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner, {str(staged_file): [" 0: group:staff somehow write"]})

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert "access control list" in problem
    assert "group:staff somehow write" in problem
    assert "ls -lde" in problem


def test_a_listing_that_cannot_be_read_is_not_protected_and_says_so(staged_file: Path) -> None:
    runner = FakeRunner()
    runner.answer_with(
        "ls", lambda command: ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=1, standard_error="denied")
    )

    problem = administrator_install.describe_protection(runner, staged_file)

    assert problem is not None
    assert "access control list" in problem


def test_the_listing_only_reads(staged_file: Path) -> None:
    runner = FakeRunner()
    script_listing(runner)

    administrator_install.describe_protection(runner, staged_file)

    assert [command.arguments[:2] for command in runner.calls] == [["ls", "-lde"]]


def test_a_missing_file_is_reported_without_listing_anything(tmp_path: Path) -> None:
    runner = FakeRunner()

    assert administrator_install.describe_protection(runner, tmp_path / "nothing") == "there is nothing there"
    assert runner.calls == []

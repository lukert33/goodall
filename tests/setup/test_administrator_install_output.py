"""Tests that the terminal output after the setup page's settings are saved says only what the person must do next.

Beads goodall-8lj ("Onboarding: the terminal output after saving the settings
is too long"). The owner called the output a wall of text. A run that makes
changes shows the table of changes, the commands it will run and what to do
next; the paragraph of details for each change is for `--plan`, where a person
reads before deciding. These tests drive `goodall onboard --answers`, the same
code the setup page's waiting command runs after it picks the saved file up.
"""

from pathlib import Path

import pytest
from test_administrator_install import (  # noqa: F401  (fixtures)
    Mac,
    administrator_account,
    files_made_by_this_test_count_as_roots,
    git_identity,
    install_goodall_for_every_account,
    install_menu_bar_icon,
    run_goodall,
    write_answers,
)

from goodall.core import exit_codes

# The prose a run prints around its table and its commands, in words.
# The administrator install's was about 590 words before this change.
LONGEST_ADMINISTRATOR_PROSE_IN_WORDS = 330


@pytest.fixture
def ready_mac() -> Mac:
    """A Mac where an administrator has installed goodall and the menu bar icon for every account."""
    install_goodall_for_every_account()
    install_menu_bar_icon()
    return Mac()


def prose_word_count(output: str) -> int:
    """Count the words outside the table rows and the commands, which are read across and never shortened."""
    count = 0
    in_table = False
    for line in output.splitlines():
        if line.startswith("Change "):
            in_table = True
            continue
        if not line.strip():
            in_table = False
            continue
        if in_table or line.startswith("Runs ") or line.startswith("      /usr/bin/sudo"):
            continue
        count += len(line.split())
    return count


def test_the_administrator_install_leaves_out_the_details_of_each_change_when_it_makes_them(
    tmp_path: Path, ready_mac: Mac
) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "owned by root" not in run.screen
    assert "Users & Groups" not in run.screen
    assert prose_word_count(run.output) <= LONGEST_ADMINISTRATOR_PROSE_IN_WORDS, run.output


def test_the_administrator_install_still_says_what_the_person_must_do(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file)], ready_mac)

    assert "Password:" in run.screen
    assert "SIGN-IN password:" in run.output
    assert "NEW password:" in run.output
    assert "password manager" in run.screen
    assert "sign out of this account and sign in as goodall-eval" in run.screen


def test_the_administrator_plan_keeps_the_details_of_each_change(tmp_path: Path, ready_mac: Mac) -> None:
    answers_file = write_answers(tmp_path)

    run = run_goodall(["onboard", "--answers", str(answers_file), "--plan"], ready_mac)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "owned by root" in run.screen

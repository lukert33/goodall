"""Tests that setting up this account prints only what the person must do next once the settings are saved.

Beads goodall-8lj. The administrator install's half is in
test_administrator_install_output.py.
"""

from pathlib import Path

from test_administrator_install_output import prose_word_count
from test_onboard import answers_text, git_identity, one_line, run_goodall, write_answers  # noqa: F401

from goodall.core import exit_codes

LONGEST_PROSE_IN_WORDS = 160


def test_setting_up_this_account_leaves_out_the_details_of_each_change_when_it_makes_them(tmp_path: Path) -> None:
    answers_file = write_answers(tmp_path, answers_text(tmp_path))

    exit_code, output, errors = run_goodall(["onboard", "--answers", str(answers_file)])

    assert exit_code == exit_codes.SUCCESS, errors
    assert "never pushes" not in output
    assert "Next: run goodall doctor" in one_line(output)
    assert prose_word_count(output) <= LONGEST_PROSE_IN_WORDS, output


def test_the_plan_for_this_account_keeps_the_details_of_each_change(tmp_path: Path) -> None:
    answers_file = write_answers(tmp_path, answers_text(tmp_path))

    exit_code, output, errors = run_goodall(["onboard", "--answers", str(answers_file), "--plan"])

    assert exit_code == exit_codes.SUCCESS, errors
    assert "never pushes" in one_line(output)

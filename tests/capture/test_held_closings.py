"""Tests for goodall.capture.held_closings: what check-time-limit held about a work block it closed.

The behavior a person sees, through goodall check-time-limit and the next
goodall status, is tested in tests/attribution/test_timeline.py beside the
other gap warnings. These tests hold the file's own rules: shown once,
written whole, a damaged or newer file left in place with a warning, and
the menu bar icon's runs told apart.
"""

import json
import stat
from pathlib import Path

from goodall.capture import held_closings
from goodall.core.terminal import Failure

WORK_BLOCK_ID = "20261116T093000Z-ada-lovelace-0a1b2c3d"
LATER_WORK_BLOCK_ID = "20261117T093000Z-ada-lovelace-4e5f6a7b"


def a_gap_warning() -> Failure:
    return Failure(
        kind="application_in_front_without_agent_session",
        what_happened="The Claude app was in front for 24 minutes of this work block.",
        why="Made-up words for a test.",
        what_to_do_next="",
    )


def a_held_closing(work_block_id: str = WORK_BLOCK_ID) -> held_closings.HeldClosing:
    return held_closings.HeldClosing(
        work_block_id=work_block_id,
        paragraphs=["Your work block on research, started earlier, was left running."],
        warnings=[a_gap_warning()],
    )


def test_a_held_closing_is_taken_once_with_its_paragraphs_and_warnings(tmp_path: Path) -> None:
    held_closings.hold(tmp_path, a_held_closing())

    taken = held_closings.take(tmp_path)
    taken_again = held_closings.take(tmp_path)

    assert taken.closings == [a_held_closing()]
    assert taken.problems == []
    assert taken_again.closings == []


def test_held_closings_are_taken_oldest_work_block_first(tmp_path: Path) -> None:
    held_closings.hold(tmp_path, a_held_closing(LATER_WORK_BLOCK_ID))
    held_closings.hold(tmp_path, a_held_closing(WORK_BLOCK_ID))

    taken = held_closings.take(tmp_path)

    ids = []
    for closing in taken.closings:
        ids.append(closing.work_block_id)
    assert ids == [WORK_BLOCK_ID, LATER_WORK_BLOCK_ID]


def test_a_held_closing_keeps_the_commands_a_warning_offers(tmp_path: Path) -> None:
    warning = Failure("kind", "What happened.", "Why.", "Run this.", commands_to_try=("goodall timeline",))
    closing = held_closings.HeldClosing(WORK_BLOCK_ID, paragraphs=[], warnings=[warning])
    held_closings.hold(tmp_path, closing)

    assert held_closings.take(tmp_path).closings == [closing]


def test_a_held_closing_file_is_readable_by_this_account_only_and_carries_its_version(tmp_path: Path) -> None:
    held_closings.hold(tmp_path, a_held_closing())

    held_file = held_closings.held_closings_folder(tmp_path) / f"{WORK_BLOCK_ID}.json"
    assert stat.S_IMODE(held_file.stat().st_mode) == 0o600
    assert json.loads(held_file.read_text())["schema_version"] == held_closings.SCHEMA_VERSION
    # Written whole, then moved into place: nothing half-written is left beside it.
    assert sorted(path.name for path in held_file.parent.iterdir()) == [held_file.name]


def test_a_damaged_held_closing_is_a_warning_every_time_and_stays_in_place(tmp_path: Path) -> None:
    folder = held_closings.held_closings_folder(tmp_path)
    folder.mkdir(parents=True)
    damaged = folder / f"{WORK_BLOCK_ID}.json"
    damaged.write_text("{not json")
    held_closings.hold(tmp_path, a_held_closing(LATER_WORK_BLOCK_ID))

    taken = held_closings.take(tmp_path)
    taken_again = held_closings.take(tmp_path)

    assert taken.closings == [a_held_closing(LATER_WORK_BLOCK_ID)]
    assert [problem.kind for problem in taken.problems] == ["held_closing_unreadable"]
    assert str(damaged) in taken.problems[0].why
    assert [problem.kind for problem in taken_again.problems] == ["held_closing_unreadable"]
    assert damaged.read_text() == "{not json"


def test_a_held_closing_from_a_newer_goodall_is_left_in_place_unread(tmp_path: Path) -> None:
    held_closings.hold(tmp_path, a_held_closing())
    held_file = held_closings.held_closings_folder(tmp_path) / f"{WORK_BLOCK_ID}.json"
    document = json.loads(held_file.read_text())
    document["schema_version"] = held_closings.SCHEMA_VERSION + 1
    held_file.write_text(json.dumps(document))

    taken = held_closings.take(tmp_path)

    assert taken.closings == []
    assert [problem.kind for problem in taken.problems] == ["held_closing_unreadable"]
    assert held_file.exists()


def test_holding_where_nothing_can_be_written_loses_only_those_words(tmp_path: Path) -> None:
    # The log directory is a file, so no folder can be made inside it.
    not_a_folder = tmp_path / "log-directory"
    not_a_folder.write_text("")

    held_closings.hold(not_a_folder, a_held_closing())

    assert held_closings.take(not_a_folder).closings == []


def test_with_nothing_held_nothing_is_taken(tmp_path: Path) -> None:
    taken = held_closings.take(tmp_path)

    assert taken.closings == []
    assert taken.problems == []


def test_only_the_menu_bar_icons_value_marks_a_run_by_the_icon() -> None:
    assert held_closings.run_by_menu_bar_icon({"GOODALL_RUN_BY": "menu-bar-icon"})
    assert not held_closings.run_by_menu_bar_icon({})
    assert not held_closings.run_by_menu_bar_icon({"GOODALL_RUN_BY": "a-script"})

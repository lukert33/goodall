"""Unit tests for goodall.analysis.analysis_layers.document_fidelity.replays: replaying a file's edits in memory.

Each test hands the replay a before-state and a list of edit steps, shaped
as a Claude Code transcript gives an edit tool's input, and reads what it
made of them. Every text here is synthetic. The outside-in tests, through
`goodall analyze document_fidelity --json`, are in test_document_fidelity.py.
"""

from goodall.analysis.analysis_layers.document_fidelity import replays
from goodall.analysis.analysis_layers.document_fidelity.replays import ReplayStep


def edit_step(old_string: str, new_string: str, replace_all: bool | None = None) -> ReplayStep:
    tool_input: dict[str, object] = {"file_path": "/x", "old_string": old_string, "new_string": new_string}
    if replace_all is not None:
        tool_input["replace_all"] = replace_all
    return ReplayStep("Edit", tool_input, result_found=True, reported_error=False)


def test_an_edit_replaces_its_old_string_once() -> None:
    assert replays.replay("one two\n", [edit_step("one", "1")]) == replays.ReplayedText("1 two\n", None)


def test_an_edit_with_replace_all_replaces_every_occurrence() -> None:
    assert replays.replay("a a a\n", [edit_step("a", "b", replace_all=True)]) == replays.ReplayedText("b b b\n", None)


def test_an_edit_whose_old_string_is_not_in_the_replayed_text_cannot_be_replayed() -> None:
    assert replays.replay("one\n", [edit_step("two", "2")]) == replays.ReplayedText(None, "old_string_not_found")


def test_an_edit_whose_old_string_occurs_twice_without_replace_all_cannot_be_replayed() -> None:
    assert replays.replay("a a\n", [edit_step("a", "b")]) == replays.ReplayedText(None, "old_string_not_unique")


def test_steps_are_applied_in_order_so_a_later_edit_sees_an_earlier_ones_change() -> None:
    steps = [edit_step("one", "two"), edit_step("two", "three")]

    assert replays.replay("one\n", steps) == replays.ReplayedText("three\n", None)


def test_a_multiedit_applies_its_edits_in_order() -> None:
    tool_input: dict[str, object] = {
        "file_path": "/x",
        "edits": [
            {"old_string": "one", "new_string": "two"},
            {"old_string": "two", "new_string": "three", "replace_all": False},
        ],
    }
    step = ReplayStep("MultiEdit", tool_input, result_found=True, reported_error=False)

    assert replays.replay("one\n", [step]) == replays.ReplayedText("three\n", None)


def test_a_write_replaces_the_whole_text_and_needs_no_before_state() -> None:
    step = ReplayStep("Write", {"file_path": "/x", "content": "new\n"}, result_found=True, reported_error=False)

    assert replays.replay(None, [step, edit_step("new", "newer")]) == replays.ReplayedText("newer\n", None)


def test_an_edit_with_no_before_state_cannot_be_replayed() -> None:
    assert replays.replay(None, [edit_step("one", "two")]) == replays.ReplayedText(None, "no_before_state")


def test_a_step_whose_tool_reported_an_error_is_skipped() -> None:
    failed = ReplayStep("Edit", {"old_string": "absent", "new_string": "x"}, result_found=True, reported_error=True)

    assert replays.replay("one\n", [failed, edit_step("one", "two")]) == replays.ReplayedText("two\n", None)


def test_a_step_with_no_result_cannot_be_replayed_because_whether_it_ran_is_unknown() -> None:
    unanswered = ReplayStep(
        "Edit", {"old_string": "one", "new_string": "two"}, result_found=False, reported_error=False
    )

    assert replays.replay("one\n", [unanswered]) == replays.ReplayedText(None, "no_result")


def test_a_notebookedit_is_not_replayed() -> None:
    step = ReplayStep(
        "NotebookEdit", {"notebook_path": "/x", "new_source": "y"}, result_found=True, reported_error=False
    )

    assert replays.replay("{}\n", [step]) == replays.ReplayedText(None, "notebook_edit")


def test_a_step_whose_input_is_not_shaped_as_its_tool_takes_it_cannot_be_replayed() -> None:
    steps = [
        ReplayStep("Edit", {"old_string": "one"}, result_found=True, reported_error=False),
        ReplayStep("MultiEdit", {"edits": "one"}, result_found=True, reported_error=False),
        ReplayStep("Write", None, result_found=True, reported_error=False),
    ]
    for step in steps:
        assert replays.replay("one\n", [step]) == replays.ReplayedText(None, "unreadable_input")


def test_the_difference_counts_lines_the_after_state_added_and_removed() -> None:
    assert replays.count_changed_lines("a\nb\nc\n", "a\nB\nc\nd\n") == (2, 1)
    assert replays.count_changed_lines("a\n", "a\n") == (0, 0)


def test_backup_bytes_are_text_only_when_they_are_utf8() -> None:
    assert replays.decode_text("café\n".encode()) == "café\n"
    assert replays.decode_text(b"\xff\xfe\x00") is None

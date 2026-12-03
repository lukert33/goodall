"""Unit tests for goodall.analysis.analysis_layers.document_fidelity.outcomes: what became of an edit's lines.

Each test hands the text rules a file's versions as strings and reads what
they made of them. Every text here is synthetic. The outside-in tests,
through `goodall analyze document_fidelity --json`, are in
test_document_fidelity.py.
"""

from goodall.analysis.analysis_layers.document_fidelity import outcomes
from goodall.analysis.analysis_layers.document_fidelity.outcomes import EditLines, LaterVersion


def test_lines_are_compared_without_trailing_whitespace_or_their_line_endings() -> None:
    assert outcomes.comparable_lines("one  \r\ntwo\t\nthree") == ["one", "two", "three"]


def test_an_edits_lines_are_those_it_inserted_that_reach_the_after_state_unchanged() -> None:
    before = "title\nold\n"
    middle = "title\nfirst\nsecond\n"
    # A second edit in the same group rewrote the first edit's second line.
    after = "title\nfirst\nthird\n"

    edit_lines = outcomes.lines_from_replay([before, middle, after], after)

    assert edit_lines == [EditLines((1,), ("old",)), EditLines((2,), ("second",))]


def test_blank_lines_are_neither_written_nor_removed() -> None:
    edit_lines = outcomes.lines_from_replay(["a\n\nb\n", "a\nc\n\n\nb\n"], "a\nc\n\n\nb\n")

    assert edit_lines == [EditLines((1,), ())]


def test_when_the_after_backup_differs_from_the_replay_lines_changed_in_between_are_not_the_agents() -> None:
    edit_lines = outcomes.lines_from_replay(["old\n", "new-1\nnew-2\n"], "new-1\nperson\n")

    assert edit_lines == [EditLines((0,), ("old",))]


def test_without_a_replay_an_edits_lines_are_the_changed_lines_its_own_input_wrote() -> None:
    edit_lines = outcomes.lines_from_backups(
        "title\ndraft\nend\n", "title\nnew\nother\nend\n", new_texts=["new\n"], old_texts=["old"]
    )

    assert edit_lines == EditLines((1,), ())


def test_edit_input_texts_are_what_each_tool_writes_and_replaces() -> None:
    assert outcomes.edit_input_texts("Edit", {"old_string": "a", "new_string": "b"}) == (["b"], ["a"])
    multi = {"edits": [{"old_string": "a", "new_string": "b"}, {"old_string": "c", "new_string": "d"}]}
    assert outcomes.edit_input_texts("MultiEdit", multi) == (["b", "d"], ["a", "c"])
    assert outcomes.edit_input_texts("Write", {"content": "x"}) == (["x"], [])
    assert outcomes.edit_input_texts("Edit", {"old_string": "a"}) is None
    assert outcomes.edit_input_texts("NotebookEdit", {"new_source": "x"}) is None


def test_with_no_later_versions_nothing_is_said_about_survival() -> None:
    outcome = outcomes.follow(EditLines((0,), ("old",)), "new\n", [])

    assert outcome == outcomes.Outcome(0, None, None, None, None, None, None, None, None)


def test_survival_compares_with_the_latest_version_while_rework_counts_any_later_change() -> None:
    # The person changed the agent's second line, then changed it back.
    later_versions = [
        LaterVersion("a\nperson\n", outcomes.OUTSIDE_AGENT),
        LaterVersion("a\nb\n", outcomes.AGENT_UNPROMPTED),
    ]

    outcome = outcomes.follow(EditLines((0, 1), ()), "a\nb\n", later_versions)

    assert outcome == outcomes.Outcome(2, 2, 1, 0, 1.0, 0.5, None, True, outcomes.OUTSIDE_AGENT)


def test_a_removed_line_is_restored_when_a_later_version_inserts_it_again() -> None:
    later_versions = [LaterVersion("old-1\nnew-2\nunrelated\n", outcomes.AGENT_AFTER_HUMAN_PROMPT)]

    outcome = outcomes.follow(EditLines((0, 1), ("old-1", "old-2")), "new-1\nnew-2\n", later_versions)

    assert outcome == outcomes.Outcome(1, 1, 1, 1, 0.5, 0.5, 0.5, True, outcomes.AGENT_AFTER_HUMAN_PROMPT)


def test_who_changed_it_later_is_whoever_made_the_first_later_version_that_reworked_or_restored_something() -> None:
    later_versions = [
        LaterVersion("a\nb\nc\n", outcomes.AGENT_UNPROMPTED),  # touches nothing of the edit's
        LaterVersion("a\nc\n", outcomes.AGENT_AFTER_HUMAN_PROMPT),
        LaterVersion("c\n", outcomes.OUTSIDE_AGENT),
    ]

    outcome = outcomes.follow(EditLines((0, 1), ()), "a\nb\n", later_versions)

    assert outcome.changed_later_by == outcomes.AGENT_AFTER_HUMAN_PROMPT


def test_rework_is_large_only_above_the_threshold() -> None:
    assert outcomes.LARGE_REWORK_THRESHOLD == 0.10
    assert outcomes.is_large_rework(0.11) is True
    assert outcomes.is_large_rework(0.10) is False


def test_when_several_made_a_later_version_the_precedence_picks_one() -> None:
    every_maker = {
        outcomes.UNKNOWN,
        outcomes.AGENT_UNPROMPTED,
        outcomes.AGENT_AFTER_HUMAN_PROMPT,
        outcomes.OUTSIDE_AGENT,
    }
    assert outcomes.by_precedence(every_maker) == outcomes.OUTSIDE_AGENT
    assert outcomes.by_precedence({outcomes.AGENT_UNPROMPTED, outcomes.UNKNOWN}) == outcomes.AGENT_UNPROMPTED
    assert outcomes.by_precedence(set()) == outcomes.UNKNOWN

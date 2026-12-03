"""Unit tests for goodall.analysis.analysis_layers.document_fidelity.sufficiency: the counts and the headline.

The counting tests build a small `delegated_edits` table and a small timeline
in memory, holding only the columns the counts read, attach the timeline as
`timeline` the way the layer's own database has it attached, and count. The
headline tests hand the headline counts directly. Every value is synthetic.
"""

import sqlite3

import pytest

from goodall.analysis.analysis_layers.document_fidelity import sufficiency


def test_every_tool_the_timeline_names_falls_in_one_group_from_the_fixed_list() -> None:
    assert sufficiency.tool_group("Edit") == "file_edit"
    assert sufficiency.tool_group("NotebookEdit") == "file_edit"
    assert sufficiency.tool_group("Grep") == "file_read"
    assert sufficiency.tool_group("Bash") == "shell"
    assert sufficiency.tool_group("WebFetch") == "web_research"
    assert sufficiency.tool_group("Task") == "subagent"
    assert sufficiency.tool_group("TodoWrite") == "other"
    assert sufficiency.tool_group("mcp_tool") == "other"
    assert sufficiency.tool_group(None) == "other"
    assert sufficiency.TOOL_GROUPS == ("file_edit", "file_read", "shell", "web_research", "subagent", "other")


def test_only_file_edits_are_tied_to_an_outcome_today() -> None:
    assert sufficiency.GROUPS_TIED_TO_AN_OUTCOME == ("file_edit",)


EDITS_SCHEMA = """
CREATE TABLE delegated_edits (
    id INTEGER PRIMARY KEY,
    edited_at TEXT NOT NULL,
    instruction_found INTEGER NOT NULL,
    before_state_found INTEGER NOT NULL,
    after_state_found INTEGER NOT NULL,
    lines_basis TEXT NOT NULL,
    later_state_observed INTEGER NOT NULL,
    analyzable INTEGER NOT NULL,
    edited_text_file_notices INTEGER NOT NULL,
    lines_written INTEGER,
    lines_surviving INTEGER,
    lines_reworked INTEGER,
    lines_removed INTEGER,
    lines_restored INTEGER
);
"""

TIMELINE_SCHEMA = """
CREATE TABLE timeline.entries (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    source TEXT NOT NULL,
    actor TEXT,
    kind TEXT NOT NULL,
    tool TEXT,
    in_subagent INTEGER NOT NULL
);
CREATE TABLE timeline.work_blocks (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL
);
"""

BLOCK_STARTED_AT = "2026-11-16T09:30:00.000000Z"
BLOCK_ENDED_AT = "2026-11-16T10:30:00.000000Z"
INSIDE = "2026-11-16T09:40:00.000000Z"
IN_THE_BLOCKS_LAST_SECOND = "2026-11-16T10:30:00.500000Z"
OUTSIDE = "2026-11-16T11:00:00.000000Z"


@pytest.fixture
def connection() -> sqlite3.Connection:
    """An in-memory layer database with an in-memory timeline attached as `timeline`, holding one work block."""
    connection = sqlite3.connect(":memory:")
    connection.execute("ATTACH DATABASE ':memory:' AS timeline")
    connection.executescript(EDITS_SCHEMA + TIMELINE_SCHEMA)
    connection.execute(
        "INSERT INTO timeline.work_blocks (started_at, ended_at) VALUES (?, ?)", (BLOCK_STARTED_AT, BLOCK_ENDED_AT)
    )
    return connection


def add_edit(
    connection: sqlite3.Connection,
    edited_at: str = INSIDE,
    analyzable: bool = True,
    lines: tuple[int | None, ...] = (4, 3, 1, 2, 1),
    notices: int = 0,
) -> None:
    """One row of `delegated_edits`: analyzable with these line counts (written, surviving, reworked, removed,
    restored), or lacking its before-state, its lines unmeasured."""
    found: tuple[object, ...]
    if analyzable:
        found = (1, 1, 1, "replay", 1, 1)
    else:
        found = (1, 0, 1, "not_measured", 1, 0)
    connection.execute(
        "INSERT INTO delegated_edits (edited_at, instruction_found, before_state_found, after_state_found, "
        "lines_basis, later_state_observed, analyzable, edited_text_file_notices, lines_written, lines_surviving, "
        "lines_reworked, lines_removed, lines_restored) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (edited_at, *found, notices, *lines),
    )


def add_entry(
    connection: sqlite3.Connection,
    tool: str | None,
    at: str = INSIDE,
    source: str = "claude",
    actor: str | None = "ai",
    kind: str = "tool_call",
    in_subagent: bool = False,
) -> None:
    connection.execute(
        "INSERT INTO timeline.entries (started_at, ended_at, source, actor, kind, tool, in_subagent) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (at, at, source, actor, kind, tool, 1 if in_subagent else 0),
    )


def test_an_empty_record_gives_every_count_as_zero_apart_from_the_work_block(connection: sqlite3.Connection) -> None:
    counts = sufficiency.count_sufficiency(connection)

    assert counts["analyzable_edits"] == 0
    assert counts["analyzable_lines_written"] == 0
    assert counts["ai_tool_calls"] == 0
    assert counts["ai_tool_calls_not_tied_to_an_outcome"] == 0
    assert counts["tool_group_tied_to_an_outcome_file_edit"] == 1
    assert counts["work_blocks"] == 1
    for name, value in counts.items():
        assert isinstance(value, int), name


def test_the_edit_counts_say_what_each_edit_lacks_and_sum_lines_over_analyzable_edits_only(
    connection: sqlite3.Connection,
) -> None:
    add_edit(connection, notices=2)
    add_edit(connection, analyzable=False, lines=(None, None, None, None, None))
    # An analyzable edit made outside every work block is still summed, and counted as outside.
    add_edit(connection, edited_at=OUTSIDE, lines=(10, 10, 0, 0, 0))

    counts = sufficiency.count_sufficiency(connection)

    assert counts["edits_lacking_before_state"] == 1
    assert counts["edits_lacking_measured_lines"] == 1
    assert counts["edits_lacking_instruction"] == 0
    assert counts["edits_lacking_later_state"] == 0
    assert counts["analyzable_edits"] == 2
    assert (
        counts["analyzable_lines_written"],
        counts["analyzable_lines_surviving"],
        counts["analyzable_lines_reworked"],
        counts["analyzable_lines_removed"],
        counts["analyzable_lines_restored"],
    ) == (14, 13, 1, 2, 1)
    assert counts["edits_with_edited_text_file_notices"] == 1
    assert counts["delegated_edits_outside_work_blocks"] == 1


def test_agent_tool_calls_are_counted_by_group_and_by_whether_they_fall_in_a_work_block(
    connection: sqlite3.Connection,
) -> None:
    add_entry(connection, "Edit")
    add_entry(connection, "WebSearch")
    add_entry(connection, "WebFetch", at=IN_THE_BLOCKS_LAST_SECOND)
    add_entry(connection, "Bash", at=OUTSIDE)
    add_entry(connection, "Read", in_subagent=True)
    add_entry(connection, "mcp_tool")
    # Not agent tool calls: a person's action, a tool's result, a harness line.
    add_entry(connection, None, actor="human", kind="typed_prompt")
    add_entry(connection, "Bash", kind="tool_result")
    add_entry(connection, "Bash", actor="harness")
    add_entry(connection, None, source="activitywatch", actor="human", kind="application_focus")

    counts = sufficiency.count_sufficiency(connection)

    assert counts["ai_tool_calls"] == 6
    assert counts["ai_tool_calls_file_edit"] == 1
    assert counts["ai_tool_calls_web_research"] == 2
    assert counts["ai_tool_calls_shell"] == 1
    assert counts["ai_tool_calls_file_read"] == 1
    assert counts["ai_tool_calls_other"] == 1
    assert counts["ai_tool_calls_subagent"] == 0
    assert counts["ai_tool_calls_tied_to_an_outcome"] == 1
    assert counts["ai_tool_calls_not_tied_to_an_outcome"] == 5
    assert counts["ai_tool_calls_in_subagents"] == 1
    assert counts["ai_tool_calls_outside_work_blocks"] == 1
    assert counts["bash_calls"] == 1
    assert counts["timeline_entries_from_claude"] == 9
    assert counts["timeline_entries_from_activitywatch"] == 1
    assert counts["timeline_entries_from_record_repo"] == 0


def test_the_counts_are_written_one_row_per_measure(connection: sqlite3.Connection) -> None:
    sufficiency.write_sufficiency(connection, {"analyzable_edits": 2, "ai_tool_calls": 7})

    rows = connection.execute("SELECT name, value FROM sufficiency ORDER BY id").fetchall()
    assert rows == [("analyzable_edits", 2), ("ai_tool_calls", 7)]


# ---------------------------------------------------------------------------
# The headline


def test_a_share_is_a_whole_percent_and_a_division_by_zero_is_not_measurable() -> None:
    assert sufficiency.percent(1, 2) == "50%"
    assert sufficiency.percent(2, 3) == "67%"
    assert sufficiency.percent(0, 5) == "0%"
    assert sufficiency.percent(5, 5) == "100%"
    assert sufficiency.percent(1, 1000) == "under 1%"
    assert sufficiency.percent(999, 1000) == "over 99%"
    assert sufficiency.percent(0, 0) is None


def headline_counts(**changes: int) -> dict[str, int]:
    """Counts for the headline: nothing at all, apart from what `changes` sets."""
    counts = {}
    for name in sufficiency.HEADLINE_COUNTS:
        counts[name] = 0
    counts.update(changes)
    return counts


def test_the_headline_gives_the_shares_of_analyzable_edits() -> None:
    counts = headline_counts(
        delegated_edits=4,
        analyzable_edits=3,
        analyzable_lines_written=10,
        analyzable_lines_surviving=8,
        analyzable_lines_reworked=3,
        analyzable_lines_removed=4,
        analyzable_lines_restored=1,
    )

    sentences = sufficiency.headline(counts, "9")

    assert sentences[0] == (
        "4 delegated edits; 75% analyzable; of those, 80% of agent-written lines survived, 30% were reworked, "
        "25% of removed lines were restored."
    )
    assert "No other delegation events were found." in sentences
    assert any("rules version 9" in sentence for sentence in sentences)


def test_the_headline_with_no_edits_reports_the_other_delegation_events() -> None:
    counts = headline_counts(
        ai_tool_calls_web_research=5,
        ai_tool_calls_subagent=1,
        ai_tool_calls_not_tied_to_an_outcome=6,
        ai_tool_calls_outside_work_blocks=2,
        bash_calls=0,
    )

    sentences = sufficiency.headline(counts, "9")

    assert sentences[0].startswith("No delegated edits")
    assert "not measurable" in sentences[0]
    assert sentences[1] == (
        "6 other delegation events (5 web research, 1 subagent) are not tied to an outcome by this layer."
    )
    assert any("2 agent tool calls were outside every work block" in sentence for sentence in sentences)

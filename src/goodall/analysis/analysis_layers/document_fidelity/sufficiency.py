"""How much of the agent's delegation the `document_fidelity` layer can tie to an outcome, and how much it cannot.

The layer follows one kind of delegation, an edit made through the agent's
file-editing tools, into the file's later versions. A real work block holds
much else: web research, shell commands, subagents, reading files. Before
anyone reads the layer's survival and rework as a finding about delegation,
they need to know how much of the delegation those numbers stand for. This
module answers that with plain counts, and builds a headline from them.

What it writes: the table `sufficiency`, one row per measure, `name` and
`value`. It holds only whole numbers under names from a fixed list (ADR
0019). The headline is never stored. It is built from the counts each time
it is shown, so a reader of the database can always rebuild it, and no
sentence goes stale against the numbers.

Where each count comes from:

- The edit counts read the layer's own `delegated_edits` rows, which hold
  the per-edit columns `instruction_found`, `before_state_found`,
  `after_state_found`, `later_state_observed` and `analyzable`
  (goodall.analysis.analysis_layers.document_fidelity.delegated_edits).
- Every other count reads the attached timeline's own columns: an agent
  tool call is an entry of kind `tool_call` whose actor is `ai`, its tool is
  the timeline's `tool`, and whether it was in a work block is read from
  `timeline.work_blocks` by the overlap rule `goodall timeline` uses. No raw
  record is read here. A count that would need something the timeline does
  not hold is left out and listed as a limit in
  docs/analysis/analysis-layers/document_fidelity.md, "Sufficiency report".

Who calls it: goodall.analysis.analysis_layers.document_fidelity.build, after
`delegated_edits` is written, and goodall.analysis.analyze_command through the
layer's `headline`, which calls `headline` here with the counts.
"""

import sqlite3
from datetime import datetime, timedelta

from goodall.analysis.analysis_layers.document_fidelity.delegated_edits import EDIT_TOOLS
from goodall.analysis.analysis_layers.document_fidelity.outcomes import NOT_MEASURED
from goodall.attribution.timeline import parse_time
from goodall.attribution.timeline_entries import KIND_TOOL_CALL, SOURCES

# The groups an agent tool call falls in, a fixed list. A tool not named in
# TOOL_GROUP_BY_TOOL, including every MCP tool and every tool the timeline
# does not list, is `other`.
FILE_EDIT = "file_edit"
FILE_READ = "file_read"
SHELL = "shell"
WEB_RESEARCH = "web_research"
SUBAGENT = "subagent"
OTHER = "other"
TOOL_GROUPS = (FILE_EDIT, FILE_READ, SHELL, WEB_RESEARCH, SUBAGENT, OTHER)

# Which tools are in which group, by the name the timeline keeps
# (goodall.attribution.timeline_entries.KNOWN_TOOLS). `Task` is the older name of
# `Agent`; `SendMessage` continues a subagent already started. The
# background-task and to-do tools (`TaskCreate`, `TaskOutput` and the rest)
# are `other`, since what they hand off is not always a subagent.
TOOL_GROUP_BY_TOOL = {
    "Read": FILE_READ,
    "Glob": FILE_READ,
    "Grep": FILE_READ,
    "LS": FILE_READ,
    "NotebookRead": FILE_READ,
    "Bash": SHELL,
    "BashOutput": SHELL,
    "KillShell": SHELL,
    "WebSearch": WEB_RESEARCH,
    "WebFetch": WEB_RESEARCH,
    "Agent": SUBAGENT,
    "Task": SUBAGENT,
    "SendMessage": SUBAGENT,
}
for edit_tool in EDIT_TOOLS:
    TOOL_GROUP_BY_TOOL[edit_tool] = FILE_EDIT

# The groups this layer follows to an outcome. Today only edits through the
# agent's file-editing tools are; a group joins this list only when a rule
# ties its calls to an outcome, with a new rules version.
GROUPS_TIED_TO_AN_OUTCOME = (FILE_EDIT,)

# How the headline names each group not tied to an outcome, in the order it lists them.
GROUP_WORDS = {
    WEB_RESEARCH: "web research",
    SHELL: "shell",
    SUBAGENT: "subagent",
    FILE_READ: "file read",
    OTHER: "other",
}

# The tool whose file changes the layer cannot see (docs, "Limits").
BASH_TOOL = "Bash"

SCHEMA = """
CREATE TABLE sufficiency (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    value INTEGER NOT NULL
);
"""

# The counts the headline reads. Every one is always in the layer's counts.
HEADLINE_COUNTS = (
    "delegated_edits",
    "analyzable_edits",
    "analyzable_lines_written",
    "analyzable_lines_surviving",
    "analyzable_lines_reworked",
    "analyzable_lines_removed",
    "analyzable_lines_restored",
    "ai_tool_calls_not_tied_to_an_outcome",
    *(f"ai_tool_calls_{group}" for group in TOOL_GROUPS),
    "ai_tool_calls_outside_work_blocks",
    "bash_calls",
    "changed_later_by_outside_agent",
)


def tool_group(tool: str | None) -> str:
    """The group from TOOL_GROUPS that a tool, by the name the timeline keeps, falls in."""
    if tool is None:
        return OTHER
    return TOOL_GROUP_BY_TOOL.get(tool, OTHER)


def count_sufficiency(connection: sqlite3.Connection) -> dict[str, int]:
    """Count what the layer can and cannot tie to an outcome, reading `delegated_edits` and the attached timeline.

    `connection` is the layer's database, already holding `delegated_edits`,
    with the timeline attached as `timeline`. Every count is always given,
    0 when there is nothing to count, so `--json` keeps one shape.
    """
    work_blocks = read_work_blocks(connection)
    counts = count_edits(connection, work_blocks)
    counts.update(count_tool_calls(connection, work_blocks))
    counts.update(count_entries_by_source(connection))
    counts["work_blocks"] = len(work_blocks)
    return counts


def count_edits(connection: sqlite3.Connection, work_blocks: list[tuple[datetime, datetime]]) -> dict[str, int]:
    """What the delegated edits lack, how many are analyzable, and the line totals over the analyzable ones."""
    row = connection.execute(
        "SELECT "
        "COALESCE(SUM(instruction_found = 0), 0), "
        "COALESCE(SUM(before_state_found = 0), 0), "
        "COALESCE(SUM(after_state_found = 0), 0), "
        "COALESCE(SUM(lines_basis = ?), 0), "
        "COALESCE(SUM(later_state_observed = 0), 0), "
        "COALESCE(SUM(analyzable), 0), "
        "COALESCE(SUM(CASE WHEN analyzable = 1 THEN lines_written END), 0), "
        "COALESCE(SUM(CASE WHEN analyzable = 1 THEN lines_surviving END), 0), "
        "COALESCE(SUM(CASE WHEN analyzable = 1 THEN lines_reworked END), 0), "
        "COALESCE(SUM(CASE WHEN analyzable = 1 THEN lines_removed END), 0), "
        "COALESCE(SUM(CASE WHEN analyzable = 1 THEN lines_restored END), 0), "
        "COALESCE(SUM(edited_text_file_notices > 0), 0) "
        "FROM delegated_edits",
        (NOT_MEASURED,),
    ).fetchone()
    names = (
        "edits_lacking_instruction",
        "edits_lacking_before_state",
        "edits_lacking_after_state",
        "edits_lacking_measured_lines",
        "edits_lacking_later_state",
        "analyzable_edits",
        "analyzable_lines_written",
        "analyzable_lines_surviving",
        "analyzable_lines_reworked",
        "analyzable_lines_removed",
        "analyzable_lines_restored",
        "edits_with_edited_text_file_notices",
    )
    counts = {}
    for name, value in zip(names, row, strict=True):
        counts[name] = int(value)
    outside = 0
    for (edited_at,) in connection.execute("SELECT edited_at FROM delegated_edits"):
        moment = parse_time(edited_at)
        if not is_inside_a_work_block(moment, moment, work_blocks):
            outside += 1
    counts["delegated_edits_outside_work_blocks"] = outside
    return counts


def count_tool_calls(connection: sqlite3.Connection, work_blocks: list[tuple[datetime, datetime]]) -> dict[str, int]:
    """Every agent tool call in the timeline, by group, by whether it is tied to an outcome, and by where it was."""
    counts = {"ai_tool_calls": 0}
    for group in TOOL_GROUPS:
        counts[f"ai_tool_calls_{group}"] = 0
    for group in TOOL_GROUPS:
        counts[f"tool_group_tied_to_an_outcome_{group}"] = 1 if group in GROUPS_TIED_TO_AN_OUTCOME else 0
    counts["ai_tool_calls_tied_to_an_outcome"] = 0
    counts["ai_tool_calls_not_tied_to_an_outcome"] = 0
    counts["ai_tool_calls_in_subagents"] = 0
    counts["ai_tool_calls_outside_work_blocks"] = 0
    counts["bash_calls"] = 0
    rows = connection.execute(
        "SELECT tool, in_subagent, started_at, ended_at FROM timeline.entries WHERE kind = ? AND actor = 'ai'",
        (KIND_TOOL_CALL,),
    )
    for tool, in_subagent, started_at, ended_at in rows:
        group = tool_group(tool)
        counts["ai_tool_calls"] += 1
        counts[f"ai_tool_calls_{group}"] += 1
        if group in GROUPS_TIED_TO_AN_OUTCOME:
            counts["ai_tool_calls_tied_to_an_outcome"] += 1
        else:
            counts["ai_tool_calls_not_tied_to_an_outcome"] += 1
        if in_subagent:
            counts["ai_tool_calls_in_subagents"] += 1
        if tool == BASH_TOOL:
            counts["bash_calls"] += 1
        call_started_at = parse_time(started_at)
        call_ended_at = parse_time(ended_at) if ended_at is not None else call_started_at
        if not is_inside_a_work_block(call_started_at, call_ended_at, work_blocks):
            counts["ai_tool_calls_outside_work_blocks"] += 1
    return counts


def count_entries_by_source(connection: sqlite3.Connection) -> dict[str, int]:
    """How many timeline entries each source gave: the Claude family, ActivityWatch and the record repo.

    The timeline has no fixed list of application categories, so time spent
    in other applications cannot be given by category; the count of entries
    from each source is what it holds.
    """
    counts = {}
    for source in SOURCES:
        counts[f"timeline_entries_from_{source}"] = 0
    for source, entry_count in connection.execute("SELECT source, COUNT(*) FROM timeline.entries GROUP BY source"):
        name = f"timeline_entries_from_{source}"
        if name in counts:
            counts[name] = int(entry_count)
    return counts


def read_work_blocks(connection: sqlite3.Connection) -> list[tuple[datetime, datetime]]:
    """When each ended work block in the timeline began and ended."""
    work_blocks = []
    for started_at, ended_at in connection.execute("SELECT started_at, ended_at FROM timeline.work_blocks"):
        work_blocks.append((parse_time(started_at), parse_time(ended_at)))
    return work_blocks


def is_inside_a_work_block(
    started_at: datetime, ended_at: datetime, work_blocks: list[tuple[datetime, datetime]]
) -> bool:
    """Whether any part of something that ran from `started_at` to `ended_at` was inside a work block.

    The rule `goodall timeline` uses (goodall.attribution.timeline.read_entries_overlapping):
    both ends count, and so does the whole of the work block's last second.
    """
    for block_started_at, block_ended_at in work_blocks:
        if started_at < block_ended_at + timedelta(seconds=1) and ended_at >= block_started_at:
            return True
    return False


def write_sufficiency(connection: sqlite3.Connection, counts: dict[str, int]) -> None:
    """Create `sufficiency` and write each count as one row, in the order given."""
    connection.executescript(SCHEMA)
    for name, value in counts.items():
        connection.execute("INSERT INTO sufficiency (name, value) VALUES (?, ?)", (name, value))


# ---------------------------------------------------------------------------
# The headline


def percent(numerator: int, denominator: int) -> str | None:
    """A share as a whole percent, or None when the denominator is 0 and the share is not measurable.

    A share that is above 0 but rounds to 0 is "under 1%", and one below
    the whole that rounds to 100 is "over 99%", so rounding never turns
    some into none or most into all.
    """
    if denominator == 0:
        return None
    whole = round(numerator * 100 / denominator)
    if numerator > 0 and whole == 0:
        return "under 1%"
    if numerator < denominator and whole == 100:
        return "over 99%"
    return f"{whole}%"


def plural(count: int, singular: str, plural_form: str) -> str:
    """The count with the noun that agrees with it: "1 delegated edit", "2 delegated edits"."""
    if count == 1:
        return f"{count} {singular}"
    return f"{count} {plural_form}"


def headline(counts: dict[str, int], rules_version: str) -> list[str]:
    """The sufficiency headline, as sentences built from the layer's counts. Never stored; built when shown.

    It says what share of the delegated edits can be analyzed and what
    became of their lines, then how much other delegation the layer counts
    but does not follow, then what it cannot see, then the rules version
    and the main limits.
    """
    return [
        edits_sentence(counts),
        other_delegation_sentence(counts),
        unseen_sentence(counts),
        f"document_fidelity rules version {rules_version}. {LIMITS_SENTENCE}",
    ]


LIMITS_SENTENCE = (
    "Main limits: only the Claude family's agents are read; a file changed through Bash or outside Claude Code "
    "shows only as a later backup of a file the agent also edited; lines are followed only to the last backup "
    "Claude Code took in the same Claude session; an edit needs an instruction, a before-state, an after-state "
    "and a later version to be analyzable (docs/analysis/analysis-layers/document_fidelity.md)."
)


def edits_sentence(counts: dict[str, int]) -> str:
    """How many delegated edits, what share is analyzable, and the three line shares over the analyzable ones."""
    delegated_edits = counts["delegated_edits"]
    if delegated_edits == 0:
        return (
            "No delegated edits: the agent changed no file through its edit tools, so the share analyzable, "
            "survival, rework and restoration are not measurable."
        )
    analyzable_share = percent(counts["analyzable_edits"], delegated_edits)
    written = counts["analyzable_lines_written"]
    removed = counts["analyzable_lines_removed"]
    surviving_share = percent(counts["analyzable_lines_surviving"], written)
    reworked_share = percent(counts["analyzable_lines_reworked"], written)
    restored_share = percent(counts["analyzable_lines_restored"], removed)
    if surviving_share is None:
        survived = "survival of agent-written lines is not measurable"
    else:
        survived = f"{surviving_share} of agent-written lines survived"
    if reworked_share is None:
        reworked = "rework is not measurable"
    else:
        reworked = f"{reworked_share} were reworked"
    if restored_share is None:
        restored = "restoration of removed lines is not measurable"
    else:
        restored = f"{restored_share} of removed lines were restored"
    edits = plural(delegated_edits, "delegated edit", "delegated edits")
    return f"{edits}; {analyzable_share} analyzable; of those, {survived}, {reworked}, {restored}."


def other_delegation_sentence(counts: dict[str, int]) -> str:
    """How many agent tool calls the layer counts but does not tie to an outcome, by group."""
    not_tied = counts["ai_tool_calls_not_tied_to_an_outcome"]
    if not_tied == 0:
        return "No other delegation events were found."
    parts = []
    for group, words in GROUP_WORDS.items():
        if group in GROUPS_TIED_TO_AN_OUTCOME:
            continue
        group_count = counts[f"ai_tool_calls_{group}"]
        if group_count > 0:
            parts.append(f"{group_count} {words}")
    events = plural(not_tied, "other delegation event", "other delegation events")
    verb = "is" if not_tied == 1 else "are"
    return f"{events} ({', '.join(parts)}) {verb} not tied to an outcome by this layer."


def unseen_sentence(counts: dict[str, int]) -> str:
    """What the layer cannot see: Bash's file changes, changes outside the agent, and calls outside work blocks."""
    bash_calls = plural(counts["bash_calls"], "Bash call", "Bash calls")
    outside_agent = plural(counts["changed_later_by_outside_agent"], "edit was", "edits were")
    outside_blocks_count = counts["ai_tool_calls_outside_work_blocks"]
    outside_blocks = plural(outside_blocks_count, "agent tool call was", "agent tool calls were")
    return (
        f"Not seen: what {bash_calls} changed in files. Seen only as a later backup: {outside_agent} changed later "
        f"outside the agent. {outside_blocks} outside every work block."
    )

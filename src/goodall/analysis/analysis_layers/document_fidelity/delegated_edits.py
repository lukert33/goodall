"""Find every delegated edit in the timeline and join it to its instruction, its result and its before-state.

A **delegated edit** (GLOSSARY.md) is a timeline entry of kind `tool_call`,
labeled `ai`, whose tool is one of EDIT_TOOLS. The timeline keeps the tool's
name, because all four are on its list of tools, so the edits are read from
the attached timeline alone. What the timeline does not keep (the call's
`tool_use_id`, and the path of the file it edits) is read from the raw
transcript line the entry points at, read-only, and the path is used only
to name the file by its hash.

Who calls it: goodall.analysis.analysis_layers.document_fidelity.build, with its own
database open and the timeline attached as `timeline`. The rules are
written out for people in docs/analysis/analysis-layers/document_fidelity.md; change
a rule, that page and the layer's RULES_VERSION together.

Each edit is joined to three things:

(a) **Its instruction**: the last entry before it, in the same transcript,
    whose actor is `human` and whose kind is one of PROMPT_KINDS, the
    prompts that reached the agent. A blocked prompt never reached it, and a
    prompt sent through the SDK has no actor in the timeline, because whether
    the person sent it is undecided (docs/attribution/timeline.md, rule 2). "Before" is
    by line number, so two entries at one moment cannot be misordered.

(b) **Its result**: the `tool_result` block, in the same transcript, whose
    `tool_use_id` is the call's `id`. Its event address is the timeline's
    `tool_result` entry for that block. A result line that carries the
    person's decision (an approval or a refusal) gives the timeline that
    action instead of a tool result (docs/attribution/timeline.md, rule 4), so then the
    address is the person's action on that line. `result_outcome` is read
    from the block's `is_error`.

(c) **Its before-state**: the latest backup of the file that Claude Code
    took at or before the edit.

What the before-state rule relies on. The test fixtures hold only empty
snapshots, so this was worked out from the development account's own Claude
Code 2.1 transcripts and file-history folders on 2026-11-30, by reading their
structure and never their text:

- Claude Code keeps a Claude session's backups in
  `file-history/<session id>/`, which goodall.capture.claude_family copies to
  `claude-config/<config folder, dashed>/file-history/<session id>/` in the
  log directory. A backup is named `<file key>@v<version>`. The file key is
  the first 16 hex digits of the SHA-256 of the file's absolute path: it
  held for every backup named in 345 transcripts whose file an edit tool
  had named. file_key_for computes it from the call's own path, so a file
  is named the same whether or not a backup of it exists.
- A `file-history-snapshot` line follows each prompt the person sends. Its
  `messageId` is that prompt's `uuid`, and `snapshot.trackedFileBackups`
  maps each file the agent has edited in the Claude session (a path relative
  to the session's folder, or absolute outside it, which this layer never
  reads) to the latest backup: `backupFileName`, `version` and `backupTime`.
  When the file changed since its last backup, a new version is taken at
  that moment, so `backupTime` is the prompt's time; otherwise the old entry
  is repeated. `backupFileName` is null when there is no copy to keep (the
  file did not exist); that is no before-state. No line had
  `isSnapshotUpdate: true`; if one does, its backups are read the same way.
- Version 1 is taken just before the agent's first edit of the file in the
  Claude session, and is in no snapshot line. So it is at or before every
  edit of that file in the session, and it is the before-state when no
  backup named in a snapshot is. A file the agent created has none.
- Subagents' transcripts hold no snapshot lines. A subagent's edit is read
  against the snapshots of the Claude session whose folder holds it.

So the before-state is exact for the first edit of a file in each turn, and
for later edits in the same turn it is the file as the turn began.
`before_backup_version` names the backup chosen, and `before_state_found` is
1 only when that backup is in the log directory's copy.

Then each file's edits are checked against what came after:

(d) **Its replay**: the edits of one file that share a before-state (in one
    Claude session, with one `before_backup_version`; usually one turn's)
    are applied in timeline order to that backup, by the text rules in
    goodall.analysis.analysis_layers.document_fidelity.replays, and the result is
    compared with the file's **next backup**: the earliest backup of the
    file that a snapshot line names with a `backupTime` after the group's
    last edit. That is the backup Claude Code took at the first prompt
    after the file last changed. A snapshot that repeats the before-state
    keeps that backup's own older `backupTime`, so it is never the next
    backup, and every agent edit of the file before the next backup is in
    the group (it would otherwise have had a later before-state). So a
    difference is a change made by something other than the agent's edit
    tools between the before-state and the next backup.

    Claude Code also writes an `attachment` line of type `edited_text_file`
    when it notices that a file it had read changed outside the agent. The
    timeline lists that line as a plain `entry` with `line_type`
    `attachment` (docs/attribution/human-action-rules.md, "Looked for and not made a
    kind"), so it is read here from the raw line: its `filename` gives the
    file's key and its `timestamp` the moment. A notice counts for a group
    when it falls after the group's first edit and before the agent's first
    edit of the file in its next group, read from the Claude session's own
    transcript and from each transcript holding one of the group's edits.

    Every edit in a group gets the same replay columns, since the backups
    hold the file only at their ends.

And then each edit is followed into the file's later versions:

(e) **Its outcome**: the lines the edit wrote and removed, followed through
    the **later versions**, the backups of the file a snapshot line names
    with a version above the edit's after-state, by the text rules in
    goodall.analysis.analysis_layers.document_fidelity.outcomes. How the edit's lines
    are found depends on its replay, and `lines_basis` records which way
    was used: from the replay when it matches, from the replay kept where
    the after backup agrees when it differs, from the two backups and the
    edit's own input when it could not be replayed, and not at all when no
    after backup (or, without a replay, no before backup) can be read.

    Who made each later version is read from the groups of edits of the
    file whose before-state is at or after the version before it and
    before this one. A group's edits that ran are the agent's, prompted or
    not by whether they have an instruction; a group that changed outside
    the agent (rule d) adds `outside_agent`; an edit with no result adds
    `unknown`. A later version with no group at all was taken because the
    file changed while the agent's edit tools did not touch it, which is
    what a replay of no edits would show, so it is `outside_agent`.

And each edit is described, so outcomes can be read by kind of document:

(f) **Its document**: the five characteristics DELEGATE-52 describes a
    document by, computed on the before-state's text by
    goodall.analysis.analysis_layers.document_fidelity.characteristics, and the
    category of the edited file, from its name's extension. The name is
    read from the call's own path, the one already read for `file_key`,
    and only the category is kept. Every edit in a group shares one
    before-state, so they share its characteristics. An edit with no
    before-state, or one that is not UTF-8 text, has none.
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path, PurePosixPath

from goodall.analysis.analysis_layers.document_fidelity import characteristics, outcomes, replays
from goodall.analysis.analysis_layers.document_fidelity.characteristics import DocumentCharacteristics
from goodall.analysis.analysis_layers.document_fidelity.outcomes import EditLines, LaterVersion, Outcome
from goodall.analysis.analysis_layers.document_fidelity.replays import ReplayStep
from goodall.attribution.timeline import parse_time
from goodall.attribution.timeline_claude import numbered_content_blocks
from goodall.attribution.timeline_entries import IN_LOG_DIRECTORY, KIND_TOOL_CALL, KIND_TOOL_RESULT
from goodall.capture import claude_family
from goodall.capture.verbatim_copies import list_folders

# The tools through which the agent edits a file, by the name a transcript
# gives them. Each is on the timeline's list of tools, so its name is kept.
EDIT_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")

# The kinds of human action that are a prompt reaching the agent (rule a).
# A relayed prompt (text the person passed on rather than typed) and a
# wrapped prompt (one an app composed around what the person sent) reach
# the agent from the person as a typed prompt does.
PROMPT_KINDS = ("typed_prompt", "queued_prompt", "relayed_prompt", "wrapped_prompt")

# Whether the tool reported an error, or never reported at all.
RESULT_OK = "ok"
RESULT_ERROR = "error"
NO_RESULT = "no_result"
RESULT_OUTCOMES = (RESULT_OK, RESULT_ERROR, NO_RESULT)

# The folder, in each copy of a Claude config folder, holding file-edit backups.
FILE_HISTORY_FOLDER_NAME = "file-history"

# How many hex digits of the SHA-256 of a file's path Claude Code names its backups with.
FILE_KEY_LENGTH = 16

SCHEMA = """
CREATE TABLE delegated_edits (
    id INTEGER PRIMARY KEY,
    kept_in TEXT NOT NULL,
    path TEXT NOT NULL,
    position INTEGER NOT NULL,
    content_block INTEGER NOT NULL,
    kind TEXT NOT NULL,
    prompt_kept_in TEXT,
    prompt_path TEXT,
    prompt_position INTEGER,
    prompt_content_block INTEGER,
    prompt_kind TEXT,
    result_kept_in TEXT,
    result_path TEXT,
    result_position INTEGER,
    result_content_block INTEGER,
    result_kind TEXT,
    tool_name TEXT NOT NULL,
    file_key TEXT,
    before_backup_version INTEGER,
    instruction_found INTEGER NOT NULL,
    before_state_found INTEGER NOT NULL,
    result_outcome TEXT NOT NULL,
    edited_at TEXT NOT NULL,
    after_backup_version INTEGER,
    after_state_found INTEGER NOT NULL,
    replay_outcome TEXT NOT NULL,
    replay_failure_reason TEXT,
    difference_lines_added INTEGER,
    difference_lines_removed INTEGER,
    changed_outside_agent INTEGER NOT NULL,
    edited_text_file_notices INTEGER NOT NULL,
    lines_basis TEXT NOT NULL,
    lines_written INTEGER,
    lines_removed INTEGER,
    later_versions_observed INTEGER NOT NULL,
    lines_surviving INTEGER,
    lines_reworked INTEGER,
    lines_restored INTEGER,
    survival REAL,
    rework REAL,
    restoration REAL,
    large_rework INTEGER,
    changed_later_by TEXT,
    later_state_observed INTEGER NOT NULL,
    analyzable INTEGER NOT NULL,
    file_category TEXT,
    before_naturalness REAL,
    before_numeric_fraction REAL,
    before_vocabulary_richness REAL,
    before_repetitiveness REAL,
    before_structural_density REAL
);
"""

# The attachment Claude Code writes when it notices a file changed outside the agent (rule d).
EDITED_TEXT_FILE_ATTACHMENT_TYPE = "edited_text_file"


@dataclass(frozen=True)
class EventAddress:
    """Where an event is, as every layer points at one (ADR 0026): never by the timeline's own `id`."""

    kept_in: str
    path: str
    position: int | None
    content_block: int | None
    kind: str


@dataclass(frozen=True)
class EditEntry:
    """One delegated edit as the timeline holds it: its address, its tool and when, and its raw record's row there."""

    address: EventAddress
    raw_record_id: int
    tool_name: str
    edited_at: str


@dataclass(frozen=True)
class EditCall:
    """What the raw transcript says about one edit call: its `id`, the path of the file it edits, and its input.

    The path and the input are held only in memory, to compute the file's
    key and to replay the edit (rule d); neither is written anywhere.
    """

    tool_use_id: str | None
    file_path: str | None
    tool_input: object = None


@dataclass(frozen=True)
class ToolResultBlock:
    """Where a tool result is in its transcript (line from 1, content block), and whether it was an error."""

    position: int
    content_block: int
    is_error: bool


@dataclass(frozen=True)
class NamedBackup:
    """A backup a `file-history-snapshot` line names: which file, which version, and when Claude Code took it."""

    file_key: str
    version: int
    backup_at: datetime


@dataclass(frozen=True)
class NoticedChange:
    """An `edited_text_file` attachment: Claude Code noticed this file changed outside the agent, at this moment."""

    file_key: str
    noticed_at: datetime


@dataclass
class TranscriptFacts:
    """What this layer reads from one raw transcript, in one pass.

    - `edit_calls`: each call to an edit tool, by (line, content block).
    - `results_by_tool_use_id`: each tool result, by the call it answers;
      the first one when a transcript holds two.
    - `named_backups`: every backup its snapshot lines name.
    - `edited_text_files`: every change outside the agent it records noticing.
    """

    edit_calls: dict[tuple[int, int], EditCall] = field(default_factory=dict)
    results_by_tool_use_id: dict[str, ToolResultBlock] = field(default_factory=dict)
    named_backups: list[NamedBackup] = field(default_factory=list)
    edited_text_files: list[NoticedChange] = field(default_factory=list)


@dataclass(frozen=True)
class Replay:
    """What rule d found for one group of edits; each column of the same name in `delegated_edits`."""

    after_backup_version: int | None
    after_state_found: bool
    replay_outcome: str
    replay_failure_reason: str | None
    difference_lines_added: int | None
    difference_lines_removed: int | None
    changed_outside_agent: bool
    edited_text_file_notices: int


@dataclass(frozen=True)
class EditOutcome:
    """What rule e found for one edit: how its lines were found, how many there were, and what became of them.

    `lines_written` and `lines_removed` are None when `lines_basis` is
    NOT_MEASURED.
    """

    lines_basis: str
    lines_written: int | None
    lines_removed: int | None
    outcome: Outcome


# What rule e records for an edit whose lines could not be found.
NOTHING_MEASURED = Outcome(0, None, None, None, None, None, None, None, None)


@dataclass
class FoundEdit:
    """One delegated edit with what rules a to c found for it, its replay once rule d has run, and its outcome (e).

    `claude_session` is the Claude session it belongs to and that session's
    own transcript, or None for a transcript path of no known shape.
    `file_category` is the edited file's category (rule f), or None when the
    call names no file; `before_characteristics` are its before-state's,
    once rule e has read that text, or None.
    """

    entry: EditEntry
    prompt: EventAddress | None
    result: EventAddress | None
    result_outcome: str
    edit_call: EditCall
    file_key: str | None
    claude_session: tuple[str, PurePosixPath] | None
    before_backup_version: int | None
    before_state_found: bool
    file_category: str | None = None
    replay: Replay | None = None
    outcome: EditOutcome | None = None
    before_characteristics: DocumentCharacteristics | None = None


# How `delegated_edits` groups a file's edits for the replay (rule d): by
# Claude session, file key and before-state version.
GroupKey = tuple[tuple[str, PurePosixPath] | None, str, int | None]


def write_delegated_edits(connection: sqlite3.Connection, log_directory: Path) -> dict[str, int]:
    """Create `delegated_edits` and fill it, one row per delegated edit in timeline order; return the counts.

    `connection` is the layer's own database with the timeline attached as
    `timeline`; the caller commits. Raw records are opened for reading only.
    """
    connection.executescript(SCHEMA)
    transcripts = TranscriptReader(log_directory)
    found_edits = []
    for edit in read_edit_entries(connection):
        found_edits.append(find_edit(connection, transcripts, edit))
    replay_every_file(found_edits, transcripts)
    follow_every_edit(found_edits, transcripts)
    counts = {
        "delegated_edits": 0,
        "with_instruction": 0,
        "with_before_state": 0,
        "with_after_state": 0,
    }
    for replay_outcome in replays.REPLAY_OUTCOMES:
        counts[f"replay_{replay_outcome}"] = 0
    counts["changed_outside_agent"] = 0
    counts["with_later_versions"] = 0
    for lines_basis in outcomes.LINES_BASES:
        counts[f"lines_basis_{lines_basis}"] = 0
    for line_count_name in OUTCOME_LINE_COUNTS:
        counts[line_count_name] = 0
    counts["large_rework"] = 0
    counts["lines_reworked_in_large_rework"] = 0
    for change_maker_value in outcomes.CHANGE_MAKERS:
        counts[f"changed_later_by_{change_maker_value}"] = 0
    for found_edit in found_edits:
        replay, edit_outcome = insert_row(connection, found_edit)
        counts["delegated_edits"] += 1
        if found_edit.prompt is not None:
            counts["with_instruction"] += 1
        if found_edit.before_state_found:
            counts["with_before_state"] += 1
        if replay.after_state_found:
            counts["with_after_state"] += 1
        counts[f"replay_{replay.replay_outcome}"] += 1
        if replay.changed_outside_agent:
            counts["changed_outside_agent"] += 1
        count_outcome(counts, edit_outcome)
    return counts


# The line totals `--json` reports, each summed over the edits whose outcome
# was measured against at least one later version, so that any two of them
# can be divided.
OUTCOME_LINE_COUNTS = ("lines_written", "lines_surviving", "lines_reworked", "lines_removed", "lines_restored")


def count_outcome(counts: dict[str, int], edit_outcome: EditOutcome) -> None:
    """Add one edit's outcome (rule e) to the counts `--json` reports."""
    outcome = edit_outcome.outcome
    counts[f"lines_basis_{edit_outcome.lines_basis}"] += 1
    if outcome.later_versions_observed > 0:
        counts["with_later_versions"] += 1
    if outcome.changed_later_by is not None:
        counts[f"changed_later_by_{outcome.changed_later_by}"] += 1
    if edit_outcome.lines_written is None or edit_outcome.lines_removed is None:
        return
    if outcome.lines_surviving is None or outcome.lines_reworked is None or outcome.lines_restored is None:
        return
    counts["lines_written"] += edit_outcome.lines_written
    counts["lines_surviving"] += outcome.lines_surviving
    counts["lines_reworked"] += outcome.lines_reworked
    counts["lines_removed"] += edit_outcome.lines_removed
    counts["lines_restored"] += outcome.lines_restored
    if outcome.large_rework:
        counts["large_rework"] += 1
        counts["lines_reworked_in_large_rework"] += outcome.lines_reworked


def find_edit(connection: sqlite3.Connection, transcripts: "TranscriptReader", edit: EditEntry) -> FoundEdit:
    """Join one delegated edit to its instruction, its result and its before-state (rules a to c)."""
    prompt = find_prompt(connection, edit)
    edit_call, tool_result = transcripts.edit_call_and_result(edit.address)
    result = None
    result_outcome = NO_RESULT
    if tool_result is not None:
        result = find_result_entry(connection, edit, tool_result)
        result_outcome = RESULT_ERROR if tool_result.is_error else RESULT_OK
    file_key = None
    file_category = None
    if edit_call.file_path is not None:
        file_key = file_key_for(edit_call.file_path)
        file_category = characteristics.file_category(PurePosixPath(edit_call.file_path).name)
    claude_session = claude_session_transcript(PurePosixPath(edit.address.path))
    before_backup_version, before_state_found = transcripts.before_state(edit, file_key)
    return FoundEdit(
        edit,
        prompt,
        result,
        result_outcome,
        edit_call,
        file_key,
        claude_session,
        before_backup_version,
        before_state_found,
        file_category,
    )


def replay_every_file(found_edits: list[FoundEdit], transcripts: "TranscriptReader") -> None:
    """Give every edit its replay (rule d), replaying together the edits of one file that share a before-state.

    `found_edits` are in timeline order, so each group's edits are in the
    order they were made, and a file's groups are in the order they began.
    """
    for found_edit in found_edits:
        if found_edit.file_key is None:
            found_edit.replay = Replay(None, False, replays.NOT_REPLAYABLE, replays.NO_FILE_PATH, None, None, False, 0)
    groups = group_by_before_state(found_edits)
    group_keys = list(groups)
    for index, group_key in enumerate(group_keys):
        claude_session, file_key, _ = group_key
        notices_until = None
        for later_key in group_keys[index + 1 :]:
            if later_key[0] == claude_session and later_key[1] == file_key:
                notices_until = parse_time(groups[later_key][0].entry.edited_at)
                break
        replay = transcripts.replay_group(groups[group_key], notices_until)
        for found_edit in groups[group_key]:
            found_edit.replay = replay


def group_by_before_state(found_edits: list[FoundEdit]) -> dict[GroupKey, list[FoundEdit]]:
    """The edits that name a file, grouped as rule d replays them, keeping timeline order within and across groups."""
    groups: dict[GroupKey, list[FoundEdit]] = {}
    for found_edit in found_edits:
        if found_edit.file_key is None:
            continue
        group_key = (found_edit.claude_session, found_edit.file_key, found_edit.before_backup_version)
        groups.setdefault(group_key, []).append(found_edit)
    return groups


def follow_every_edit(found_edits: list[FoundEdit], transcripts: "TranscriptReader") -> None:
    """Give every edit its outcome (rule e): its lines, followed through the file's later versions.

    Runs after rule d, since how an edit's lines are found depends on its
    group's replay.
    """
    for found_edit in found_edits:
        if found_edit.file_key is None:
            found_edit.outcome = EditOutcome(outcomes.NOT_MEASURED, None, None, NOTHING_MEASURED)
    groups = group_by_before_state(found_edits)
    for group_key, group in groups.items():
        claude_session, file_key, _ = group_key
        file_groups = []
        for other_key, other_group in groups.items():
            if other_key[0] == claude_session and other_key[1] == file_key:
                file_groups.append(other_group)
        follow_group(group, file_groups, transcripts)


def follow_group(group: list[FoundEdit], file_groups: list[list[FoundEdit]], transcripts: "TranscriptReader") -> None:
    """Find each edit's lines in one group and follow them through the later versions (rule e).

    `file_groups` are all the groups of the same file in the same Claude
    session, which say who made each later version.
    """
    first = group[0]
    replay = first.replay
    claude_session = first.claude_session
    file_key = first.file_key
    if replay is None or file_key is None:
        raise ValueError("Every group names a file and has been replayed before it is followed.")
    after_text = None
    later_versions: list[LaterVersion] = []
    if claude_session is not None and replay.after_backup_version is not None:
        if replay.after_state_found:
            after_text = transcripts.backup_text(claude_session[0], file_key, replay.after_backup_version)
        later_versions = transcripts.later_versions(claude_session, file_key, replay.after_backup_version, file_groups)
    before_text = None
    if claude_session is not None and first.before_state_found and first.before_backup_version is not None:
        before_text = transcripts.backup_text(claude_session[0], file_key, first.before_backup_version)
    if before_text is not None:
        # Rule f: the group's edits share one before-state.
        before_characteristics = characteristics.characteristics_of(before_text)
        for found_edit in group:
            found_edit.before_characteristics = before_characteristics
    every_edit_lines = find_each_edits_lines(group, replay.replay_outcome, before_text, after_text)
    for found_edit, (lines_basis, edit_lines) in zip(group, every_edit_lines, strict=True):
        if edit_lines is None or after_text is None:
            unmeasured = replace(NOTHING_MEASURED, later_versions_observed=len(later_versions))
            found_edit.outcome = EditOutcome(lines_basis, None, None, unmeasured)
            continue
        outcome = outcomes.follow(edit_lines, after_text, later_versions)
        found_edit.outcome = EditOutcome(lines_basis, len(edit_lines.written), len(edit_lines.removed), outcome)


def find_each_edits_lines(
    group: list[FoundEdit], replay_outcome: str, before_text: str | None, after_text: str | None
) -> list[tuple[str, EditLines | None]]:
    """For each edit in the group, the `lines_basis` used and the lines found, or NOT_MEASURED and None (rule e)."""
    not_measured: list[tuple[str, EditLines | None]] = []
    for _ in group:
        not_measured.append((outcomes.NOT_MEASURED, None))
    if after_text is None:
        return not_measured
    if replay_outcome in (replays.MATCHES, replays.DIFFERS):
        lines_basis = outcomes.REPLAY if replay_outcome == replays.MATCHES else outcomes.REPLAY_AND_AFTER_BACKUP
        found: list[tuple[str, EditLines | None]] = []
        for edit_lines in outcomes.lines_from_replay(replayed_states(before_text, group), after_text):
            found.append((lines_basis, edit_lines))
        return found
    if before_text is None:
        return not_measured
    found = []
    for found_edit in group:
        if found_edit.result_outcome == RESULT_ERROR:
            # The tool refused, so the edit wrote and removed nothing.
            found.append((outcomes.BACKUPS_AND_EDIT_INPUT, EditLines((), ())))
            continue
        input_texts = outcomes.edit_input_texts(found_edit.entry.tool_name, found_edit.edit_call.tool_input)
        if found_edit.result_outcome == NO_RESULT or input_texts is None:
            found.append((outcomes.NOT_MEASURED, None))
            continue
        new_texts, old_texts = input_texts
        found.append(
            (
                outcomes.BACKUPS_AND_EDIT_INPUT,
                outcomes.lines_from_backups(before_text, after_text, new_texts, old_texts),
            )
        )
    return found


def replayed_states(before_text: str | None, group: list[FoundEdit]) -> list[str]:
    """The text before the group's first edit and after each of its edits, by replaying ever longer runs of them.

    Only called for a group whose whole replay went through, so each
    shorter run goes through too. The one exception is a file that did not
    exist yet: before a Write creates it, its text is taken to be empty.
    """
    steps = replay_steps(group)
    states = [before_text if before_text is not None else ""]
    for step_count in range(1, len(steps) + 1):
        replayed = replays.replay(before_text, steps[:step_count])
        if replayed.text is None:
            states.append(states[-1])
        else:
            states.append(replayed.text)
    return states


def replay_steps(group: list[FoundEdit]) -> list[ReplayStep]:
    """A group's edits as the replay applies them (rule d), in the order they were made."""
    steps = []
    for found_edit in group:
        result_found = found_edit.result_outcome != NO_RESULT
        reported_error = found_edit.result_outcome == RESULT_ERROR
        steps.append(
            ReplayStep(found_edit.entry.tool_name, found_edit.edit_call.tool_input, result_found, reported_error)
        )
    return steps


def change_maker(groups: list[list[FoundEdit]]) -> str:
    """Who made a later version, from the groups of the file's edits made since the version before it (rule e).

    No group means the file changed while the agent's edit tools left it
    alone: a replay of no edits would differ from the new backup.
    """
    if not groups:
        return outcomes.OUTSIDE_AGENT
    makers = set()
    for group in groups:
        replay = group[0].replay
        if replay is not None and replay.changed_outside_agent:
            makers.add(outcomes.OUTSIDE_AGENT)
        for found_edit in group:
            if found_edit.result_outcome == RESULT_OK and found_edit.prompt is not None:
                makers.add(outcomes.AGENT_AFTER_HUMAN_PROMPT)
            elif found_edit.result_outcome == RESULT_OK:
                makers.add(outcomes.AGENT_UNPROMPTED)
            elif found_edit.result_outcome == NO_RESULT:
                makers.add(outcomes.UNKNOWN)
    return outcomes.by_precedence(makers)


def read_edit_entries(connection: sqlite3.Connection) -> list[EditEntry]:
    """Every delegated edit in the timeline, in the timeline's own order (time, then a fixed order)."""
    placeholders = ", ".join("?" for _ in EDIT_TOOLS)
    rows = connection.execute(
        "SELECT raw_records.kept_in, raw_records.path, entries.position, entries.content_block, entries.kind, "
        "entries.raw_record_id, entries.tool, entries.started_at "
        "FROM timeline.entries JOIN timeline.raw_records ON raw_records.id = entries.raw_record_id "
        f"WHERE entries.kind = ? AND entries.actor = 'ai' AND entries.tool IN ({placeholders}) "
        "AND raw_records.kept_in = ? AND entries.position IS NOT NULL AND entries.content_block IS NOT NULL "
        "ORDER BY entries.id",
        (KIND_TOOL_CALL, *EDIT_TOOLS, IN_LOG_DIRECTORY),
    ).fetchall()
    edits = []
    for kept_in, path, position, content_block, kind, raw_record_id, tool, started_at in rows:
        address = EventAddress(kept_in, path, position, content_block, kind)
        edits.append(EditEntry(address, raw_record_id, tool, started_at))
    return edits


def find_prompt(connection: sqlite3.Connection, edit: EditEntry) -> EventAddress | None:
    """The edit's instruction (rule a): the last prompt from the person before it in its transcript, or None."""
    placeholders = ", ".join("?" for _ in PROMPT_KINDS)
    row = connection.execute(
        "SELECT position, content_block, kind FROM timeline.entries "
        f"WHERE raw_record_id = ? AND actor = 'human' AND kind IN ({placeholders}) AND position < ? "
        "ORDER BY position DESC, id DESC LIMIT 1",
        (edit.raw_record_id, *PROMPT_KINDS, edit.address.position),
    ).fetchone()
    if row is None:
        return None
    position, content_block, kind = row
    return EventAddress(edit.address.kept_in, edit.address.path, position, content_block, kind)


def find_result_entry(
    connection: sqlite3.Connection, edit: EditEntry, tool_result: ToolResultBlock
) -> EventAddress | None:
    """The timeline entry that stands for the edit's result (rule b), or None when the timeline has none.

    The tool result entry for that block when there is one; otherwise the
    person's action on that line (its first, in timeline order), because a
    result that carries the person's decision is listed as that decision.
    """
    row = connection.execute(
        "SELECT content_block, kind FROM timeline.entries "
        "WHERE raw_record_id = ? AND position = ? "
        "AND ((kind = ? AND content_block = ?) OR (actor = 'human' AND content_block IS NULL)) "
        "ORDER BY kind = ? DESC, id LIMIT 1",
        (edit.raw_record_id, tool_result.position, KIND_TOOL_RESULT, tool_result.content_block, KIND_TOOL_RESULT),
    ).fetchone()
    if row is None:
        return None
    content_block, kind = row
    return EventAddress(edit.address.kept_in, edit.address.path, tool_result.position, content_block, kind)


def insert_row(connection: sqlite3.Connection, found_edit: FoundEdit) -> tuple[Replay, EditOutcome]:
    """Write one delegated edit's row, and return its replay and its outcome for counting.

    An address that was not found is NULL in every one of its columns.
    """
    replay = found_edit.replay
    edit_outcome = found_edit.outcome
    if replay is None or edit_outcome is None:
        raise ValueError("Every delegated edit is replayed and followed before its row is written.")
    outcome = edit_outcome.outcome
    large_rework = None
    if outcome.large_rework is not None:
        large_rework = 1 if outcome.large_rework else 0
    before_characteristics: list[object] = [None, None, None, None, None]
    if found_edit.before_characteristics is not None:
        before_characteristics = [
            found_edit.before_characteristics.naturalness,
            found_edit.before_characteristics.numeric_fraction,
            found_edit.before_characteristics.vocabulary_richness,
            found_edit.before_characteristics.repetitiveness,
            found_edit.before_characteristics.structural_density,
        ]
    values: list[object] = list(address_values(found_edit.entry.address))
    values.extend(address_values(found_edit.prompt))
    values.extend(address_values(found_edit.result))
    values.extend(
        [
            found_edit.entry.tool_name,
            found_edit.file_key,
            found_edit.before_backup_version,
            1 if found_edit.prompt is not None else 0,
            1 if found_edit.before_state_found else 0,
            found_edit.result_outcome,
            found_edit.entry.edited_at,
            replay.after_backup_version,
            1 if replay.after_state_found else 0,
            replay.replay_outcome,
            replay.replay_failure_reason,
            replay.difference_lines_added,
            replay.difference_lines_removed,
            1 if replay.changed_outside_agent else 0,
            replay.edited_text_file_notices,
            edit_outcome.lines_basis,
            edit_outcome.lines_written,
            edit_outcome.lines_removed,
            outcome.later_versions_observed,
            outcome.lines_surviving,
            outcome.lines_reworked,
            outcome.lines_restored,
            outcome.survival,
            outcome.rework,
            outcome.restoration,
            large_rework,
            outcome.changed_later_by,
            1 if outcome.later_versions_observed > 0 else 0,
            1 if is_analyzable(found_edit) else 0,
            found_edit.file_category,
            *before_characteristics,
        ]
    )
    placeholders = ", ".join("?" for _ in values)
    connection.execute(
        "INSERT INTO delegated_edits (kept_in, path, position, content_block, kind, "
        "prompt_kept_in, prompt_path, prompt_position, prompt_content_block, prompt_kind, "
        "result_kept_in, result_path, result_position, result_content_block, result_kind, "
        "tool_name, file_key, before_backup_version, instruction_found, before_state_found, result_outcome, edited_at, "
        "after_backup_version, after_state_found, replay_outcome, replay_failure_reason, "
        "difference_lines_added, difference_lines_removed, changed_outside_agent, edited_text_file_notices, "
        "lines_basis, lines_written, lines_removed, later_versions_observed, lines_surviving, lines_reworked, "
        "lines_restored, survival, rework, restoration, large_rework, changed_later_by, later_state_observed, "
        "analyzable, file_category, before_naturalness, before_numeric_fraction, before_vocabulary_richness, "
        "before_repetitiveness, before_structural_density) "
        f"VALUES ({placeholders})",
        values,
    )
    return replay, edit_outcome


def is_analyzable(found_edit: FoundEdit) -> bool:
    """Whether the edit has every ingredient the layer needs to tie it to an outcome (the column `analyzable`).

    An instruction (rule a), a before-state in the copy (rule c), an
    after-state in the copy (rule d), lines found by some basis other than
    `not_measured`, and at least one later version (rule e). Lacking any one,
    the edit is counted but nothing is said of what became of it. A file the
    agent created has no before-state, so its edits are never analyzable,
    even when its lines were followed: the before-state is what the edit is
    compared against, and what the document's characteristics describe.
    """
    replay = found_edit.replay
    edit_outcome = found_edit.outcome
    if replay is None or edit_outcome is None:
        return False
    return (
        found_edit.prompt is not None
        and found_edit.before_state_found
        and replay.after_state_found
        and edit_outcome.lines_basis != outcomes.NOT_MEASURED
        and edit_outcome.outcome.later_versions_observed > 0
    )


def address_values(address: EventAddress | None) -> tuple[object, ...]:
    """An event address as the five column values it is written as; five NULLs for none."""
    if address is None:
        return (None, None, None, None, None)
    return (address.kept_in, address.path, address.position, address.content_block, address.kind)


def file_key_for(file_path: str) -> str:
    """The name Claude Code gives a file's backups: the first 16 hex digits of the SHA-256 of its path.

    It names one file across edits and backups without holding its path,
    which ADR 0019 keeps out of derived data. See the module docstring for
    how the rule was checked.
    """
    return hashlib.sha256(file_path.encode("utf-8")).hexdigest()[:FILE_KEY_LENGTH]


def choose_before_backup(
    named_backups: list[NamedBackup], file_key: str, edited_at: datetime, first_backup_kept: bool
) -> int | None:
    """The version of the latest backup of this file taken at or before the edit (rule c); None when there is none.

    `named_backups` are those the Claude session's snapshot lines name.
    `first_backup_kept` says whether version 1, which no snapshot names,
    is in the copy: it was taken at the first edit of the file, so it is at
    or before every edit and is chosen when no named backup is. Two backups
    at one moment: the higher version is the later.
    """
    chosen: NamedBackup | None = None
    for named_backup in named_backups:
        if named_backup.file_key != file_key or named_backup.backup_at > edited_at:
            continue
        if chosen is None or (named_backup.backup_at, named_backup.version) > (chosen.backup_at, chosen.version):
            chosen = named_backup
    if chosen is not None:
        return chosen.version
    if first_backup_kept:
        return 1
    return None


def choose_after_backup(named_backups: list[NamedBackup], file_key: str, last_edited_at: datetime) -> int | None:
    """The version of the file's next backup (rule d): the earliest named with a time after the last edit; or None.

    A snapshot that names an older backup again keeps that backup's own
    time, so only a backup taken after the edits can be chosen. Two
    backups at one moment: the lower version is the earlier.
    """
    chosen: NamedBackup | None = None
    for named_backup in named_backups:
        if named_backup.file_key != file_key or named_backup.backup_at <= last_edited_at:
            continue
        if chosen is None or (named_backup.backup_at, named_backup.version) < (chosen.backup_at, chosen.version):
            chosen = named_backup
    if chosen is None:
        return None
    return chosen.version


def claude_session_transcript(path: PurePosixPath) -> tuple[str, PurePosixPath] | None:
    """The Claude session a copied transcript belongs to, and that session's own transcript, by path in the logs.

    A session's transcript is `transcripts/<project folder>/<session id>.jsonl`;
    a subagent's is under `transcripts/<project folder>/<session id>/`
    (goodall.capture.claude_family). None for a path of neither shape.
    """
    parts = path.parts
    if len(parts) < 3 or parts[0] != claude_family.TRANSCRIPTS_FOLDER_NAME:
        return None
    project_folder_name = parts[1]
    if len(parts) == 3:
        claude_session = PurePosixPath(parts[2]).stem
    else:
        claude_session = parts[2]
    session_transcript = PurePosixPath(parts[0], project_folder_name, f"{claude_session}.jsonl")
    return claude_session, session_transcript


def read_transcript_facts(transcript: Path) -> TranscriptFacts:
    """Read one raw transcript, read-only, for its edit calls, tool results and named backups.

    It is read as goodall.attribution.timeline_claude reads it (text with bad bytes
    replaced, lines counted from 1, blank lines counted and skipped) so the
    line numbers agree with the timeline's positions. A line that is not a
    JSON object is skipped. Raises OSError when the file cannot be read.
    """
    facts = TranscriptFacts()
    with transcript.open(encoding="utf-8", errors="replace") as lines:
        for line_number, line in enumerate(lines, start=1):
            if line.strip() == "":
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            if record.get("type") == "file-history-snapshot":
                facts.named_backups.extend(backups_named_in(record))
                continue
            if record.get("type") == "attachment":
                noticed_change = noticed_change_in(record)
                if noticed_change is not None:
                    facts.edited_text_files.append(noticed_change)
                continue
            for place, block in numbered_content_blocks(record):
                block_type = block.get("type")
                if block_type == "tool_use" and block.get("name") in EDIT_TOOLS:
                    facts.edit_calls[(line_number, place)] = edit_call_in(block)
                elif block_type == "tool_result":
                    tool_use_id = block.get("tool_use_id")
                    if isinstance(tool_use_id, str) and tool_use_id not in facts.results_by_tool_use_id:
                        is_error = block.get("is_error") is True
                        facts.results_by_tool_use_id[tool_use_id] = ToolResultBlock(line_number, place, is_error)
    return facts


def edit_call_in(block: dict[str, object]) -> EditCall:
    """The `id` of an edit tool's call and the path it edits: `notebook_path` for NotebookEdit, else `file_path`."""
    tool_use_id = block.get("id")
    tool_input = block.get("input")
    file_path = None
    if isinstance(tool_input, dict):
        path_field = "notebook_path" if block.get("name") == "NotebookEdit" else "file_path"
        file_path = tool_input.get(path_field)
    return EditCall(
        tool_use_id if isinstance(tool_use_id, str) else None,
        file_path if isinstance(file_path, str) else None,
        tool_input,
    )


def noticed_change_in(record: dict[str, object]) -> NoticedChange | None:
    """The file and moment of an `edited_text_file` attachment line; None for any other line, or one with neither.

    Only the key of the attachment's `filename` is kept; its `snippet`,
    which quotes the file, is never read.
    """
    attachment = record.get("attachment")
    if not isinstance(attachment, dict) or attachment.get("type") != EDITED_TEXT_FILE_ATTACHMENT_TYPE:
        return None
    file_name = attachment.get("filename")
    timestamp = record.get("timestamp")
    if not isinstance(file_name, str) or not isinstance(timestamp, str):
        return None
    try:
        noticed_at = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    if noticed_at.tzinfo is None:
        return None
    return NoticedChange(file_key_for(file_name), noticed_at)


def backups_named_in(record: dict[str, object]) -> list[NamedBackup]:
    """Every backup one `file-history-snapshot` line names; one with no file, version or zoned time is passed over."""
    named: list[NamedBackup] = []
    snapshot = record.get("snapshot")
    if not isinstance(snapshot, dict):
        return named
    tracked_file_backups = snapshot.get("trackedFileBackups")
    if not isinstance(tracked_file_backups, dict):
        return named
    for backup in tracked_file_backups.values():
        if not isinstance(backup, dict):
            continue
        backup_file_name = backup.get("backupFileName")
        version = backup.get("version")
        backup_time = backup.get("backupTime")
        if not isinstance(backup_file_name, str) or "@" not in backup_file_name:
            continue
        if not isinstance(version, int) or isinstance(version, bool) or not isinstance(backup_time, str):
            continue
        try:
            backup_at = datetime.fromisoformat(backup_time)
        except ValueError:
            continue
        if backup_at.tzinfo is None:
            continue
        file_key = backup_file_name.partition("@")[0]
        named.append(NamedBackup(file_key, version, backup_at))
    return named


class TranscriptReader:
    """Reads each raw transcript at most once per run, and finds backups in the log directory's copies."""

    def __init__(self, log_directory: Path) -> None:
        self.log_directory = log_directory
        self.facts_by_path: dict[PurePosixPath, TranscriptFacts] = {}

    def facts(self, path: PurePosixPath) -> TranscriptFacts:
        """The facts of the transcript at this path in the log directory. Raises OSError when it cannot be read."""
        if path not in self.facts_by_path:
            self.facts_by_path[path] = read_transcript_facts(self.log_directory / path)
        return self.facts_by_path[path]

    def edit_call_and_result(self, address: EventAddress) -> tuple[EditCall, ToolResultBlock | None]:
        """The raw call an edit entry points at, and the tool result that names its `id`, if any."""
        facts = self.facts(PurePosixPath(address.path))
        edit_call = EditCall(None, None)
        if address.position is not None and address.content_block is not None:
            edit_call = facts.edit_calls.get((address.position, address.content_block), edit_call)
        if edit_call.tool_use_id is None:
            return edit_call, None
        return edit_call, facts.results_by_tool_use_id.get(edit_call.tool_use_id)

    def before_state(self, edit: EditEntry, file_key: str | None) -> tuple[int | None, bool]:
        """The version of the edit's before-state (rule c), or None, and whether that backup is in the copy."""
        if file_key is None:
            return None, False
        session = claude_session_transcript(PurePosixPath(edit.address.path))
        if session is None:
            return None, False
        claude_session, _ = session
        first_backup_kept = self.backup_file(claude_session, file_key, 1) is not None
        named_backups = self.named_backups(session)
        version = choose_before_backup(named_backups, file_key, parse_time(edit.edited_at), first_backup_kept)
        if version is None:
            return None, False
        return version, self.backup_file(claude_session, file_key, version) is not None

    def named_backups(self, session: tuple[str, PurePosixPath]) -> list[NamedBackup]:
        """Every backup the Claude session's own transcript names; none when that transcript was not copied."""
        _, session_transcript = session
        if not (self.log_directory / session_transcript).is_file():
            return []
        return self.facts(session_transcript).named_backups

    def replay_group(self, group: list[FoundEdit], notices_until: datetime | None) -> Replay:
        """Replay one file's edits that share a before-state, and compare the result with the next backup (rule d).

        `group` is in the order the edits were made. `notices_until` is when
        the agent first edits the file again after a newer backup, or None;
        an `edited_text_file` notice counts up to then.
        """
        first = group[0]
        claude_session = first.claude_session
        file_key = first.file_key
        if file_key is None:
            raise ValueError("A group of edits always names a file.")
        first_edited_at = parse_time(first.entry.edited_at)
        last_edited_at = parse_time(group[-1].entry.edited_at)
        notices = self.count_notices(group, file_key, first_edited_at, notices_until)
        after_backup_version = None
        after_file = None
        if claude_session is not None:
            after_backup_version = choose_after_backup(self.named_backups(claude_session), file_key, last_edited_at)
            if after_backup_version is not None:
                after_file = self.backup_file(claude_session[0], file_key, after_backup_version)
        after_state_found = after_file is not None

        def replay_of(outcome: str, failure_reason: str | None, lines: tuple[int, int] | None = None) -> Replay:
            lines_added, lines_removed = lines if lines is not None else (None, None)
            changed_outside_agent = outcome == replays.DIFFERS or notices > 0
            return Replay(
                after_backup_version,
                after_state_found,
                outcome,
                failure_reason,
                lines_added,
                lines_removed,
                changed_outside_agent,
                notices,
            )

        before_text = None
        if first.before_state_found and claude_session is not None and first.before_backup_version is not None:
            before_file = self.backup_file(claude_session[0], file_key, first.before_backup_version)
            if before_file is not None:
                before_text = replays.decode_text(before_file.read_bytes())
                if before_text is None:
                    return replay_of(replays.NOT_REPLAYABLE, replays.NOT_TEXT)
        replayed = replays.replay(before_text, replay_steps(group))
        if replayed.text is None:
            return replay_of(replays.NOT_REPLAYABLE, replayed.failure_reason)
        if after_file is None:
            return replay_of(replays.NO_AFTER_STATE, None)
        after_text = replays.decode_text(after_file.read_bytes())
        if after_text is None:
            return replay_of(replays.NOT_REPLAYABLE, replays.NOT_TEXT)
        if after_text == replayed.text:
            return replay_of(replays.MATCHES, None, (0, 0))
        return replay_of(replays.DIFFERS, None, replays.count_changed_lines(replayed.text, after_text))

    def count_notices(
        self, group: list[FoundEdit], file_key: str, first_edited_at: datetime, notices_until: datetime | None
    ) -> int:
        """How many `edited_text_file` notices of the file fall after the group's first edit and before `notices_until`.

        Read from the Claude session's own transcript and from each
        transcript holding one of the group's edits, each counted once.
        """
        transcript_paths: list[PurePosixPath] = []
        claude_session = group[0].claude_session
        if claude_session is not None and (self.log_directory / claude_session[1]).is_file():
            transcript_paths.append(claude_session[1])
        for found_edit in group:
            edit_transcript = PurePosixPath(found_edit.entry.address.path)
            if edit_transcript not in transcript_paths:
                transcript_paths.append(edit_transcript)
        notices = 0
        for transcript_path in transcript_paths:
            for noticed_change in self.facts(transcript_path).edited_text_files:
                if noticed_change.file_key != file_key or noticed_change.noticed_at <= first_edited_at:
                    continue
                if notices_until is not None and noticed_change.noticed_at >= notices_until:
                    continue
                notices += 1
        return notices

    def backup_text(self, claude_session: str, file_key: str, version: int) -> str | None:
        """A backup's text, or None when it is not in the copy or is not UTF-8."""
        backup = self.backup_file(claude_session, file_key, version)
        if backup is None:
            return None
        return replays.decode_text(backup.read_bytes())

    def later_versions(
        self,
        session: tuple[str, PurePosixPath],
        file_key: str,
        after_backup_version: int,
        file_groups: list[list[FoundEdit]],
    ) -> list[LaterVersion]:
        """The file's backups after its after-state that can be read, oldest first, each with who made it (rule e).

        A later version is a backup the Claude session's snapshot lines name
        with a version above `after_backup_version`. One that is not in the
        copy, or is not text, is passed over, so the next one read stands
        for both changes. `file_groups` are the file's groups of edits in
        that Claude session.
        """
        claude_session, _ = session
        versions = set()
        for named_backup in self.named_backups(session):
            if named_backup.file_key == file_key and named_backup.version > after_backup_version:
                versions.add(named_backup.version)
        later: list[LaterVersion] = []
        previous_version = after_backup_version
        for version in sorted(versions):
            text = self.backup_text(claude_session, file_key, version)
            if text is None:
                continue
            groups_between = []
            for group in file_groups:
                before_backup_version = group[0].before_backup_version
                if before_backup_version is not None and previous_version <= before_backup_version < version:
                    groups_between.append(group)
            later.append(LaterVersion(text, change_maker(groups_between)))
            previous_version = version
        return later

    def backup_file(self, claude_session: str, file_key: str, version: int) -> Path | None:
        """Where the log directory keeps this backup, in any Claude config folder's copy; None when it is in none."""
        copies_folder = self.log_directory / claude_family.CLAUDE_CONFIG_COPIES_FOLDER_NAME
        for config_copy_name in list_folders(copies_folder):
            backup = (
                copies_folder / config_copy_name / FILE_HISTORY_FOLDER_NAME / claude_session / f"{file_key}@v{version}"
            )
            if backup.is_file():
                return backup
        return None

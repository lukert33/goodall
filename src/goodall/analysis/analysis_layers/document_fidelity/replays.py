"""Replay a file's delegated edits in memory, and measure how far the result is from the file Claude Code kept next.

The replay check (rule d in docs/analysis/analysis-layers/document_fidelity.md) asks
whether the agent's own edit tools account for how a file changed between
two of Claude Code's backups. It starts from the before-state, applies each
edit the way the tool would, and compares the result with the next backup.
Where the two differ, something other than the agent's edit tools changed
the file: the person in an editor, a Bash command, or another program.

This module holds only the text rules, working on strings in memory:
`replay` applies a list of steps, and `count_changed_lines` measures a
difference. goodall.analysis.analysis_layers.document_fidelity.delegated_edits finds
the steps, the backups and the files' notices in the raw records, and calls
these. No text from here is written anywhere: the layer's database holds the
outcome, the reason from FAILURE_REASONS and the line counts (ADR 0019).

How each tool is applied, following the descriptions Claude Code gives the
model of its own tools (not checked against Claude Code's code):

- **Edit** replaces `old_string` with `new_string`. Without `replace_all`
  the old string must occur exactly once, otherwise the tool refuses; with
  `replace_all` every occurrence is replaced.
- **MultiEdit** applies its `edits` in order, each as an Edit, to the text
  the previous one left; it succeeds or fails as a whole.
- **Write** replaces the whole file with `content`, so it needs no
  before-state.
- **NotebookEdit** changes one cell of a notebook's JSON. Rewriting the JSON
  as Claude Code does (its key order, indentation and cell ids) is not
  attempted, so it is recorded as `notebook_edit`.

A step whose tool reported an error is not applied. What that relies on:
Claude Code's edit tools check their input against the file before writing
(the old string is present, and unique unless `replace_all`; the file was
read and has not changed since), and report a failed check as an error
result without touching the file. A person's refusal of the call is also an
error result, and the tool never ran. So the file after an errored step is
the file before it. A step with no result at all may or may not have run,
so the replay stops there with `no_result`.

The replay matches strings exactly. Claude Code may accept an old string
that differs from the file only in its quotation marks, and keeps a file's
line endings when writing; neither is imitated here. Such an edit shows as
`old_string_not_found`, or as a difference in every line, rather than as a
guess.
"""

import difflib
from dataclasses import dataclass

# Why a replay could not be carried through (the column `replay_failure_reason`).
NO_FILE_PATH = "no_file_path"  # the call names no file, so its backups cannot be found
NO_BEFORE_STATE = "no_before_state"  # no before-state backup in the copy, and the replay does not start with a Write
NOT_TEXT = "not_text"  # a backup is not UTF-8 text
NO_RESULT = "no_result"  # the call has no result in its transcript, so whether it ran is unknown
UNREADABLE_INPUT = "unreadable_input"  # the call's input is not shaped as its tool takes it
OLD_STRING_NOT_FOUND = "old_string_not_found"  # the replayed text does not hold the old string
OLD_STRING_NOT_UNIQUE = "old_string_not_unique"  # it holds it more than once, and replace_all was not set
NOTEBOOK_EDIT = "notebook_edit"  # a NotebookEdit, which is not replayed
FAILURE_REASONS = (
    NO_FILE_PATH,
    NO_BEFORE_STATE,
    NOT_TEXT,
    NO_RESULT,
    UNREADABLE_INPUT,
    OLD_STRING_NOT_FOUND,
    OLD_STRING_NOT_UNIQUE,
    NOTEBOOK_EDIT,
)

# What the replay found (the column `replay_outcome`).
MATCHES = "matches"  # the replayed text is the next backup, byte for byte
DIFFERS = "differs"  # it is not: something other than the agent's edit tools changed the file
NOT_REPLAYABLE = "not_replayable"  # the replay could not be carried through; the reason says why
NO_AFTER_STATE = "no_after_state"  # it was, but no next backup is in the copy to compare with
REPLAY_OUTCOMES = (MATCHES, DIFFERS, NOT_REPLAYABLE, NO_AFTER_STATE)


@dataclass(frozen=True)
class ReplayStep:
    """One delegated edit as the replay applies it: its tool, its input as the transcript gave it, and its result.

    `tool_input` is held only in memory, for as long as the replay runs.
    """

    tool_name: str
    tool_input: object
    result_found: bool
    reported_error: bool


@dataclass(frozen=True)
class ReplayedText:
    """The text the replay ended with, or None and the reason, from FAILURE_REASONS, that it stopped."""

    text: str | None
    failure_reason: str | None


@dataclass(frozen=True)
class StringEdit:
    """One replacement, as Edit takes it and as each of MultiEdit's `edits` is."""

    old_string: str
    new_string: str
    replace_all: bool


def replay(before_text: str | None, steps: list[ReplayStep]) -> ReplayedText:
    """Apply `steps` in order to `before_text` (None when there is no before-state); stop at the first that fails."""
    text = before_text
    for step in steps:
        if not step.result_found:
            return ReplayedText(None, NO_RESULT)
        if step.reported_error:
            continue
        if step.tool_name == "NotebookEdit":
            return ReplayedText(None, NOTEBOOK_EDIT)
        if step.tool_name == "Write":
            content = written_content(step.tool_input)
            if content is None:
                return ReplayedText(None, UNREADABLE_INPUT)
            text = content
            continue
        string_edits = string_edits_in(step.tool_name, step.tool_input)
        if string_edits is None:
            return ReplayedText(None, UNREADABLE_INPUT)
        if text is None:
            return ReplayedText(None, NO_BEFORE_STATE)
        for string_edit in string_edits:
            edited = apply_string_edit(text, string_edit)
            if edited.text is None:
                return edited
            text = edited.text
    if text is None:
        return ReplayedText(None, NO_BEFORE_STATE)
    return ReplayedText(text, None)


def apply_string_edit(text: str, string_edit: StringEdit) -> ReplayedText:
    """One replacement as Edit makes it: the old string exactly once, or every time with `replace_all`."""
    occurrences = text.count(string_edit.old_string)
    if string_edit.old_string == "" or occurrences == 0:
        return ReplayedText(None, OLD_STRING_NOT_FOUND)
    if string_edit.replace_all:
        return ReplayedText(text.replace(string_edit.old_string, string_edit.new_string), None)
    if occurrences > 1:
        return ReplayedText(None, OLD_STRING_NOT_UNIQUE)
    return ReplayedText(text.replace(string_edit.old_string, string_edit.new_string, 1), None)


def written_content(tool_input: object) -> str | None:
    """Write's `content`, or None when the input has none."""
    if not isinstance(tool_input, dict):
        return None
    content = tool_input.get("content")
    if not isinstance(content, str):
        return None
    return content


def string_edits_in(tool_name: str, tool_input: object) -> list[StringEdit] | None:
    """The replacements an Edit or a MultiEdit asks for, in order; None when the input is not shaped as the tool's."""
    if not isinstance(tool_input, dict):
        return None
    if tool_name == "Edit":
        string_edit = string_edit_in(tool_input)
        if string_edit is None:
            return None
        return [string_edit]
    edits = tool_input.get("edits")
    if not isinstance(edits, list):
        return None
    string_edits = []
    for edit in edits:
        string_edit = string_edit_in(edit)
        if string_edit is None:
            return None
        string_edits.append(string_edit)
    return string_edits


def string_edit_in(edit: object) -> StringEdit | None:
    """One replacement from an object holding `old_string`, `new_string` and, optionally, `replace_all`."""
    if not isinstance(edit, dict):
        return None
    old_string = edit.get("old_string")
    new_string = edit.get("new_string")
    replace_all = edit.get("replace_all", False)
    if not isinstance(old_string, str) or not isinstance(new_string, str) or not isinstance(replace_all, bool):
        return None
    return StringEdit(old_string, new_string, replace_all)


def count_changed_lines(replayed_text: str, after_text: str) -> tuple[int, int]:
    """How many lines the after-state has that the replay lacks, and how many the replay has that it lacks.

    Counted by difflib over lines with their line endings, so a changed
    line counts once as added and once as removed. Its opcodes are read
    rather than a printed diff, whose `+++` and `---` headers a line of the
    file could imitate.
    """
    lines_added = 0
    lines_removed = 0
    replayed_lines = replayed_text.splitlines(keepends=True)
    after_lines = after_text.splitlines(keepends=True)
    matcher = difflib.SequenceMatcher(None, replayed_lines, after_lines, autojunk=False)
    for operation, replayed_start, replayed_end, after_start, after_end in matcher.get_opcodes():
        if operation in ("replace", "delete"):
            lines_removed += replayed_end - replayed_start
        if operation in ("replace", "insert"):
            lines_added += after_end - after_start
    return lines_added, lines_removed


def decode_text(backup_bytes: bytes) -> str | None:
    """A backup's bytes as text, or None when they are not UTF-8, which the replay cannot edit as a string."""
    try:
        return backup_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return None

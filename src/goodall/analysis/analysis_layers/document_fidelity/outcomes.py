"""Follow the lines one delegated edit wrote and removed through the file's later versions.

DELEGATE-52 (docs/research/related-work.md) scores how much of a document survives a
round trip, and splits what is lost into deletion and corruption. Real work
has no target to score against, so rule 5 of the `document_fidelity` layer
(docs/analysis/analysis-layers/document_fidelity.md) asks what became of each edit in
the file's **later versions**: the backups Claude Code took after the edit's
after-state. Three shares answer it:

- **survival**: of the lines the edit wrote, the share still present,
  unchanged, in the latest later version.
- **restoration** (DELEGATE-52's deletion): of the lines it removed, the
  share a later version put back.
- **rework** (DELEGATE-52's corruption): of the lines it wrote, the share a
  later version changed or removed.

Survival compares the after-state with the latest version directly, while
rework follows the lines version by version. So a line someone changed and
later changed back both survives and is reworked.

This module holds only the text rules, working on strings in memory.
goodall.analysis.analysis_layers.document_fidelity.delegated_edits reads the backups,
replays the edits, decides who made each later version, and calls these. No
text from here is written anywhere: the layer's database holds line counts,
shares and values from the fixed lists below (ADR 0019).

The word is "rework", never "mistake": a later change says only that the
text did not stay as the agent wrote it, not that it was wrong (ADR 0018).

How lines are compared, and why:

- Lines are split as Python's `str.splitlines` splits them, and compared
  with their trailing whitespace and line ending removed. An editor that
  strips trailing spaces or changes line endings has not reworked anything.
- Blank lines are never counted as written, removed, reworked or restored,
  because they carry no content and would let an edit look restored by any
  blank line. They still take part in the diff that lines the versions up.
- A line is followed by its position, through the `equal` blocks of
  difflib's opcodes between one version and the next. A line that difflib
  pairs with nothing is changed or removed. Restoration is the one rule
  that matches by text: a removed line counts as put back when a later
  version inserts a line with the same text, each inserted line putting back
  at most one.
"""

import difflib
from collections import Counter
from dataclasses import dataclass

from goodall.analysis.analysis_layers.document_fidelity import replays

# An edit's rework is large when more than this share of its lines was
# reworked. DELEGATE-52 found 80-98% of its loss in rare drops of 10 or more
# (it says "10%" in one place and "10 points" in another), so the layer asks
# the same question of real work: how much of all rework came from edits
# reworked by more than a tenth.
LARGE_REWORK_THRESHOLD = 0.10

# How the edit's lines were found (the column `lines_basis`).
REPLAY = "replay"  # the replay matches the after backup: the lines come from the replay alone
REPLAY_AND_AFTER_BACKUP = "replay_and_after_backup"  # it differs: the replay's lines still unchanged in the backup
BACKUPS_AND_EDIT_INPUT = "backups_and_edit_input"  # no replay: changed lines that the edit's own input names
NOT_MEASURED = "not_measured"  # none of these could be read
LINES_BASES = (REPLAY, REPLAY_AND_AFTER_BACKUP, BACKUPS_AND_EDIT_INPUT, NOT_MEASURED)

# Who made a later version (the column `changed_later_by`), in order of precedence.
OUTSIDE_AGENT = "outside_agent"  # something other than the agent's edit tools changed the file
AGENT_AFTER_HUMAN_PROMPT = "agent_after_human_prompt"  # a later delegated edit with an instruction
AGENT_UNPROMPTED = "agent_unprompted"  # a later delegated edit with no instruction
UNKNOWN = "unknown"  # the file changed and none of these can be shown
CHANGE_MAKERS = (OUTSIDE_AGENT, AGENT_AFTER_HUMAN_PROMPT, AGENT_UNPROMPTED, UNKNOWN)


@dataclass(frozen=True)
class EditLines:
    """What one edit wrote and removed, held only in memory.

    `written` holds the positions, in the after-state's comparable lines,
    of the lines the edit wrote. `removed` holds the comparable text of the
    lines it removed, which restoration looks for in later versions.
    """

    written: tuple[int, ...]
    removed: tuple[str, ...]


@dataclass(frozen=True)
class LaterVersion:
    """One later backup of the file, as text, and who made the change from the version before it."""

    text: str
    changed_by: str


@dataclass(frozen=True)
class Outcome:
    """What became of one edit's lines; each field is the column of the same name in `delegated_edits`.

    Every field but `later_versions_observed` is None when there were no
    later versions, because then nothing can be said: an edit nobody has
    looked at since is not an edit that survived. A share is also None when
    the count under it is 0.
    """

    later_versions_observed: int
    lines_surviving: int | None
    lines_reworked: int | None
    lines_restored: int | None
    survival: float | None
    rework: float | None
    restoration: float | None
    large_rework: bool | None
    changed_later_by: str | None


def comparable_lines(text: str) -> list[str]:
    """The text's lines as this module compares them: without trailing whitespace or line endings."""
    lines = []
    for line in text.splitlines():
        lines.append(line.rstrip())
    return lines


def line_mapping(old_lines: list[str], new_lines: list[str]) -> dict[int, int]:
    """Where each line of `old_lines` that difflib finds unchanged is in `new_lines`, by position."""
    mapping = {}
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for operation, old_start, old_end, new_start, _ in matcher.get_opcodes():
        if operation != "equal":
            continue
        for offset in range(old_end - old_start):
            mapping[old_start + offset] = new_start + offset
    return mapping


def changed_lines(old_lines: list[str], new_lines: list[str]) -> tuple[list[int], list[str]]:
    """The non-blank lines `new_lines` inserted (their positions) and the non-blank lines it removed (their text)."""
    inserted = []
    removed = []
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for operation, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if operation in ("replace", "delete"):
            for line in old_lines[old_start:old_end]:
                if line != "":
                    removed.append(line)
        if operation in ("replace", "insert"):
            for position in range(new_start, new_end):
                if new_lines[position] != "":
                    inserted.append(position)
    return inserted, removed


def follow_positions(positions: list[int], versions: list[list[str]]) -> list[int]:
    """Follow line positions in `versions[0]` version by version; return where those still unchanged are in the last."""
    for index in range(len(versions) - 1):
        mapping = line_mapping(versions[index], versions[index + 1])
        followed = []
        for position in positions:
            if position in mapping:
                followed.append(mapping[position])
        positions = followed
    return positions


def lines_from_replay(states: list[str], after_text: str) -> list[EditLines]:
    """Each edit's lines, from the replay: `states[0]` is the before-state, `states[i]` the text after edit i.

    An edit wrote the lines it inserted into the replayed text, counted
    only when they reach the after backup unchanged. A line a later edit of
    the same group changed is that later edit's, and a line something else
    changed before the backup was taken never reached a backup as the agent
    wrote it, so neither counts. An edit removed the lines its own step
    took out. An edit whose tool reported an error left the text as it was,
    so it wrote and removed nothing.
    """
    versions = []
    for state in states:
        versions.append(comparable_lines(state))
    versions.append(comparable_lines(after_text))
    every_edit_lines = []
    for step in range(1, len(states)):
        inserted, removed = changed_lines(versions[step - 1], versions[step])
        written = follow_positions(inserted, versions[step:])
        every_edit_lines.append(EditLines(tuple(written), tuple(removed)))
    return every_edit_lines


def lines_from_backups(before_text: str, after_text: str, new_texts: list[str], old_texts: list[str]) -> EditLines:
    """An edit's lines when its group could not be replayed: what changed between the backups that its input names.

    It wrote the lines the after backup inserted whose text is a line of
    what its input writes (`new_texts`), and removed the lines the after
    backup lost whose text is a line of what its input replaces
    (`old_texts`). Each line of the input accounts for at most one line.
    """
    before_lines = comparable_lines(before_text)
    after_lines = comparable_lines(after_text)
    inserted, removed = changed_lines(before_lines, after_lines)
    new_line_counts = line_counts(new_texts)
    written = []
    for position in inserted:
        if new_line_counts[after_lines[position]] > 0:
            new_line_counts[after_lines[position]] -= 1
            written.append(position)
    old_line_counts = line_counts(old_texts)
    removed_by_edit = []
    for line in removed:
        if old_line_counts[line] > 0:
            old_line_counts[line] -= 1
            removed_by_edit.append(line)
    return EditLines(tuple(written), tuple(removed_by_edit))


def line_counts(texts: list[str]) -> Counter[str]:
    """How many times each non-blank comparable line occurs across `texts`."""
    counts: Counter[str] = Counter()
    for text in texts:
        for line in comparable_lines(text):
            if line != "":
                counts[line] += 1
    return counts


def edit_input_texts(tool_name: str, tool_input: object) -> tuple[list[str], list[str]] | None:
    """What an edit's input writes and what it replaces; None for a NotebookEdit or an input of the wrong shape."""
    if tool_name == "Write":
        content = replays.written_content(tool_input)
        if content is None:
            return None
        return [content], []
    if tool_name not in ("Edit", "MultiEdit"):
        return None
    string_edits = replays.string_edits_in(tool_name, tool_input)
    if string_edits is None:
        return None
    new_texts = []
    old_texts = []
    for string_edit in string_edits:
        new_texts.append(string_edit.new_string)
        old_texts.append(string_edit.old_string)
    return new_texts, old_texts


def follow(edit_lines: EditLines, after_text: str, later_versions: list[LaterVersion]) -> Outcome:
    """What became of one edit's lines in the file's later versions, oldest first."""
    if not later_versions:
        return Outcome(0, None, None, None, None, None, None, None, None)
    after_lines = comparable_lines(after_text)
    latest_lines = comparable_lines(later_versions[-1].text)
    surviving = follow_positions(list(edit_lines.written), [after_lines, latest_lines])
    still_unchanged = list(edit_lines.written)
    not_yet_restored = Counter(edit_lines.removed)
    lines_reworked = 0
    lines_restored = 0
    changed_later_by = None
    previous_lines = after_lines
    for later_version in later_versions:
        version_lines = comparable_lines(later_version.text)
        mapping = line_mapping(previous_lines, version_lines)
        followed = []
        for position in still_unchanged:
            if position in mapping:
                followed.append(mapping[position])
        reworked_here = len(still_unchanged) - len(followed)
        still_unchanged = followed
        restored_here = 0
        inserted, _ = changed_lines(previous_lines, version_lines)
        for position in inserted:
            line = version_lines[position]
            if not_yet_restored[line] > 0:
                not_yet_restored[line] -= 1
                restored_here += 1
        if changed_later_by is None and (reworked_here > 0 or restored_here > 0):
            changed_later_by = later_version.changed_by
        lines_reworked += reworked_here
        lines_restored += restored_here
        previous_lines = version_lines
    rework = share(lines_reworked, len(edit_lines.written))
    return Outcome(
        len(later_versions),
        len(surviving),
        lines_reworked,
        lines_restored,
        share(len(surviving), len(edit_lines.written)),
        rework,
        share(lines_restored, len(edit_lines.removed)),
        is_large_rework(rework) if rework is not None else None,
        changed_later_by,
    )


def share(part: int, whole: int) -> float | None:
    """`part` over `whole`, or None when `whole` is 0 and there is nothing to take a share of."""
    if whole == 0:
        return None
    return part / whole


def is_large_rework(rework: float) -> bool:
    """Whether an edit's rework is above LARGE_REWORK_THRESHOLD."""
    return rework > LARGE_REWORK_THRESHOLD


def by_precedence(makers: set[str]) -> str:
    """The one value from CHANGE_MAKERS that stands for a later version several made; UNKNOWN for none.

    Precedence runs from the change the agent's tools do not explain to the
    one least is known about. A change outside the agent comes first: a
    replay already shows the agent's own edits, and the change outside them
    is the one this layer alone can point at. A prompted edit comes before
    an unprompted one because it follows something the person said.
    """
    for maker in CHANGE_MAKERS:
        if maker in makers:
            return maker
    return UNKNOWN

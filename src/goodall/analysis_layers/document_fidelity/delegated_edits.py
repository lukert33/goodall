"""Find every delegated edit in the timeline and join it to its instruction, its result and its before-state.

A **delegated edit** (GLOSSARY.md) is a timeline entry of kind `tool_call`,
labeled `ai`, whose tool is one of EDIT_TOOLS. The timeline keeps the tool's
name, because all four are on its list of tools, so the edits are read from
the attached timeline alone. What the timeline does not keep (the call's
`tool_use_id`, and the path of the file it edits) is read from the raw
transcript line the entry points at, read-only, and the path is used only
to name the file by its hash.

Who calls it: goodall.analysis_layers.document_fidelity.build, with its own
database open and the timeline attached as `timeline`. The rules are
written out for people in docs/analysis-layers/document_fidelity.md; change
a rule, that page and the layer's RULES_VERSION together.

Each edit is joined to three things:

(a) **Its instruction**: the last entry before it, in the same transcript,
    whose actor is `human` and whose kind is one of PROMPT_KINDS, the
    prompts that reached the agent. A blocked prompt never reached it, and a
    prompt sent through the SDK has no actor in the timeline, because whether
    the person sent it is undecided (docs/timeline.md, rule 2). "Before" is
    by line number, so two entries at one moment cannot be misordered.

(b) **Its result**: the `tool_result` block, in the same transcript, whose
    `tool_use_id` is the call's `id`. Its event address is the timeline's
    `tool_result` entry for that block. A result line that carries the
    person's decision (an approval or a refusal) gives the timeline that
    action instead of a tool result (docs/timeline.md, rule 4), so then the
    address is the person's action on that line. `result_outcome` is read
    from the block's `is_error`.

(c) **Its before-state**: the latest backup of the file that Claude Code
    took at or before the edit.

What the before-state rule relies on. The test fixtures hold only empty
snapshots, so this was worked out from the development account's own Claude
Code 2.1 transcripts and file-history folders on 2026-11-30, by reading their
structure and never their text:

- Claude Code keeps a Claude session's backups in
  `file-history/<session id>/`, which goodall.claude_family copies to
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
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from goodall import claude_family
from goodall.timeline import parse_time
from goodall.timeline_claude import numbered_content_blocks
from goodall.timeline_entries import IN_LOG_DIRECTORY, KIND_TOOL_CALL, KIND_TOOL_RESULT
from goodall.verbatim_copies import list_folders

# The tools through which the agent edits a file, by the name a transcript
# gives them. Each is on the timeline's list of tools, so its name is kept.
EDIT_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")

# The kinds of human action that are a prompt reaching the agent (rule a).
PROMPT_KINDS = ("typed_prompt", "queued_prompt")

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
    edited_at TEXT NOT NULL
);
"""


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
    """What the raw transcript says about one edit call: its `id`, and the path of the file it edits.

    The path is held only in memory, to compute the file's key; it is never
    written anywhere.
    """

    tool_use_id: str | None
    file_path: str | None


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


@dataclass
class TranscriptFacts:
    """What this layer reads from one raw transcript, in one pass.

    - `edit_calls`: each call to an edit tool, by (line, content block).
    - `results_by_tool_use_id`: each tool result, by the call it answers;
      the first one when a transcript holds two.
    - `named_backups`: every backup its snapshot lines name.
    """

    edit_calls: dict[tuple[int, int], EditCall] = field(default_factory=dict)
    results_by_tool_use_id: dict[str, ToolResultBlock] = field(default_factory=dict)
    named_backups: list[NamedBackup] = field(default_factory=list)


def write_delegated_edits(connection: sqlite3.Connection, log_directory: Path) -> dict[str, int]:
    """Create `delegated_edits` and fill it, one row per delegated edit in timeline order; return the counts.

    `connection` is the layer's own database with the timeline attached as
    `timeline`; the caller commits. Raw records are opened for reading only.
    """
    connection.executescript(SCHEMA)
    transcripts = TranscriptReader(log_directory)
    edit_count = 0
    with_instruction = 0
    with_before_state = 0
    for edit in read_edit_entries(connection):
        prompt = find_prompt(connection, edit)
        edit_call, tool_result = transcripts.edit_call_and_result(edit.address)
        result = None
        result_outcome = NO_RESULT
        if tool_result is not None:
            result = find_result_entry(connection, edit, tool_result)
            result_outcome = RESULT_ERROR if tool_result.is_error else RESULT_OK
        file_key = None
        if edit_call.file_path is not None:
            file_key = file_key_for(edit_call.file_path)
        before_backup_version, before_state_found = transcripts.before_state(edit, file_key)
        insert_row(
            connection, edit, prompt, result, file_key, before_backup_version, before_state_found, result_outcome
        )
        edit_count += 1
        if prompt is not None:
            with_instruction += 1
        if before_state_found:
            with_before_state += 1
    return {"delegated_edits": edit_count, "with_instruction": with_instruction, "with_before_state": with_before_state}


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


def insert_row(
    connection: sqlite3.Connection,
    edit: EditEntry,
    prompt: EventAddress | None,
    result: EventAddress | None,
    file_key: str | None,
    before_backup_version: int | None,
    before_state_found: bool,
    result_outcome: str,
) -> None:
    """Write one delegated edit's row; an address that was not found is NULL in every one of its columns."""
    values: list[object] = list(address_values(edit.address))
    values.extend(address_values(prompt))
    values.extend(address_values(result))
    values.extend(
        [
            edit.tool_name,
            file_key,
            before_backup_version,
            1 if prompt is not None else 0,
            1 if before_state_found else 0,
            result_outcome,
            edit.edited_at,
        ]
    )
    placeholders = ", ".join("?" for _ in values)
    connection.execute(
        "INSERT INTO delegated_edits (kept_in, path, position, content_block, kind, "
        "prompt_kept_in, prompt_path, prompt_position, prompt_content_block, prompt_kind, "
        "result_kept_in, result_path, result_position, result_content_block, result_kind, "
        "tool_name, file_key, before_backup_version, instruction_found, before_state_found, result_outcome, edited_at) "
        f"VALUES ({placeholders})",
        values,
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


def claude_session_transcript(path: PurePosixPath) -> tuple[str, PurePosixPath] | None:
    """The Claude session a copied transcript belongs to, and that session's own transcript, by path in the logs.

    A session's transcript is `transcripts/<project folder>/<session id>.jsonl`;
    a subagent's is under `transcripts/<project folder>/<session id>/`
    (goodall.claude_family). None for a path of neither shape.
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

    It is read as goodall.timeline_claude reads it (text with bad bytes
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
    )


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
        claude_session, session_transcript = session
        named_backups: list[NamedBackup] = []
        if (self.log_directory / session_transcript).is_file():
            named_backups = self.facts(session_transcript).named_backups
        first_backup_kept = self.backup_file(claude_session, file_key, 1) is not None
        version = choose_before_backup(named_backups, file_key, parse_time(edit.edited_at), first_backup_kept)
        if version is None:
            return None, False
        return version, self.backup_file(claude_session, file_key, version) is not None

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

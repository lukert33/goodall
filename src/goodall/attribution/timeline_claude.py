"""Timeline entries from the Claude family's transcripts, in a folder laid out like Claude Code's projects folder.

For an eval it reads `<log directory>/transcripts/`, the copies
goodall.capture.claude_family makes: each Claude session's transcript and
its subagents' transcripts. Nothing else there is read, so earlier copies
kept in `superseded-transcripts/` never count twice. For a preview it reads
Claude Code's own projects folder in place, which has the same layout, and
may be given the session files to read (entries_from_projects_folder).
Either way it only reads: nothing in the folder is written or changed.

Who calls it: goodall.attribution.timeline, when it builds the eval's
timeline, and goodall.attribution.timeline_preview, when it builds a
preview. The rules below are numbered in docs/attribution/timeline.md;
change both together and raise TIMELINE_RULES_VERSION
(goodall.attribution.timeline_entries).

How a transcript line becomes entries:

1. A line with no time (its top-level `timestamp`, read by the same rule
   that decides whether an agent session is copied) is in no entry. Titles,
   modes and other bookkeeping lines carry none.
2. Each human action goodall.attribution.human_actions finds on the line is an entry:
   the person did it. Its kind is the action's kind. A prompt sent through
   the SDK is the one exception to "the person": whether that is the
   person is undecided, so its actor is left empty.
3. Unless the line's actor label is `human`, the line itself also gives
   entries, labeled with its actor: one for each tool the model asked for
   (`tool_call`), each tool result (`tool_result`, with `ok` or `error`),
   each piece of the model's words (`message_text`) and of its reasoning
   (`thinking`). A line with none of these is one `entry`, whose
   `line_type` and `label_rule` say what sort of line it was.
4. A line the person produced (rule 2 found an action and the label is
   `human`) gives no entry of its own: the action entries stand for it.
   So a tool result that carries the person's approval or refusal appears
   as that approval or refusal, not as a tool result as well.
5. An entry made from one content block (rule 3's tool calls, tool
   results, words and reasoning, and a human action a rule read from one
   tool result) holds that block's place in the line's `message.content`
   list, counting from 0, in `content_block`. The place is the one in the
   raw list, counting every item Claude Code wrote there, so it is part of
   a lasting event address (ADR 0026), and two refusals on one line are
   two addresses. A whole line, and a human action read from the line as a
   whole (a prompt, a marker, a permission decision), have none.
6. A line whose entry is also kept in another transcript read with it, first
   by path, gives no entry: Claude Code sometimes keeps one session's
   transcript under two project folders, and each entry is counted once,
   from the first folder by path (the human-action rule
   `is_counted_in_another_transcript`).
7. A tool call that reads or changes one file of the agent's memory
   (GLOSSARY.md, "Agent memory") is marked with how, in `memory_access`,
   and so is its result, found by the tool call's id: `read` for Read,
   `write` for Write, `edit` for Edit, MultiEdit and NotebookEdit. Its
   input's `file_path` or `notebook_path` is a memory path when it has the
   folders `projects/<one folder>/memory/` followed by a file, or ends
   `projects/<one folder>/MEMORY.md` (is_memory_path). The folder above
   `projects/` is not checked, because the timeline cannot know which
   config folder a session used. The mark is a new column and not a new
   kind, because the kind is part of the event address (ADR 0026): an
   entry marked here keeps the address it had before rule 7.
   New in version 20: a `write` or `edit` tool call read from the log
   directory also holds, in `memory_before`, the pointer to Claude Code's
   backup of the memory file as it was just before the change, chosen by
   goodall.attribution.claude_file_history from the Claude session's
   snapshot lines (the latest backup of the file taken at or before the
   tool call), when that backup was copied. A Read's text is in its
   result's line, and a Write's or an Edit's new text in its call's, so
   each entry's own pointer leads to those. A preview, read in place,
   holds no `memory_before`.
8. Every entry rule 3 makes from an assistant line (its words, reasoning
   and tool calls, or its one `entry` when it has none of these) holds the
   line's `message.model`, kept only when goodall lists it
   (timeline_entries.KNOWN_MODELS) and `other_model` otherwise. A model id
   of `<synthetic>`, an empty one, or none gives no model: Claude Code
   wrote that line without calling a model (the actor-label rule for
   `<synthetic>`, docs/attribution/actor-label-rules.md). Every other
   entry, from a user line (a prompt, a tool result) or a human action,
   has no model: no model wrote it.

What is read from a line and what is kept: the time, the type, the
`entrypoint`, the types of its content blocks, a tool's name (kept only
when goodall lists it), whether a result was an error, whether a tool
call's file is a memory file, and an assistant line's model (kept only
when goodall lists it). The file's path is read to decide that, and to
name its backups by their key, and is never kept. No text of a prompt, a reply, a tool's input or its output
is kept, or shown in a problem.
"""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from goodall.attribution.actor_labels import EntryLabel, LabeledTranscript, label_transcript
from goodall.attribution.claude_file_history import (
    NamedBackup,
    backups_named_in,
    choose_before_backup,
    claude_session_transcript,
    file_key_for,
    find_backup,
)
from goodall.attribution.human_actions import (
    EntryIdentity,
    ParseResult,
    first_transcript_of_each_entry,
    is_counted_in_another_transcript,
    parse_human_actions,
)
from goodall.attribution.human_activity import HumanAction, category_of
from goodall.attribution.timeline_entries import (
    IN_LOG_DIRECTORY,
    KIND_ENTRY,
    KIND_MESSAGE_TEXT,
    KIND_THINKING,
    KIND_TOOL_CALL,
    KIND_TOOL_RESULT,
    KIND_UNFAMILIAR_ENTRY,
    LINE_TYPES,
    MEMORY_EDIT,
    MEMORY_READ,
    MEMORY_WRITE,
    OUTCOME_ERROR,
    OUTCOME_OK,
    SOURCE_CLAUDE,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
    listed_model,
    listed_source_application,
    listed_tool,
)
from goodall.attribution.transcript_lines import NumberedRecord, UnreadableLine, read_numbered_records
from goodall.capture import claude_family
from goodall.capture.verbatim_copies import describe_error, list_files_at, list_folders

# The human action whose actor is left empty (rule 2).
UNDECIDED_ACTION_KIND = "sdk_prompt"

# The model id Claude Code writes on an assistant line it wrote itself, without calling a model (rule 8).
SYNTHETIC_MODEL = "<synthetic>"

# The folder, inside a Claude session's own folder, that holds its subagents' transcripts.
SUBAGENTS_FOLDER_NAME = "subagents"

# Rule 7: the tools that read or change one file, with how each touches it.
MEMORY_ACCESS_BY_TOOL = {
    "Read": MEMORY_READ,
    "Write": MEMORY_WRITE,
    "Edit": MEMORY_EDIT,
    "MultiEdit": MEMORY_EDIT,
    "NotebookEdit": MEMORY_EDIT,
}
# The fields of those tools' input that hold the file's path.
TOOL_INPUT_PATH_FIELDS = ("file_path", "notebook_path")
# The folders of a memory path, inside Claude Code's config folder:
# `projects/<project folder>/memory/<file>`, or the older index
# `projects/<project folder>/MEMORY.md`.
PROJECTS_FOLDER_NAME = "projects"
MEMORY_FOLDER_NAME = "memory"
MEMORY_INDEX_NAME = "MEMORY.md"


@dataclass(frozen=True)
class RememberedToolCall:
    """What a later line's tool result is given from the tool call it answers: the tool's name, and rule 7's mark."""

    tool_name: str
    memory_access: str | None


def entries_from_transcripts(log_directory: Path) -> SourceEntries:
    """Every entry from every Claude session copied into the log directory, in no particular order.

    Never raises for anything on the disk: a transcript that cannot be read
    becomes a problem naming the file, and the rest are still read.
    """
    return entries_from_projects_folder(
        log_directory / claude_family.TRANSCRIPTS_FOLDER_NAME,
        IN_LOG_DIRECTORY,
        PurePosixPath(claude_family.TRANSCRIPTS_FOLDER_NAME),
        backups_in=log_directory,
    )


def entries_from_projects_folder(
    projects_folder: Path,
    kept_in: str,
    path_inside: PurePosixPath,
    session_files: Collection[Path] | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    backups_in: Path | None = None,
) -> SourceEntries:
    """Every entry from the Claude sessions in a folder laid out like Claude Code's projects folder.

    - `projects_folder` holds one folder for each project, and in each a
      Claude session's `<session id>.jsonl` and its `<session id>/subagents/`.
    - `kept_in` and `path_inside` make each entry's pointer: the folder the
      raw record is kept in, and where `projects_folder` is inside it. A
      pointer's path is `path_inside` followed by the transcript's path
      inside `projects_folder`.
    - `session_files`, when given, are the Claude sessions' own transcripts
      to read, by their path; every other session is passed over. A chosen
      session's subagents' transcripts are read with it, because they are
      part of the same session. None reads every session.

    - `on_progress`, when given, is called with (transcripts looked at,
      transcripts to read) before the first one and after each, so a page can
      show a progress bar (goodall-kei4). The total is known first because
      the transcripts are listed before any is read.
    - `backups_in`, when given, is the log directory whose copies of Claude
      Code's file-edit backups a change to the agent's memory is pointed at
      (rule 7). It is given only for the log directory's own transcripts,
      whose paths claude_file_history knows how to read.

    Never raises for anything on the disk: a transcript that cannot be read
    becomes a problem naming the file, and the rest are still read.
    """
    gathered = SourceEntries()
    # Problems say "copied" for the log directory's copies, so a person knows
    # which of the two folders, with the same layout, a problem is about.
    copied = "copied " if kept_in == IN_LOG_DIRECTORY else ""
    chosen_files = None
    if session_files is not None:
        chosen_files = set()
        for session_file in session_files:
            chosen_files.add(session_file.resolve())
    try:
        project_folder_names = list_folders(projects_folder)
    except OSError as error:
        if copied:
            gathered.problems.append(f"The copied transcripts in the log directory: {describe_error(error)}.")
        else:
            gathered.problems.append(f"Claude Code's projects folder: {describe_error(error)}.")
        return gathered
    # Each transcript is read and parsed once, and its human actions, labels
    # and entries all made from those records (goodall-z94t). Every
    # transcript is read before any entry is kept, so that an entry kept in
    # two of them can be given to one (rule 6).
    to_read: list[tuple[Path, bool]] = []
    for project_folder_name in project_folder_names:
        for relative_path, in_subagent in transcript_files(projects_folder, project_folder_name, copied, gathered):
            if chosen_files is not None and session_file_of(projects_folder, relative_path) not in chosen_files:
                continue
            to_read.append((relative_path, in_subagent))
    read_transcripts: list[ReadTranscript] = []
    if on_progress is not None:
        on_progress(0, len(to_read))
    looked_at = 0
    for relative_path, in_subagent in to_read:
        raw_record = RawRecordPointer(kept_in, path_inside / relative_path.as_posix())
        transcript = projects_folder / relative_path
        try:
            read_transcripts.append(read_transcript(transcript, raw_record, in_subagent))
        except OSError as error:
            gathered.problems.append(f"The {copied}transcript {raw_record.path}: {describe_error(error)}.")
        looked_at += 1
        if on_progress is not None:
            on_progress(looked_at, len(to_read))
    counted_entries = []
    for read in read_transcripts:
        counted_entries.append((read.transcript, read.counted_entries_by_line.values()))
    first_transcript_by_entry = first_transcript_of_each_entry(counted_entries)
    named_backups_by_transcript: dict[PurePosixPath, list[NamedBackup]] = {}
    for read in read_transcripts:
        named_backups_by_transcript[read.raw_record.path] = read.named_backups
    for read in read_transcripts:
        gathered.without_a_time += read.without_a_time
        for line_number, line_entries in read.entries_by_line.items():
            entry_identity = read.counted_entries_by_line.get(line_number)
            if is_counted_in_another_transcript(entry_identity, read.transcript, first_transcript_by_entry):
                continue
            for line_entry in line_entries:
                if backups_in is not None:
                    line_entry = with_memory_before(line_entry, read, named_backups_by_transcript, backups_in)
                gathered.entries.append(line_entry)
    return gathered


def with_memory_before(
    entry: TimelineEntry,
    read: "ReadTranscript",
    named_backups_by_transcript: dict[PurePosixPath, list[NamedBackup]],
    log_directory: Path,
) -> TimelineEntry:
    """The entry, holding the pointer to its memory file's backup from just before, when it changed memory (rule 7).

    Any other entry, and a change whose backup was not copied or never
    existed (a memory file the agent created has none), is given back as it
    is. The backups are chosen from the snapshot lines of the Claude
    session's own transcript, since a subagent's transcript holds none.
    """
    if entry.kind != KIND_TOOL_CALL or entry.memory_access not in (MEMORY_WRITE, MEMORY_EDIT):
        return entry
    if entry.position is None or entry.content_block is None:
        return entry
    file_key = read.memory_file_keys.get((entry.position, entry.content_block))
    session = claude_session_transcript(read.raw_record.path)
    if file_key is None or session is None:
        return entry
    claude_session, session_transcript = session
    named_backups = named_backups_by_transcript.get(session_transcript, [])
    first_backup_kept = find_backup(log_directory, claude_session, file_key, 1) is not None
    version = choose_before_backup(named_backups, file_key, entry.started_at, first_backup_kept)
    if version is None:
        return entry
    backup = find_backup(log_directory, claude_session, file_key, version)
    if backup is None:
        return entry
    return replace(entry, memory_before=RawRecordPointer(IN_LOG_DIRECTORY, backup))


@dataclass
class ReadTranscript:
    """One transcript's entries by line, before rule 6 decides which lines another transcript keeps.

    `counted_entries_by_line` is the human actions' (ParseResult), which
    rule 6 is decided from. `without_a_time` counts the lines that hold
    something but no time (rule 1). For rule 7's backups: `named_backups`
    are the backups the transcript's snapshot lines name, and
    `memory_file_keys` the key of the memory file each tool call names, by
    its line and content block. A key is a hash of the path, never the path.
    """

    transcript: Path
    raw_record: RawRecordPointer
    entries_by_line: dict[int, list[TimelineEntry]]
    counted_entries_by_line: dict[int, EntryIdentity]
    without_a_time: int
    named_backups: list[NamedBackup] = field(default_factory=list)
    memory_file_keys: dict[tuple[int, int], str] = field(default_factory=dict)


def read_transcript(transcript: Path, raw_record: RawRecordPointer, in_subagent: bool) -> ReadTranscript:
    """Read one transcript once, and make every line's entries from it. Raises OSError when it cannot be read.

    The records are parsed once and given to the human actions, the actor
    labels and the entries alike, rather than each reading the file again.
    They are let go when this returns, so only one transcript's records are
    held at a time.
    """
    records = read_numbered_records(transcript)
    parse_result = parse_human_actions(transcript, records)
    labeled = label_transcript(transcript, records, parse_result)
    entries_by_line, without_a_time = entries_by_line_of(records, raw_record, in_subagent, parse_result, labeled)
    read = ReadTranscript(transcript, raw_record, entries_by_line, parse_result.counted_entries_by_line, without_a_time)
    for line_number, record in records:
        if isinstance(record, UnreadableLine):
            continue
        read.named_backups.extend(backups_named_in(record))
        for place, block in numbered_content_blocks(record):
            if block.get("type") != "tool_use":
                continue
            memory_file = memory_file_of(block.get("name"), block.get("input"))
            if memory_file is not None:
                read.memory_file_keys[(line_number, place)] = file_key_for(memory_file)
    return read


def session_file_of(projects_folder: Path, relative_path: Path) -> Path:
    """The Claude session's own transcript a transcript belongs to: itself, or for a subagent's, its session's.

    A subagent's transcript is under `<project>/<session id>/subagents/`, so
    its session's transcript is `<project>/<session id>.jsonl`.
    """
    project_folder_name = relative_path.parts[0]
    session_part = relative_path.parts[1]
    if len(relative_path.parts) > 2:
        session_part += ".jsonl"
    return (projects_folder / project_folder_name / session_part).resolve()


def transcript_files(
    projects_folder: Path, project_folder_name: str, copied: str, gathered: SourceEntries
) -> list[tuple[Path, bool]]:
    """The transcripts in one project folder, by path inside `projects_folder`, each with whether a subagent's.

    A Claude session's own transcript is `<session id>.jsonl`; its
    subagents' are the `.jsonl` files under `<session id>/subagents/`, at
    any depth. Other `.jsonl` files, such as a tool's saved output, are not
    transcripts.
    """
    found: list[tuple[Path, bool]] = []
    try:
        claude_sessions = claude_family.list_claude_sessions(projects_folder / project_folder_name)
    except OSError as error:
        gathered.problems.append(f"The {copied}project folder {project_folder_name}: {describe_error(error)}.")
        return found
    for claude_session in claude_sessions:
        transcript = Path(project_folder_name) / f"{claude_session}.jsonl"
        if (projects_folder / transcript).is_file():
            found.append((transcript, False))
        subagents_folder = Path(project_folder_name) / claude_session / SUBAGENTS_FOLDER_NAME
        subagent_files, _ = list_files_at(projects_folder, subagents_folder)
        for subagent_file in subagent_files:
            if subagent_file.suffix == ".jsonl":
                found.append((subagent_file, True))
    return found


def entries_by_line_of(
    records: Iterable[NumberedRecord],
    raw_record: RawRecordPointer,
    in_subagent: bool,
    parse_result: ParseResult,
    labeled: LabeledTranscript,
) -> tuple[dict[int, list[TimelineEntry]], int]:
    """The entries each timed line of one transcript gives, by line number, and how many lines have no time.

    Each entry points at `raw_record`. Every line's entries are made,
    including a line another transcript keeps (rule 6), which the caller
    leaves out: a line's entries never depend on whether an earlier line was
    kept. The lines are numbered by goodall.attribution.transcript_lines,
    as the labels' and the human actions' are, so the three agree.
    """
    labels_by_line: dict[int, EntryLabel] = {}
    for label in labeled.labels:
        labels_by_line[label.line_number] = label
    actions_by_line: dict[int, list[HumanAction]] = {}
    for action in parse_result.actions:
        actions_by_line.setdefault(action.line_number, []).append(action)

    entries_by_line: dict[int, list[TimelineEntry]] = {}
    without_a_time = 0
    # Each tool call the model made, by the id its result names.
    tool_calls_by_id: dict[str, RememberedToolCall] = {}
    for line_number, record in records:
        if isinstance(record, UnreadableLine):
            without_a_time += 1
            continue
        started_at = claude_family.time_in_record(record)
        if started_at is None:
            without_a_time += 1
            continue
        content_blocks = numbered_content_blocks(record)
        # A tool call's name is remembered even from a line counted
        # elsewhere, because a later line here may hold its result.
        remember_tool_calls(content_blocks, tool_calls_by_id)
        entries_by_line[line_number] = entries_from_line(
            record,
            content_blocks,
            started_at,
            labels_by_line.get(line_number),
            actions_by_line.get(line_number, []),
            tool_calls_by_id,
            raw_record,
            line_number,
            in_subagent,
        )
    return entries_by_line, without_a_time


def numbered_content_blocks(record: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    """The content blocks of a transcript line's message, each with its place in the list, counting from 0.

    None when the line has no message or its content is plain text. An item
    that is not an object is skipped, but still counted, so that each place
    is the one Claude Code gave the block (rule 5).
    """
    message = record.get("message")
    if not isinstance(message, dict):
        return []
    content = message.get("content")
    if not isinstance(content, list):
        return []
    blocks = []
    for place, block in enumerate(content):
        if isinstance(block, dict):
            blocks.append((place, block))
    return blocks


def remember_tool_calls(
    content_blocks: list[tuple[int, dict[str, Any]]], tool_calls_by_id: dict[str, RememberedToolCall]
) -> None:
    """Note each tool call a line makes, so the line holding its result can be given its tool and rule 7's mark."""
    for _, block in content_blocks:
        tool_call_id = block.get("id")
        tool_name = block.get("name")
        if block.get("type") == "tool_use" and isinstance(tool_call_id, str) and isinstance(tool_name, str):
            memory_access = memory_access_of(tool_name, block.get("input"))
            tool_calls_by_id[tool_call_id] = RememberedToolCall(tool_name, memory_access)


def memory_access_of(tool_name: object, tool_input: object) -> str | None:
    """How a tool call touches the agent's memory (rule 7): `read`, `write` or `edit`, or None when it does not.

    Only a tool that reads or changes one named file can be told apart by
    its input. A shell command or a search over the memory folder is not
    looked at: docs/attribution/timeline.md lists what this misses.
    """
    if not isinstance(tool_name, str) or memory_file_of(tool_name, tool_input) is None:
        return None
    return MEMORY_ACCESS_BY_TOOL[tool_name]


def memory_file_of(tool_name: object, tool_input: object) -> str | None:
    """The path of the memory file a tool call reads or changes (rule 7), or None when it touches none.

    The path is used only to decide and to name the file's backups by
    their key; it is never kept.
    """
    if not isinstance(tool_name, str) or tool_name not in MEMORY_ACCESS_BY_TOOL:
        return None
    if not isinstance(tool_input, dict):
        return None
    for path_field in TOOL_INPUT_PATH_FIELDS:
        path = tool_input.get(path_field)
        if isinstance(path, str) and is_memory_path(path):
            return path
    return None


def is_memory_path(path: str) -> bool:
    """True when a path is one of the agent's memory files, by rule 7's shape, under any folder.

    The shape is `projects/<one folder>/memory/` followed by a file (at any
    depth), or `projects/<one folder>/MEMORY.md` at the end. Every
    `projects` folder in the path is tried, since the folders above it are
    not checked: a folder of the person's own that happens to be laid out
    the same way is counted too, which docs/attribution/timeline.md says.
    """
    parts = PurePosixPath(path).parts
    for place, part in enumerate(parts):
        if part != PROJECTS_FOLDER_NAME:
            continue
        # after[0] is the project folder's name.
        after = parts[place + 1 :]
        if len(after) >= 3 and after[1] == MEMORY_FOLDER_NAME:
            return True
        if len(after) == 2 and after[1] == MEMORY_INDEX_NAME:
            return True
    return False


def model_of_line(record: dict[str, Any]) -> str | None:
    """The model that wrote a transcript line, by rule 8: an assistant line's listed `message.model`, or None."""
    if record.get("type") != "assistant":
        return None
    message = record.get("message")
    if not isinstance(message, dict):
        return None
    model_id = message.get("model")
    if model_id == SYNTHETIC_MODEL:
        return None
    return listed_model(model_id)


def entries_from_line(
    record: dict[str, Any],
    content_blocks: list[tuple[int, dict[str, Any]]],
    started_at: datetime,
    label: EntryLabel | None,
    actions: list[HumanAction],
    tool_calls_by_id: dict[str, RememberedToolCall],
    raw_record: RawRecordPointer,
    line_number: int,
    in_subagent: bool,
) -> list[TimelineEntry]:
    """The entries one timed transcript line gives, by rules 2 to 5, 7 and 8 in the module docstring."""
    record_type = record.get("type")
    line_type = record_type if record_type in LINE_TYPES else None
    actor = None
    label_rule = None
    if label is not None:
        actor = label.actor_label
        label_rule = label.rule_name

    def entry(
        kind: str,
        entry_actor: str | None,
        content_block: int | None = None,
        tool: str | None = None,
        category: str | None = None,
        outcome: str | None = None,
        memory_access: str | None = None,
        model: str | None = None,
    ) -> TimelineEntry:
        """One entry for this line: everything but its kind and what the kind adds is the same for each."""
        return TimelineEntry(
            started_at=started_at,
            duration_seconds=None,
            source=SOURCE_CLAUDE,
            kind=kind,
            actor=entry_actor,
            raw_record=raw_record,
            position=line_number,
            content_block=content_block,
            source_application=listed_source_application(record.get("entrypoint")),
            line_type=line_type,
            label_rule=label_rule,
            tool=tool,
            category=category,
            outcome=outcome,
            memory_access=memory_access,
            in_subagent=in_subagent,
            model=model,
        )

    entries = []
    for action in actions:
        action_actor: str | None = "human"
        if action.kind == UNDECIDED_ACTION_KIND:
            action_actor = None
        tool_name = getattr(action, "tool_name", None)
        if not isinstance(tool_name, str):
            tool_name = None
        # Only the kinds a rule can read from one tool result carry a content block.
        content_block = getattr(action, "content_block", None)
        if not isinstance(content_block, int):
            content_block = None
        entries.append(
            entry(
                action.kind,
                action_actor,
                content_block=content_block,
                tool=listed_tool(tool_name),
                category=category_of(action.kind),
            )
        )
    if actions and (label is None or label.actor_label == "human"):
        return entries

    # Rule 8: what the model wrote holds the model; a tool's result does not.
    model = model_of_line(record)
    line_entries = []
    for place, block in content_blocks:
        block_type = block.get("type")
        if block_type == "tool_use":
            tool_name = block.get("name")
            listed = listed_tool(tool_name if isinstance(tool_name, str) else "")
            memory_access = memory_access_of(tool_name, block.get("input"))
            line_entries.append(
                entry(KIND_TOOL_CALL, actor, content_block=place, tool=listed, memory_access=memory_access, model=model)
            )
        elif block_type == "tool_result":
            tool_call_id = block.get("tool_use_id")
            tool_call = tool_calls_by_id.get(tool_call_id) if isinstance(tool_call_id, str) else None
            tool_name = None
            memory_access = None
            if tool_call is not None:
                tool_name = tool_call.tool_name
                memory_access = tool_call.memory_access
            outcome = OUTCOME_ERROR if block.get("is_error") is True else OUTCOME_OK
            line_entries.append(
                entry(
                    KIND_TOOL_RESULT,
                    actor,
                    content_block=place,
                    tool=listed_tool(tool_name),
                    outcome=outcome,
                    memory_access=memory_access,
                )
            )
        elif block_type == "text" and record_type == "assistant":
            line_entries.append(entry(KIND_MESSAGE_TEXT, actor, content_block=place, model=model))
        elif block_type in ("thinking", "redacted_thinking"):
            line_entries.append(entry(KIND_THINKING, actor, content_block=place, model=model))
    if not line_entries:
        line_entries.append(entry(KIND_ENTRY if line_type is not None else KIND_UNFAMILIAR_ENTRY, actor, model=model))
    return entries + line_entries

"""Timeline entries from the Codex family's rollout files, as copied into the log directory or read in place.

Reads a folder laid out like Codex's own: `sessions/<yyyy>/<mm>/<dd>/` and
the flat `archived_sessions/`. For an eval's timeline that is
`<log directory>/codex/`, the copies goodall.capture.codex_family makes;
nothing in `superseded-codex/` is read, so earlier copies never count twice.
For a preview timeline (goodall.attribution.timeline_preview) it is Codex's
own folder, read in place and never written, and only the threads the
backfill chose are read.

Who calls it: goodall.attribution.timeline, when it builds the timeline, and
goodall.attribution.timeline_preview, when it builds a preview. The
rules below are numbered in docs/attribution/timeline.md; change both
together and raise TIMELINE_RULES_VERSION (goodall.attribution.timeline_entries).
Who an entry is by is decided by goodall.attribution.actor_labels_codex.

How a rollout record becomes entries:

1. A line with no time (its top-level `timestamp`) or that is not JSON is in
   no entry, and is counted.
2. Only `response_item` and `compacted` records give entries. The same
   turn is also in the file as `event_msg` records (`item_completed`), which
   the application showed; reading both would count every turn twice. Every
   other record type (`session_meta`, `turn_context`, `token_usage_record`,
   `world_state`, `event_msg`, `inter_agent_communication_metadata`) is in
   no entry, and is not counted: they are bookkeeping. `session_meta` is
   read for how the thread was started, and gives an entry only for a fork
   whose earlier part is not in the timeline (rule 13); `turn_context` is
   read for the model (rule 12).
3. A `response_item` gives, by its `payload.type`: a user message, one entry
   (the person's `typed_prompt`, a `sdk_prompt` whose actor is undecided, or
   an `entry` for injected context); an assistant message, one
   `message_text` for each `output_text` item; `reasoning`, one `thinking`;
   `custom_tool_call` or `function_call`, one `tool_call`;
   `custom_tool_call_output` or `function_call_output`, one `tool_result`;
   a developer message or `additional_tools`, one `entry`;
   `agent_message` (another agent of the run writing to this thread), one
   `entry` by `ai`; any other type, one `unfamiliar_entry` with no actor.
4. An entry made from one item of a message's `content` list holds its
   place in the list, counting from 0, in `content_block`. Its position is
   the line's number, counting from 1.
5. A tool result is given the tool its call named, found by `call_id`. Its
   outcome is left empty: the result's own record does not say whether the
   command failed.
6. A thread copied before and after it was archived has the same file in
   `sessions/` and in `archived_sessions/`. Only the archived one is read.
7. A compressed file (`.jsonl.zst`) is read as the same file uncompressed
   would be, and its lines numbered alike, with the standard library's
   `compression.zstd`. Python before 3.14 does not have it: there each
   compressed file is passed over, and one problem says how many. A
   compressed file that cannot be decompressed (cut short, or damaged)
   gives no entries, and a problem. A rollout kept both plain and
   compressed is read once, from the plain file, so its event addresses do
   not depend on the Python; rule 6 then picks the folder.
8. A rollout's origin (its application, and whether an agent started it) is
   read from its own `session_meta`, the first in the file; later ones are
   passed over. A subagent's rollout holds its own `session_meta` first and
   then its parent's, so reading the last would give the subagent's lines
   the parent's origin, and its prompts could be labeled the person's.
9. Every entry of a rollout whose own `session_meta` says an agent started it
   is `in_subagent` (ThreadOrigin.started_by_agent).
10. A `compacted` record is one `entry` by `ai`: Codex replaced the
    thread's history with a model's summary. Nothing inside it is read: its
    `replacement_history` and `retained_context` repeat messages already in
    the file, which would count them twice, and the summary is encrypted.
11. A record before the hand-over a subagent rollout's own `session_meta`
    names (`subagent_history_start_ordinal`, compared with each record's
    top-level `ordinal`) is its parent's history, replayed. It still gives
    the entries rule 3 says, so every raw line keeps an event address, but
    each is labeled `codex_replayed_from_parent` by `harness`, and a user
    message there is an `entry`, not a prompt: the original is counted in
    the parent's rollout.
12. A `turn_context` record names the model of the turn it starts
    (`payload.model`). Every entry the model wrote after it in the same
    file holds that model, kept only when goodall lists it
    (timeline_entries.KNOWN_MODELS) and `other_model` otherwise, until the
    next `turn_context`: an assistant message's entries, `thinking`, a
    `tool_call`, and a compaction. Before any `turn_context`, or after one
    that names no model, there is none. Every other entry has no model: a
    user or developer message, a tool's result, an unfamiliar item, and an
    `agent_message`, which another agent wrote, not this thread's model. In
    a subagent's rollout a replayed `turn_context` (rule 11) is passed over
    and replayed entries have no model, so the subagent's model comes only
    from its own `turn_context` records.
13. A thread made with `codex fork` (or `codex exec fork`) holds only what
    happened after the fork: its own `session_meta` points back at the
    thread it carries on from, in a `history_base` object, rather than
    replaying it, as a subagent's does (rule 11). When that thread (its
    `thread_id`, or the `forked_from_id` beside it) is not among the
    threads this timeline reads, the `session_meta` line gives one entry,
    `forked_from_thread_not_in_timeline` by `harness`, so a reader knows
    the thread's first prompt and earlier turns are elsewhere. A
    `history_base` that names no thread gives the entry too. Which threads
    are read is the folder's, less those `thread_ids` leaves out: for an
    eval, every thread copied in any work block. Positions stay line
    numbers, so a fork's ordinals beginning partway through change no
    event address.

What is read and what is kept: the time, the type of each record and
item, the roles, a tool's name and a turn's model (each kept only when
goodall lists it), and for a user message whether its text begins as
injected text does. No text of a prompt, a reply or a tool's input or
output is kept, or shown in a problem.
"""

from collections.abc import Collection, Iterable
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from goodall.attribution.actor_labels_codex import (
    ThreadOrigin,
    is_replayed_from_parent,
    label_response_item,
    labeled,
    thread_origin,
)
from goodall.attribution.human_activity import category_of
from goodall.attribution.timeline_entries import (
    IN_CODEX_HOME,
    IN_LOG_DIRECTORY,
    KIND_ENTRY,
    KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE,
    KIND_MESSAGE_TEXT,
    KIND_THINKING,
    KIND_TOOL_CALL,
    KIND_TOOL_RESULT,
    KIND_UNFAMILIAR_ENTRY,
    SOURCE_CODEX,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
    listed_model,
    listed_originator,
    listed_tool,
)
from goodall.attribution.transcript_lines import UnreadableLine, numbered_records, numbered_records_of_byte_lines
from goodall.capture import codex_family
from goodall.capture.source_applications import zoned_time
from goodall.capture.verbatim_copies import describe_error

# The kinds of a user message, as for Claude's prompts: a person's, or one
# whose sender is undecided.
KIND_TYPED_PROMPT = "typed_prompt"
KIND_SCRIPTED_PROMPT = "sdk_prompt"


def entries_from_rollouts(log_directory: Path) -> SourceEntries:
    """Every entry from every Codex rollout file copied into the log directory, in no particular order.

    Never raises for anything on the disk: a file that cannot be read
    becomes a problem naming the file's place, and the rest are still read.
    """
    copies_folder_name = codex_family.COPIES_FOLDER_NAME
    return entries_from_codex_folder(
        log_directory / copies_folder_name, IN_LOG_DIRECTORY, PurePosixPath(copies_folder_name)
    )


def entries_from_codex_folder(
    codex_folder: Path,
    kept_in: str,
    path_inside: PurePosixPath,
    thread_ids: Collection[str] | None = None,
) -> SourceEntries:
    """Every entry from the rollout files in a folder laid out like Codex's own, in no particular order.

    - `codex_folder` holds `sessions/` and `archived_sessions/`: Codex's own
      folder, or the log directory's copy of it. Nothing in it is written.
    - `kept_in` and `path_inside` make each entry's pointer: the folder the
      raw record is kept in, and where `codex_folder` is inside it. A
      pointer's path is `path_inside` followed by the rollout file's path
      inside `codex_folder`.
    - `thread_ids`, when given, are the threads to read; every other
      thread's files are passed over. None reads every thread.

    Never raises for anything on the disk: a file that cannot be read
    becomes a problem naming the file's place, and the rest are still read.
    """
    gathered = SourceEntries()
    # Problems name which of the two folders, with the same layout, they are about.
    if kept_in == IN_CODEX_HOME:
        place = "in Codex's own folder"
        files_described = f"Codex rollout files {place}"
        file_described = f"A Codex rollout file {place}"
    else:
        place = "in the log directory"
        files_described = f"copied Codex rollout files {place}"
        file_described = "A copied Codex rollout file"
    # None on a Python before 3.14, which cannot read a compressed file (rule 7).
    can_decompress = codex_family.standard_library_zstd() is not None
    try:
        rollouts_by_thread, notes = codex_family.list_rollouts(codex_folder)
    except OSError as error:
        gathered.problems.append(f"The {files_described}: {describe_error(error)}.")
        return gathered
    for note in notes:
        gathered.problems.append(f"The {files_described}, {note}.")
    # The threads this timeline reads, which a fork's earlier part must be among (rule 13).
    threads_read = set()
    for thread_id in rollouts_by_thread:
        if thread_ids is None or thread_id in thread_ids:
            threads_read.add(thread_id)
    compressed_count = 0
    for thread_id, relative_paths in rollouts_by_thread.items():
        if thread_id not in threads_read:
            continue
        for relative_path in files_to_read(relative_paths):
            if relative_path.name.endswith(codex_family.COMPRESSED_SUFFIX) and not can_decompress:
                compressed_count += 1
                continue
            raw_record = RawRecordPointer(kept_in, path_inside / relative_path.as_posix())
            try:
                gathered.add(entries_from_rollout(codex_folder / relative_path, raw_record, threads_read))
            except codex_family.CannotDecompressRollout:
                # Its message names the file, and so the thread: say only what happened.
                gathered.problems.append(
                    f"{file_described} is compressed, and cut short or damaged: it gives no entries."
                )
            except OSError as error:
                gathered.problems.append(f"{file_described}: {describe_error(error)}.")
    if compressed_count > 0:
        gathered.problems.append(
            f"{compressed_count} compressed Codex rollout file(s) {place} are not in the timeline: "
            "goodall cannot read them with this Python (goodall-fs9.44)."
        )
    return gathered


def files_to_read(relative_paths: list[Path]) -> list[Path]:
    """One thread's rollout files, each rollout taken from one of its copies only (rules 6 and 7).

    A rollout may be kept as up to four files: plain or compressed, in
    `sessions/` or in `archived_sessions/`. Reading two of them would count
    every line twice under two addresses, so one is chosen. A plain file is
    chosen over a compressed one, so a rollout's event addresses (ADR 0026)
    stay the same on every Python and after Codex compresses it, and a
    damaged compressed file never hides a good plain one. The trap: a plain
    copy made before the rollout stopped changing misses the lines written
    after it, which only the compressed file holds. Then the archived file
    is chosen over the one in `sessions/`.
    """
    copies_by_rollout: dict[str, list[Path]] = {}
    for path in relative_paths:
        rollout_name = path.name.removesuffix(codex_family.COMPRESSED_SUFFIX)
        copies_by_rollout.setdefault(rollout_name, []).append(path)
    kept = []
    for copies in copies_by_rollout.values():
        compressed = []
        plain = []
        for path in copies:
            if path.name.endswith(codex_family.COMPRESSED_SUFFIX):
                compressed.append(path)
            else:
                plain.append(path)
        if plain:
            candidates = plain
        else:
            candidates = compressed
        archived = []
        for path in candidates:
            if path.parts[0] == "archived_sessions":
                archived.append(path)
        kept.append((archived or candidates)[0])
    return kept


def entries_from_rollout(
    rollout_file: Path, raw_record: RawRecordPointer, threads_read: Collection[str]
) -> SourceEntries:
    """The entries from one rollout file, plain or compressed, each pointing at `raw_record`.

    `threads_read` are the ids of every thread the timeline reads, which
    decide whether a fork's earlier part is in it (rule 13).

    Raises OSError when it cannot be read, and its subclass
    codex_family.CannotDecompressRollout when it is compressed and cannot be
    decompressed, or this Python cannot decompress it (rule 7). The file is
    only opened for reading, and a compressed one is decompressed in memory.
    """
    if not rollout_file.name.endswith(codex_family.COMPRESSED_SUFFIX):
        return entries_from_records(numbered_records(rollout_file), raw_record, threads_read)
    with codex_family.compressed_rollout_lines(rollout_file) as byte_lines:
        return entries_from_records(numbered_records_of_byte_lines(byte_lines), raw_record, threads_read)


def entries_from_records(
    records: Iterable[tuple[int, dict[str, Any] | UnreadableLine]],
    raw_record: RawRecordPointer,
    threads_read: Collection[str],
) -> SourceEntries:
    """The entries from one rollout file's numbered records, each pointing at `raw_record`.

    `threads_read` are the ids of every thread the timeline reads (rule 13).
    """
    gathered = SourceEntries()
    origin = ThreadOrigin()
    source_application: str | None = None
    # Only the first `session_meta` is the rollout's own (rule 8).
    own_session_meta_read = False
    # The name of each tool the model called, by the id its output names.
    tool_names_by_call_id: dict[str, str] = {}
    # The model of the turn under way, from the last of this rollout's own `turn_context` records (rule 12).
    model: str | None = None
    for line_number, record in records:
        if isinstance(record, UnreadableLine):
            gathered.without_a_time += 1
            continue
        started_at = zoned_time(record, "timestamp")
        if started_at is None:
            gathered.without_a_time += 1
            continue
        payload = record.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        if record.get("type") == "session_meta":
            if not own_session_meta_read:
                origin = thread_origin(payload)
                source_application = listed_originator(payload.get("originator"))
                own_session_meta_read = True
                if begins_at_fork_not_read(payload, threads_read):
                    gathered.entries.append(fork_entry(started_at, origin, source_application, raw_record, line_number))
        elif record.get("type") == "turn_context":
            if not is_replayed_from_parent(record, origin):
                model = listed_model(payload.get("model"))
        elif record.get("type") == "compacted":
            replayed = is_replayed_from_parent(record, origin)
            gathered.entries.append(
                compaction_entry(started_at, origin, replayed, source_application, model, raw_record, line_number)
            )
        elif record.get("type") == "response_item":
            replayed = is_replayed_from_parent(record, origin)
            gathered.entries.extend(
                entries_from_item(
                    payload,
                    started_at,
                    origin,
                    replayed,
                    source_application,
                    model,
                    tool_names_by_call_id,
                    raw_record,
                    line_number,
                )
            )
    return gathered


def begins_at_fork_not_read(session_meta_payload: dict[str, Any], threads_read: Collection[str]) -> bool:
    """Whether a rollout's own `session_meta` says it carries on from a thread the timeline does not read (rule 13).

    Only a `history_base` says the thread's earlier part is in another
    thread's file. A subagent's `session_meta` names the thread it came from
    in `forked_from_id` too, but its file replays that history, so
    `forked_from_id` alone is not enough.
    """
    history_base = session_meta_payload.get("history_base")
    if not isinstance(history_base, dict):
        return False
    forked_from = history_base.get("thread_id")
    if not isinstance(forked_from, str):
        forked_from = session_meta_payload.get("forked_from_id")
    if not isinstance(forked_from, str):
        return True
    return forked_from not in threads_read


def fork_entry(
    started_at: datetime,
    origin: ThreadOrigin,
    source_application: str | None,
    raw_record: RawRecordPointer,
    line_number: int,
) -> TimelineEntry:
    """The entry a fork's own `session_meta` gives when the thread it was forked from is not read (rule 13).

    Codex wrote the record, so its actor is `harness`. No actor-label rule
    names it: like goodall's own records, the timeline rule decides.
    """
    return TimelineEntry(
        started_at=started_at,
        duration_seconds=None,
        source=SOURCE_CODEX,
        kind=KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE,
        actor="harness",
        raw_record=raw_record,
        position=line_number,
        content_block=None,
        source_application=source_application,
        label_rule=None,
        tool=None,
        category=None,
        in_subagent=origin.started_by_agent,
        model=None,
    )


def compaction_entry(
    started_at: datetime,
    origin: ThreadOrigin,
    replayed: bool,
    source_application: str | None,
    model: str | None,
    raw_record: RawRecordPointer,
    line_number: int,
) -> TimelineEntry:
    """The one entry a `compacted` record gives, by rule 10 (or 11 when replayed); nothing inside it is read.

    `model` is the turn's (rule 12); a replayed compaction holds none.
    """
    label = labeled("codex_replayed_from_parent" if replayed else "codex_compaction")
    return TimelineEntry(
        started_at=started_at,
        duration_seconds=None,
        source=SOURCE_CODEX,
        kind=KIND_ENTRY,
        actor=label.actor_label,
        raw_record=raw_record,
        position=line_number,
        content_block=None,
        source_application=source_application,
        label_rule=label.rule_name,
        tool=None,
        category=None,
        in_subagent=origin.started_by_agent,
        model=None if replayed else model,
    )


def entries_from_item(
    payload: dict[str, Any],
    started_at: datetime,
    origin: ThreadOrigin,
    replayed: bool,
    source_application: str | None,
    turn_model: str | None,
    tool_names_by_call_id: dict[str, str],
    raw_record: RawRecordPointer,
    line_number: int,
) -> list[TimelineEntry]:
    """The entries one `response_item` gives, by rule 3 in the module docstring, labeled by rule 11 when replayed.

    A replayed item keeps the kind its type gives, except that a user
    message is an `entry` rather than a prompt, since only the label
    decides that. `turn_model` is the turn's model, held by the entries
    the model wrote (rule 12); a replayed item's entries hold none.
    """
    own_label = label_response_item(payload, origin)
    label = labeled("codex_replayed_from_parent") if replayed else own_label
    item_type = payload.get("type")
    written_by_model = None if replayed else turn_model

    def entry(
        kind: str,
        content_block: int | None = None,
        tool: str | None = None,
        category: str | None = None,
        actor: str | None = None,
        model: str | None = None,
    ) -> TimelineEntry:
        """One entry for this line: everything but its kind and what the kind adds is the same for each."""
        return TimelineEntry(
            started_at=started_at,
            duration_seconds=None,
            source=SOURCE_CODEX,
            kind=kind,
            actor=actor,
            raw_record=raw_record,
            position=line_number,
            content_block=content_block,
            source_application=source_application,
            label_rule=label.rule_name,
            tool=tool,
            category=category,
            in_subagent=origin.started_by_agent,
            model=model,
        )

    actor = label.actor_label
    if item_type == "message" and payload.get("role") == "assistant":
        entries = []
        content = payload.get("content")
        if isinstance(content, list):
            for place, item in enumerate(content):
                if isinstance(item, dict) and item.get("type") == "output_text":
                    entries.append(entry(KIND_MESSAGE_TEXT, content_block=place, actor=actor, model=written_by_model))
        return entries or [entry(KIND_ENTRY, actor=actor, model=written_by_model)]
    if item_type == "message" and payload.get("role") == "user":
        if label.rule_name == "codex_typed_prompt":
            return [entry(KIND_TYPED_PROMPT, category=category_of(KIND_TYPED_PROMPT), actor=actor)]
        if label.rule_name == "codex_scripted_prompt":
            return [entry(KIND_SCRIPTED_PROMPT, category=category_of(KIND_SCRIPTED_PROMPT), actor=actor)]
        return [entry(KIND_ENTRY, actor=actor)]
    if item_type == "reasoning":
        return [entry(KIND_THINKING, actor=actor, model=written_by_model)]
    if item_type in ("custom_tool_call", "function_call"):
        tool_name = payload.get("name")
        call_id = payload.get("call_id")
        if isinstance(tool_name, str) and isinstance(call_id, str):
            tool_names_by_call_id[call_id] = tool_name
        listed = listed_tool(tool_name if isinstance(tool_name, str) else "")
        return [entry(KIND_TOOL_CALL, tool=listed, actor=actor, model=written_by_model)]
    if item_type in ("custom_tool_call_output", "function_call_output"):
        call_id = payload.get("call_id")
        tool_name = tool_names_by_call_id.get(call_id) if isinstance(call_id, str) else None
        return [entry(KIND_TOOL_RESULT, tool=listed_tool(tool_name), actor=actor)]
    if own_label.rule_name == "codex_unfamiliar_item":
        return [entry(KIND_UNFAMILIAR_ENTRY, actor=actor)]
    return [entry(KIND_ENTRY, actor=actor)]

"""The record of a step: the part of its raw record a timeline entry stands for, read back from where it points.

Who calls it: the metadata export's tier of the highlighted steps' records
(goodall.export.metadata_export, `--highlighted-records`), which passes
what this returns through the redaction policy before it leaves the Mac.
This module only reads. The rules are written for a person in
docs/export/metadata-export.md, "The records of the highlighted steps";
change both together and raise METADATA_EXPORT_RULES_VERSION there.

What a step's record is, by the source of its entry:

- A Claude Code transcript line: the content block the entry is, when it
  is one (a reply's words, its reasoning, a tool call, a tool's result),
  or else the whole of the line's `message.content`, or for a line with
  no message its `attachment`, only when the entry is a prompt the person
  queued while the agent was busy (kind `queued_prompt`, which the human
  action rules give only to a `queued_command` attachment from the
  person). Claude Code writes many other attachments (a CLAUDE.md it read,
  a file's contents, a task's output), and none of them is a step's words.
- A Codex rollout line: the item in the payload's `content` the entry is,
  when it is one, or else the whole `payload`.
- An Antigravity step: the step, one line of its transcript.
- A compaction gives none: a Codex `compacted` line and a Claude Code
  compaction summary (`isCompactSummary`) retell or replay the steps
  before them, prompts and replies included, and a highlight that names
  the compaction does not name those steps. A copy of another session's
  step (COPY_LABEL_RULES: a forked Claude session's copies, a Codex
  subagent's replay of its parent) gives none either: it is a step of
  another session.
- Anything else gives none: ActivityWatch's events hold window titles and
  page addresses, which never leave (ADR 0016), and the record repo's
  notes and mistakes leave only in their own tier, as their own words
  (ADR 0047).

Decisions a reader would otherwise reverse-engineer:

- Only the step's own part is read, never the line around it. A Claude
  line also holds the folder the session worked in, its branch, its
  session id and a second copy of a tool's output (`toolUseResult`), and
  none of those is the step.
- Inside that part, only the keys CARRIED names for its kind are carried,
  by the part's `type` (a Claude content block's, a Codex payload's or
  content item's), and every other key is left on the Mac. The list names
  what is carried rather than what is dropped, so a key a later version
  of an agent app adds stays here until someone chooses to carry it. What
  is carried is the words: a prompt, a reply, the reasoning, a tool
  call's input and a tool's result, with what says which they are
  (`type`, a message's `role`, whether a result is an error, a step's
  status). Of a Codex shell call's `action`, only the command is carried,
  never the folder it ran in, the user it ran as or the environment it
  was given, which can hold a token. What is not: the record's own ids
  and pointers, which point back to the raw records; a signature or an
  encrypted copy, which are not words; a tool's own name, which the entry
  already gives from goodall's list (an MCP server's name is in the raw
  one), wherever it is, a tool reference's `tool_name` and an Antigravity
  tool call's `name` included; and times to the second, where the export
  cuts every time to the minute. A part of a kind CARRIED does not name carries only its `type`.
- A tool call's input and a tool's own output are carried whole, every
  key in them, because they are the agent's and the tool's words, and a
  key inside them (a `name`, an `id`) means whatever the agent meant by
  it. Only where the agent app's own format holds them (a tool result's
  list of blocks, Codex's content items) is each block passed through
  CARRIED again, and a tool's output that is a dictionary of its own,
  with no `type`, is carried as its JSON text (see `carried`).
- The pointer's path is inside one of the folders the timeline was read
  from, by `kept_in`. Codex may have more than one, so the first folder
  that holds the file is the one.
- A record is found by its line's number, so the line is checked to be
  the one the entry came from before any of it is carried: its time (a
  Claude or Codex line's `timestamp`, an Antigravity step's `created_at`)
  must be the entry's. A line whose time differs gives no record, and one
  sentence in `changed`, which names the file and the line and never what
  is in it. Raw records are never edited, so a differing line means the
  file was replaced since the timeline read it, and its words may be
  another step's.
- It never raises for anything on the disk. A file that is gone or cannot
  be read is one sentence in `problems`, which names the file and never
  what is in it; a line that is not in its file gives no record and no
  problem. A compressed Codex rollout is read decompressed in memory.

Standard library only.
"""

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from goodall.attribution.session_words import read_pointed_at
from goodall.attribution.timeline_entries import SOURCE_ANTIGRAVITY, SOURCE_CLAUDE, SOURCE_CODEX, TimelineEntry
from goodall.attribution.work_block_summary import COPY_LABEL_RULES
from goodall.capture.source_applications import zoned_time

# The sources whose entries have a record to give: the agent apps' own.
SOURCES_WITH_RECORDS = (SOURCE_CLAUDE, SOURCE_CODEX, SOURCE_ANTIGRAVITY)

# How a value under a carried key is carried: WHOLE, as the agent, the tool
# or the person wrote it, or as parts of a known format, each passed through
# the table of CARRIED with that name.
WHOLE = "whole"
# The kind of part, in a table, that every part of it is, whatever its `type`.
EVERY_TYPE = "*"

# The keys carried of each kind of part, by table and then by the part's `type`.
CLAUDE_BLOCK = "claude_block"
CLAUDE_ATTACHMENT = "claude_attachment"
CODEX_PAYLOAD = "codex_payload"
CODEX_CONTENT_ITEM = "codex_content_item"
CODEX_SHELL_ACTION = "codex_shell_action"
# A tool's own output, in the format of the table each names. Where the
# format would have a list of its parts, or a text, a tool may give a
# dictionary of its own (`{"stdout": ..., "exit_code": ...}`), with no
# `type`: that is carried as its JSON text, every key and value of it.
CLAUDE_TOOL_OUTPUT = "claude_tool_output"
CODEX_TOOL_OUTPUT = "codex_tool_output"
TOOL_OUTPUT_FORMATS = {CLAUDE_TOOL_OUTPUT: CLAUDE_BLOCK, CODEX_TOOL_OUTPUT: CODEX_CONTENT_ITEM}
ANTIGRAVITY_STEP = "antigravity_step"
ANTIGRAVITY_TOOL_CALL = "antigravity_tool_call"
CARRIED: dict[str, dict[str, dict[str, str]]] = {
    # A block of a Claude Code line's `message.content`, or of a tool result's `content`.
    CLAUDE_BLOCK: {
        "text": {"type": WHOLE, "text": WHOLE},
        "thinking": {"type": WHOLE, "thinking": WHOLE},
        "tool_use": {"type": WHOLE, "input": WHOLE},
        "server_tool_use": {"type": WHOLE, "input": WHOLE},
        "tool_result": {"type": WHOLE, "content": CLAUDE_TOOL_OUTPUT, "is_error": WHOLE},
    },
    # A Claude Code line with no message: a prompt queued while the agent was busy.
    CLAUDE_ATTACHMENT: {
        "queued_command": {"type": WHOLE, "prompt": CLAUDE_BLOCK},
    },
    # A Codex `response_item` line's payload.
    CODEX_PAYLOAD: {
        "message": {"type": WHOLE, "role": WHOLE, "content": CODEX_CONTENT_ITEM},
        "reasoning": {"type": WHOLE, "summary": CODEX_CONTENT_ITEM, "content": CODEX_CONTENT_ITEM},
        "function_call": {"type": WHOLE, "arguments": WHOLE},
        "function_call_output": {"type": WHOLE, "output": CODEX_TOOL_OUTPUT},
        "custom_tool_call": {"type": WHOLE, "input": WHOLE, "status": WHOLE},
        "custom_tool_call_output": {"type": WHOLE, "output": CODEX_TOOL_OUTPUT},
        "local_shell_call": {"type": WHOLE, "action": CODEX_SHELL_ACTION, "status": WHOLE},
    },
    # A Codex shell call's `action`: the command alone. Beside it Codex keeps
    # the folder it ran in, the user it ran as and the environment it was
    # given, which can hold a token, and none of those is the agent's words.
    CODEX_SHELL_ACTION: {
        "exec": {"type": WHOLE, "command": WHOLE},
    },
    # An item of a Codex message's `content`, a reasoning's `summary`, or a tool's `output`.
    CODEX_CONTENT_ITEM: {
        "input_text": {"type": WHOLE, "text": WHOLE},
        "output_text": {"type": WHOLE, "text": WHOLE},
        "summary_text": {"type": WHOLE, "text": WHOLE},
        "reasoning_text": {"type": WHOLE, "text": WHOLE},
    },
    # An Antigravity step, whatever its type, and each of its tool calls.
    ANTIGRAVITY_STEP: {
        EVERY_TYPE: {
            "source": WHOLE,
            "type": WHOLE,
            "status": WHOLE,
            "content": WHOLE,
            "thinking": WHOLE,
            "tool_calls": ANTIGRAVITY_TOOL_CALL,
        },
    },
    ANTIGRAVITY_TOOL_CALL: {
        EVERY_TYPE: {"args": WHOLE},
    },
}

# The kind of entry a prompt the person queued is (goodall.attribution.human_actions): the one attachment carried.
QUEUED_PROMPT = "queued_prompt"

# The key that holds a line's time, by the source of its entry: the time the timeline gave the entry.
TIME_KEYS = {SOURCE_CLAUDE: "timestamp", SOURCE_CODEX: "timestamp", SOURCE_ANTIGRAVITY: "created_at"}


def records_of_steps(
    entries: Sequence[TimelineEntry], folders: dict[str, list[Path]], problems: list[str], changed: list[str]
) -> list[object | None]:
    """The record of each entry, in the order given: a JSON value, or None when it has none or it cannot be read.

    `folders` are the folders the timeline was read from, by `kept_in`.
    What cannot be read is a sentence added to `problems`; a line that is
    no longer the one the entry came from is a sentence added to `changed`.
    """
    # Each file is read once, for all the lines its entries point at.
    entries_by_file: dict[Path, list[TimelineEntry]] = {}
    file_of_entry: list[Path | None] = []
    for entry in entries:
        file = None
        if entry.source in SOURCES_WITH_RECORDS and entry.position is not None:
            file = file_pointed_at(entry, folders, problems)
        file_of_entry.append(file)
        if file is not None:
            entries_by_file.setdefault(file, []).append(entry)
    lines_by_file: dict[Path, dict[tuple[PurePosixPath, int | None], dict[str, Any]]] = {}
    for file, entries_in_file in entries_by_file.items():
        files = {entries_in_file[0].raw_record.path: file}
        lines_by_file[file] = read_pointed_at(entries_in_file, files, problems)

    records: list[object | None] = []
    for entry, file in zip(entries, file_of_entry, strict=True):
        if file is None:
            records.append(None)
            continue
        line = lines_by_file[file].get((entry.raw_record.path, entry.position))
        if line is None:
            records.append(None)
            continue
        if not is_the_line_of(entry, line):
            sentence = f"Line {entry.position} of {file} is no longer the line the timeline read there."
            if sentence not in changed:
                changed.append(sentence)
            records.append(None)
            continue
        records.append(part_of_line(entry, line))
    return records


def is_the_line_of(entry: TimelineEntry, line: dict[str, Any]) -> bool:
    """True when `line` is the one `entry` came from: it carries the time the timeline gave the entry.

    The timeline gives every entry of a line that line's own time, and
    keeps it to the microsecond, so the two are equal unless the line is
    another one.
    """
    moment: datetime | None = zoned_time(line, TIME_KEYS[entry.source])
    return moment is not None and moment == entry.started_at


def file_pointed_at(entry: TimelineEntry, folders: dict[str, list[Path]], problems: list[str]) -> Path | None:
    """The file an entry's pointer leads to, in the first of its folders that holds it; else None, and a problem."""
    candidates = folders.get(entry.raw_record.kept_in, [])
    if not candidates:
        return None
    for folder in candidates:
        file = folder / entry.raw_record.path
        if file.is_file():
            return file
    problem = f"The raw record {candidates[0] / entry.raw_record.path} is gone, or is not a file goodall can read."
    if problem not in problems:
        problems.append(problem)
    return None


def part_of_line(entry: TimelineEntry, line: dict[str, Any]) -> object | None:
    """The step's own part of the line it points at, by its source (see the module docstring)."""
    if entry.label_rule in COPY_LABEL_RULES or is_a_compaction(entry, line):
        return None
    if entry.source == SOURCE_ANTIGRAVITY:
        return carried(line, ANTIGRAVITY_STEP)
    container: object
    if entry.source == SOURCE_CODEX:
        container = line.get("payload")
        if not isinstance(container, dict):
            return None
        content = container.get("content")
        if entry.content_block is not None and isinstance(content, list) and entry.content_block < len(content):
            return carried(content[entry.content_block], CODEX_CONTENT_ITEM)
        return carried(container, CODEX_PAYLOAD)
    container = line.get("message")
    if not isinstance(container, dict):
        attachment = line.get("attachment")
        if entry.kind == QUEUED_PROMPT and isinstance(attachment, dict):
            return carried(attachment, CLAUDE_ATTACHMENT)
        return None
    content = container.get("content")
    if entry.content_block is not None and isinstance(content, list) and entry.content_block < len(content):
        return carried(content[entry.content_block], CLAUDE_BLOCK)
    return carried(content, CLAUDE_BLOCK)


def is_a_compaction(entry: TimelineEntry, line: dict[str, Any]) -> bool:
    """True for a Codex `compacted` line or a Claude Code compaction summary: words of the steps before it."""
    if entry.source == SOURCE_CODEX:
        return line.get("type") == "compacted"
    if entry.source == SOURCE_CLAUDE:
        return line.get("isCompactSummary") is True
    return False


def carried(part: object, table: str) -> object:
    """What is carried of `part`, a part of the format CARRIED[table] describes (see the module docstring).

    A text is carried as it is: a prompt or a tool's result may be a plain
    text where it could be a list of blocks. A list is carried part by
    part. A dictionary keeps only the keys its kind names, in the order the
    record has them; one of a kind not named keeps only its `type`.

    A tool's output (TOOL_OUTPUT_FORMATS) that is a dictionary with no
    `type` is the tool's own, not a part of the format, so it is carried as
    its JSON text. Carried whole as a dictionary, a value under a key such
    as `id` would skip the redaction policy's guess at random-looking
    secrets; as one text, every word of it passes the policy like any other
    tool output. Non-ASCII is kept as it is, so a term in the person's list
    is still found.
    """
    if table in TOOL_OUTPUT_FORMATS:
        if isinstance(part, dict) and not isinstance(part.get("type"), str):
            return json.dumps(part, ensure_ascii=False)
        if isinstance(part, list):
            parts = []
            for item in part:
                parts.append(carried(item, table))
            return parts
        table = TOOL_OUTPUT_FORMATS[table]
    if isinstance(part, list):
        parts = []
        for item in part:
            parts.append(carried(item, table))
        return parts
    if not isinstance(part, dict):
        return part
    part_type = part.get("type")
    kinds = CARRIED[table]
    keys = kinds.get(EVERY_TYPE)
    if isinstance(part_type, str) and part_type in kinds:
        keys = kinds[part_type]
    if keys is None:
        return {"type": part_type} if isinstance(part_type, str) else {}
    kept: dict[str, object] = {}
    for key, value in part.items():
        how = keys.get(key)
        if how is None:
            continue
        kept[key] = value if how == WHOLE else carried(value, how)
    return kept

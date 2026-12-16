"""The note a Scout export puts in place of words that were given to an agent (ADR 0048, Beads goodall-4ev6.11.7).

The insights command gives an agent the words of the sessions a person
approved, and keeps a record of which sessions and when
(goodall.export.sessions_given). A session given that way can still reach
a Scout export later, most often because a continued session's transcript
starts with a copy of its parent's lines. Where it does, the export puts
this note in place of each prompt and reply that was given:

    [Left out: these words were given to an agent on December 14, 2026 at the person's request.]

The words are the owner's (goodall-4ev6.11.3); only the date is filled in.

Who calls it: goodall.export.scout_additions, which gathers what goodall
adds to the export, hands the result to goodall.export.scout_import_folder
(the copied lines Scout's importer reads) and puts the note in the
human-action events of the prompts noted.

Decisions a reader would otherwise reverse-engineer:

- Which words were given is decided by the session words reader's own
  chooser (goodall.attribution.session_words, given_parts_of_claude_transcript),
  never by a second set of rules here, so the export leaves out exactly
  what the insights command gave. A rule added there is followed here.
- A line is noted when its own `sessionId` names a session given, and it
  was written at or before the latest time that session was given. A
  continued session's copy of its parent's lines keeps the parent's
  `sessionId`, so the copy is caught though the child was never given:
  those lines are read as the parent's own (handed to the chooser under the
  parent's name, alone), since that is how they were read when the parent
  was given. A file in which no line names the session its file name says
  (a renamed file) is also matched by its file name, as session words
  reads it under that name.
- A line Claude Code wrote with no time gives no timeline entry, so the
  chooser never gives its words, and it is kept.
- A subagent's words were never given: lines marked `isSidechain` and
  files under `<session>/subagents/` are never noted. Scout's importer also
  matches a subagent's file to the Task call that started it by the start
  of its prompt, which a note would break.
- The date is the first time the words were given after the line was
  written, in UTC like every time in an export (a local date can say where
  a person is). It is written out in English, never with the computer's
  own language for month names.
- What is replaced: a reply's text block; a queued prompt's prompt in its
  attachment; a slash command's arguments, inside its `<command-args>` span,
  keeping the command's name; and for any other prompt, each text block, or
  the message's text, that holds words once what the harness wrote is
  taken out (session words rule 2). Such a block is replaced whole, so a
  reminder written in the same text goes with it. Images, reasoning, tool
  calls and tool results stay.
- A slash command's arguments are also repeated in the prompt Claude Code
  expands the command into: user lines marked `isMeta`, the first one's
  `parentUuid` the command's line ("...ARGUMENTS: <the arguments>").
  Scout's importer passes over the command's line but imports the
  expansion, so each verbatim copy of the noted arguments there is
  replaced by the note too, and counted. The rest of the expansion is the
  command's own text, never given, and stays. The trap: an argument of
  one short word is replaced wherever that word appears in the expansion,
  since telling the copy from the command's own text would mean guessing.
- The raw copies are never changed (invariant 2). A noted line is a new
  JSON line, written compactly as Claude Code writes them; the import
  folder puts it in a new file in place of the raw line. It is written
  with ASCII escapes, the same JSON value, because a line may hold a lone
  surrogate (an escaped half of an emoji), which has no UTF-8 form.
- Only Claude Code transcripts reach the Scout export today, so only the
  record's `claude` sessions apply. When a Codex or Antigravity import into
  Scout is added, it must honor the record too.

Standard library only, as goodall.export.scout_import_folder is, so it is
tested without the optional `scout` extra.
"""

import copy
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from goodall.attribution.human_actions import own_session_of
from goodall.attribution.session_words import (
    SLASH_COMMAND,
    TURN_REPLY,
    GivenPart,
    given_parts_of_claude_transcript,
    without_harness_spans,
)
from goodall.attribution.transcript_lines import NumberedRecord, UnreadableLine, read_numbered_records
from goodall.capture.claude_family import time_in_record
from goodall.export.sessions_given import SessionGiven

# The owner's words for the note (goodall-4ev6.11.3), with the date to fill in.
NOTE_TEMPLATE = "[Left out: these words were given to an agent on {date} at the person's request.]"

# Month names in English, whatever language the computer uses.
MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# Any note this module writes, and nothing else, so redaction can leave a
# note's own words alone (goodall.export.redaction).
NOTE_PATTERN = re.compile(
    re.escape(NOTE_TEMPLATE).replace(re.escape("{date}"), "(?:" + "|".join(MONTH_NAMES) + r") [0-9]{1,2}, [0-9]{4}")
)

# The app family whose sessions reach the Scout export (goodall.export.sessions_given's name for it).
CLAUDE_FAMILY = "claude"

# A slash command's arguments, as Claude Code writes them in the prompt.
COMMAND_ARGUMENTS_PATTERN = re.compile(r"(<command-args>)(.*?)(</command-args>)", re.DOTALL)

# The timeline's kind for a queued prompt, whose words are in its attachment.
QUEUED_PROMPT = "queued_prompt"


@dataclass
class NotedLines:
    """The lines of one copied transcript that get the note, as the export writes them.

    `lines` holds each noted line's new content, by line number counted as
    goodall's parsers count them, without its line ending. `noted_blocks`
    counts what was replaced: each reply block, prompt block, queued prompt
    and slash command's arguments, and each copy of those arguments in the
    prompt the command expanded into. `noted_prompts` is the note put in place
    of each prompt that is one of this transcript's own human actions, by
    line number, for the human action's event.
    """

    lines: dict[int, bytes] = field(default_factory=dict)
    noted_blocks: int = 0
    noted_prompts: dict[int, str] = field(default_factory=dict)


def note_for(given_at: datetime) -> str:
    """The note for words first given at `given_at`, dated in UTC: "December 14, 2026"."""
    day = given_at.astimezone(UTC)
    return NOTE_TEMPLATE.format(date=f"{MONTH_NAMES[day.month - 1]} {day.day}, {day.year}")


def noted_transcripts(transcripts_folder: Path, sessions_given: Sequence[SessionGiven]) -> dict[Path, NotedLines]:
    """The noted lines of each session's own transcript in `transcripts_folder`, by path; one with none is absent.

    Raises OSError when a transcript that may hold a given session cannot be read.
    """
    given_times: dict[str, list[datetime]] = {}
    for session in sessions_given:
        if session.app_family == CLAUDE_FAMILY:
            given_times.setdefault(session.session_id, []).append(session.given_at)
    noted: dict[Path, NotedLines] = {}
    if not given_times or not transcripts_folder.is_dir():
        return noted
    # Each session's own transcript, `<project folder>/<session id>.jsonl`;
    # a subagent's is deeper, in `<session id>/subagents/`, and never noted.
    for transcript in sorted(transcripts_folder.glob("*/*.jsonl")):
        noted_lines = noted_lines_of(transcript, given_times)
        if noted_lines.lines:
            noted[transcript] = noted_lines
    return noted


def noted_lines_of(transcript: Path, given_times: dict[str, list[datetime]]) -> NotedLines:
    """The noted lines of one transcript, given the times each session id was given."""
    noted_lines = NotedLines()
    if not may_name_a_session(transcript, given_times):
        return noted_lines
    records = read_numbered_records(transcript)
    records_by_line: dict[int, dict[str, Any]] = {}
    for line_number, record in records:
        if isinstance(record, dict):
            records_by_line[line_number] = record

    # Each reading: the name to read records under, the records, and the session they are read as.
    readings: list[tuple[Path, Sequence[NumberedRecord], str]] = []
    own_session = own_session_of(transcript, records)
    session_read_whole = own_session if own_session is not None else transcript.stem
    if session_read_whole in given_times:
        readings.append((transcript, records, session_read_whole))
    for session_id, session_records in records_by_named_session(records).items():
        if session_id != own_session and session_id in given_times:
            readings.append((transcript.parent / f"{session_id}.jsonl", session_records, session_id))

    first_given_by_line: dict[int, datetime] = {}
    parts_by_line: dict[int, list[GivenPart]] = {}
    for name, reading_records, session_id in readings:
        for part in given_parts_of_claude_transcript(name, reading_records):
            first_given = first_time_given_after(records_by_line[part.line_number], given_times[session_id])
            if first_given is None:
                continue
            # A line read as two sessions is dated by the earlier.
            earlier = first_given_by_line.get(part.line_number)
            if earlier is None or first_given < earlier:
                first_given_by_line[part.line_number] = first_given
            line_parts = parts_by_line.setdefault(part.line_number, [])
            if part not in line_parts:
                line_parts.append(part)

    lines_copied = copied_lines(records, own_session)
    noted_records: dict[int, dict[str, Any]] = {}
    for line_number, line_parts in sorted(parts_by_line.items()):
        note = note_for(first_given_by_line[line_number])
        original = records_by_line[line_number]
        record = noted_records.get(line_number, copy.deepcopy(original))
        replaced = 0
        prompt_noted = False
        arguments_noted = False
        for part in line_parts:
            part_replaced = put_note_in_place(record, part, note)
            replaced += part_replaced
            if part_replaced > 0 and part.turn_kind != TURN_REPLY:
                prompt_noted = True
            if part_replaced > 0 and part.entry_kind == SLASH_COMMAND:
                arguments_noted = True
        if replaced == 0:
            continue
        noted_records[line_number] = record
        noted_lines.noted_blocks += replaced
        if prompt_noted and line_number not in lines_copied:
            noted_lines.noted_prompts[line_number] = note
        if arguments_noted:
            noted_lines.noted_blocks += note_arguments_in_expansion(original, records, noted_records, note)
    for line_number, record in noted_records.items():
        # ASCII escapes keep a lone surrogate, which has no UTF-8 form, as
        # the same JSON value Claude Code wrote.
        noted_lines.lines[line_number] = json.dumps(record, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return noted_lines


def note_arguments_in_expansion(
    command: dict[str, Any], records: Sequence[NumberedRecord], noted_records: dict[int, dict[str, Any]], note: str
) -> int:
    """Put `note` in place of each copy of a slash command's arguments in the prompt it expanded into; return how many.

    Claude Code writes the prompt a command expands into as user lines of
    its own, marked `isMeta`, the first one's parent the command's line, and
    repeats the arguments in it ("ARGUMENTS: ..."). Scout's importer passes
    over the command's line but imports the expansion, so without this the
    given arguments would reach the export there. The rest of the expansion
    is the command's own text, never given, and is kept. Noted expansion
    lines are added to, or changed in, `noted_records`.
    """
    command_id = command.get("uuid")
    message = command.get("message")
    if not isinstance(command_id, str) or not isinstance(message, dict):
        return 0
    arguments = command_arguments_of(message.get("content"))
    if not arguments:
        return 0
    # Longest first, so an argument that holds another is replaced whole.
    arguments_pattern = re.compile("|".join(re.escape(words) for words in sorted(arguments, key=len, reverse=True)))
    replaced = 0
    belonging_ids = {command_id}
    for line_number, record in records:
        if isinstance(record, UnreadableLine) or not is_expansion_line(record, belonging_ids):
            continue
        belonging_ids.add(record["uuid"])
        expansion = noted_records.get(line_number, copy.deepcopy(record))
        expansion_message = expansion.get("message")
        if not isinstance(expansion_message, dict):
            continue
        expansion_message["content"], line_replaced = content_with_pattern_noted(
            expansion_message.get("content"), arguments_pattern, note
        )
        if line_replaced > 0:
            noted_records[line_number] = expansion
            replaced += line_replaced
    return replaced


def is_expansion_line(record: dict[str, Any], belonging_ids: set[str]) -> bool:
    """Whether a line is part of a slash command's expansion.

    That is a user line Claude Code marked `isMeta`, whose parent is the
    command's line or an earlier line of its expansion.
    """
    return (
        record.get("type") == "user"
        and record.get("isMeta") is True
        and record.get("parentUuid") in belonging_ids
        and isinstance(record.get("uuid"), str)
    )


def command_arguments_of(content: Any) -> list[str]:
    """The words inside each `<command-args>` span of a slash command's content that holds any, trimmed."""
    texts = []
    if isinstance(content, str):
        texts.append(content)
    elif isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
    arguments = []
    for text in texts:
        for match in COMMAND_ARGUMENTS_PATTERN.finditer(text):
            words = match.group(2).strip()
            if words != "" and words not in arguments:
                arguments.append(words)
    return arguments


def content_with_pattern_noted(content: Any, pattern: re.Pattern[str], note: str) -> tuple[Any, int]:
    """A message's content with each match of `pattern` in its text replaced by `note`, and how many."""
    if isinstance(content, str):
        return pattern.subn(lambda _match: note, content)
    if not isinstance(content, list):
        return content, 0
    replaced = 0
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            block["text"], block_replaced = pattern.subn(lambda _match: note, block["text"])
            replaced += block_replaced
    return content, replaced


def may_name_a_session(transcript: Path, given_times: dict[str, list[datetime]]) -> bool:
    """Whether the file is named for a given session or holds its id anywhere, a cheap test before parsing it."""
    if transcript.stem in given_times:
        return True
    text = transcript.read_text(encoding="utf-8", errors="replace")
    for session_id in given_times:
        if session_id in text:
            return True
    return False


def records_by_named_session(records: Sequence[NumberedRecord]) -> dict[str, list[NumberedRecord]]:
    """The records that name a session in their `sessionId`, by that session."""
    by_session: dict[str, list[NumberedRecord]] = {}
    for line_number, record in records:
        if isinstance(record, UnreadableLine):
            continue
        session_id = record.get("sessionId")
        if isinstance(session_id, str):
            by_session.setdefault(session_id, []).append((line_number, record))
    return by_session


def copied_lines(records: Sequence[NumberedRecord], own_session: str | None) -> set[int]:
    """The lines copied from another session, which the human actions do not count (human-action rule 0)."""
    copied: set[int] = set()
    if own_session is None:
        return copied
    for line_number, record in records:
        if isinstance(record, UnreadableLine):
            continue
        session_id = record.get("sessionId")
        if isinstance(session_id, str) and session_id != own_session:
            copied.add(line_number)
    return copied


def first_time_given_after(record: dict[str, Any], given_times: list[datetime]) -> datetime | None:
    """The first time a line's session was given at or after the line was written; None when it never was.

    A line with no time counts as given, at the first time the session was.
    """
    written_at = time_in_record(record)
    first_given = None
    for given_at in given_times:
        if written_at is not None and written_at > given_at:
            continue
        if first_given is None or given_at < first_given:
            first_given = given_at
    return first_given


def put_note_in_place(record: dict[str, Any], part: GivenPart, note: str) -> int:
    """Put `note` in place of one given part of `record`, changing `record`; return how many blocks it replaced."""
    if part.turn_kind == TURN_REPLY:
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list) or part.content_block is None or part.content_block >= len(content):
            return 0
        block = content[part.content_block]
        if not isinstance(block, dict) or not isinstance(block.get("text"), str):
            return 0
        block["text"] = note
        return 1
    if part.entry_kind == QUEUED_PROMPT:
        holder = record.get("attachment")
        key = "prompt"
    else:
        holder = record.get("message")
        key = "content"
    if not isinstance(holder, dict):
        return 0
    if part.entry_kind == SLASH_COMMAND:
        new_content, replaced = content_with_arguments_noted(holder.get(key), note)
    else:
        new_content, replaced = prompt_content_noted(holder.get(key), note)
    holder[key] = new_content
    return replaced


def prompt_content_noted(content: Any, note: str) -> tuple[Any, int]:
    """A prompt's content with each text that holds words of the person's replaced by `note`, and how many."""
    if isinstance(content, str):
        if without_harness_spans(content) == "":
            return content, 0
        return note, 1
    if not isinstance(content, list):
        return content, 0
    replaced = 0
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text" or not isinstance(block.get("text"), str):
            continue
        if without_harness_spans(block["text"]) == "":
            continue
        block["text"] = note
        replaced += 1
    return content, replaced


def content_with_arguments_noted(content: Any, note: str) -> tuple[Any, int]:
    """A slash command's content with the words inside its `<command-args>` span replaced by `note`, and how many."""
    if isinstance(content, str):
        return text_with_arguments_noted(content, note)
    if not isinstance(content, list):
        return content, 0
    replaced = 0
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            block["text"], block_replaced = text_with_arguments_noted(block["text"], note)
            replaced += block_replaced
    return content, replaced


def text_with_arguments_noted(text: str, note: str) -> tuple[str, int]:
    """One text with each `<command-args>` span that holds words given `note` for its words, and how many."""
    pieces = []
    replaced = 0
    position = 0
    for match in COMMAND_ARGUMENTS_PATTERN.finditer(text):
        if match.group(2).strip() == "":
            continue
        pieces.append(text[position : match.start(2)])
        pieces.append(note)
        position = match.end(2)
        replaced += 1
    pieces.append(text[position:])
    return "".join(pieces), replaced

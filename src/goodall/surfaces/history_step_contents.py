"""What each step of the history on this Mac said or did, for the setup page's "Where it went wrong" screen.

Called by goodall.surfaces.history_share when it writes the history into
the setup page (goodall-fxs6). A person looking for the step where it went
wrong needs to read the steps: the prompt they typed, the command the
agent ran, what the tool answered. The timeline holds none of that, only
where each entry is in a raw record, so this module follows that pointer
and reads the text back out of the record, in place.

The page that gets this text is the person's own, on their own Mac, and is
never the export: goodall.surfaces.history_share says where it is written
and why that is acceptable. Nothing here reaches `goodall export metadata`.

Decisions a reader would otherwise reverse-engineer:

- Nothing is changed or copied: each transcript is opened for reading,
  once, and only the lines that hold a listed step are parsed.
- A step's text is cut to MOST_CHARACTERS_OF_A_STEP, and the page says it
  is shown in part, so a page holding a few thousand steps stays light
  enough to open and to search.
- A step goodall has no words for (a compressed Codex rollout, a record
  shaped in a way it does not know, a file that has gone) has no contents,
  and the page says so rather than guess.
- The three applications keep their words in different places. The rules
  for which entry is which are the timeline's
  (goodall.attribution.timeline_claude, timeline_codex and
  timeline_preview_antigravity); this module only reads the text of the
  record an entry already points at.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from goodall.attribution.timeline_entries import (
    IN_CLAUDE_PROJECTS,
    IN_CODEX_HOME,
    IN_GEMINI_FOLDER,
    SOURCE_ANTIGRAVITY,
    SOURCE_CODEX,
    TimelineEntry,
)
from goodall.attribution.transcript_lines import UnreadableLine, numbered_lines, record_of_line

# The most characters of one step's contents the page holds.
MOST_CHARACTERS_OF_A_STEP = 1500


@dataclass(frozen=True)
class StepContents:
    """One step's contents as the page shows them: the text, and whether it was cut to fit."""

    text: str
    shown_in_part: bool


@dataclass
class RecordFolders:
    """The folders the entries' pointers lead into, by what the pointer calls each (kept_in).

    Codex may keep threads in more than one folder, and a pointer's path
    is inside one of them, so each is tried in turn.
    """

    claude_projects: Path
    codex_folders: list[Path]
    gemini_folder: Path | None

    def candidates_for(self, kept_in: str) -> list[Path]:
        """The folders a pointer kept in `kept_in` may lead into."""
        if kept_in == IN_CLAUDE_PROJECTS:
            return [self.claude_projects]
        if kept_in == IN_CODEX_HOME:
            return self.codex_folders
        if kept_in == IN_GEMINI_FOLDER and self.gemini_folder is not None:
            return [self.gemini_folder]
        return []


def contents_of_entries(entries: list[TimelineEntry], folders: RecordFolders) -> list[StepContents | None]:
    """The contents of each entry, in the order given; None for one goodall has no words for.

    Never raises for anything on the disk: a file that cannot be read
    leaves its entries with no contents.
    """
    # The lines wanted from each file, so each file is read once.
    lines_wanted: dict[tuple[str, str], set[int]] = {}
    for entry in entries:
        if entry.position is None:
            continue
        key = (entry.raw_record.kept_in, entry.raw_record.path.as_posix())
        lines_wanted.setdefault(key, set()).add(entry.position)
    records: dict[tuple[str, str], dict[int, dict[str, Any]]] = {}
    for key, wanted in lines_wanted.items():
        records[key] = records_at_lines(key[0], key[1], wanted, folders)

    contents: list[StepContents | None] = []
    for entry in entries:
        key = (entry.raw_record.kept_in, entry.raw_record.path.as_posix())
        record = None
        if entry.position is not None:
            record = records.get(key, {}).get(entry.position)
        if record is None:
            contents.append(None)
            continue
        text = text_of_entry(entry, record).strip()
        if not text:
            contents.append(None)
        elif len(text) > MOST_CHARACTERS_OF_A_STEP:
            contents.append(StepContents(text[:MOST_CHARACTERS_OF_A_STEP].rstrip(), True))
        else:
            contents.append(StepContents(text, False))
    return contents


def records_at_lines(kept_in: str, path: str, wanted: set[int], folders: RecordFolders) -> dict[int, dict[str, Any]]:
    """The records at the lines `wanted` of one raw record, by line number, counting from 1 as the timeline does.

    A compressed file is passed over: its entries get no contents.
    """
    found: dict[int, dict[str, Any]] = {}
    for folder in folders.candidates_for(kept_in):
        record_file = folder / path
        if record_file.suffix != ".jsonl":
            continue
        try:
            if not record_file.is_file():
                continue
            for line_number, line in numbered_lines(record_file):
                if line_number not in wanted:
                    continue
                record = record_of_line(line)
                if not isinstance(record, UnreadableLine):
                    found[line_number] = record
        except OSError:
            continue
        break
    return found


def text_of_entry(entry: TimelineEntry, record: dict[str, Any]) -> str:
    """The words of one entry, from the record it points at; empty when goodall knows none."""
    if entry.source == SOURCE_CODEX:
        payload = record.get("payload")
        if not isinstance(payload, dict):
            return ""
        return text_of_codex_item(payload, entry.content_block)
    if entry.source == SOURCE_ANTIGRAVITY:
        return text_of_antigravity_step(record)
    return text_of_claude_line(record, entry.content_block)


def text_of_claude_line(record: dict[str, Any], content_block: int | None) -> str:
    """A Claude Code transcript line's words: one content block's when the entry is one block, or the whole line's."""
    message = record.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    if content_block is not None:
        if 0 <= content_block < len(content) and isinstance(content[content_block], dict):
            return text_of_claude_block(content[content_block])
        return ""
    texts = []
    for block in content:
        if isinstance(block, dict):
            text = text_of_claude_block(block)
            if text:
                texts.append(text)
    return "\n\n".join(texts)


def text_of_claude_block(block: dict[str, Any]) -> str:
    """One content block's words: what was written, the tool call's input, or what the tool answered."""
    block_type = block.get("type")
    if block_type == "text":
        return text_or_empty(block.get("text"))
    if block_type == "thinking":
        return text_or_empty(block.get("thinking"))
    if block_type == "tool_use":
        return tool_call_text(block.get("name"), block.get("input"))
    if block_type == "tool_result":
        return text_of_parts(block.get("content"))
    return ""


def text_of_codex_item(payload: dict[str, Any], content_block: int | None) -> str:
    """A Codex `response_item`'s words: a message, the reasoning's summary, a tool call or what the tool answered."""
    item_type = payload.get("type")
    if item_type == "message":
        content = payload.get("content")
        if content_block is not None and isinstance(content, list):
            if 0 <= content_block < len(content):
                return text_of_parts([content[content_block]])
            return ""
        return text_of_parts(content)
    if item_type == "reasoning":
        return text_of_parts(payload.get("summary")) or text_of_parts(payload.get("content"))
    if item_type == "function_call":
        arguments = payload.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                pass
        return tool_call_text(payload.get("name"), arguments)
    if item_type == "custom_tool_call":
        return tool_call_text(payload.get("name"), payload.get("input"))
    if item_type in ("function_call_output", "custom_tool_call_output"):
        output = payload.get("output")
        if isinstance(output, dict):
            return text_of_parts(output.get("content")) or text_or_empty(output.get("output"))
        return text_of_parts(output)
    return ""


def text_of_antigravity_step(record: dict[str, Any]) -> str:
    """An Antigravity step's words: its content, and each tool call it made."""
    texts = []
    content = text_or_empty(record.get("content"))
    if content:
        texts.append(content)
    tool_calls = record.get("tool_calls")
    if isinstance(tool_calls, list):
        for tool_call in tool_calls:
            if isinstance(tool_call, dict):
                texts.append(tool_call_text(tool_call.get("name"), tool_call.get("args")))
    return "\n\n".join(texts)


def tool_call_text(name: object, tool_input: object) -> str:
    """A tool call as a person reads one: the tool's name, then its command, or its whole input.

    A command is what a person looks for, so it is shown as typed: a
    string, or a list of words such as `["bash", "-lc", "..."]`, whose
    last word is the command itself when the first is a shell.
    """
    heading = text_or_empty(name)
    body = ""
    if isinstance(tool_input, dict):
        command = tool_input.get("command")
        if isinstance(command, str):
            body = command
        elif isinstance(command, list) and command and all(isinstance(word, str) for word in command):
            body = " ".join(command)
            if len(command) == 3 and command[0] in ("bash", "sh", "zsh") and command[1] in ("-c", "-lc"):
                body = command[2]
        if body:
            # What else the tool was given (the folder it ran in, a time limit), a line each under the command.
            for key, value in tool_input.items():
                if key != "command":
                    shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                    body += f"\n{key}: {shown}"
        else:
            body = json.dumps(tool_input, indent=1, ensure_ascii=False)
    elif isinstance(tool_input, str):
        body = tool_input
    if heading and body:
        return f"{heading}\n{body}"
    return heading or body


def text_of_parts(parts: object) -> str:
    """The words in a value that is text, or a list of text parts such as `{"type": "text", "text": "..."}`."""
    if isinstance(parts, str):
        return parts
    if not isinstance(parts, list):
        return ""
    texts = []
    for part in parts:
        if isinstance(part, str):
            texts.append(part)
        elif isinstance(part, dict) and isinstance(part.get("text"), str):
            texts.append(part["text"])
    return "\n".join(texts)


def text_or_empty(value: object) -> str:
    """`value` when it is text, and nothing otherwise."""
    if isinstance(value, str):
        return value
    return ""

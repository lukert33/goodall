"""One agent session's words, read in place: the person's prompts and the agent's replies, tool calls named.

Who calls it: the insights command (ADR 0048, Beads goodall-4ev6.11.8),
which the analysis seat builds. It hands the agent that asked the words of
the sessions the person approved, after redaction. This module only reads;
what is handed over, and the size limit, are the command's. The Scout
export (goodall.export.scout_given_words) asks it which parts of a Claude
transcript's lines are given (given_parts_of_claude_transcript), to put a
note in their place when a given session reaches an export: one chooser,
`chosen_turns`, decides for both, so they cannot drift apart.

What it gives, as `SessionWords`, for one Claude session, Codex thread or
Antigravity conversation: turns in the order they were written, each a
prompt the person wrote (with its words), a reply the agent wrote (with its
words), or a tool call the agent made (the tool's name, and nothing it was
given or gave back). The rules that decide which is which are numbered in
docs/attribution/session-words-rules.md and carry
SESSION_WORDS_RULES_VERSION (invariant 3): change both together and raise
the version.

Decisions a reader would otherwise reverse-engineer:

- The words are read in place, from the agent app's own folder in this
  macOS user account, as `goodall report` reads them. Files are only opened
  for reading, and nothing is copied or kept (invariant 2, ADR 0048).
- Which Claude and Codex lines are the person's prompts is the actor
  labels' question, not this module's: a line counts only when the
  timeline's own reading of it (goodall.attribution.timeline_claude and
  timeline_codex) gives it a prompt's kind and the actor `human`. Claude
  Code's user lines also hold tool results, hook output and injected
  reminders, and the labels already tell those apart.
- Reasoning (Claude's thinking blocks, Codex's reasoning items,
  Antigravity's `thinking`) is left out and counted, as the work block
  summary does: it is not a reply the agent wrote (ADR 0048), and leaving it
  out gives less away. The analysis seat took this default for the owner
  (Beads goodall-4ev6.11.5).
- A Claude session's subagents are not read. Their prompts were written by
  the main agent, not the person, and what they found reaches the main
  agent as a tool result, which is never given.
- A tool is named as the timeline names it for Claude and Codex, from
  goodall's list (`other_tool` and `mcp_tool` for the rest), so an MCP
  server's name never leaves this way. Antigravity has no such list yet,
  and its tools are named as the step writes them.
- Words that cannot be found where an entry points are never guessed: the
  turn is left out and counted under WORDS_NOT_FOUND.
- Like the timeline's readers, it never raises for anything on the disk:
  what goes wrong becomes one of the result's problems, which name files
  and never what is in them.

Standard library only.
"""

from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from goodall.attribution import timeline_claude, timeline_codex, timeline_preview_antigravity
from goodall.attribution.actor_labels import label_transcript
from goodall.attribution.human_actions import (
    QueuedPrompt,
    SlashCommand,
    TypedPrompt,
    WrappedPrompt,
    parse_human_actions,
)
from goodall.attribution.timeline_entries import (
    IN_CLAUDE_PROJECTS,
    IN_CODEX_HOME,
    IN_GEMINI_FOLDER,
    KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE,
    KIND_MESSAGE_TEXT,
    KIND_THINKING,
    KIND_TOOL_CALL,
    OTHER_SOURCE_APPLICATION,
    SOURCE_ANTIGRAVITY,
    SOURCE_CLAUDE,
    SOURCE_CODEX,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
)
from goodall.attribution.transcript_lines import (
    NumberedRecord,
    numbered_lines,
    numbered_lines_of_byte_lines,
    read_numbered_records,
    record_of_line,
)
from goodall.attribution.work_block_summary import COPY_LABEL_RULES, words_of_record
from goodall.capture import codex_family
from goodall.capture.verbatim_copies import describe_error

# The version of the rules in docs/attribution/session-words-rules.md.
SESSION_WORDS_RULES_VERSION = 3

# Rule 2: the tags whose spans the harness writes into a prompt's message,
# taken out wherever they are in it. The Claude family's are the human
# actions' harness tags (goodall.attribution.human_actions) and what an IDE
# adds; the Codex family's are what Codex writes around a person's prompt.
HARNESS_TAG_NAMES = (
    "system-reminder",
    "command-name",
    "command-message",
    "command-args",
    "local-command-stdout",
    "local-command-stderr",
    "local-command-caveat",
    "task-notification",
    "bash-input",
    "bash-stdout",
    "bash-stderr",
    "side-sessions-event",
    "ide_selection",
    "ide_opened_file",
    "ide_diagnostics",
    "environment_context",
    "user_instructions",
    "user_shell_command",
    "turn_aborted",
)

# The kinds of turn.
TURN_PROMPT = "prompt"
TURN_REPLY = "reply"
TURN_TOOL_CALL = "tool_call"

# Rule 1: the prompt kinds a person writes. A refused prompt
# (`blocked_prompt`) never reached the agent, and a relayed, SDK or
# scripted prompt is not the person's.
PERSONS_PROMPT_KINDS = ("typed_prompt", "queued_prompt", "wrapped_prompt")
# Rule 1a: a Claude slash command the person typed is a prompt when they
# typed arguments after its name. Rule 2 takes out the `<command-args>` span
# the harness writes, so the arguments come from the human action instead.
SLASH_COMMAND = "slash_command"
HUMAN = "human"
AI = "ai"

# What `left_out` counts.
REASONING = "reasoning"
COPIES = "records copied from another session"
SUBAGENT_LINES = "subagent lines in the session's own transcript"
WORDS_NOT_FOUND = "words not found"
OTHER_STEPS = "other Antigravity steps"

# Rules 6 to 8: what an Antigravity step's `source` and `type` must be.
ANTIGRAVITY_PERSON_SOURCE = "USER_EXPLICIT"
ANTIGRAVITY_PROMPT_TYPE = "USER_INPUT"
ANTIGRAVITY_MODEL_SOURCE = "MODEL"
ANTIGRAVITY_REPLY_TYPE = "PLANNER_RESPONSE"


@dataclass(frozen=True)
class Turn:
    """One prompt, reply or tool call. `text` is the words of a prompt or reply; `tool` the name of a tool called."""

    at: datetime
    kind: str
    text: str | None = None
    tool: str | None = None


@dataclass
class SessionWords:
    """One agent session's turns in order, what was left out (counted), and what went wrong.

    `app_family` is the timeline's source for the family (`claude`,
    `codex`, `antigravity`) and `session_id` the agent app's own id for the
    session, the pair goodall.export.sessions_given keys a record by.
    `begins_at_fork` is true for a Codex thread made with `codex fork`
    whose turns begin at the fork: the part before it is in the thread it
    was forked from, which these words do not hold (rule 4a).
    """

    app_family: str
    session_id: str
    turns: list[Turn] = field(default_factory=list)
    begins_at_fork: bool = False
    left_out: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    rules_version: int = SESSION_WORDS_RULES_VERSION


def words_of_claude_session(transcript: Path) -> SessionWords:
    """A Claude session's turns, from its own transcript (FoundSession.transcript), its subagents' not read."""
    words = new_session_words(SOURCE_CLAUDE, transcript.stem)
    try:
        records = read_numbered_records(transcript)
    except OSError as error:
        words.problems.append(f"The Claude Code transcript {transcript}: {describe_error(error)}.")
        return words
    reading = read_claude_transcript(transcript, records)
    words.left_out[SUBAGENT_LINES] += reading.subagent_entries
    add_transcript_turns(words, reading.entries, {PurePosixPath(transcript.name): transcript}, reading.prompt_texts)
    return words


@dataclass(frozen=True)
class GivenPart:
    """One part of a Claude transcript's line whose words are given: a person's prompt, or one block of a reply.

    `turn_kind` is TURN_PROMPT or TURN_REPLY, and `entry_kind` the
    timeline entry's kind (`typed_prompt`, `queued_prompt`,
    `wrapped_prompt`, `slash_command` or `message_text`), which says where
    on the line the words are: a queued prompt's in its attachment, a slash
    command's in its arguments, any other prompt's in the line's message,
    and a reply's in its own content block, `content_block`. A prompt has
    no `content_block`, because its words are the whole message's less what
    the harness wrote (rule 2).
    """

    line_number: int
    turn_kind: str
    entry_kind: str
    content_block: int | None


def given_parts_of_claude_transcript(transcript: Path, records: Sequence[NumberedRecord]) -> list[GivenPart]:
    """The parts of each line whose words words_of_claude_session gives, in line order, tool calls left out.

    Who calls it: the Scout export (goodall.export.scout_given_words),
    which puts a note in place of words that were given to an agent. It
    makes the same choice as words_of_claude_session, through the same
    `chosen_turns`, so the two can never drift apart. `records` are the
    transcript's, already read; `transcript` is read for nothing but its
    name, which says whose session it is, so a caller may hand the records
    of one session under that session's name. A part is listed even when
    its words turn out empty after rule 2; the caller decides what that
    leaves to change.
    """
    reading = read_claude_transcript(transcript, records)
    left_out = new_session_words(SOURCE_CLAUDE, transcript.stem).left_out
    parts = []
    for entry, kind in chosen_turns(reading.entries, reading.prompt_texts, left_out):
        if kind == TURN_TOOL_CALL or entry.position is None:
            continue
        content_block = None
        if kind == TURN_REPLY:
            content_block = entry.content_block
        parts.append(GivenPart(entry.position, kind, entry.kind, content_block))

    def line_order(part: GivenPart) -> tuple[int, int]:
        return (part.line_number, part.content_block if part.content_block is not None else -1)

    return sorted(parts, key=line_order)


@dataclass
class ClaudeTranscriptReading:
    """A Claude transcript's timeline entries, its subagent lines' left out and counted, and its prompts' words.

    `prompt_texts` is the text of each of the person's prompts by line
    number, as add_transcript_turns takes it.
    """

    entries: list[TimelineEntry]
    subagent_entries: int
    prompt_texts: dict[int, str]


def read_claude_transcript(transcript: Path, records: Sequence[NumberedRecord]) -> ClaudeTranscriptReading:
    """Read a Claude transcript's records as the timeline reads them (timeline_claude.read_transcript).

    The human actions are kept, because their prompts hold the words the
    person typed. A subagent's lines kept in the session's own transcript
    (`isSidechain`) give no entries here: their prompts were written by the
    main agent, not the person.
    """
    raw_record = RawRecordPointer(IN_CLAUDE_PROJECTS, PurePosixPath(transcript.name))
    parse_result = parse_human_actions(transcript, records)
    labeled = label_transcript(transcript, records, parse_result)
    entries_by_line, _ = timeline_claude.entries_by_line_of(records, raw_record, False, parse_result, labeled)
    prompt_texts: dict[int, str] = {}
    for action in parse_result.actions:
        if isinstance(action, (TypedPrompt, QueuedPrompt, WrappedPrompt)):
            prompt_texts[action.line_number] = action.text
        elif isinstance(action, SlashCommand):
            slash_command_text = words_of_slash_command(action)
            if slash_command_text is not None:
                prompt_texts[action.line_number] = slash_command_text
    entries = []
    subagent_entries = 0
    for line_number, record in records:
        if isinstance(record, dict) and record.get("isSidechain") is True:
            subagent_entries += len(entries_by_line.get(line_number, []))
            continue
        entries.extend(entries_by_line.get(line_number, []))
    return ClaudeTranscriptReading(entries, subagent_entries, prompt_texts)


def words_of_codex_thread(codex_folder: Path, thread_id: str) -> SessionWords:
    """A Codex thread's turns, from its rollout files in `codex_folder` (FoundThread.folder), found by its id."""
    words = new_session_words(SOURCE_CODEX, thread_id)
    gathered = timeline_codex.entries_from_codex_folder(codex_folder, IN_CODEX_HOME, PurePosixPath(), [thread_id])
    words.problems.extend(gathered.problems)
    if not gathered.entries and not gathered.problems:
        words.problems.append(f"No rollout file for this Codex thread was found in {codex_folder}.")
    files = files_pointed_at(gathered.entries, codex_folder)
    add_transcript_turns(words, gathered.entries, files)
    # Rule 4a: only this thread is read, so a fork's earlier part never is.
    for entry in gathered.entries:
        if entry.kind == KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE:
            words.begins_at_fork = True
    return words


def words_of_antigravity_conversation(application_folder: Path, conversation_id: str) -> SessionWords:
    """An Antigravity conversation's turns, from `application_folder` (FoundConversation's), by rules 6 to 10."""
    words = new_session_words(SOURCE_ANTIGRAVITY, conversation_id)
    gathered: SourceEntries = timeline_preview_antigravity.entries_from_conversation(
        application_folder, conversation_id, OTHER_SOURCE_APPLICATION, IN_GEMINI_FOLDER, PurePosixPath()
    )
    words.problems.extend(gathered.problems)
    if not gathered.entries and not gathered.problems:
        words.problems.append(f"No transcript for this Antigravity conversation was found in {application_folder}.")
    files = files_pointed_at(gathered.entries, application_folder)
    steps = read_pointed_at(gathered.entries, files, words.problems)
    found: list[tuple[datetime, int, dict[str, Any]]] = []
    for entry in gathered.entries:
        step = steps.get((entry.raw_record.path, entry.position))
        if step is not None:
            step_index = step.get("step_index")
            if not isinstance(step_index, int):
                step_index = -1
            found.append((entry.started_at, step_index, step))
    # Rule 10: steps in the same second are ordered by `step_index`, since a
    # step read from a chunk and one from the whole transcript have line
    # numbers that cannot be compared.
    found.sort(key=lambda found_step: (found_step[0], found_step[1]))
    for at, _, step in found:
        add_antigravity_turns(words, at, step)
    return words


def new_session_words(app_family: str, session_id: str) -> SessionWords:
    """An empty SessionWords whose `left_out` names every count, at nought, so a reader sees each one."""
    left_out = {REASONING: 0, COPIES: 0, SUBAGENT_LINES: 0, WORDS_NOT_FOUND: 0, OTHER_STEPS: 0}
    return SessionWords(app_family, session_id, left_out=left_out)


def files_pointed_at(entries: list[TimelineEntry], folder: Path) -> dict[PurePosixPath, Path]:
    """Each file the entries point into, by its pointer's path, which is its path inside `folder`."""
    files: dict[PurePosixPath, Path] = {}
    for entry in entries:
        files[entry.raw_record.path] = folder / entry.raw_record.path
    return files


def in_order(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    """Entries in the order they were written: by time, then by line, then by block within a line."""

    def order(entry: TimelineEntry) -> tuple[datetime, int, int]:
        position = entry.position if entry.position is not None else 0
        content_block = entry.content_block if entry.content_block is not None else -1
        return (entry.started_at, position, content_block)

    return sorted(entries, key=order)


def add_transcript_turns(
    words: SessionWords,
    entries: list[TimelineEntry],
    files: dict[PurePosixPath, Path],
    prompt_texts: dict[int, str] | None = None,
) -> None:
    """Add the turns of a Claude transcript's or Codex rollout's entries, by rules 1 to 5 (and 1a).

    `prompt_texts`, for a Claude transcript, is the text of each of the
    person's prompts by line number, as the human actions read it: less the
    reminders in front of it, and for a queued prompt, from its attachment;
    for a slash command with arguments, its name and arguments. A Codex
    prompt's words are read from its line.
    """
    chosen = chosen_turns(entries, prompt_texts, words.left_out)
    wanted = []
    for entry, kind in chosen:
        if kind == TURN_REPLY or (kind == TURN_PROMPT and prompt_texts is None):
            wanted.append(entry)
    records = read_pointed_at(wanted, files, words.problems)
    for entry, kind in chosen:
        if kind == TURN_TOOL_CALL:
            words.turns.append(Turn(entry.started_at, kind, tool=entry.tool))
            continue
        if kind == TURN_PROMPT and prompt_texts is not None:
            text = prompt_texts.get(entry.position or 0)
        else:
            record = records.get((entry.raw_record.path, entry.position))
            text = words_of_record(record, entry.source, entry.content_block, whole_message=kind == TURN_PROMPT)
        if text is not None and kind == TURN_PROMPT:
            text = without_harness_spans(text)
        if text is None or text.strip() == "":
            words.left_out[WORDS_NOT_FOUND] += 1
            continue
        words.turns.append(Turn(entry.started_at, kind, text=text.strip()))


def chosen_turns(
    entries: list[TimelineEntry], prompt_texts: dict[int, str] | None, left_out: dict[str, int]
) -> list[tuple[TimelineEntry, str]]:
    """Which entries are given, and as which kind of turn, in the order written: rules 1, 1a, 3 and 4.

    The one place this choice is made. add_transcript_turns reads the words
    of what it chooses, and the Scout export puts a note in place of them
    (given_parts_of_claude_transcript), so the two always agree. Copies and
    reasoning are counted in `left_out` (rule 5); everything else not
    chosen is left out without a count.
    """
    chosen: list[tuple[TimelineEntry, str]] = []
    for entry in in_order(entries):
        if entry.label_rule in COPY_LABEL_RULES:
            left_out[COPIES] += 1
        elif entry.kind == KIND_THINKING:
            left_out[REASONING] += 1
        elif entry.kind in PERSONS_PROMPT_KINDS and entry.actor == HUMAN:
            chosen.append((entry, TURN_PROMPT))
        elif entry.kind == SLASH_COMMAND and entry.actor == HUMAN and is_slash_command_with_words(entry, prompt_texts):
            chosen.append((entry, TURN_PROMPT))
        elif entry.kind == KIND_MESSAGE_TEXT and entry.actor == AI:
            chosen.append((entry, TURN_REPLY))
        elif entry.kind == KIND_TOOL_CALL and entry.actor == AI:
            chosen.append((entry, TURN_TOOL_CALL))
    return chosen


def words_of_slash_command(slash_command: SlashCommand) -> str | None:
    """A slash command as the person typed it, its name then its arguments (rule 1a); None when it has no arguments.

    Only the name and arguments are the person's. The prompt a command
    expands into is the command author's, and a local command's output is
    the app's, so neither is ever read: the human action keeps neither.
    """
    if slash_command.arguments is None or slash_command.arguments.strip() == "":
        return None
    return f"{slash_command.command_name} {slash_command.arguments.strip()}"


def is_slash_command_with_words(entry: TimelineEntry, prompt_texts: dict[int, str] | None) -> bool:
    """Whether a slash command's entry has typed arguments to give; one without has no words, and is not counted."""
    if prompt_texts is None:
        return False
    return (entry.position or 0) in prompt_texts


def add_antigravity_turns(words: SessionWords, at: datetime, step: dict[str, Any]) -> None:
    """Add one Antigravity step's turns, by rules 6 to 10."""
    source = step.get("source")
    step_type = step.get("type")
    if source == ANTIGRAVITY_PERSON_SOURCE and step_type == ANTIGRAVITY_PROMPT_TYPE:
        content = step.get("content")
        if isinstance(content, str) and content.strip():
            words.turns.append(Turn(at, TURN_PROMPT, text=content.strip()))
        else:
            words.left_out[WORDS_NOT_FOUND] += 1
        return
    if source != ANTIGRAVITY_MODEL_SOURCE or step_type != ANTIGRAVITY_REPLY_TYPE:
        words.left_out[OTHER_STEPS] += 1
        return
    if isinstance(step.get("thinking"), str) and step["thinking"].strip():
        words.left_out[REASONING] += 1
    content = step.get("content")
    if isinstance(content, str) and content.strip():
        words.turns.append(Turn(at, TURN_REPLY, text=content.strip()))
    tool_calls = step.get("tool_calls")
    if isinstance(tool_calls, list):
        for tool_call in tool_calls:
            if isinstance(tool_call, dict) and isinstance(tool_call.get("name"), str):
                words.turns.append(Turn(at, TURN_TOOL_CALL, tool=tool_call["name"]))


def without_harness_spans(text: str) -> str:
    """`text` with every span the harness wrote taken out (rule 2): `<tag>` to `</tag>`, for each HARNESS_TAG_NAMES.

    A span that never closes is taken out to the end of the text, so what
    follows an opening tag is never given by mistake.
    """
    remainder = text
    for tag_name in HARNESS_TAG_NAMES:
        opening = f"<{tag_name}"
        closing = f"</{tag_name}>"
        search_from = 0
        while True:
            start = remainder.find(opening, search_from)
            if start == -1:
                break
            # The name must end there: `<command-name` is not `<command-names`.
            after_name = remainder[start + len(opening) : start + len(opening) + 1]
            if after_name not in (">", " ", ""):
                search_from = start + 1
                continue
            end = remainder.find(closing, start)
            if end == -1:
                remainder = remainder[:start]
            else:
                remainder = remainder[:start] + remainder[end + len(closing) :]
            search_from = start
    return remainder.strip()


def read_pointed_at(
    entries: list[TimelineEntry], files: dict[PurePosixPath, Path], problems: list[str]
) -> dict[tuple[PurePosixPath, int | None], dict[str, Any]]:
    """The records at the lines the entries point at, by (pointer path, line number), each file read once.

    Only the lines pointed at are parsed. A file that cannot be read
    becomes a problem, and its entries find no record.
    """
    wanted: dict[PurePosixPath, set[int]] = {}
    for entry in entries:
        if entry.position is not None:
            wanted.setdefault(entry.raw_record.path, set()).add(entry.position)
    found: dict[tuple[PurePosixPath, int | None], dict[str, Any]] = {}
    for path, line_numbers in wanted.items():
        file = files[path]
        try:
            with lines_of(file) as lines:
                for line_number, line in lines:
                    if line_number not in line_numbers:
                        continue
                    record = record_of_line(line)
                    if isinstance(record, dict):
                        found[(path, line_number)] = record
        except OSError as error:
            problems.append(f"The raw record {file}: {describe_error(error)}.")
    return found


@contextmanager
def lines_of(file: Path) -> Iterator[Iterable[tuple[int, str]]]:
    """A file's numbered lines, as the timeline numbered them; a compressed Codex rollout decompressed in memory."""
    if file.name.endswith(codex_family.COMPRESSED_SUFFIX):
        with codex_family.compressed_rollout_lines(file) as byte_lines:
            yield numbered_lines_of_byte_lines(byte_lines)
    else:
        yield numbered_lines(file)

"""A work block summary's factual part: what was asked, what was done and by whom, in time order.

Called by goodall.surfaces.work_block_page, which draws it on goodall's
work block page (`goodall summary`). The glossary's "Work block summary"
has two parts; this is the first, the one built from the record each time
it is shown. The part a remote model writes is not here.

What a summary holds, for one ended work block, as `WorkBlockSummary`:

- Rows in time order. A row is one of: a prompt the person (or a program)
  gave an agent, with its words; the model's reply, with its words; a run
  of tool calls, as the names of the tools and how many failed, with no
  words; something the person did in a window or at the agent (an
  application they were in, a call they approved, an interruption), with
  no words; a note, with its words; and a mistake the person marked, with
  its words. Each has an actor label: `human`, `ai`, `harness` or
  `unknown` (rules are goodall.attribution.actor_labels).
- Counts of what the work block held, and counts of what the rows leave out.

Unlike the timeline (goodall.attribution.timeline_entries), whose entries
hold no words by design, this reads the words from the raw records, at the
place each entry points to (`RawRecordPointer`, `position` as the line's
number counting from 1, `content_block`), when the summary is built. That
is allowed because the only reader is the person whose work it is
(the owner's decision of 2026-12-07 on the work block page). Nothing here
is kept: the words go into one page file, and are read again from the raw
records the next time. Raw records are only read (invariant 2).
Standard library only.

Decisions a reader would otherwise reverse-engineer:

- Only the Claude family's transcripts and the Codex family's rollout files
  copied into the log directory are read for words, and notes in the record
  repo. An entry that points into Claude Code's or Codex's own folder (a
  preview, goodall.attribution.timeline_preview) is shown without words and
  says so. A work block still running has no copies yet and is not in the
  timeline, so it is not summarized: it appears once it has ended.
- Reasoning ("thinking") is left out and counted. It is the model's private
  working, and the page is for what was asked and done.
- A tool call's input and a tool's output are never shown: only the tool's
  name from goodall's list (`other_tool` and `mcp_tool` are written as
  "another tool" and "an MCP tool") and whether the call failed. Tool inputs
  hold file contents and commands; `goodall timeline --pointers` leads to
  the raw record for a person who wants them.
- Consecutive tool calls and their results are one row. Without it a long
  work block is hundreds of rows saying "tool call", and the prompts and
  replies cannot be found among them. A run ends at any other row.
- Each text is cut to MAXIMUM_TEXT_CHARACTERS and says it was cut, so a
  pasted log does not make one page megabytes. A work block is cut to
  MAXIMUM_ROWS rows and says how many were left out, for the same reason.
- A raw record that cannot be read (deleted, moved, not valid JSON, no text
  at the place) never stops the summary: the row stays, without words, with
  a `problem` saying so. Words are never guessed.
- A copy of another session's records is passed over and counted in
  `left_out` under COPIES_LEFT_OUT: the lines a Claude fork's transcript
  copies from its parent (actor-label rule `entry_copied_from_another_session`)
  and the history replayed at the start of a Codex subagent's rollout
  (`codex_replayed_from_parent`). Without it a copied reply is shown twice,
  by `harness`, and counted twice, and a run of tool calls that begins with
  a copy takes the copy's actor. The original is shown where it was
  recorded. The cost: when the parent session was never copied, its words
  are not on this page, only counted; they stay in the raw record.
- A marked mistake belongs to a work block when it names it or when it was
  marked between its start and its end, as a note does by its moment. It is
  read from the record repo, not from the timeline, which does not hold it.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from goodall.attribution import timeline, timeline_records
from goodall.attribution.timeline_entries import (
    IN_LOG_DIRECTORY,
    IN_RECORD_REPO,
    KIND_ENTRY,
    KIND_MESSAGE_TEXT,
    KIND_NOTE,
    KIND_THINKING,
    KIND_TOOL_CALL,
    KIND_TOOL_RESULT,
    KIND_UNFAMILIAR_ENTRY,
    MCP_TOOL,
    OTHER_TOOL,
    OUTCOME_ERROR,
    SOURCE_CODEX,
    RawRecordPointer,
    TimelineEntry,
    TimelineWorkBlock,
)
from goodall.attribution.transcript_lines import numbered_lines, numbered_lines_of_byte_lines, record_of_line
from goodall.capture import codex_family, records
from goodall.core.durations import written_out

# How many characters of one text are kept, and how many rows of one work block.
MAXIMUM_TEXT_CHARACTERS = 1500
MAXIMUM_ROWS = 1000

# How many of the most recent work blocks a page holds by default.
MAXIMUM_WORK_BLOCKS = 30

CUT_MARK = "…"

# The actor-label rules that mark a copy of another session's records, and
# what the page calls them in its "Not shown" sentence.
COPY_LABEL_RULES = ("entry_copied_from_another_session", "codex_replayed_from_parent")
COPIES_LEFT_OUT = "records copied from another session"
UNKNOWN_ACTOR = "unknown"

# The kinds of row.
ROW_PROMPT = "prompt"
ROW_REPLY = "reply"
ROW_TOOL_RUN = "tool_run"
ROW_PERSON = "person"
ROW_NOTE = "note"
ROW_MISTAKE = "mistake"

# What each kind of prompt is called. Their words are read from the raw record.
PROMPT_WORDS = {
    "typed_prompt": "Asked the agent",
    "relayed_prompt": "A prompt relayed from another session",
    "wrapped_prompt": "Asked the agent, through a tool that wrapped the prompt",
    "queued_prompt": "Asked the agent, while it was busy",
    "blocked_prompt": "Asked the agent, and goodall's prompt gate refused it",
    "sdk_prompt": "A prompt sent by a program",
}

# What each human action that has no words of its own is called.
PERSON_WORDS = {
    "question_answer": "Answered the agent's question",
    "interruption": "Stopped the agent",
    "tool_call_rejection": "Refused a tool call",
    "tool_call_approval_once": "Approved a tool call once",
    "tool_call_approval_always": "Approved a tool call every time",
    "permission_prompt_dismissal": "Dismissed a permission prompt",
    "plan_approval": "Approved the agent's plan",
    "slash_command": "Ran a slash command",
    "permission_mode_change": "Changed the permission mode",
    "shell_command": "Ran a shell command themselves",
}

# Kinds that say where the person was. Where they were is shown; whether
# they were at the keyboard is only counted.
FOCUS_KINDS = ("application_focus", "browser_page_focus", "editor_file_focus")
PRESENCE_KINDS = ("active_at_keyboard", "away_from_keyboard")

# What the text blocks of a prompt that goodall's harness added, not the person, start with.
HARNESS_TEXT_STARTS = ("<system-reminder>", "<environment_context>", "# AGENTS.md instructions")

# What is said of a row whose words cannot be shown.
WORDS_NOT_READ_FROM_PREVIEW = "Its words are in a folder goodall does not copy from, so they are not shown here."
RECORD_UNREADABLE = "The raw record it points to could not be read, so its words are not shown."
WORDS_NOT_FOUND = "No words were found at the place the timeline points to in the raw record."


@dataclass
class SummaryRow:
    """One row of a summary. `text` is the words, None when the row has none or they could not be read.

    `what` is goodall's own short description of the row, never a person's
    words. `problem` says why words that should be there are not.
    `detail` is more of goodall's own words, such as a mistake's impact.
    `pointer` leads to the entry's raw record (the pointer, its position,
    its content block and its source) and `entry_kind` its kind: together they are the row's event address, which
    the JSON gives as `address` so a marked mistake can point at the row
    (goodall.surfaces.retrospective).
    """

    at: datetime
    actor: str
    kind: str
    what: str
    text: str | None = None
    text_cut: bool = False
    problem: str | None = None
    detail: str | None = None
    in_subagent: bool = False
    pointer: tuple[RawRecordPointer, int | None, int | None, str] | None = field(default=None, repr=False)
    entry_kind: str | None = None


@dataclass
class WorkBlockSummary:
    """The factual part of one ended work block's summary."""

    id: str
    workstream: str | None
    started_at: datetime
    ended_at: datetime
    end_state: str | None
    rows: list[SummaryRow] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    left_out: dict[str, int] = field(default_factory=dict)
    rows_not_shown: int = 0
    problems: list[str] = field(default_factory=list)


def summarize_work_blocks(
    log_directory: Path, record_repo: Path, timeline_file: Path, limit: int = MAXIMUM_WORK_BLOCKS
) -> list[WorkBlockSummary]:
    """Summarize the most recent `limit` ended work blocks in the timeline, newest first.

    Raises sqlite3.Error when the timeline cannot be read. Everything else
    that can go wrong is a `problem` of one summary or one row.
    """
    ended = timeline.read_work_blocks(timeline_file)
    chosen = ended[-limit:]
    mistakes = read_mistakes(record_repo)
    reader = RawTextReader(log_directory, record_repo)
    summaries = []
    for work_block in reversed(chosen):
        entries = timeline.read_entries_overlapping(timeline_file, work_block.started_at, work_block.ended_at)
        summaries.append(summarize(work_block, entries, mistakes, reader, log_directory, record_repo))
    return summaries


def summarize(
    work_block: TimelineWorkBlock,
    entries: list[TimelineEntry],
    mistakes: list[records.Mistake],
    reader: "RawTextReader",
    log_directory: Path,
    record_repo: Path,
) -> WorkBlockSummary:
    """One work block's summary, from its entries and the mistakes marked in it."""
    work_block_id = work_block.raw_record.path.stem
    summary = WorkBlockSummary(
        id=work_block_id,
        workstream=read_workstream(work_block, log_directory, record_repo),
        started_at=work_block.started_at,
        ended_at=work_block.ended_at,
        end_state=work_block.end_state,
        left_out={"reasoning": 0, "bookkeeping": 0, "keyboard presence": 0, COPIES_LEFT_OUT: 0},
    )
    counts = {"prompts": 0, "replies": 0, "tool_calls": 0, "notes": 0, "mistakes": 0}
    rows: list[SummaryRow] = []
    tool_run: list[TimelineEntry] = []

    def end_tool_run() -> None:
        if tool_run:
            rows.append(tool_run_row(tool_run))
            tool_run.clear()

    for entry in entries:
        if entry.label_rule in COPY_LABEL_RULES:
            summary.left_out[COPIES_LEFT_OUT] += 1
            continue
        if entry.kind in (KIND_TOOL_CALL, KIND_TOOL_RESULT):
            if tool_run and tool_run[-1].in_subagent != entry.in_subagent:
                end_tool_run()
            if entry.kind == KIND_TOOL_CALL:
                counts["tool_calls"] += 1
            tool_run.append(entry)
            continue
        row = row_for(entry, counts, summary.left_out)
        if row is not None:
            end_tool_run()
            rows.append(row)
    end_tool_run()
    for mistake in mistakes:
        if mistake.work_block_id == work_block_id or work_block.started_at <= mistake.marked_at <= work_block.ended_at:
            counts["mistakes"] += 1
            rows.append(mistake_row(mistake))
    rows.sort(key=lambda row: row.at)
    if len(rows) > MAXIMUM_ROWS:
        summary.rows_not_shown = len(rows) - MAXIMUM_ROWS
        rows = rows[:MAXIMUM_ROWS]
    reader.fill_in_words(rows, summary.problems)
    summary.rows = rows
    summary.counts = counts
    return summary


def row_for(entry: TimelineEntry, counts: dict[str, int], left_out: dict[str, int]) -> SummaryRow | None:
    """The row one entry gives, or None when the entry is left out (and counted in `left_out`)."""
    actor = entry.actor or UNKNOWN_ACTOR
    pointer = (entry.raw_record, entry.position, entry.content_block, entry.source)

    def row(kind: str, what: str) -> SummaryRow:
        return SummaryRow(
            at=entry.started_at,
            actor=actor,
            kind=kind,
            what=what,
            in_subagent=entry.in_subagent,
            pointer=pointer,
            entry_kind=entry.kind,
        )

    if entry.kind in PROMPT_WORDS:
        counts["prompts"] += 1
        return row(ROW_PROMPT, PROMPT_WORDS[entry.kind])
    if entry.kind == KIND_MESSAGE_TEXT:
        counts["replies"] += 1
        return row(ROW_REPLY, "Replied")
    if entry.kind == KIND_NOTE:
        counts["notes"] += 1
        return row(ROW_NOTE, "Wrote a note")
    if entry.kind == KIND_THINKING:
        left_out["reasoning"] += 1
        return None
    if entry.kind in (KIND_ENTRY, KIND_UNFAMILIAR_ENTRY):
        left_out["bookkeeping"] += 1
        return None
    if entry.kind in PRESENCE_KINDS:
        left_out["keyboard presence"] += 1
        return None
    if entry.kind in FOCUS_KINDS:
        return row(ROW_PERSON, describe_focus(entry))
    return row(ROW_PERSON, PERSON_WORDS.get(entry.kind, entry.kind.replace("_", " ").capitalize()))


def describe_focus(entry: TimelineEntry) -> str:
    """ "In Safari for 2 minutes and 5 seconds": where the person was, from goodall's list of application names.

    A phrase read as a sentence, so the length is written out. A row's own length column would keep the short form.
    """
    if entry.application is None or entry.application == "other_application":
        place = "an application goodall has no name for"
    else:
        place = entry.application
    if entry.kind == "browser_page_focus":
        place = f"a page in {place}"
    elif entry.kind == "editor_file_focus":
        place = f"a file in {place}"
    if entry.duration_seconds is None:
        return f"In {place}"
    return f"In {place} for {written_out(timedelta(seconds=entry.duration_seconds))}"


def describe_seconds(seconds: float) -> str:
    """A length of time to the second, for a person: `2 min 5 s`, `1 h 0 min 30 s`, `30 s`."""
    whole_seconds = round(seconds)
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, seconds_left = divmod(remainder, 60)
    parts = []
    if hours > 0:
        parts.append(f"{hours} h")
    if minutes > 0 or (hours > 0 and seconds_left > 0):
        parts.append(f"{minutes} min")
    if seconds_left > 0 or not parts:
        parts.append(f"{seconds_left} s")
    return " ".join(parts)


def tool_run_row(run: list[TimelineEntry]) -> SummaryRow:
    """One row for a run of tool calls and their results: which tools, and how many results were errors."""
    names: list[str] = []
    results = 0
    failed = 0
    for entry in run:
        name = tool_words(entry.tool)
        if name not in names:
            names.append(name)
        if entry.kind == KIND_TOOL_RESULT:
            results += 1
            if entry.outcome == OUTCOME_ERROR:
                failed += 1
    what = f"Used {join_words(names)}"
    if failed > 0:
        what += f", {failed} of {results} failed"
    return SummaryRow(
        at=run[0].started_at,
        actor=run[0].actor or UNKNOWN_ACTOR,
        kind=ROW_TOOL_RUN,
        what=what,
        in_subagent=run[0].in_subagent,
    )


def tool_words(tool: str | None) -> str:
    """A tool's name as goodall lists it, in words. The names of other and MCP tools are never in the timeline."""
    if tool == OTHER_TOOL or tool is None:
        return "another tool"
    if tool == MCP_TOOL:
        return "an MCP tool"
    return tool


def join_words(names: list[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def mistake_row(mistake: records.Mistake) -> SummaryRow:
    """The row for a mistake the person marked; its words are already known, and are cut like any text."""
    text, cut = cut_to_limit(mistake.text)
    return SummaryRow(
        at=mistake.marked_at,
        actor="human",
        kind=ROW_MISTAKE,
        what="Marked a mistake",
        text=text,
        text_cut=cut,
        detail=(
            f"Mistake impact: {mistake.impact.replace('_', ' ')}. Made by: {mistake.made_by}. "
            f"Caught: {mistake.caught.replace('_', ' ')}."
        ),
    )


def cut_to_limit(text: str) -> tuple[str, bool]:
    """`text` as it is shown: whole, or cut to MAXIMUM_TEXT_CHARACTERS and ended with a mark, and whether it was cut."""
    stripped = text.strip()
    if len(stripped) <= MAXIMUM_TEXT_CHARACTERS:
        return stripped, False
    return stripped[:MAXIMUM_TEXT_CHARACTERS].rstrip() + CUT_MARK, True


def read_mistakes(record_repo: Path) -> list[records.Mistake]:
    """Every marked mistake in the record repo that can be read. One that cannot is left out."""
    problems: list[str] = []
    found = timeline_records.read_record_files(
        record_repo, records.MISTAKES_FOLDER, "*.md", records.parse_mistake, problems
    )
    mistakes = []
    for mistake, _ in found:
        mistakes.append(mistake)
    return mistakes


def read_workstream(work_block: TimelineWorkBlock, log_directory: Path, record_repo: Path) -> str | None:
    """The workstream named in a work block's record, or None when the record cannot be read."""
    base = record_repo if work_block.raw_record.kept_in == IN_RECORD_REPO else log_directory
    try:
        text = (base / work_block.raw_record.path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    work_block_record = records.parse_work_block_record(text).record
    if work_block_record is None:
        return None
    return work_block_record.workstream


class RawTextReader:
    """Reads the words rows stand for from the raw records, each file once however many rows point into it."""

    def __init__(self, log_directory: Path, record_repo: Path) -> None:
        self.bases = {IN_LOG_DIRECTORY: log_directory, IN_RECORD_REPO: record_repo}

    def fill_in_words(self, rows: list[SummaryRow], problems: list[str]) -> None:
        """Give each row that has words its text (or its problem), cut to the limit."""
        wanted: dict[tuple[str, str], list[SummaryRow]] = {}
        for row in rows:
            if row.pointer is None or row.kind not in (ROW_PROMPT, ROW_REPLY, ROW_NOTE):
                continue
            raw_record = row.pointer[0]
            wanted.setdefault((raw_record.kept_in, str(raw_record.path)), []).append(row)
        for (kept_in, path), file_rows in wanted.items():
            base = self.bases.get(kept_in)
            if base is None:
                for row in file_rows:
                    row.problem = WORDS_NOT_READ_FROM_PREVIEW
                continue
            file_problem = self.read_file(base / path, file_rows)
            if file_problem is not None:
                problems.append(file_problem)

    def read_file(self, file: Path, file_rows: list[SummaryRow]) -> str | None:
        """Fill in the rows that point into one file; a sentence about the file when it cannot be read."""
        try:
            if file.suffix == ".md":
                self.read_note(file, file_rows)
            else:
                self.read_lines(file, file_rows)
        except (OSError, UnicodeDecodeError):
            for row in file_rows:
                row.problem = RECORD_UNREADABLE
            return f"A raw record that holds words, {file.name}, could not be read."
        return None

    def read_note(self, file: Path, file_rows: list[SummaryRow]) -> None:
        """Give each row pointing at a note file the note's body."""
        note = records.parse_note(file.read_text(encoding="utf-8")).record
        for row in file_rows:
            if note is None:
                row.problem = RECORD_UNREADABLE
            else:
                set_words(row, note.body)

    def read_lines(self, file: Path, file_rows: list[SummaryRow]) -> None:
        """Read the transcript lines the rows point at, going through the file once.

        Lines are numbered by goodall.attribution.transcript_lines, as the
        timeline numbered them when it made the pointers.
        """
        rows_by_line: dict[int, list[SummaryRow]] = {}
        for row in file_rows:
            if row.pointer is not None and row.pointer[1] is not None:
                rows_by_line.setdefault(row.pointer[1], []).append(row)
            else:
                row.problem = WORDS_NOT_FOUND
        # Only the lines pointed at are parsed: a transcript may be large and the rows few.
        if file.name.endswith(codex_family.COMPRESSED_SUFFIX):
            # A compressed Codex rollout (timeline rule 7), decompressed in memory as it is read.
            with codex_family.compressed_rollout_lines(file) as byte_lines:
                self.fill_in_lines(numbered_lines_of_byte_lines(byte_lines), rows_by_line)
        else:
            self.fill_in_lines(numbered_lines(file), rows_by_line)
        for missing_rows in rows_by_line.values():
            for row in missing_rows:
                row.problem = WORDS_NOT_FOUND

    def fill_in_lines(self, lines: Iterable[tuple[int, str]], rows_by_line: dict[int, list[SummaryRow]]) -> None:
        """Give the rows pointing at each numbered line their words, taking them out of `rows_by_line`."""
        for line_number, line in lines:
            line_rows = rows_by_line.pop(line_number, None)
            if line_rows is None:
                continue
            record = record_of_line(line)
            for row in line_rows:
                words = words_in_line(record, row)
                if words is None:
                    row.problem = WORDS_NOT_FOUND
                else:
                    set_words(row, words)


def set_words(row: SummaryRow, words: str) -> None:
    """Put `words` on the row, cut; or the problem that there are none."""
    if words.strip() == "":
        row.problem = WORDS_NOT_FOUND
        return
    row.text, row.text_cut = cut_to_limit(words)


def words_in_line(record: object, row: SummaryRow) -> str | None:
    """The words of one transcript line, for a prompt (the whole message) or a reply (one content block)."""
    if row.pointer is None:
        return None
    _, _, content_block, source = row.pointer
    return words_of_record(record, source, content_block, whole_message=row.kind != ROW_REPLY)


def words_of_record(record: object, source: str, content_block: int | None, whole_message: bool) -> str | None:
    """The words of one Claude transcript line or Codex rollout line, or None when it holds none.

    With `whole_message`, the words of a prompt: every block of words in
    the message, less the blocks the harness added (HARNESS_TEXT_STARTS).
    Otherwise the words of a reply: the one content block `content_block`.
    goodall.attribution.session_words reads with it too.
    """
    if not isinstance(record, dict):
        return None
    if source == SOURCE_CODEX:
        container = record.get("payload")
    else:
        container = record.get("message")
    if not isinstance(container, dict):
        return None
    content = container.get("content")
    if isinstance(content, str):
        if not whole_message and content_block is not None:
            return None
        return content
    if not isinstance(content, list):
        return None
    if not whole_message:
        if content_block is None or content_block >= len(content):
            return None
        return words_of_block(content[content_block])
    paragraphs = []
    for block in content:
        words = words_of_block(block)
        if words is not None and not words.lstrip().startswith(HARNESS_TEXT_STARTS):
            paragraphs.append(words)
    if not paragraphs:
        return None
    return "\n\n".join(paragraphs)


def words_of_block(block: object) -> str | None:
    """The `text` of one content block, or None when it is not a block of words."""
    if not isinstance(block, dict):
        return None
    if block.get("type") not in ("text", "input_text", "output_text"):
        return None
    text = block.get("text")
    if isinstance(text, str):
        return text
    return None


def as_json(summary: WorkBlockSummary) -> dict[str, object]:
    """One summary as the page's script reads it. Times are UTC, as in records."""
    rows: list[dict[str, object]] = []
    for row in summary.rows:
        address: dict[str, object] | None = None
        if row.pointer is not None:
            raw_record, position, content_block, _ = row.pointer
            address = {
                "kept_in": raw_record.kept_in,
                "path": str(raw_record.path),
                "position": position,
                "content_block": content_block,
                "kind": row.entry_kind,
            }
        rows.append(
            {
                "address": address,
                "at": timeline.format_time(row.at),
                "actor": row.actor,
                "kind": row.kind,
                "what": row.what,
                "text": row.text,
                "text_cut": row.text_cut,
                "problem": row.problem,
                "detail": row.detail,
                "in_subagent": row.in_subagent,
            }
        )
    return {
        "id": summary.id,
        "workstream": summary.workstream,
        "started_at": timeline.format_time(summary.started_at),
        "ended_at": timeline.format_time(summary.ended_at),
        "end_state": summary.end_state,
        "rows": rows,
        "counts": summary.counts,
        "left_out": summary.left_out,
        "rows_not_shown": summary.rows_not_shown,
        "problems": summary.problems,
    }

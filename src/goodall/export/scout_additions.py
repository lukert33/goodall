"""What only goodall knows, gathered for the Scout export, as plain values.

`goodall export scout` builds an Inspect Scout database in two halves. Scout's
own `claude_code` importer turns the copied Claude Code transcripts into Scout
transcripts (goodall.export.scout_database). This module gathers the other half:
goodall's own records from the record repo (work blocks and notes), the
human actions and actor labels goodall derives from the
same transcripts, and the prompts the prompt gate refused, which Scout's
importer drops. It describes each addition in Inspect's words (an approval
event, an info event, transcript metadata) but only as plain Python values.

Who calls it: goodall.export.scout_export, which hands the result to
goodall.export.scout_database. It imports only the standard library and goodall's
own standard-library modules, so it can be read, tested and imported without
the optional `scout` extra (AGENTS.md invariant 8); only
goodall.export.scout_database turns these values into Inspect objects.

Design decisions a reader would otherwise reverse-engineer:

- Approvals and refusals of a tool call become approval events; the call
  itself is filled in later from Scout's own tool event with the same id.
  A note has no tool call, so it is an info event, never an approval
  event (owner decision 2026-11-17, Q11).
- An answer to the agent's question tool becomes an input event and an
  interruption an interrupt event, because those are Inspect's events for
  exactly those moments. Every other kind of human action is an info event
  whose `source` is "goodall.human_action".
- Every added event carries goodall's metadata keys (all starting
  `goodall_`), including `goodall_actor_label`, so events can be filtered by
  who produced them. Scout's own events are left without labels: the
  importer does not keep which transcript line an event came from, so a
  label could not be attached without guessing.
- goodall's records also get transcripts of their own: one per work block
  (`goodall-work-block-<id>`), holding the work block and its notes, and
  one (`goodall-outside-work-blocks`) for notes with no recorded work block
  and for prompts refused while no work block was active. A note is tied to
  a moment, not to any one Claude session (ADR 0029), so it would otherwise
  have nowhere to go. A journal entry or intervention written before notes
  existed is read as a note (records.parse_note) and exported as one; an
  intervention's category, decision and Claude session stay in the note's
  `kept_fields`, in its data.
- A note's prose is left out (ADR 0031). It may hold email addresses and
  names, and the Scout export does not carry it, as ADR 0016 decided for
  window titles and page addresses. The one export that does is the
  metadata export, when the person asks for its notes and mistakes, and
  then redacted (ADR 0047, goodall.export.notes_and_mistakes). The note's event keeps everything else: its id, moment,
  `written_at`, work block and contributor, so an analyst still sees that
  a note was written and when. `data` simply has no `body` key, rather than
  a placeholder in it, so nothing can be mistaken for the person's words;
  `goodall_note_prose` in the metadata says it was left out on purpose.
- Event ids are made from where the thing was found, never at random, so
  exporting again gives the same ids: the database is derived data and
  must be regenerable (ADR 0003).
- Values that are the same for every transcript of the eval, such as the
  rule versions, are repeated on each one, because Scout filters
  transcripts by their own metadata columns.
- Claude Code sometimes keeps one session's transcript under two project
  folders. Every transcript is read before any is described, so that an
  entry kept in two of them is counted once, in the one first by path
  (human-action rule 0b, `is_counted_in_another_transcript`). What the other
  file keeps of it is in `ScoutAdditions.kept_elsewhere`, so that
  goodall.export.scout_import_folder can leave the same lines out of what
  Scout's importer reads, and goodall's counts and Scout's transcripts agree.
- A session whose words were given to an agent (ADR 0048) gets a note in
  place of those words (goodall.export.scout_given_words). The noted lines
  are in `ScoutAdditions.given_words`, for the folder Scout's importer
  reads, and the same note goes in the info event of each human action
  whose prompt was given, whose `data` would otherwise hold the prompt's
  words, read from the raw copy.
- A line goodall's readers cannot read (not JSON, nested too deep, or JSON
  that is not an object) holds no entry, and is named in
  `ScoutAdditions.unreadable_lines`, so that the folder Scout's importer
  reads leaves it out too. inspect_scout 0.6.2's importer stops the whole
  export on a line nested too deep or one that is not an object
  (goodall-atkb, raised upstream by the owner); it skips a line that is not
  JSON by itself, so leaving that one out changes nothing Scout makes.
"""

import hashlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePath
from typing import Any, Literal

from goodall.attribution.actor_labels import ACTOR_LABEL_RULES_VERSION, label_transcript
from goodall.attribution.human_actions import (
    RULES_VERSION as HUMAN_ACTION_RULES_VERSION,
)
from goodall.attribution.human_actions import (
    Interruption,
    ParseResult,
    PermissionPromptDismissal,
    PlanApproval,
    QuestionAnswer,
    ToolCallApproval,
    ToolCallRejection,
    first_transcript_of_each_entry,
    is_counted_in_another_transcript,
    parse_human_actions,
)
from goodall.attribution.human_activity import (
    HumanAction,
    MergedInterruption,
    category_of,
    merge_repeated_interruptions,
)
from goodall.attribution.session_words import PERSONS_PROMPT_KINDS, SLASH_COMMAND
from goodall.attribution.timeline_records import account_mode_of
from goodall.attribution.transcript_lines import NESTED_TOO_DEEP, NOT_AN_OBJECT, NOT_JSON
from goodall.capture import records
from goodall.capture.claude_family import TRANSCRIPTS_FOLDER_NAME
from goodall.core.terminal import Failure
from goodall.export.analysis_layer_reading import AnalysisLayersReading, read_analysis_layers
from goodall.export.scout_given_words import NotedLines, noted_transcripts
from goodall.export.sessions_given import SessionGiven

# Raise this whenever the mapping below changes (which record becomes which
# event, or which metadata key means what), so a database says which mapping
# made it.
EXPORT_RULES_VERSION = "10"

# What `goodall_note_prose` says on every note's event: its prose is not in
# the export (ADR 0031). A redaction policy may later add other values.
NOTE_PROSE_LEFT_OUT = "left_out"

# The transcript that holds goodall's records with no recorded work block.
OUTSIDE_WORK_BLOCKS_TRANSCRIPT_ID = "goodall-outside-work-blocks"
WORK_BLOCK_TRANSCRIPT_PREFIX = "goodall-work-block-"

# Inspect's name for whoever made an approval decision. Inspect's own human
# approver is called "human" too.
HUMAN_APPROVER = "human"

# Inspect's InterruptEvent has no value for "the person pressed Escape in
# Claude Code". `user_cancel`, a client canceling a running turn, is the
# nearest one.
PERSON_INTERRUPTED = "user_cancel"

EventType = Literal["approval", "info", "input", "interrupt"]

# The human actions whose words session words gives (its rules 1 and 1a),
# and the fields of their `data` that hold those words: a prompt's text, a
# slash command's arguments. A given one's words are replaced by the note.
NOTED_ACTION_KINDS = (*PERSONS_PROMPT_KINDS, SLASH_COMMAND)
NOTED_ACTION_FIELDS = ("text", "arguments")


class TranscriptUnreadable(Exception):
    """A copied transcript could not be read, so the export cannot be built from all of them.

    `reading_error` is the OSError that stopped the reading; its filename
    names the transcript. Raised by gather_additions, and turned into a
    failure by goodall.export.scout_export.
    """

    def __init__(self, reading_error: OSError) -> None:
        super().__init__(str(reading_error))
        self.reading_error = reading_error


@dataclass(frozen=True)
class AddedEvent:
    """One event goodall adds to the database, as plain values in Inspect's words.

    `fields` holds the Inspect event's own fields (for an approval:
    `decision`, `approver`, `explanation`; for an info event: `source` and
    `data`; and so on). An approval's `call` is not here: goodall.export.scout_database
    fills it from Scout's tool event with id `tool_call_id`, and falls back to
    `tool_name` with no arguments when there is none. `timestamp` is None when
    the raw record gave no readable time; the event then goes at the start.
    """

    event_type: EventType
    uuid: str
    timestamp: datetime | None
    fields: dict[str, Any]
    metadata: dict[str, Any]
    tool_call_id: str | None = None
    tool_name: str | None = None


@dataclass
class GoodallTranscript:
    """A transcript of goodall's own records: one work block, or the records outside any."""

    transcript_id: str
    date: datetime | None
    metadata: dict[str, Any]
    events: list[AddedEvent]


@dataclass
class ClaudeSessionAdditions:
    """What goodall adds to the Scout transcript of one Claude session.

    `human_action_events` come from the session's own transcript files.
    `work_blocks` are the ids of the work blocks whose records list the session.
    """

    session_id: str
    metadata: dict[str, Any]
    human_action_events: list[AddedEvent]
    work_blocks: list[str]


@dataclass(frozen=True)
class KeptElsewhere:
    """The lines of one copied transcript whose entries another transcript keeps (human-action rule 0b).

    `line_numbers` are the lines, counted as goodall's parsers count them,
    whose entry a transcript first by path also holds. `whole_file` is true
    when that is every entry the file counts: the file then gives the export
    nothing at all, not even its lines that hold no entry of their own.
    """

    line_numbers: frozenset[int]
    whole_file: bool

    def leaves_out(self, line_number: int) -> bool:
        """Whether the export leaves this line of the file out."""
        return self.whole_file or line_number in self.line_numbers


@dataclass
class ScoutAdditions:
    """Everything this module gathered, ready for goodall.export.scout_database.

    `record_counts` counts the records that could be read, by kind.
    `kept_elsewhere` names, by path, each copied transcript holding entries
    that a transcript first by path keeps, and which lines those are; a
    transcript with none is not in it.
    `given_words` names, by path, each copied transcript with lines that
    get the note in place of words given to an agent, and those lines.
    `unreadable_lines` names, by path, each copied transcript with lines
    goodall cannot read, and those lines' numbers.
    `analysis_layers` are the factual analysis layers the export carries,
    and the ones it leaves out (goodall.export.analysis_layer_reading).
    `warnings` name every record or transcript that could not be read; the
    export goes on without it and says so.
    """

    claude_sessions: dict[str, ClaudeSessionAdditions]
    work_block_transcripts: list[GoodallTranscript]
    outside_work_blocks: GoodallTranscript
    record_counts: dict[str, int]
    rules_versions: dict[str, str]
    kept_elsewhere: dict[Path, KeptElsewhere] = field(default_factory=dict)
    given_words: dict[Path, NotedLines] = field(default_factory=dict)
    unreadable_lines: dict[Path, frozenset[int]] = field(default_factory=dict)
    analysis_layers: AnalysisLayersReading = field(default_factory=AnalysisLayersReading)
    warnings: list[Failure] = field(default_factory=list)


def rules_versions() -> dict[str, str]:
    """The version of every set of rules that decides what goes into the database."""
    return {
        "actor_labels": ACTOR_LABEL_RULES_VERSION,
        "human_actions": HUMAN_ACTION_RULES_VERSION,
        "export": EXPORT_RULES_VERSION,
    }


def gather_additions(
    record_repo: Path, log_directory: Path, eval_name: str, sessions_given: Sequence[SessionGiven] = ()
) -> ScoutAdditions:
    """Read goodall's records and derive human actions and labels, for the Scout export.

    This is the module's entry point. It reads the record repo's record
    folders, the transcript files under `<log directory>/transcripts` and
    the analysis layers' databases in `analyses/`; nothing else in the
    log directory, so earlier copies in `superseded-transcripts/` never
    count twice. `sessions_given` is the record of sessions whose words
    were given to an agent (goodall.export.sessions_given), which the
    caller reads and refuses to go on without. It writes nothing.

    Raises TranscriptUnreadable when a copied transcript cannot be read:
    going on without it would export a session in part, and could carry
    words that were given to an agent.
    """
    warnings: list[Failure] = []
    work_blocks = read_records(record_repo, records.WORK_BLOCKS_FOLDER, "*.json", records.parse_work_block_record)
    fixes = read_records(record_repo, records.WORK_BLOCK_FIXES_FOLDER, "*.json", records.parse_work_block_fix)
    notes: list[records.Note] = []
    for folder_name in records.NOTE_FOLDERS:
        notes_in_folder = read_records(record_repo, folder_name, "*.md", records.parse_note)
        notes.extend(notes_in_folder.records)
        warnings.extend(notes_in_folder.warnings)
    warnings.extend(work_blocks.warnings)
    warnings.extend(fixes.warnings)
    workstreams = records.effective_workstreams(work_blocks.records, fixes.records)
    versions = rules_versions()

    work_blocks_by_session: dict[str, list[records.WorkBlockRecord]] = {}
    for work_block in work_blocks.records:
        for session_id in work_block.claude_session_ids:
            work_blocks_by_session.setdefault(session_id, []).append(work_block)

    # Every transcript is read before any session is described, so that an
    # entry kept in two of them is counted in one (human-action rule 0b).
    transcripts_folder = log_directory / TRANSCRIPTS_FOLDER_NAME
    session_files_by_id: dict[str, list[Path]] = {}
    parse_results: dict[Path, ParseResult] = {}
    try:
        for session_file in main_session_files(transcripts_folder):
            session_files_by_id.setdefault(session_file.stem, []).append(session_file)
            for transcript_file in [session_file, *subagent_files(session_file)]:
                parse_results[transcript_file] = parse_human_actions(transcript_file)
        given_words = noted_transcripts(transcripts_folder, sessions_given)
    except OSError as reading_error:
        raise TranscriptUnreadable(reading_error) from reading_error
    kept_elsewhere = entries_kept_elsewhere(parse_results)

    claude_sessions: dict[str, ClaudeSessionAdditions] = {}
    for session_id, session_files in session_files_by_id.items():
        sessions_work_blocks = work_blocks_by_session.get(session_id, [])
        claude_sessions[session_id] = session_additions(
            session_id,
            SessionTranscripts(session_files, parse_results, kept_elsewhere, given_words),
            log_directory,
            eval_name,
            sessions_work_blocks,
            workstreams,
            versions,
        )

    work_block_ids = set()
    for work_block in work_blocks.records:
        work_block_ids.add(work_block.id)
    work_block_transcripts = []
    for work_block in sorted(work_blocks.records, key=lambda record: (record.started_at, record.id)):
        block_notes = []
        for note in notes:
            if note.work_block_id == work_block.id:
                block_notes.append(note)
        work_block_transcripts.append(
            work_block_transcript(work_block, workstreams[work_block.id], block_notes, eval_name, versions)
        )

    outside_notes = []
    for note in notes:
        if note.work_block_id not in work_block_ids:
            outside_notes.append(note)
    outside = outside_work_blocks_transcript(outside_notes, eval_name, versions)
    analysis_layers = read_analysis_layers(log_directory)
    warnings.extend(analysis_layers.warnings)

    return ScoutAdditions(
        claude_sessions=claude_sessions,
        work_block_transcripts=work_block_transcripts,
        outside_work_blocks=outside,
        record_counts={
            "work_blocks": len(work_blocks.records),
            "notes": len(notes),
        },
        rules_versions=versions,
        kept_elsewhere=kept_elsewhere,
        given_words=given_words,
        unreadable_lines=lines_goodall_cannot_read(parse_results),
        analysis_layers=analysis_layers,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Reading goodall's records
# ---------------------------------------------------------------------------


@dataclass
class RecordReading[RecordType]:
    """The records of one kind that could be read, and a warning for each file that could not."""

    records: list[RecordType]
    warnings: list[Failure]


def read_records[RecordType](
    record_repo: Path,
    folder_name: str,
    pattern: str,
    parse: Callable[[str], records.ParseResult[RecordType]],
) -> RecordReading[RecordType]:
    """Read every record file in one folder of the record repo, oldest name first.

    `parse` is one of the `records.parse_...` functions. A file that cannot
    be read, or that does not parse into a record, is left out with a
    warning naming it; problems that still let a record be built (an unknown
    key, say) are not the export's business, and `goodall doctor` reports them.

    A deleted work block (`goodall delete`) sits in `work-blocks/` in place
    of the record it replaced. It holds nothing to export, so it is passed
    over without a warning.
    """
    reading: RecordReading[RecordType] = RecordReading(records=[], warnings=[])
    folder = record_repo / folder_name
    if not folder.is_dir():
        return reading
    for record_file in sorted(folder.glob(pattern)):
        try:
            text = record_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reading.warnings.append(record_unreadable_warning(record_repo, record_file))
            continue
        if pattern == "*.json" and records.json_record_type(text) == records.DELETED_WORK_BLOCK_RECORD_TYPE:
            continue
        parse_result = parse(text)
        if parse_result.record is None:
            reading.warnings.append(record_unreadable_warning(record_repo, record_file))
            continue
        reading.records.append(parse_result.record)
    return reading


def record_unreadable_warning(record_repo: Path, record_file: Path) -> Failure:
    """The warning for a record file the export had to leave out. It names the file, never its content."""
    relative_path = record_file.relative_to(record_repo)
    return Failure(
        kind="record_unreadable",
        what_happened=f"The record {relative_path} in the record repo could not be read, so it is not in the export.",
        why="The file is not in the shape goodall writes, or this macOS user account cannot read it.",
        what_to_do_next=(
            "Run goodall doctor to see what is wrong with it. Once it is fixed, run goodall export scout again: "
            "the database is rebuilt from the records each time."
        ),
    )


# ---------------------------------------------------------------------------
# Claude sessions: human actions, actor labels and metadata
# ---------------------------------------------------------------------------


def main_session_files(transcripts_folder: Path) -> list[Path]:
    """Return every Claude session's own transcript, `<project folder>/<session id>.jsonl`, in name order.

    Subagent transcripts sit inside the session's own folder and are read
    with their session (see `subagent_files`), not as sessions of their own.
    One session may have a file in more than one project folder.
    """
    if not transcripts_folder.is_dir():
        return []
    return sorted(transcripts_folder.glob("*/*.jsonl"))


def subagent_files(session_file: Path) -> list[Path]:
    """Return the transcripts of a Claude session's subagents, from `<session id>/subagents/`."""
    subagents_folder = session_file.parent / session_file.stem / "subagents"
    if not subagents_folder.is_dir():
        return []
    return sorted(subagents_folder.glob("*.jsonl"))


def lines_goodall_cannot_read(parse_results: dict[Path, ParseResult]) -> dict[Path, frozenset[int]]:
    """Say, for each transcript with any, which of its lines goodall's readers cannot read.

    goodall.attribution.transcript_lines gives each such line one of three
    reasons, and human_actions reports it as an unfamiliar entry with that
    reason; an entry that is unfamiliar for any other reason was read, and
    is not one of these.
    """
    unreadable_reasons = {NOT_JSON, NESTED_TOO_DEEP, NOT_AN_OBJECT}
    unreadable_lines: dict[Path, frozenset[int]] = {}
    for transcript_file, parse_result in parse_results.items():
        line_numbers = set()
        for unfamiliar_entry in parse_result.unfamiliar_entries:
            if unfamiliar_entry.reason in unreadable_reasons:
                line_numbers.add(unfamiliar_entry.line_number)
        if line_numbers:
            unreadable_lines[transcript_file] = frozenset(line_numbers)
    return unreadable_lines


def entries_kept_elsewhere(parse_results: dict[Path, ParseResult]) -> dict[Path, KeptElsewhere]:
    """Say, for each transcript, which of its lines hold an entry a transcript first by path keeps.

    `parse_results` holds every transcript the export reads, main and
    subagent alike, by path. The choice of transcript is human-action rule
    0b's (`first_transcript_of_each_entry`, `is_counted_in_another_transcript`),
    the same one the timeline makes.
    """
    counted_entries = []
    for transcript_file, parse_result in parse_results.items():
        counted_entries.append((transcript_file, parse_result.counted_entries_by_line.values()))
    first_transcript_by_entry = first_transcript_of_each_entry(counted_entries)

    kept_elsewhere: dict[Path, KeptElsewhere] = {}
    for transcript_file, parse_result in parse_results.items():
        line_numbers = set()
        for line_number, entry_identity in parse_result.counted_entries_by_line.items():
            if is_counted_in_another_transcript(entry_identity, transcript_file, first_transcript_by_entry):
                line_numbers.add(line_number)
        if line_numbers:
            whole_file = len(line_numbers) == len(parse_result.counted_entries_by_line)
            kept_elsewhere[transcript_file] = KeptElsewhere(frozenset(line_numbers), whole_file)
    return kept_elsewhere


@dataclass
class SessionTranscripts:
    """One Claude session's own transcript files, one per project folder that keeps it, and what was read from them.

    `parse_results`, `kept_elsewhere` and `given_words` cover every
    transcript the export reads, by path; `session_files` are this
    session's own.
    """

    session_files: list[Path]
    parse_results: dict[Path, ParseResult]
    kept_elsewhere: dict[Path, KeptElsewhere]
    given_words: dict[Path, NotedLines] = field(default_factory=dict)

    def leaves_out(self, transcript_file: Path, line_number: int) -> bool:
        """Whether a line of one of the transcripts is counted in another transcript instead."""
        kept = self.kept_elsewhere.get(transcript_file)
        return kept is not None and kept.leaves_out(line_number)

    def note_for(self, action: HumanAction) -> str | None:
        """The note in place of a prompt's words, from the line the action was read from; None when not given."""
        if action.kind not in NOTED_ACTION_KINDS:
            return None
        transcript_file = getattr(action, "transcript_path", None)
        line_number = getattr(action, "line_number", None)
        if not isinstance(transcript_file, Path) or not isinstance(line_number, int):
            return None
        noted = self.given_words.get(transcript_file)
        if noted is None:
            return None
        return noted.noted_prompts.get(line_number)


def session_additions(
    session_id: str,
    transcripts: SessionTranscripts,
    log_directory: Path,
    eval_name: str,
    work_blocks: list[records.WorkBlockRecord],
    workstreams: dict[str, str],
    versions: dict[str, str],
) -> ClaudeSessionAdditions:
    """Gather what goodall adds to one Claude session's Scout transcripts.

    Human actions are read from the session's transcripts and its subagents'
    together, so an interruption written in both counts once
    (`merge_repeated_interruptions`). Actor labels are counted for the
    session's own transcripts only, which is what Scout's transcripts show
    as their messages. A line whose entry another transcript keeps is
    counted there, not here (`SessionTranscripts.leaves_out`), so a session
    kept under two project folders is counted once.
    """
    actions: list[HumanAction] = []
    unfamiliar_entries = 0
    for session_file in transcripts.session_files:
        for transcript_file in [session_file, *subagent_files(session_file)]:
            parse_result = transcripts.parse_results[transcript_file]
            for transcript_action in parse_result.actions:
                if not transcripts.leaves_out(transcript_file, transcript_action.line_number):
                    actions.append(transcript_action)
            for unfamiliar_entry in parse_result.unfamiliar_entries:
                if not transcripts.leaves_out(transcript_file, unfamiliar_entry.line_number):
                    unfamiliar_entries += 1
    actions = merge_repeated_interruptions(actions)

    human_action_events = []
    actions_by_kind: dict[str, int] = {}
    refused_prompts = 0
    for action in actions:
        human_action_events.append(event_for_human_action(action, log_directory, transcripts.note_for(action)))
        actions_by_kind[action.kind] = actions_by_kind.get(action.kind, 0) + 1
        if action.kind == "blocked_prompt":
            refused_prompts += 1

    entries_by_label = {"human": 0, "ai": 0, "harness": 0}
    unlabeled_entries = 0
    for session_file in transcripts.session_files:
        labeled = label_transcript(session_file)
        for label in labeled.labels:
            if not transcripts.leaves_out(session_file, label.line_number):
                entries_by_label[label.actor_label] += 1
        for unmatched in labeled.unmatched:
            if not transcripts.leaves_out(session_file, unmatched.line_number):
                unlabeled_entries += 1

    work_block_ids = []
    session_workstreams: list[str] = []
    contributor_ids: list[str] = []
    account_modes: list[str] = []
    for work_block in work_blocks:
        work_block_ids.append(work_block.id)
        add_once(session_workstreams, workstreams[work_block.id])
        add_once(contributor_ids, work_block.contributor_id)
        account_mode = account_mode_of(work_block)
        if account_mode is not None:
            add_once(account_modes, account_mode)

    metadata: dict[str, Any] = {
        "goodall_eval": eval_name,
        "goodall_transcript_kind": "claude_code",
        "goodall_claude_session_id": session_id,
    }
    metadata.update(work_block_metadata(work_block_ids, session_workstreams, contributor_ids, account_modes))
    metadata.update(
        {
            "goodall_human_entries": entries_by_label["human"],
            "goodall_ai_entries": entries_by_label["ai"],
            "goodall_harness_entries": entries_by_label["harness"],
            "goodall_unlabeled_entries": unlabeled_entries,
            "goodall_human_actions": len(actions),
            "goodall_human_actions_by_kind": actions_by_kind,
            "goodall_refused_prompts": refused_prompts,
            "goodall_unfamiliar_entries": unfamiliar_entries,
        }
    )
    metadata.update(version_metadata(versions))
    return ClaudeSessionAdditions(
        session_id=session_id,
        metadata=metadata,
        human_action_events=human_action_events,
        work_blocks=work_block_ids,
    )


def work_block_metadata(
    work_block_ids: list[str], workstreams: list[str], contributor_ids: list[str], account_modes: list[str]
) -> dict[str, Any]:
    """The metadata saying which work blocks a transcript belongs to.

    `goodall_work_block_id` is the one work block when there is exactly one, and
    None otherwise, so that the everyday filter is a plain comparison. The
    lists hold every one, for a Claude session resumed in a later work block.
    Workstream, contributor and account mode follow the same pattern.
    """
    return {
        "goodall_work_block_id": only_value(work_block_ids),
        "goodall_work_block_ids": work_block_ids,
        "goodall_workstream": only_value(workstreams),
        "goodall_workstreams": workstreams,
        "goodall_contributor_id": only_value(contributor_ids),
        "goodall_contributor_ids": contributor_ids,
        "goodall_account_mode": only_value(account_modes),
        "goodall_account_modes": account_modes,
    }


def known_account_modes(work_block: records.WorkBlockRecord) -> list[str]:
    """The work block's account mode as a list of one, or none when its record holds a value off the list.

    The record itself is left as it was: its event's data still shows what
    the file says.
    """
    account_mode = account_mode_of(work_block)
    if account_mode is None:
        return []
    return [account_mode]


def version_metadata(versions: dict[str, str]) -> dict[str, Any]:
    """The rule versions, as metadata, so a database says which rules made it."""
    return {
        "goodall_actor_label_rules_version": versions["actor_labels"],
        "goodall_human_action_rules_version": versions["human_actions"],
        "goodall_export_rules_version": versions["export"],
    }


def only_value(values: list[str]) -> str | None:
    """The single value in `values`, or None when there are none or several."""
    if len(values) == 1:
        return values[0]
    return None


def add_once(values: list[str], value: str) -> None:
    """Append `value` unless it is already there, keeping first-seen order."""
    if value not in values:
        values.append(value)


# ---------------------------------------------------------------------------
# Human actions as events
# ---------------------------------------------------------------------------


def event_for_human_action(action: HumanAction, log_directory: Path, note: str | None = None) -> AddedEvent:
    """Describe one human action as the Inspect event it most nearly is.

    Approvals and refusals of a tool call are approval events, an answer to
    the agent's question is an input event, an interruption is an interrupt
    event, and every other kind is an info event carrying the action's own
    fields. `note` is the note in place of the prompt's words when they
    were given to an agent (goodall.export.scout_given_words); it then
    takes the place of the words in the event's `data` too.
    """
    place = place_of(action, log_directory)
    metadata = {
        "goodall_actor_label": "human",
        "goodall_kind": action.kind,
        "goodall_category": category_of(action.kind),
        "goodall_rule": action.rule,
        "goodall_source": action.source,
        "goodall_transcript_file": place.transcript_file,
        "goodall_line_number": place.line_number,
    }
    uuid = stable_id("human-action", place.transcript_file, str(place.line_number), action.kind)
    timestamp = parse_timestamp(action.timestamp)

    if isinstance(action, ToolCallApproval | PlanApproval | ToolCallRejection | PermissionPromptDismissal):
        explanation = None
        if isinstance(action, ToolCallRejection):
            explanation = action.feedback
        tool_name = None
        if not isinstance(action, PlanApproval):
            tool_name = action.tool_name
        return AddedEvent(
            event_type="approval",
            uuid=uuid,
            timestamp=timestamp,
            fields={"decision": action.decision, "approver": HUMAN_APPROVER, "explanation": explanation},
            metadata=metadata,
            tool_call_id=action.tool_call_id,
            tool_name=tool_name,
        )
    if isinstance(action, QuestionAnswer):
        answer_text = "\n".join(action.answers)
        return AddedEvent(
            event_type="input",
            uuid=uuid,
            timestamp=timestamp,
            fields={"input": answer_text, "input_ansi": answer_text, "outcome": "accepted"},
            metadata=metadata,
        )
    if isinstance(action, Interruption | MergedInterruption):
        interrupted = action.stands_for[0].interrupted if isinstance(action, MergedInterruption) else action.interrupted
        return AddedEvent(
            event_type="interrupt",
            uuid=uuid,
            timestamp=timestamp,
            fields={
                "source": PERSON_INTERRUPTED,
                "interrupted": interrupted,
                "interrupted_tool_call_id": action.interrupted_tool_call_id,
            },
            metadata=metadata,
        )
    data = plain_fields(action)
    if note is not None and action.kind in NOTED_ACTION_KINDS:
        for field_name in NOTED_ACTION_FIELDS:
            if isinstance(data.get(field_name), str):
                data[field_name] = note
    return AddedEvent(
        event_type="info",
        uuid=uuid,
        timestamp=timestamp,
        fields={"source": "goodall.human_action", "data": data},
        metadata=metadata,
    )


@dataclass(frozen=True)
class ActionPlace:
    """Where an action was found: its transcript, relative to the log directory, and line."""

    transcript_file: str | None
    line_number: int | None


def place_of(action: HumanAction, log_directory: Path) -> ActionPlace:
    """Say where an action was found. A merged interruption is placed where its first original was."""
    if isinstance(action, MergedInterruption):
        action = action.stands_for[0]
    transcript_path = getattr(action, "transcript_path", None)
    line_number = getattr(action, "line_number", None)
    transcript_file = None
    if isinstance(transcript_path, Path):
        try:
            transcript_file = transcript_path.relative_to(log_directory).as_posix()
        except ValueError:
            transcript_file = transcript_path.name
    return ActionPlace(transcript_file=transcript_file, line_number=line_number)


# ---------------------------------------------------------------------------
# goodall's records as events and transcripts
# ---------------------------------------------------------------------------


def event_for_work_block(work_block: records.WorkBlockRecord, workstream: str) -> AddedEvent:
    """Describe a work block record as an info event at its start. goodall wrote it, so its label is harness.

    The record's machine facts are left out: the owner decided on
    2026-11-17 that a work block's hostname never leaves the Mac before
    release, and the Mac's macOS, goodall and Claude Code versions go with
    it, since no analysis needs them from here (export rules version 10).
    """
    data = plain_fields(work_block)
    del data["machine"]
    data["effective_workstream"] = workstream
    return AddedEvent(
        event_type="info",
        uuid=stable_id("record", work_block.id),
        timestamp=work_block.started_at,
        fields={"source": "goodall.work_block", "data": data},
        metadata={
            "goodall_actor_label": "harness",
            "goodall_record_type": records.WORK_BLOCK_RECORD_TYPE,
            "goodall_record_id": work_block.id,
        },
    )


def event_for_note(note: records.Note) -> AddedEvent:
    """Describe a note as an info event at the moment it is about. A person wrote it.

    Not an approval event, even for a note read from an intervention, which
    has a `decision`: an approval event needs the tool call that was
    decided, and a note names none. `goodall_upgraded_from` says which kind
    of older file a note was read from, or is None for a note written as one.

    The note's prose, its `body`, is left out (ADR 0031; the module
    docstring says why), and `goodall_note_prose` says so.
    """
    data = plain_fields(note)
    del data["body"]
    return AddedEvent(
        event_type="info",
        uuid=stable_id("record", note.id),
        timestamp=note.occurred_at,
        fields={"source": "goodall.note", "data": data},
        metadata={
            "goodall_actor_label": "human",
            "goodall_record_type": records.NOTE_RECORD_TYPE,
            "goodall_record_id": note.id,
            "goodall_upgraded_from": note.upgraded_from,
            "goodall_note_prose": NOTE_PROSE_LEFT_OUT,
        },
    )


def work_block_transcript(
    work_block: records.WorkBlockRecord,
    workstream: str,
    notes: list[records.Note],
    eval_name: str,
    versions: dict[str, str],
) -> GoodallTranscript:
    """Build the transcript of one work block's own records, in time order."""
    events = [event_for_work_block(work_block, workstream)]
    for note in notes:
        events.append(event_for_note(note))
    metadata: dict[str, Any] = {
        "goodall_eval": eval_name,
        "goodall_transcript_kind": "work_block",
        "goodall_claude_session_id": None,
    }
    metadata.update(
        work_block_metadata([work_block.id], [workstream], [work_block.contributor_id], known_account_modes(work_block))
    )
    metadata.update(
        {
            "goodall_started_at": format_timestamp(work_block.started_at),
            "goodall_ended_at": format_timestamp(work_block.ended_at),
            "goodall_end_state": work_block.end_state,
            "goodall_claude_session_ids": list(work_block.claude_session_ids),
            "goodall_notes": len(notes),
        }
    )
    metadata.update(version_metadata(versions))
    return GoodallTranscript(
        transcript_id=WORK_BLOCK_TRANSCRIPT_PREFIX + work_block.id,
        date=work_block.started_at,
        metadata=metadata,
        events=in_time_order(events),
    )


def outside_work_blocks_transcript(
    notes: list[records.Note], eval_name: str, versions: dict[str, str]
) -> GoodallTranscript:
    """Build the transcript for notes with no recorded work block.

    That is a note about a moment when no work block was active, or naming
    one whose record is not in the record repo yet (a work block still
    running). goodall.export.scout_database adds prompts refused while no work block
    was active, from Claude sessions Scout made no transcript of.
    """
    events = []
    contributor_ids: list[str] = []
    for note in notes:
        events.append(event_for_note(note))
        add_once(contributor_ids, note.contributor_id)
    metadata: dict[str, Any] = {
        "goodall_eval": eval_name,
        "goodall_transcript_kind": "outside_work_blocks",
        "goodall_claude_session_id": None,
    }
    metadata.update(work_block_metadata([], [], contributor_ids, []))
    metadata["goodall_notes"] = len(notes)
    metadata.update(version_metadata(versions))
    return GoodallTranscript(
        transcript_id=OUTSIDE_WORK_BLOCKS_TRANSCRIPT_ID,
        date=None,
        metadata=metadata,
        events=in_time_order(events),
    )


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def in_time_order(events: Iterable[AddedEvent]) -> list[AddedEvent]:
    """Sort events oldest first; an event with no time goes first, and ties keep their order."""
    oldest_possible = datetime.min.replace(tzinfo=UTC)
    return sorted(events, key=lambda event: event.timestamp or oldest_possible)


def stable_id(*parts: str | None) -> str:
    """An event id made from where the thing was found, so exporting again gives the same id."""
    joined = "\x1f".join(part or "" for part in parts)
    return "goodall-" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:24]


def parse_timestamp(text: str | None) -> datetime | None:
    """Read a timestamp as Claude Code writes it, in UTC; None when it is missing or unreadable."""
    if text is None:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def format_timestamp(moment: datetime | None) -> str | None:
    """Write a record's timestamp as records do: UTC, whole seconds, with a Z."""
    if moment is None:
        return None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def plain_fields(record: Any) -> dict[str, Any]:
    """Turn a record or action into a dictionary of JSON values, for an info event's `data`.

    A transcript path is left out, because it says where a copy was read
    from on this Mac, and `goodall_transcript_file` in the metadata already
    says where in the log directory it was found.
    """
    data: dict[str, Any] = {}
    for record_field in fields(record):
        if record_field.name == "transcript_path":
            continue
        data[record_field.name] = plain_value(getattr(record, record_field.name))
    return data


def plain_value(value: Any) -> Any:
    """Turn one field's value into a JSON value: times as record timestamps, records as dictionaries."""
    if isinstance(value, datetime):
        return format_timestamp(value)
    if isinstance(value, PurePath):
        return value.as_posix()
    if is_dataclass(value) and not isinstance(value, type):
        return plain_fields(value)
    if isinstance(value, tuple | list):
        items = []
        for item in value:
            items.append(plain_value(item))
        return items
    if isinstance(value, dict):
        plain_dictionary = {}
        for key, item in value.items():
            plain_dictionary[str(key)] = plain_value(item)
        return plain_dictionary
    return value

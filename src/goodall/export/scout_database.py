"""Build the Inspect Scout database: Scout's own import, plus what only goodall knows.

The one goodall module that imports inspect-ai and inspect-scout, the
optional `scout` extra (AGENTS.md invariant 8). goodall.export.scout_export imports
it only when `goodall export scout` runs, and tells the person how to install
the extra when the import fails, so nothing else in goodall needs the extra.

Design decisions a reader would otherwise reverse-engineer:

- Scout's `claude_code` importer is called through its Python API, in this
  process, not by running the `scout import` command through the runner.
  Scout's database never overwrites a transcript it already holds, so
  goodall's additions have to be in each transcript before it is written;
  calling the importer directly hands goodall each transcript on its way to
  the database. It also starts no program, so the runner gateway (ADR 0011)
  has nothing to run. goodall does not convert transcripts itself.
- The importer is always given `<log directory>/transcripts`, or a folder
  made from it (goodall.export.scout_import_folder) when one session's
  transcript is kept under two project folders: then the lines whose entry
  the transcript first by path keeps are left out of the other (human-action
  rule 0b). That folder holds transcript text, so it is made in the
  account's own temporary folder (mode 700 on macOS), never in or beside
  the export: a process killed before deleting it leaves the text where only
  this account can read it, not beside an export the person may share, and
  beside a redacted export as unredacted text. The same folder is made
  when a session whose words were given to an agent reaches the export:
  its copy there holds a note in place of those words (ADR 0048,
  goodall.export.scout_given_words), before redaction, so the plain and
  the redacted database both carry it. Given no path the importer
  would read the person's own Claude Code folder
  in their home folder. `superseded-transcripts/` sits beside it and is
  never read (ADR 0015).
- Each Scout transcript's `source_uri` names the raw copy it was made from,
  even when the importer read a folder made from them, and transcripts are
  taken in path order. A copy that still holds entries of its own becomes a
  transcript of its own, but Scout names a transcript for its session
  alone, so its id gets `-in-<project folder>`: the database keeps only the
  first transcript of any one id.
- Every Scout transcript is held in memory until all are read, because a
  human action is placed in the part of its Claude session it happened in,
  and a session split by /clear arrives as several transcripts. An eval's
  sessions are expected to fit; a very large eval would need this to stream.
- A redacted database (`goodall export scout --redact`) is the same
  transcripts passed through a `Redactor` (goodall.export.redaction) as the
  very last step before they are written, after goodall's own events and
  metadata are in. Everything that is written has then been through the
  rules, whichever part of this module made it. A transcript is turned
  into plain dictionaries and lists for that, and read back by Inspect's
  own validation, so a redaction that broke a transcript's shape fails the
  export and writes nothing.
- Added events go where they happened: an approval just before the tool
  event it decided, in the same span; anything else before the first event
  that happened later. Each takes `working_start` from its neighbor,
  because Scout's own values for imported transcripts count from no fixed
  moment.
"""

import asyncio
import functools
import tempfile
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import inspect_ai
import inspect_scout
from inspect_ai.event import ApprovalEvent, Event, InfoEvent, InputEvent, InterruptEvent, ToolEvent
from inspect_ai.tool import ToolCall
from inspect_scout import Transcript, transcripts_db
from inspect_scout.sources import claude_code

from goodall.export.redaction import REDACTION_POLICY_VERSION, RedactionBrokeATranscript, Redactor
from goodall.export.scout_additions import (
    WORK_BLOCK_TRANSCRIPT_PREFIX,
    AddedEvent,
    ClaudeSessionAdditions,
    GoodallTranscript,
    ScoutAdditions,
    in_time_order,
)
from goodall.export.scout_import_folder import write_import_folder

# The source type of goodall's own transcripts, beside Scout's "claude_code".
GOODALL_SOURCE_TYPE = "goodall"

# The metadata key that says which redaction policy a transcript went
# through. A transcript without it is unredacted.
REDACTION_POLICY_VERSION_KEY = "goodall_redaction_policy_version"

# The folder Scout's importer reads when lines have to be left out. It is
# made in the account's own temporary folder, never beside the export, and
# deleted before the database is written.
IMPORT_FOLDER_NAME = "goodall-import-transcripts"

# The metadata key that counts the blocks of words in a transcript's raw
# copy that the note took the place of, because they were given to an agent.
GIVEN_WORDS_NOTED_KEY = "goodall_given_words_noted"

# The time given to an event when neither it nor its transcript has one.
NO_TIME = datetime.fromtimestamp(0, UTC)


@dataclass
class DatabaseSummary:
    """What went into the database, counted for the person who asked for it."""

    claude_code_transcripts: int = 0
    work_block_transcripts: int = 0
    outside_work_blocks_transcripts: int = 0
    events_added: dict[str, int] = field(default_factory=lambda: {"approval": 0, "info": 0, "input": 0, "interrupt": 0})


def package_versions() -> dict[str, str]:
    """The versions of the Inspect packages that built the database."""
    return {"inspect_ai": inspect_ai.__version__, "inspect_scout": inspect_scout.__version__}


def build_database(
    transcripts_folder: Path, database_folder: Path, additions: ScoutAdditions, redactor: Redactor | None = None
) -> DatabaseSummary:
    """Write a new Scout database in `database_folder` and return what went into it.

    `database_folder` should be new and empty: Scout keeps any transcript a
    folder already holds, so writing twice would keep stale copies. With a
    `redactor`, every transcript goes through it before it is written.
    """
    return asyncio.run(build_database_async(transcripts_folder, database_folder, additions, redactor))


async def build_database_async(
    transcripts_folder: Path, database_folder: Path, additions: ScoutAdditions, redactor: Redactor | None = None
) -> DatabaseSummary:
    """The asynchronous body of `build_database`; Scout's importer and database are asynchronous."""
    summary = DatabaseSummary()
    imported = []
    if transcripts_folder.is_dir():
        with tempfile.TemporaryDirectory(prefix="goodall-scout-import-") as staging_parent:
            staging_folder = Path(staging_parent).resolve() / IMPORT_FOLDER_NAME
            import_folder = write_import_folder(
                transcripts_folder,
                additions.kept_elsewhere,
                additions.given_words,
                additions.unreadable_lines,
                staging_folder,
            )
            async for transcript in claude_code(path=str(import_folder)):
                imported.append(transcript)
        scout_transcripts = as_made_from_raw_copies(imported, import_folder, transcripts_folder)
    else:
        scout_transcripts = []

    placed_events = place_session_events(scout_transcripts, additions.claude_sessions.values())
    noted_blocks_by_raw_path: dict[str, int] = {}
    for raw_file, noted in additions.given_words.items():
        noted_blocks_by_raw_path[raw_file.relative_to(transcripts_folder.parent).as_posix()] = noted.noted_blocks
    finished: list[Transcript] = []
    for transcript in scout_transcripts:
        events_to_add = placed_events.get(transcript.transcript_id, [])
        raw_path = raw_path_of(transcript, transcripts_folder.parent)
        file_counts = additions.analysis_layers.counts_for(raw_path)
        file_counts[GIVEN_WORDS_NOTED_KEY] = noted_blocks_by_raw_path.get(raw_path, 0)
        finished.append(with_goodall_additions(transcript, additions, events_to_add, file_counts, summary))
        summary.claude_code_transcripts += 1

    unplaced_by_work_block, unplaced_outside = unplaced_session_events(scout_transcripts, additions)
    for work_block_transcript in additions.work_block_transcripts:
        extra_events = unplaced_by_work_block.get(work_block_transcript.transcript_id, [])
        finished.append(goodall_transcript(work_block_transcript, extra_events, summary))
        summary.work_block_transcripts += 1
    outside = additions.outside_work_blocks
    if outside.events or unplaced_outside:
        finished.append(goodall_transcript(outside, unplaced_outside, summary))
        summary.outside_work_blocks_transcripts += 1

    if redactor is not None:
        redacted = []
        for transcript in finished:
            redacted.append(redacted_transcript(transcript, redactor))
        finished = redacted

    database_folder.mkdir(parents=True, exist_ok=True)
    async with transcripts_db(str(database_folder)) as database:
        await database.insert(as_async(finished))
    return summary


def redacted_transcript(transcript: Transcript, redactor: Redactor) -> Transcript:
    """A copy of `transcript` with every text in it redacted, stamped with the redaction policy's version.

    The transcript is the unit that is written, so redacting it whole
    covers its messages, its events and its metadata alike, whether Scout's
    importer or goodall put them there. The format's fixed words and its
    timestamps are kept (see `fixed_words_of_the_format` and
    `timestamp_keys_of_the_format`). Raises RedactionBrokeATranscript,
    with no text of the transcript in it, if Inspect refuses the result.
    """
    as_plain_values = redactor.redact_value(
        transcript.model_dump(),
        fixed_words=fixed_words_of_the_format(),
        timestamp_keys=timestamp_keys_of_the_format(),
    )
    as_plain_values["metadata"][REDACTION_POLICY_VERSION_KEY] = REDACTION_POLICY_VERSION
    try:
        return Transcript.model_validate(as_plain_values)
    except ValueError:
        # Inspect's validation error is a ValueError. Its own message
        # quotes the values it refused, so it is not passed on.
        raise RedactionBrokeATranscript() from None


@functools.cache
def fixed_words_of_the_format() -> dict[str, set[str]]:
    """For each field of Inspect's transcript format that may hold a fixed word, the words it allows.

    A message's role, an event's kind and a content part's type are each
    one of a few words, and Inspect refuses a transcript with any other
    word there, so redaction must not change them (goodall.export.redaction
    explains why it could). The words are read from Inspect's own schema
    of a transcript, where each is a `const` or an `enum`, so a word a new
    version of Inspect adds is kept without a change here. The same key
    may be free text in another part of the format; the redactor keeps a
    value only when it is exactly one of these words.
    """
    words_by_key: dict[str, set[str]] = {}
    schema_parts: list[Any] = [Transcript.model_json_schema()]
    while schema_parts:
        part = schema_parts.pop()
        if isinstance(part, list):
            schema_parts.extend(part)
            continue
        if not isinstance(part, dict):
            continue
        properties = part.get("properties")
        if isinstance(properties, dict):
            for key, property_schema in properties.items():
                words = fixed_words_in(property_schema)
                if words:
                    words_by_key.setdefault(key, set()).update(words)
        schema_parts.extend(part.values())
    return words_by_key


@functools.cache
def timestamp_keys_of_the_format() -> set[str]:
    """The fields of Inspect's transcript format whose value is a timestamp.

    Inspect refuses a transcript whose timestamp is not one, and a term
    with digits in it, such as a year, can be found inside one
    (goodall-saby), so redaction keeps a whole timestamp under these keys.
    They are read from Inspect's own schema, where each is a string of
    format `date-time`, so one a new version of Inspect adds is kept
    without a change here.
    """
    keys: set[str] = set()
    schema_parts: list[Any] = [Transcript.model_json_schema()]
    while schema_parts:
        part = schema_parts.pop()
        if isinstance(part, list):
            schema_parts.extend(part)
            continue
        if not isinstance(part, dict):
            continue
        properties = part.get("properties")
        if isinstance(properties, dict):
            for key, property_schema in properties.items():
                if holds_a_timestamp(property_schema):
                    keys.add(key)
        schema_parts.extend(part.values())
    return keys


def holds_a_timestamp(property_schema: Any) -> bool:
    """Whether one property's schema, or one of its alternatives, is a string of format `date-time`."""
    if not isinstance(property_schema, dict):
        return False
    if property_schema.get("format") == "date-time":
        return True
    for combinator in ("anyOf", "oneOf", "allOf"):
        for alternative in property_schema.get(combinator, []):
            if holds_a_timestamp(alternative):
                return True
    return False


def fixed_words_in(property_schema: Any) -> set[str]:
    """The fixed words one property's schema allows: its `const` and `enum` texts, and those of its alternatives."""
    words: set[str] = set()
    if not isinstance(property_schema, dict):
        return words
    constant = property_schema.get("const")
    if isinstance(constant, str):
        words.add(constant)
    for allowed in property_schema.get("enum", []):
        if isinstance(allowed, str):
            words.add(allowed)
    for combinator in ("anyOf", "oneOf", "allOf"):
        for alternative in property_schema.get(combinator, []):
            words.update(fixed_words_in(alternative))
    if property_schema.get("type") == "array":
        words.update(fixed_words_in(property_schema.get("items")))
    return words


def as_made_from_raw_copies(
    imported: list[Transcript], import_folder: Path, transcripts_folder: Path
) -> list[Transcript]:
    """Point each imported transcript at the raw copy it came from, in path order, each with an id of its own.

    Scout's `source_uri` is `file://<file it read>#<transcript id>`. When
    the importer read a folder made from the raw copies, the file is
    renamed to the raw copy's path. A transcript whose id an earlier one by
    path already has is from a copy of the same session under another
    project folder, holding only entries the earlier one lacks; it gets
    `-in-<project folder>` on its id.
    """
    by_file: list[tuple[tuple[str, ...], Transcript]] = []
    for transcript in imported:
        raw_file = raw_file_of(transcript, import_folder, transcripts_folder)
        update: dict[str, Any] = {}
        if raw_file is not None and transcript.source_uri is not None:
            fragment = transcript.source_uri.partition("#")[2]
            update["source_uri"] = f"file://{raw_file}" + (f"#{fragment}" if fragment else "")
        sort_key: tuple[str, ...] = ()
        if raw_file is not None:
            sort_key = raw_file.parts
        by_file.append((sort_key, transcript.model_copy(update=update)))
    by_file.sort(key=lambda key_and_transcript: key_and_transcript[0])

    named: list[Transcript] = []
    taken_ids: set[str] = set()
    for sort_key, transcript in by_file:
        if transcript.transcript_id in taken_ids and len(sort_key) >= 2:
            copy_id = f"{transcript.transcript_id}-in-{sort_key[-2]}"
            transcript = transcript.model_copy(update={"transcript_id": copy_id})
        taken_ids.add(transcript.transcript_id)
        named.append(transcript)
    return named


def raw_file_of(transcript: Transcript, import_folder: Path, transcripts_folder: Path) -> Path | None:
    """The raw copy in `transcripts_folder` a transcript was made from, or None when its `source_uri` does not say."""
    source_uri = transcript.source_uri
    if not isinstance(source_uri, str) or not source_uri.startswith("file://"):
        return None
    read_file = Path(source_uri.removeprefix("file://").partition("#")[0])
    try:
        return transcripts_folder / read_file.relative_to(import_folder)
    except ValueError:
        return None


def raw_path_of(transcript: Transcript, log_directory: Path) -> str:
    """The raw copy a transcript was made from, relative to the log directory, as a layer's `path` column holds it.

    Empty when the transcript's `source_uri` names no file in the log
    directory; no layer's row then points into it.
    """
    source_uri = transcript.source_uri
    if not isinstance(source_uri, str) or not source_uri.startswith("file://"):
        return ""
    raw_file = Path(source_uri.removeprefix("file://").partition("#")[0])
    try:
        return raw_file.relative_to(log_directory).as_posix()
    except ValueError:
        return ""


async def as_async(transcripts: Iterable[Transcript]) -> AsyncIterator[Transcript]:
    """Hand a list to Scout's database, which reads transcripts as they arrive."""
    for transcript in transcripts:
        yield transcript


# ---------------------------------------------------------------------------
# Which Scout transcript each added event belongs in
# ---------------------------------------------------------------------------


def sessions_of(transcript: Transcript) -> list[str]:
    """The Claude session ids a Scout transcript was made from.

    Scout's importer merges the sessions of a plan and its execution into one
    transcript and lists them in `session_ids`; otherwise `source_id` is the
    one session.
    """
    session_ids = transcript.metadata.get("session_ids")
    if isinstance(session_ids, list) and session_ids:
        found = []
        for session_id in session_ids:
            found.append(str(session_id))
        return found
    if transcript.source_id is None:
        return []
    return [transcript.source_id]


def start_of(transcript: Transcript) -> datetime | None:
    """When a transcript's first event happened, or None for one with no events."""
    return start_of_events(transcript.events)


def place_session_events(
    scout_transcripts: list[Transcript], sessions: Iterable[ClaudeSessionAdditions]
) -> dict[str, list[AddedEvent]]:
    """Decide which Scout transcript each session's added events go in, by transcript id.

    A Claude session split by /clear becomes several Scout transcripts. Each
    event goes in the last part that started at or before it, or the first
    part when it came before them all (a prompt refused just before the first
    accepted one) or has no time.
    """
    parts_by_session: dict[str, list[Transcript]] = {}
    for transcript in scout_transcripts:
        for session_id in sessions_of(transcript):
            parts_by_session.setdefault(session_id, []).append(transcript)

    placed: dict[str, list[AddedEvent]] = {}
    for session in sessions:
        parts = parts_by_session.get(session.session_id, [])
        if not parts:
            continue
        timed_parts = []
        for part in parts:
            timed_parts.append((start_of(part), part))
        for event in session.human_action_events:
            chosen = parts[0]
            for part_start, part in timed_parts:
                if event.timestamp is not None and part_start is not None and part_start <= event.timestamp:
                    chosen = part
            placed.setdefault(chosen.transcript_id, []).append(event)
    return placed


def unplaced_session_events(
    scout_transcripts: list[Transcript], additions: ScoutAdditions
) -> tuple[dict[str, list[AddedEvent]], list[AddedEvent]]:
    """Find the human actions of Claude sessions Scout made no transcript of, and where they go instead.

    That is, nearly always, a session whose only prompt the prompt gate
    refused: Scout's importer skips a session with no messages. Its actions
    go in the transcript of the session's work block when its record lists
    one, and otherwise in the one for records outside work blocks.
    """
    imported_sessions = set()
    for transcript in scout_transcripts:
        imported_sessions.update(sessions_of(transcript))
    by_work_block: dict[str, list[AddedEvent]] = {}
    outside: list[AddedEvent] = []
    for session in additions.claude_sessions.values():
        if session.session_id in imported_sessions or not session.human_action_events:
            continue
        if session.work_blocks:
            transcript_id = WORK_BLOCK_TRANSCRIPT_PREFIX + session.work_blocks[0]
            by_work_block.setdefault(transcript_id, []).extend(session.human_action_events)
        else:
            outside.extend(session.human_action_events)
    return by_work_block, outside


# ---------------------------------------------------------------------------
# Turning goodall's plain values into Inspect events and transcripts
# ---------------------------------------------------------------------------


def with_goodall_additions(
    transcript: Transcript,
    additions: ScoutAdditions,
    events_to_add: list[AddedEvent],
    layer_counts: dict[str, int],
    summary: DatabaseSummary,
) -> Transcript:
    """Return a Scout transcript with goodall's events merged in and its metadata added.

    goodall's metadata describes the whole Claude session, so every part of
    a session split by /clear carries the same values; with several merged
    sessions, the first one's. `layer_counts` are the counts for the raw
    copy the transcript was made from: the analysis layers'
    (goodall.export.analysis_layer_reading) and the blocks the note took
    the place of, so every part of one file carries that file's counts too.
    """
    metadata = dict(transcript.metadata)
    for session_id in sessions_of(transcript):
        session = additions.claude_sessions.get(session_id)
        if session is not None:
            metadata.update(session.metadata)
            break
    metadata.update(layer_counts)
    events = merge_events(transcript.events, events_to_add, summary)
    return transcript.model_copy(update={"metadata": metadata, "events": events})


def merge_events(scout_events: list[Event], events_to_add: list[AddedEvent], summary: DatabaseSummary) -> list[Event]:
    """Put each added event where it happened among Scout's events, keeping Scout's own order.

    An approval goes just before the tool event it decided, in its span; an
    approval whose tool event Scout did not keep, and every other event, goes
    before the first event that happened after it.
    """
    tool_event_positions: dict[str, int] = {}
    for position, scout_event in enumerate(scout_events):
        if isinstance(scout_event, ToolEvent):
            tool_event_positions.setdefault(scout_event.id, position)

    start = start_of_events(scout_events)
    added_before: dict[int, list[Event]] = {}
    for added in events_to_add:
        if added.event_type == "approval" and added.tool_call_id in tool_event_positions:
            position = tool_event_positions[added.tool_call_id]
        else:
            position = position_by_time(scout_events, added.timestamp)
        neighbor: Event | None = None
        if position < len(scout_events):
            neighbor = scout_events[position]
        elif scout_events:
            neighbor = scout_events[-1]
        inspect_event = to_inspect_event(added, neighbor, start)
        added_before.setdefault(position, []).append(inspect_event)
        summary.events_added[added.event_type] += 1

    merged: list[Event] = []
    for position, scout_event in enumerate(scout_events):
        merged.extend(added_before.get(position, []))
        merged.append(scout_event)
    merged.extend(added_before.get(len(scout_events), []))
    return merged


def start_of_events(events: list[Event]) -> datetime | None:
    """When the first of `events` happened, or None when there are none."""
    if not events:
        return None
    # Named with its type so mypy checks the same way whether or not the
    # scout extra is installed (without it, Inspect's types are unknown).
    first_timestamp: datetime = events[0].timestamp
    return first_timestamp


def position_by_time(scout_events: list[Event], moment: datetime | None) -> int:
    """The position of the first event that happened after `moment`; 0 for no time, the end for the latest."""
    if moment is None:
        return 0
    for position, scout_event in enumerate(scout_events):
        if scout_event.timestamp > moment:
            return position
    return len(scout_events)


def to_inspect_event(added: AddedEvent, neighbor: Event | None, start: datetime | None) -> Event:
    """Build the Inspect event an `AddedEvent` describes.

    An approval's tool call comes from the neighboring tool event when it is
    the one decided, which is how Inspect itself records an approval: the
    call as the model made it. When Scout kept no tool event for the call,
    the call has the tool's name and no arguments, and
    `goodall_tool_call_found` in its metadata says so.
    """
    # An event with no time of its own takes the transcript's start, or a
    # fixed moment, never the time now: exporting again must give the same.
    timestamp = added.timestamp
    if timestamp is None:
        timestamp = start if start is not None else NO_TIME
    working_start = 0.0
    span_id = None
    if neighbor is not None:
        working_start = neighbor.working_start
    common: dict[str, Any] = {
        "uuid": added.uuid,
        "timestamp": timestamp,
        "working_start": working_start,
        "metadata": dict(added.metadata),
    }
    if added.event_type == "approval":
        tool_event = None
        if isinstance(neighbor, ToolEvent) and neighbor.id == added.tool_call_id:
            tool_event = neighbor
        if tool_event is not None:
            call = ToolCall(id=tool_event.id, function=tool_event.function, arguments=dict(tool_event.arguments))
            span_id = tool_event.span_id
        else:
            call = ToolCall(id=added.tool_call_id or "", function=added.tool_name or "", arguments={})
        common["metadata"]["goodall_tool_call_found"] = tool_event is not None
        return ApprovalEvent(span_id=span_id, message="", call=call, **common, **added.fields)
    if added.event_type == "input":
        return InputEvent(**common, **added.fields)
    if added.event_type == "interrupt":
        return InterruptEvent(**common, **added.fields)
    return InfoEvent(**common, **added.fields)


def goodall_transcript(
    transcript: GoodallTranscript, extra_events: list[AddedEvent], summary: DatabaseSummary
) -> Transcript:
    """Build a Scout transcript of goodall's own records. It has events and no messages."""
    added = in_time_order([*transcript.events, *extra_events])
    start = transcript.date
    if start is None and added:
        start = added[0].timestamp
    events: list[Event] = []
    for added_event in added:
        inspect_event = to_inspect_event(added_event, None, start)
        if start is not None:
            inspect_event.working_start = max(0.0, (inspect_event.timestamp - start).total_seconds())
        events.append(inspect_event)
        summary.events_added[added_event.event_type] += 1
    date = None
    if start is not None:
        date = start.isoformat()
    eval_name = transcript.metadata.get("goodall_eval")
    return Transcript(
        transcript_id=transcript.transcript_id,
        source_type=GOODALL_SOURCE_TYPE,
        source_id=eval_name,
        date=date,
        task_set=eval_name,
        task_id=transcript.transcript_id,
        task_repeat=1,
        message_count=0,
        messages=[],
        events=events,
        metadata=dict(transcript.metadata),
    )

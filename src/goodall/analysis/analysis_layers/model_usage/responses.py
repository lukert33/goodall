"""Every model response the copied transcripts and rollouts hold, with its tokens, each counted once.

The `model_usage` layer (docs/analysis/analysis-layers/model_usage.md)
calls `read_responses` to find what to write to its `model_responses`
table. It reads the raw records the timeline read, by the timeline's own
choice of files, so the two agree on which copy of a Codex rollout counts
and which files a Python cannot read.

Decisions a reader would otherwise reverse-engineer:

- A Claude response is split over as many transcript lines as it has
  content blocks, and each line repeats the whole response's `usage`. So a
  response is counted once, by its `message.id`, at the first line that
  holds it.
- A forked or resumed Claude session starts with the lines of the session
  it came from, so one response can be in two transcripts (929 of 22,522
  were, on the owner's Mac on 2026-12-16). A response is therefore counted
  once across all files: at its earliest line, then by path and line
  number. The same holds for a Codex `response_id`, which a subagent's
  rollout can replay. `repeated_response_lines` counts every line passed
  over, in the same file or another.
- Claude Code writes some lines itself under the model name `<synthetic>`;
  no model wrote them, so they are not responses.
- Claude's `input_tokens` leaves out the tokens read from and written to
  the cache, which have keys of their own. Codex's `input_tokens` includes
  `cached_input_tokens`. Both are put on Claude's footing: input not from
  the cache, read from the cache, written to the cache, and output.
- A Codex response's model is the `model` in its own `token_usage_record`
  when it has one, and otherwise the one the latest `turn_context` before
  it names.
"""

import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from goodall.attribution.timeline import format_time
from goodall.attribution.timeline_entries import listed_model
from goodall.attribution.transcript_lines import (
    NumberedRecord,
    UnreadableLine,
    numbered_records,
    numbered_records_of_byte_lines,
)
from goodall.capture import codex_family

CLAUDE = "claude"
CODEX = "codex"

# SQLite's INTEGER holds a signed 64-bit number; a larger one cannot be stored.
LARGEST_STORED_NUMBER = 2**63 - 1

# The model name Claude Code gives a line it wrote itself.
SYNTHETIC_MODEL = "<synthetic>"

# Where the timeline says a copied raw record is kept. The layer reads only
# copies in the log directory: a layer runs over an eval's record.
IN_LOG_DIRECTORY = "log_directory"


@dataclass(frozen=True)
class ModelResponse:
    """One model response and its tokens, with the transcript line that first holds it."""

    path: str
    position: int
    responded_at: datetime
    source: str
    model: str | None
    uncached_input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int


@dataclass
class ResponsesRead:
    """What `read_responses` found: the responses, each once, and what it could not read."""

    responses: list[ModelResponse]
    repeated_response_lines: int = 0
    usage_records_not_read: int = 0
    files_not_read: int = 0


@dataclass(frozen=True)
class Candidate:
    """A line holding a response, before repeats of the same response are dropped."""

    response_id: str
    response: ModelResponse


def read_responses(connection: sqlite3.Connection, log_directory: Path) -> ResponsesRead:
    """Every model response in the raw records the attached timeline read, each counted once."""
    candidates: list[Candidate] = []
    found = ResponsesRead(responses=[])
    for source, path in files_the_timeline_read(connection):
        try:
            records = records_of(log_directory / path)
            if source == CLAUDE:
                file_candidates = claude_candidates(path, records, found)
            else:
                file_candidates = codex_candidates(path, records, found)
            candidates.extend(file_candidates)
        except OSError:
            found.files_not_read += 1
    candidates.sort(
        key=lambda candidate: (candidate.response.responded_at, candidate.response.path, candidate.response.position)
    )
    seen: set[tuple[str, str]] = set()
    for candidate in candidates:
        key = (candidate.response.source, candidate.response_id)
        if key in seen:
            found.repeated_response_lines += 1
            continue
        seen.add(key)
        found.responses.append(candidate.response)
    return found


def files_the_timeline_read(connection: sqlite3.Connection) -> list[tuple[str, str]]:
    """Each copied Claude transcript and Codex rollout the timeline has entries from, with its source."""
    rows = connection.execute(
        "SELECT DISTINCT timeline.entries.source, timeline.raw_records.path FROM timeline.entries "
        "JOIN timeline.raw_records ON timeline.raw_records.id = timeline.entries.raw_record_id "
        "WHERE timeline.raw_records.kept_in = ? AND timeline.entries.source IN (?, ?) "
        "ORDER BY timeline.raw_records.path",
        (IN_LOG_DIRECTORY, CLAUDE, CODEX),
    ).fetchall()
    files = []
    for source, path in rows:
        files.append((str(source), str(path)))
    return files


def records_of(raw_record_file: Path) -> list[NumberedRecord]:
    """Every numbered record of a transcript or rollout, plain or compressed. Raises OSError.

    A compressed rollout is in the timeline only when this Python can
    decompress it, so it can here too.
    """
    if not raw_record_file.name.endswith(codex_family.COMPRESSED_SUFFIX):
        return list(numbered_records(raw_record_file))
    with codex_family.compressed_rollout_lines(raw_record_file) as byte_lines:
        return list(numbered_records_of_byte_lines(byte_lines))


def claude_candidates(path: str, records: Iterable[NumberedRecord], found: ResponsesRead) -> Iterator[Candidate]:
    """Each line of a Claude transcript that holds a model's response and its usage."""
    for position, record in records:
        if isinstance(record, UnreadableLine) or record.get("type") != "assistant":
            continue
        message = record.get("message")
        if not isinstance(message, dict) or "usage" not in message:
            continue
        if message.get("model") == SYNTHETIC_MODEL:
            continue
        message_usage = message["usage"]
        response_id = message.get("id")
        responded_at = parse_record_time(record.get("timestamp"))
        if not isinstance(message_usage, dict) or not isinstance(response_id, str) or responded_at is None:
            found.usage_records_not_read += 1
            continue
        uncached = whole_number(message_usage.get("input_tokens"))
        cache_read = whole_number(message_usage.get("cache_read_input_tokens", 0))
        cache_write = whole_number(message_usage.get("cache_creation_input_tokens", 0))
        output = whole_number(message_usage.get("output_tokens"))
        if uncached is None or cache_read is None or cache_write is None or output is None:
            found.usage_records_not_read += 1
            continue
        response = ModelResponse(
            path,
            position,
            responded_at,
            CLAUDE,
            listed_model(message.get("model")),
            uncached,
            cache_read,
            cache_write,
            output,
        )
        yield Candidate(response_id, response)


def codex_candidates(path: str, records: Iterable[NumberedRecord], found: ResponsesRead) -> Iterator[Candidate]:
    """Each `token_usage_record` of a Codex rollout, the one record Codex writes for each response."""
    model_in_force: object = None
    for position, record in records:
        if isinstance(record, UnreadableLine):
            continue
        payload = record.get("payload")
        if not isinstance(payload, dict):
            continue
        if record.get("type") == "turn_context":
            model_in_force = payload.get("model")
            continue
        if record.get("type") != "token_usage_record":
            continue
        token_counts = payload.get("usage")
        response_id = payload.get("response_id")
        responded_at = parse_record_time(record.get("timestamp"))
        if not isinstance(token_counts, dict) or not isinstance(response_id, str) or responded_at is None:
            found.usage_records_not_read += 1
            continue
        input_tokens = whole_number(token_counts.get("input_tokens"))
        cache_read = whole_number(token_counts.get("cached_input_tokens", 0))
        cache_write = whole_number(token_counts.get("cache_write_input_tokens", 0))
        output = whole_number(token_counts.get("output_tokens"))
        if input_tokens is None or cache_read is None or cache_write is None or output is None:
            found.usage_records_not_read += 1
            continue
        if cache_read > input_tokens:
            found.usage_records_not_read += 1
            continue
        model = payload.get("model")
        if not isinstance(model, str) or model == "":
            model = model_in_force
        response = ModelResponse(
            path,
            position,
            responded_at,
            CODEX,
            listed_model(model),
            input_tokens - cache_read,
            cache_read,
            cache_write,
            output,
        )
        yield Candidate(response_id, response)


def whole_number(value: Any) -> int | None:
    """A token count, or None when the record holds something that is not a whole number of zero or more.

    A number too large for SQLite's 64-bit INTEGER is None too, so one odd
    record is counted as not read rather than failing the build.

    `bool` is a subclass of `int` in Python, so it is ruled out by name.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > LARGEST_STORED_NUMBER:
        return None
    return value


def parse_record_time(value: Any) -> datetime | None:
    """A record's own `timestamp`, or None when it has none or it is not a time with a zone."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment


def time_text(moment: datetime) -> str:
    """A moment as the timeline writes it, so the two sort together."""
    return format_time(moment)

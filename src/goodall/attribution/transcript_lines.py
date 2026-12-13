"""The one way goodall numbers the lines of a copied transcript and reads the record on each.

A transcript line's number is part of every event address that points
into it (ADR 0026), so everything that reports a line number must count
lines alike: the human actions, the actor labels, the timeline, the work
block summary and the analysis layers. Each of them reads a Claude Code
transcript or a Codex rollout through this module. The one other place
that counts a transcript's lines is goodall.export.scout_import_folder,
which cuts lines out of a copy as bytes, and counts them as this module
does (see below).

Who calls it: goodall.attribution.human_actions, actor_labels,
timeline_claude, timeline_codex and work_block_summary, and the document
fidelity layer (goodall.analysis). Standard library only, as all of
`attribution/` is.

Decisions a reader would otherwise reverse-engineer:

- The file is read as text, with any byte that is not UTF-8 replaced, and
  counted from 1. Python's text files end a line at `\\n`, at `\\r\\n` and at
  a bare `\\r`, and nowhere else (not at U+2028, as `str.splitlines` does).
  A bare `\\r` is the trap: JSON allows one between two fields, a file read
  as bytes does not end a line there, and so a reader that switched to bytes
  would move every later line's number. Claude Code never writes one, but a
  copy may hold one. goodall.export.scout_import_folder cuts lines with
  `bytes.splitlines`, which ends them at the same three places; a test
  (tests/attribution/test_transcript_lines.py) holds the two together.
- A compressed Codex rollout is decompressed into lines of bytes, each
  ended at `\\n` alone (numbered_records_of_byte_lines). Each is decoded,
  with any byte that is not UTF-8 replaced, and cut again at a bare `\\r`,
  so its lines get the numbers the same file would get uncompressed. A
  `\\n` byte is never inside a UTF-8 character, so decoding line by line
  replaces the same bytes that decoding the whole file would.
- A blank line, or one of spaces only, holds no record. It is counted, so
  the lines after it keep their numbers, and it is not yielded.
- A line that is not a JSON object is yielded as an `UnreadableLine` with a
  reason that names no content, so a caller can count or report it and go
  on to the next line. Any ValueError is "not valid JSON", including an
  integer too long for Python to read. Python's JSON reader raises
  RecursionError, not a decoding error, on a line nested thousands deep,
  and such a line is unreadable too.
- Capture's readers (goodall.capture.claude_family and backfill_inventory)
  read the same files as bytes and look for a substring before parsing, for
  speed; they report no line numbers, so they are left as they are.
"""

import io
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

NOT_JSON = "line is not valid JSON"
NESTED_TOO_DEEP = "line is JSON nested too deep to read"
NOT_AN_OBJECT = "line is JSON but not an object"


@dataclass(frozen=True)
class UnreadableLine:
    """A line that holds something, but not a record: its `reason` is one of the three above."""

    reason: str


# One line that holds something: its number, and its record or why it holds none.
NumberedRecord = tuple[int, dict[str, Any] | UnreadableLine]


def numbered_lines(transcript: Path) -> Iterator[tuple[int, str]]:
    """Each line of `transcript` that holds something, with its number. Raises OSError when it cannot be read.

    For a caller that wants only a few lines' records: it can parse just
    those with record_of_line. Everyone else uses numbered_records.
    """
    with transcript.open(encoding="utf-8", errors="replace") as transcript_file:
        yield from lines_that_hold_something(transcript_file)


def lines_that_hold_something(text_lines: Iterable[str]) -> Iterator[tuple[int, str]]:
    """Each of `text_lines` that holds something, with its number, counting every line from 1."""
    for line_number, line in enumerate(text_lines, start=1):
        if line.strip() == "":
            continue
        yield line_number, line


def text_lines_of(byte_lines: Iterable[bytes]) -> Iterator[str]:
    """Lines of bytes, each ended at `\\n` alone, as the lines a file opened as text would give.

    A file opened as text also ends a line at a bare `\\r`, so each line is
    cut there again; io.StringIO with `newline=None` cuts where a text file
    does, and nowhere else.
    """
    for byte_line in byte_lines:
        text = byte_line.decode("utf-8", errors="replace")
        yield from io.StringIO(text, newline=None)


def record_of_line(line: str) -> dict[str, Any] | UnreadableLine:
    """The record one line holds, or why it holds none."""
    try:
        record = json.loads(line)
    except ValueError:
        return UnreadableLine(NOT_JSON)
    except RecursionError:
        return UnreadableLine(NESTED_TOO_DEEP)
    if not isinstance(record, dict):
        return UnreadableLine(NOT_AN_OBJECT)
    return record


def numbered_records(transcript: Path) -> Iterator[NumberedRecord]:
    """Each line of `transcript` that holds something, with its number and its record.

    Raises OSError when the file cannot be read.
    """
    for line_number, line in numbered_lines(transcript):
        yield line_number, record_of_line(line)


def read_numbered_records(transcript: Path) -> list[NumberedRecord]:
    """Every record numbered_records gives, read and parsed once and held, for a caller with several readers.

    The timeline gives one transcript's records to the human actions, the
    actor labels and its own entries, so each line is parsed once rather
    than once for each of them (goodall-z94t). Raises OSError when the file
    cannot be read.
    """
    return list(numbered_records(transcript))


def numbered_lines_of_byte_lines(byte_lines: Iterable[bytes]) -> Iterator[tuple[int, str]]:
    """As numbered_lines, for a file already open as lines of bytes. Raises whatever reading `byte_lines` raises."""
    return lines_that_hold_something(text_lines_of(byte_lines))


def numbered_records_of_byte_lines(
    byte_lines: Iterable[bytes],
) -> Iterator[NumberedRecord]:
    """As numbered_records, for a file already open as lines of bytes: a compressed rollout, decompressed as it is read.

    Raises whatever reading `byte_lines` raises.
    """
    for line_number, line in numbered_lines_of_byte_lines(byte_lines):
        yield line_number, record_of_line(line)

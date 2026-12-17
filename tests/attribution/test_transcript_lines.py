"""Tests of how goodall numbers a Claude transcript's lines, which every event address depends on.

A line number is part of ADR 0026's event address, so the timeline, the
human actions, the actor labels, the Scout export and the analysis layers
must all count a transcript's lines the same way, today and after any
change to how they read it.

The golden test builds the timeline and gathers the Scout export's
additions (which hold the human actions and actor labels) over every
synthetic transcript fixture, plus one transcript
written to hold every awkward kind of line, and compares what comes out
with `golden_claude_transcript_lines.json`, written by the code as it was
before the readers were made one. The work block summary, the Codex
timeline and the document fidelity layer read through the same reader but
are not in it. A change that moves any line number, any
event address or any count fails it. When a change to a rule is meant to
change what comes out, write the file again with
`GOODALL_WRITE_GOLDEN=1 uv run pytest tests/attribution/test_transcript_lines.py`
and say why in the pull request.
"""

import io
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nested_too_deep import line_nested_too_deep

from goodall.analysis.analysis_layers.document_fidelity.delegated_edits import read_transcript_facts
from goodall.attribution.actor_labels import label_transcript
from goodall.attribution.human_actions import parse_human_actions
from goodall.attribution.timeline import build_timeline
from goodall.attribution.transcript_lines import (
    NESTED_TOO_DEEP,
    NOT_AN_OBJECT,
    NOT_JSON,
    UnreadableLine,
    numbered_lines,
    numbered_records,
    numbered_records_of_byte_lines,
)
from goodall.export.scout_additions import KeptElsewhere, gather_additions, plain_value
from goodall.export.scout_import_folder import lines_not_left_out, write_import_folder

FIXTURES = Path(__file__).parent.parent / "fixtures" / "claude_code_transcripts"
GOLDEN_FILE = Path(__file__).parent / "golden_claude_transcript_lines.json"
BUILT_AT = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
EDGE_SESSION = "session-z"
# The metadata that changes with every build or every release, not with what was read.
METADATA_LEFT_OUT = {"built_at", "goodall_version"}


def edge_line(entry_id: str, second: int, **fields: Any) -> dict[str, Any]:
    """One entry of the edge-case transcript, in the session it names, at 09:00 plus `second`."""
    return {
        "uuid": entry_id,
        "sessionId": EDGE_SESSION,
        "timestamp": f"2026-01-10T09:00:{second:02d}.000Z",
        "isSidechain": False,
        **fields,
    }


def compact(entry: dict[str, Any]) -> bytes:
    """An entry written as Claude Code writes it: no spaces, characters outside ASCII left as they are."""
    return json.dumps(entry, separators=(",", ":"), ensure_ascii=False).encode()


def edge_case_transcript() -> bytes:
    """A transcript holding every kind of line that two ways of reading a file could count differently.

    Claude Code never writes most of these, but a copy may hold them, and
    every reader must count them alike.
    """
    prompt = edge_line(
        "z-1", 0, type="user", origin={"kind": "human"}, message={"role": "user", "content": "Example prompt one"}
    )
    tool_call = edge_line(
        "z-4",
        4,
        type="assistant",
        message={
            "role": "assistant",
            "model": "example-model",
            "content": [{"type": "tool_use", "id": "toolu_z1", "name": "Bash", "input": {"command": "ls"}}],
        },
    )
    tool_result = edge_line(
        "z-5",
        5,
        type="user",
        message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_z1", "content": "a"}]},
    )
    second_prompt = edge_line(
        "z-6",
        6,
        type="user",
        origin={"kind": "human"},
        # U+2028 and U+0085 are line breaks to str.splitlines but not to a file read a line at a time.
        message={"role": "user", "content": "Example prompt\u2028with odd\u0085breaks"},
    )
    copied_prompt = {
        **edge_line(
            "a-copy", 7, type="user", origin={"kind": "human"}, message={"role": "user", "content": "Example copy"}
        ),
        "sessionId": "session-a",
    }
    reply = edge_line(
        "z-9",
        9,
        type="assistant",
        message={"role": "assistant", "model": "example-model", "content": [{"type": "text", "text": "Done."}]},
    )
    parts = [
        compact(prompt) + b"\n",
        b"\n",
        b"   \n",
        compact(tool_call) + b"\r\n",
        # A bare carriage return between two of the entry's fields: JSON allows it as space,
        # and a file read as text ends a line there.
        compact(tool_result).replace(b'"type":', b'\r"type":', 1) + b"\n",
        compact(second_prompt) + b"\n",
        # Bytes that are not UTF-8 inside a string.
        compact(edge_line("z-8", 8, type="user", message={"role": "user", "content": "caf"})).replace(
            b'"caf"', b'"caf\xe9"'
        )
        + b"\n",
        line_nested_too_deep("").encode(),
        b'"a string, not an entry"\n',
        b'{"type": "user", "uuid": \n',
        compact(copied_prompt) + b"\n",
        # The last line has no line ending.
        compact(reply),
    ]
    return b"".join(parts)


def session_id_for(fixture_session: str) -> str:
    """A Claude session id for a fixture's made-up session name, such as `session-l`.

    goodall reads a copied transcript only when it is named for a session
    id, so each fixture's session is given one, the same for every fixture
    that names the same session.
    """
    letter = fixture_session.removeprefix("session-")
    return f"00000000-0000-4000-8000-{ord(letter):012d}"


def with_session_ids(content: bytes) -> bytes:
    """A fixture's content with each made-up session name replaced by its session id, and nothing else changed."""
    for letter in "abcdefghijklmnopqrstuvwxyz":
        fixture_session = f"session-{letter}"
        content = content.replace(f'"{fixture_session}"'.encode(), f'"{session_id_for(fixture_session)}"'.encode())
    return content


def write_log_directory(log_directory: Path) -> None:
    """Copy every transcript fixture where goodall.capture.claude_family copies a session, plus the edge cases.

    Each fixture is a session of its own, named for the session its entries
    name, in a project folder of its own; three fixtures name one session,
    so some of their entries are kept in more than one file. The edge-case
    transcript is also kept, cut short, in a project folder first by path,
    so the lines both hold are left out of the second (human-action rule 0b).
    """
    transcripts = log_directory / "transcripts"
    for fixture in sorted(FIXTURES.glob("*.jsonl")):
        session_id = session_id_for(session_named_in(fixture))
        project_folder = transcripts / f"-Users-ada-{fixture.stem.replace('_', '-')}"
        project_folder.mkdir(parents=True)
        (project_folder / f"{session_id}.jsonl").write_bytes(with_session_ids(fixture.read_bytes()))
        subagents = FIXTURES / fixture.stem / "subagents"
        if subagents.is_dir():
            (project_folder / session_id / "subagents").mkdir(parents=True)
            for subagent in sorted(subagents.glob("*.jsonl")):
                subagent_copy = project_folder / session_id / "subagents" / subagent.name
                subagent_copy.write_bytes(with_session_ids(subagent.read_bytes()))
    edge_case = with_session_ids(edge_case_transcript())
    edge_session_id = session_id_for(EDGE_SESSION)
    full_copy = transcripts / "-Users-ada-zz-edge" / f"{edge_session_id}.jsonl"
    full_copy.parent.mkdir(parents=True)
    full_copy.write_bytes(edge_case)
    partial_copy = transcripts / "-Users-ada-aa-edge" / f"{edge_session_id}.jsonl"
    partial_copy.parent.mkdir(parents=True)
    partial_copy.write_bytes(edge_case[: edge_case.index("Example prompt\u2028".encode())])


def session_named_in(fixture: Path) -> str:
    """The made-up session a fixture's entries name."""
    for line in fixture.read_text().splitlines():
        entry = json.loads(line) if line.startswith("{") else None
        if isinstance(entry, dict) and isinstance(entry.get("sessionId"), str):
            return str(entry["sessionId"])
    raise AssertionError(f"{fixture.name} names no session")


def timeline_tables(timeline_file: Path) -> dict[str, list[dict[str, Any]]]:
    """Every row of every table in the timeline file, in `id` order, less the metadata that changes on its own."""
    connection = sqlite3.connect(timeline_file)
    connection.row_factory = sqlite3.Row
    try:
        table_names = []
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
            table_names.append(row["name"])
        tables: dict[str, list[dict[str, Any]]] = {}
        for table_name in table_names:
            order = "key" if table_name == "metadata" else "id"
            rows = []
            for row in connection.execute(f"SELECT * FROM {table_name} ORDER BY {order}"):
                if table_name == "metadata" and row["key"] in METADATA_LEFT_OUT:
                    continue
                rows.append(dict(row))
            tables[table_name] = rows
        return tables
    finally:
        connection.close()


def import_folder_contents(import_folder: Path) -> dict[str, str]:
    """Each file Scout's importer would read, by path inside the folder, as text with bad bytes made visible."""
    contents = {}
    for file in sorted(import_folder.rglob("*")):
        if file.is_file():
            contents[file.relative_to(import_folder).as_posix()] = file.read_bytes().decode("utf-8", "backslashreplace")
    return contents


def sorted_set(value: object) -> list[Any]:
    """A set's members in order, so that a line-number set is written the same way every time."""
    if isinstance(value, set | frozenset):
        return sorted(value)
    raise TypeError(f"{type(value).__name__} is not JSON")


def everything_derived(tmp_path: Path) -> dict[str, Any]:
    """The timeline, the Scout export's additions and the folder Scout's importer reads, as one JSON value."""
    log_directory = tmp_path / "logs"
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    write_log_directory(log_directory)

    build = build_timeline(log_directory, record_repo, BUILT_AT)
    assert build.built, build.problems
    additions = gather_additions(record_repo, log_directory, "goodall-pilot")
    import_folder = write_import_folder(
        log_directory / "transcripts",
        additions.kept_elsewhere,
        additions.given_words,
        additions.unreadable_lines,
        tmp_path / "import",
    )

    derived = {
        "timeline": timeline_tables(build.timeline_file),
        "scout_additions": plain_value(additions),
        "import_folder": import_folder_contents(import_folder),
    }
    # Paths inside tmp_path differ on every run; what follows them does not.
    text = json.dumps(derived, sort_keys=True, ensure_ascii=False, default=sorted_set).replace(str(tmp_path), "<tmp>")
    loaded: dict[str, Any] = json.loads(text)
    return loaded


def test_the_timeline_and_the_scout_export_number_every_kind_of_line_as_they_did(tmp_path: Path) -> None:
    derived = everything_derived(tmp_path)

    if os.environ.get("GOODALL_WRITE_GOLDEN") == "1":
        GOLDEN_FILE.write_text(json.dumps(derived, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    golden = json.loads(GOLDEN_FILE.read_text())
    assert derived == golden


def test_a_bare_carriage_return_ends_a_line_for_every_reader_that_numbers_lines(tmp_path: Path) -> None:
    # Claude Code never writes one, but JSON allows it between fields. A file
    # read as text ends a line there and a file read as bytes does not, so
    # every reader that gives a line number must read as text, and the
    # Scout export's import folder must cut lines as text does.
    edge_session_id = session_id_for(EDGE_SESSION)
    first_prompt = edge_line(
        "z-1", 0, type="user", origin={"kind": "human"}, message={"role": "user", "content": "Example one"}
    )
    split_prompt = edge_line(
        "z-2", 1, type="user", origin={"kind": "human"}, message={"role": "user", "content": "Example two"}
    )
    last_prompt = edge_line(
        "z-3", 2, type="user", origin={"kind": "human"}, message={"role": "user", "content": "Example three"}
    )
    content = with_session_ids(
        compact(first_prompt)
        + b"\n"
        + compact(split_prompt).replace(b'"type":', b'\r"type":', 1)
        + b"\n"
        + compact(last_prompt)
        + b"\n"
    )
    transcript = tmp_path / f"{edge_session_id}.jsonl"
    transcript.write_bytes(content)

    actions = parse_human_actions(transcript).actions
    labels = label_transcript(transcript)
    without_the_last = lines_not_left_out(content, KeptElsewhere(frozenset({4}), whole_file=False))

    assert [action.line_number for action in actions] == [1, 4]
    assert [label.line_number for label in labels.labels] == [1, 4]
    assert [unmatched.line_number for unmatched in labels.unmatched] == [2, 3]
    assert without_the_last == content[: content.index(compact(last_prompt)[:20])]


def test_numbered_records_counts_blank_lines_but_yields_only_lines_that_hold_something(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_bytes(b'{"type":"user"}\n\n   \n{"type":"assistant"}\r\n{"type":"system"}')

    assert list(numbered_records(transcript)) == [
        (1, {"type": "user"}),
        (4, {"type": "assistant"}),
        (5, {"type": "system"}),
    ]


def test_a_line_that_holds_no_record_is_yielded_with_a_reason_that_names_no_content(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_bytes(b'{"type": \n' + line_nested_too_deep("").encode() + b'["an", "array"]\n')

    assert list(numbered_records(transcript)) == [
        (1, UnreadableLine(NOT_JSON)),
        (2, UnreadableLine(NESTED_TOO_DEEP)),
        (3, UnreadableLine(NOT_AN_OBJECT)),
    ]


def test_line_breaks_inside_a_string_that_str_splitlines_would_cut_at_do_not_end_a_line(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text('{"text":"one\u2028two\u0085three\x0cfour"}\n{"type":"user"}\n', encoding="utf-8")

    assert [line_number for line_number, _ in numbered_lines(transcript)] == [1, 2]


def test_lines_read_as_bytes_are_numbered_as_the_same_file_read_from_the_disk_is(tmp_path: Path) -> None:
    # A compressed Codex rollout is decompressed into lines of bytes, each
    # ended at `\n` only; its lines must get the numbers the same file
    # would get uncompressed, a bare `\r` and bytes that are not UTF-8 included.
    contents = (
        b'{"type":"user"}\r{"type":"assistant"}\r\n\n   \n'
        b'{"text":"one\xe2\x80\xa8two"}\n{"text":"caf\xe9"}\n{"text":"cut \xe2\x82\n'
        b'["an", "array"]\n{"type":"system"}'
    )
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_bytes(contents)

    read_as_bytes = list(numbered_records_of_byte_lines(io.BytesIO(contents)))

    assert read_as_bytes == list(numbered_records(transcript))
    assert [line_number for line_number, _ in read_as_bytes] == [1, 2, 5, 6, 7, 8, 9]


def test_bytes_that_are_not_utf8_are_replaced_and_the_record_is_still_read(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_bytes(b'{"text":"caf\xe9"}\n')

    assert list(numbered_records(transcript)) == [(1, {"text": "caf\ufffd"})]


def test_a_line_holding_an_integer_too_long_to_read_is_reported_not_raised(tmp_path: Path) -> None:
    # Python refuses to read an integer of more than 4300 digits with a
    # ValueError that is not a JSONDecodeError, which once stopped goodall timeline.
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_bytes(b'{"type":"user","n":' + b"1" * 5000 + b"}\n")

    assert [unfamiliar.reason for unfamiliar in parse_human_actions(transcript).unfamiliar_entries] == [NOT_JSON]
    assert [unmatched.reason for unmatched in label_transcript(transcript).unmatched] == [NOT_JSON]


def test_the_document_fidelity_layer_reads_past_a_line_nested_too_deep_to_read(tmp_path: Path) -> None:
    # It caught only ValueError before it used the shared reader, and Python's
    # JSON reader raises RecursionError on such a line.
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_bytes(line_nested_too_deep("").encode())

    facts = read_transcript_facts(transcript)

    assert facts.edit_calls == {}

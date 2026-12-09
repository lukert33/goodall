"""Unit tests for goodall.export.analysis_layer_reading: which layers an export carries, and their counts.

The layer databases are written by hand, as `goodall analyze` would leave
them, because export/ may not import analysis/ (AGENTS.md invariant 8). These
tests need no optional extra.
"""

import sqlite3
from pathlib import Path

from goodall.export.analysis_layer_reading import read_analysis_layers

TRANSCRIPT = "transcripts/-work-example/11111111-2222-4333-8444-555555555555.jsonl"
OTHER_TRANSCRIPT = "transcripts/-work-example/22222222-3333-4444-8555-666666666666.jsonl"


def layer_metadata(name: str, kind: str = "factual") -> dict[str, str]:
    return {
        "layer": name,
        "kind": kind,
        "rules_version": "1",
        "built_at": "2026-11-16T12:00:00.000000Z",
        "goodall_version": "0.0.1",
        "timeline_schema_version": "5",
        "entry_kinds_rules_version": "2",
    }


def write_database(database_file: Path, metadata: dict[str, str], rows: list[tuple[str, str]]) -> None:
    """A layer database with `metadata`, an `edits` table of (kept_in, path) addresses, and a table without any."""
    database_file.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_file)
    try:
        with connection:
            connection.execute("CREATE TABLE metadata (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, value TEXT)")
            for key, value in metadata.items():
                connection.execute("INSERT INTO metadata (key, value) VALUES (?, ?)", (key, value))
            connection.execute(
                "CREATE TABLE edits (id INTEGER PRIMARY KEY, kept_in TEXT, path TEXT, position INTEGER, "
                "content_block INTEGER, kind TEXT)"
            )
            for position, (kept_in, path) in enumerate(rows):
                connection.execute(
                    "INSERT INTO edits (kept_in, path, position, content_block, kind) VALUES (?, ?, ?, NULL, 'prompt')",
                    (kept_in, path, position),
                )
            connection.execute("CREATE TABLE totals (id INTEGER PRIMARY KEY, name TEXT, value INTEGER)")
    finally:
        connection.close()


def test_a_log_directory_with_no_analyses_folder_carries_no_layers(tmp_path: Path) -> None:
    reading = read_analysis_layers(tmp_path)

    assert reading.layers == []
    assert reading.skipped == []
    assert reading.warnings == []


def test_a_factual_layer_is_stamped_with_its_metadata(tmp_path: Path) -> None:
    write_database(tmp_path / "analyses" / "entry_kinds" / "entry_kinds.sqlite3", layer_metadata("entry_kinds"), [])

    reading = read_analysis_layers(tmp_path)

    assert reading.stamp() == [
        {
            "layer": "entry_kinds",
            "kind": "factual",
            "rules_version": "1",
            "built_at": "2026-11-16T12:00:00.000000Z",
            "versions": {
                "goodall_version": "0.0.1",
                "timeline_schema_version": "5",
                "entry_kinds_rules_version": "2",
            },
        }
    ]


def test_rows_are_counted_by_the_transcript_their_address_is_in(tmp_path: Path) -> None:
    rows = [
        ("log_directory", TRANSCRIPT),
        ("log_directory", TRANSCRIPT),
        ("log_directory", OTHER_TRANSCRIPT),
        # Claude Code's projects folder, read in place by a preview timeline:
        # not the copy the export reads, so not counted.
        ("claude_projects", TRANSCRIPT),
    ]
    write_database(tmp_path / "analyses" / "entry_kinds" / "entry_kinds.sqlite3", layer_metadata("entry_kinds"), rows)

    reading = read_analysis_layers(tmp_path)

    assert reading.counts_for(TRANSCRIPT) == {"entry_kinds_edits_count": 2}
    assert reading.counts_for(OTHER_TRANSCRIPT) == {"entry_kinds_edits_count": 1}
    assert reading.counts_for("transcripts/-work-example/none.jsonl") == {"entry_kinds_edits_count": 0}


def test_a_layer_with_run_folders_is_skipped_as_judgmental(tmp_path: Path) -> None:
    run = tmp_path / "analyses" / "prompt_judgments" / "20261116T104000.000000Z" / "prompt_judgments.sqlite3"
    write_database(run, layer_metadata("prompt_judgments", kind="judgmental"), [("log_directory", TRANSCRIPT)])

    reading = read_analysis_layers(tmp_path)

    assert reading.layers == []
    assert [(skipped.layer, skipped.reason) for skipped in reading.skipped] == [("prompt_judgments", "judgmental")]
    assert reading.counts_for(TRANSCRIPT) == {}


def test_a_database_that_says_it_is_judgmental_is_skipped(tmp_path: Path) -> None:
    database = tmp_path / "analyses" / "odd_layer" / "odd_layer.sqlite3"
    write_database(database, layer_metadata("odd_layer", kind="judgmental"), [])

    reading = read_analysis_layers(tmp_path)

    assert reading.layers == []
    assert [(skipped.layer, skipped.reason) for skipped in reading.skipped] == [("odd_layer", "judgmental")]


def test_a_layer_never_built_is_absent_not_an_error(tmp_path: Path) -> None:
    layer_folder = tmp_path / "analyses" / "entry_kinds"
    layer_folder.mkdir(parents=True)
    (layer_folder / ".entry_kinds.sqlite3.1a2b3c4d.building").write_bytes(b"")

    reading = read_analysis_layers(tmp_path)

    assert reading.layers == []
    assert reading.skipped == []
    assert reading.warnings == []


def test_an_unreadable_database_is_skipped_with_a_warning(tmp_path: Path) -> None:
    database = tmp_path / "analyses" / "entry_kinds" / "entry_kinds.sqlite3"
    database.parent.mkdir(parents=True)
    database.write_bytes(b"not a database at all, just bytes")

    reading = read_analysis_layers(tmp_path)

    assert reading.layers == []
    assert [(skipped.layer, skipped.reason) for skipped in reading.skipped] == [("entry_kinds", "unreadable")]
    assert len(reading.warnings) == 1
    assert "goodall analyze entry_kinds" in " ".join(reading.warnings[0].commands_to_try)


def test_a_database_naming_another_layer_is_skipped_as_unreadable(tmp_path: Path) -> None:
    write_database(tmp_path / "analyses" / "entry_kinds" / "entry_kinds.sqlite3", layer_metadata("other_name"), [])

    reading = read_analysis_layers(tmp_path)

    assert reading.layers == []
    assert [(skipped.layer, skipped.reason) for skipped in reading.skipped] == [("entry_kinds", "unreadable")]


def test_reading_a_layer_changes_nothing_on_disk(tmp_path: Path) -> None:
    database = tmp_path / "analyses" / "entry_kinds" / "entry_kinds.sqlite3"
    write_database(database, layer_metadata("entry_kinds"), [("log_directory", TRANSCRIPT)])
    before = (database.read_bytes(), database.stat().st_mtime_ns, sorted(database.parent.iterdir()))

    read_analysis_layers(tmp_path)

    assert (database.read_bytes(), database.stat().st_mtime_ns, sorted(database.parent.iterdir())) == before

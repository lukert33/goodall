"""Unit tests for goodall.export.scout_import_folder: the folder Scout's importer reads.

These need no Inspect package. The transcripts are a few made-up lines,
written into a pretend `<log directory>/transcripts`.
"""

from pathlib import Path

from goodall.export.scout_additions import KeptElsewhere
from goodall.export.scout_import_folder import write_import_folder

LINES = [b'{"uuid": "u-1"}\n', b'{"uuid": "u-2"}\r\n', b"\n", b'{"uuid": "u-3"}\n']


def write_transcripts(transcripts_folder: Path) -> dict[str, Path]:
    """Write one session under three project folders, and a subagent's transcript; return them by name."""
    files = {
        "first": transcripts_folder / "-work-a" / "session-1.jsonl",
        "subagent": transcripts_folder / "-work-a" / "session-1" / "subagents" / "agent-1.jsonl",
        "partial": transcripts_folder / "-work-b" / "session-1.jsonl",
        "whole": transcripts_folder / "-work-c" / "session-1.jsonl",
    }
    for transcript in files.values():
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_bytes(b"".join(LINES))
    return files


def test_with_nothing_kept_elsewhere_the_importer_reads_the_transcripts_folder_itself(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    write_transcripts(transcripts_folder)

    import_folder = write_import_folder(transcripts_folder, {}, tmp_path / "import")

    assert import_folder == transcripts_folder
    assert not (tmp_path / "import").exists()


def test_a_copy_gives_the_importer_only_the_lines_no_other_transcript_keeps(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    files = write_transcripts(transcripts_folder)
    raw_before = {}
    for transcript in files.values():
        raw_before[transcript] = transcript.read_bytes()
    kept_elsewhere = {
        files["partial"]: KeptElsewhere(line_numbers=frozenset({1, 4}), whole_file=False),
        files["whole"]: KeptElsewhere(line_numbers=frozenset({1, 2, 4}), whole_file=True),
    }

    import_folder = write_import_folder(transcripts_folder, kept_elsewhere, tmp_path / "import")

    assert import_folder == tmp_path / "import"
    # Lines are counted as goodall's parsers count them, and a kept line is
    # copied byte for byte, its own line ending included.
    assert (import_folder / "-work-b" / "session-1.jsonl").read_bytes() == LINES[1] + LINES[2]
    assert not (import_folder / "-work-c" / "session-1.jsonl").exists()
    for name in ["first", "subagent"]:
        given = import_folder / files[name].relative_to(transcripts_folder)
        assert given.read_bytes() == b"".join(LINES)
        assert given.resolve() == files[name].resolve()
    # Invariant 2: the raw copies the export reads are left as they were.
    for transcript, content in raw_before.items():
        assert transcript.read_bytes() == content

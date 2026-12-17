"""Unit tests for goodall.export.scout_import_folder: the folder Scout's importer reads.

These need no Inspect package. The transcripts are a few made-up lines,
written into a pretend `<log directory>/transcripts`.
"""

from pathlib import Path

from goodall.export.scout_additions import KeptElsewhere
from goodall.export.scout_given_words import NotedLines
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

    import_folder = write_import_folder(transcripts_folder, {}, {}, {}, tmp_path / "import")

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

    import_folder = write_import_folder(transcripts_folder, kept_elsewhere, {}, {}, tmp_path / "import")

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


def test_a_transcript_with_noted_lines_is_written_anew_with_them_even_when_nothing_is_kept_elsewhere(
    tmp_path: Path,
) -> None:
    transcripts_folder = tmp_path / "transcripts"
    files = write_transcripts(transcripts_folder)
    raw_before = {}
    for transcript in files.values():
        raw_before[transcript] = transcript.read_bytes()
    noted = {files["first"]: NotedLines(lines={2: b'{"uuid":"u-2","noted":true}'}, noted_blocks=1)}

    import_folder = write_import_folder(transcripts_folder, {}, noted, {}, tmp_path / "import")

    assert import_folder == tmp_path / "import"
    given = import_folder / "-work-a" / "session-1.jsonl"
    assert not given.is_symlink()
    # The noted line keeps the raw line's own ending; every other line is copied byte for byte.
    assert given.read_bytes() == LINES[0] + b'{"uuid":"u-2","noted":true}\r\n' + LINES[2] + LINES[3]
    assert (import_folder / "-work-b" / "session-1.jsonl").is_symlink()
    # Invariant 2: the raw copies the export reads are left as they were.
    for transcript, content in raw_before.items():
        assert transcript.read_bytes() == content


def test_a_transcript_with_lines_kept_elsewhere_and_lines_noted_gets_both_in_one_pass(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    files = write_transcripts(transcripts_folder)
    kept_elsewhere = {files["partial"]: KeptElsewhere(line_numbers=frozenset({1}), whole_file=False)}
    noted = {files["partial"]: NotedLines(lines={4: b'{"uuid":"u-3","noted":true}'}, noted_blocks=1)}

    import_folder = write_import_folder(transcripts_folder, kept_elsewhere, noted, {}, tmp_path / "import")

    given = import_folder / "-work-b" / "session-1.jsonl"
    assert given.read_bytes() == LINES[1] + LINES[2] + b'{"uuid":"u-3","noted":true}\n'


def test_a_line_goodall_cannot_read_is_left_out_of_what_the_importer_reads(tmp_path: Path) -> None:
    # inspect_scout 0.6.2's claude_code importer stops on a line nested too
    # deep or one that is not an object (goodall-atkb), so the export leaves
    # every line goodall's own readers cannot read out of the folder it reads.
    transcripts_folder = tmp_path / "transcripts"
    files = write_transcripts(transcripts_folder)
    unreadable = b"[1]\n"
    files["first"].write_bytes(LINES[0] + unreadable + b"".join(LINES[1:]))
    raw_before = files["first"].read_bytes()
    unreadable_lines = {files["first"]: frozenset({2})}

    import_folder = write_import_folder(transcripts_folder, {}, {}, unreadable_lines, tmp_path / "import")

    assert import_folder == tmp_path / "import"
    assert (import_folder / "-work-a" / "session-1.jsonl").read_bytes() == b"".join(LINES)
    subagent = import_folder / files["subagent"].relative_to(transcripts_folder)
    assert subagent.resolve() == files["subagent"].resolve()
    assert files["first"].read_bytes() == raw_before


def test_unreadable_lines_kept_elsewhere_and_noted_lines_are_all_applied_in_one_pass(tmp_path: Path) -> None:
    transcripts_folder = tmp_path / "transcripts"
    files = write_transcripts(transcripts_folder)
    kept_elsewhere = {files["partial"]: KeptElsewhere(line_numbers=frozenset({1}), whole_file=False)}
    noted = {files["partial"]: NotedLines(lines={4: b'{"uuid":"u-3","noted":true}'}, noted_blocks=1)}
    unreadable_lines = {files["partial"]: frozenset({2})}

    import_folder = write_import_folder(
        transcripts_folder, kept_elsewhere, noted, unreadable_lines, tmp_path / "import"
    )

    given = import_folder / "-work-b" / "session-1.jsonl"
    assert given.read_bytes() == LINES[2] + b'{"uuid":"u-3","noted":true}\n'

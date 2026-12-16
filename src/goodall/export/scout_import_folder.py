"""The folder Scout's importer reads: the copied transcripts, less what another transcript keeps, with notes.

Claude Code sometimes keeps one session's transcript under two project
folders, `<folder A>/<session id>.jsonl` and `<folder B>/<session id>.jsonl`.
goodall counts each entry once, in the transcript first by path
(human-action rule 0b), and goodall.export.scout_additions says which lines
of the other file that leaves out (`KeptElsewhere`). And a session whose
words were given to an agent gets a note in place of those words
(ADR 0048, goodall.export.scout_given_words, `NotedLines`). Scout's
`claude_code` importer reads files from a folder and nothing else, so for
Scout to leave the same lines out, and read the notes, it has to be given
a folder made that way. A line goodall cannot read (not JSON, nested too
deep, or JSON that is not an object) is left out of it as well:
inspect_scout 0.6.2's importer stops the whole export on the last two
(goodall-atkb), and goodall's own readers skip all three.

Who calls it: goodall.export.scout_database, just before it runs Scout's
importer, and it deletes the folder once the importer has read it.

Design decisions a reader would otherwise reverse-engineer:

- The raw copies are never changed (AGENTS.md invariant 2). When nothing is
  kept elsewhere, noted or unreadable, which is the usual case, the
  importer reads `<log directory>/transcripts` itself and nothing is
  written. Otherwise a new folder mirrors it: a file the export takes whole
  is a symbolic link to the raw copy, so nothing large is copied; a file
  with lines left out or noted is written anew, in one pass; a file whose
  every entry is kept elsewhere is not there at all, so Scout makes no
  transcript of it.
- Lines are counted as goodall's parsers count them (`enumerate` over the
  file's lines from 1, where `\\r`, `\\n` and `\\r\\n` each end a line).
  Each line kept and not noted is copied byte for byte; a noted line is
  the new line goodall.export.scout_given_words made, with the raw line's
  own ending. So the importer reads exactly what the raw copy holds, less
  the lines left out, with the notes in place.
- Leaving out a line goodall cannot read is a workaround: once
  inspect_scout skips such lines itself, it changes nothing the importer
  makes, because the line holds no entry to make anything from.
- It imports only the standard library, so it is tested without the
  optional `scout` extra.
"""

from pathlib import Path

from goodall.export.scout_additions import KeptElsewhere
from goodall.export.scout_given_words import NotedLines


def write_import_folder(
    transcripts_folder: Path,
    kept_elsewhere: dict[Path, KeptElsewhere],
    noted: dict[Path, NotedLines],
    unreadable_lines: dict[Path, frozenset[int]],
    import_folder: Path,
) -> Path:
    """Return the folder Scout's importer should read, writing it at `import_folder` when it is needed.

    `kept_elsewhere` comes from `ScoutAdditions.kept_elsewhere`, `noted`
    from `ScoutAdditions.given_words` and `unreadable_lines` from
    `ScoutAdditions.unreadable_lines`, each by path inside
    `transcripts_folder`. With nothing in any of them, `transcripts_folder`
    itself is returned and nothing is written. `import_folder` should not
    exist yet; the caller deletes it once the importer is done.
    """
    if not kept_elsewhere and not noted and not unreadable_lines:
        return transcripts_folder
    import_folder.mkdir(parents=True)
    for raw_file in sorted(transcripts_folder.rglob("*")):
        if raw_file.is_dir():
            continue
        given_file = import_folder / raw_file.relative_to(transcripts_folder)
        kept = kept_elsewhere.get(raw_file)
        if kept is not None and kept.whole_file:
            continue
        noted_lines = noted.get(raw_file)
        unreadable = unreadable_lines.get(raw_file, frozenset())
        given_file.parent.mkdir(parents=True, exist_ok=True)
        if kept is None and noted_lines is None and not unreadable:
            given_file.symlink_to(raw_file)
        else:
            content = raw_file.read_bytes()
            given_file.write_bytes(lines_given_to_the_importer(content, kept, noted_lines, unreadable))
    return import_folder


def lines_given_to_the_importer(
    content: bytes,
    kept: KeptElsewhere | None,
    noted: NotedLines | None,
    unreadable: frozenset[int] = frozenset(),
) -> bytes:
    """The lines of a transcript's content that the export keeps, each as it was unless it is noted.

    A line is left out when another transcript keeps its entry or when its
    number is in `unreadable`.
    """
    given_lines = []
    for line_number, line in enumerate(content.splitlines(keepends=True), start=1):
        if kept is not None and kept.leaves_out(line_number):
            continue
        if line_number in unreadable:
            continue
        if noted is not None and line_number in noted.lines:
            line_ending = line[len(line.rstrip(b"\r\n")) :]
            given_lines.append(noted.lines[line_number] + line_ending)
            continue
        given_lines.append(line)
    return b"".join(given_lines)


def lines_not_left_out(content: bytes, kept: KeptElsewhere) -> bytes:
    """The lines of a transcript's content that the export keeps, each exactly as it was."""
    return lines_given_to_the_importer(content, kept, None)

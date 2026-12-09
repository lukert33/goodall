"""The folder Scout's importer reads: the copied transcripts, less what another transcript keeps.

Claude Code sometimes keeps one session's transcript under two project
folders, `<folder A>/<session id>.jsonl` and `<folder B>/<session id>.jsonl`.
goodall counts each entry once, in the transcript first by path
(human-action rule 0b), and goodall.export.scout_additions says which lines
of the other file that leaves out (`KeptElsewhere`). Scout's `claude_code`
importer reads files from a folder and nothing else, so for Scout to leave
the same lines out it has to be given a folder without them.

Who calls it: goodall.export.scout_database, just before it runs Scout's
importer, and it deletes the folder once the importer has read it.

Design decisions a reader would otherwise reverse-engineer:

- The raw copies are never changed (AGENTS.md invariant 2). When nothing is
  kept elsewhere, which is the usual case, the importer reads
  `<log directory>/transcripts` itself and nothing is written. Otherwise a
  new folder mirrors it: a file the rule leaves whole is a symbolic link to
  the raw copy, so nothing large is copied; a file with lines left out is
  written anew with only the others; a file whose every entry is kept
  elsewhere is not there at all, so Scout makes no transcript of it.
- Lines are counted as goodall's parsers count them (`enumerate` over the
  file's lines from 1, where `\\r`, `\\n` and `\\r\\n` each end a line), and
  each kept line is copied byte for byte, so the importer reads exactly
  what the raw copy holds, less the lines left out.
- It imports only the standard library, so it is tested without the
  optional `scout` extra.
"""

from pathlib import Path

from goodall.export.scout_additions import KeptElsewhere


def write_import_folder(
    transcripts_folder: Path, kept_elsewhere: dict[Path, KeptElsewhere], import_folder: Path
) -> Path:
    """Return the folder Scout's importer should read, writing it at `import_folder` when it is needed.

    `kept_elsewhere` comes from `ScoutAdditions.kept_elsewhere`, by path
    inside `transcripts_folder`. With nothing in it, `transcripts_folder`
    itself is returned and nothing is written. `import_folder` should not
    exist yet; the caller deletes it once the importer is done.
    """
    if not kept_elsewhere:
        return transcripts_folder
    import_folder.mkdir(parents=True)
    for raw_file in sorted(transcripts_folder.rglob("*")):
        if raw_file.is_dir():
            continue
        given_file = import_folder / raw_file.relative_to(transcripts_folder)
        kept = kept_elsewhere.get(raw_file)
        if kept is not None and kept.whole_file:
            continue
        given_file.parent.mkdir(parents=True, exist_ok=True)
        if kept is None:
            given_file.symlink_to(raw_file)
        else:
            given_file.write_bytes(lines_not_left_out(raw_file.read_bytes(), kept))
    return import_folder


def lines_not_left_out(content: bytes, kept: KeptElsewhere) -> bytes:
    """The lines of a transcript's content that the export keeps, each exactly as it was."""
    kept_lines = []
    for line_number, line in enumerate(content.splitlines(keepends=True), start=1):
        if not kept.leaves_out(line_number):
            kept_lines.append(line)
    return b"".join(kept_lines)

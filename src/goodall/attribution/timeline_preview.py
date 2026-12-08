"""A preview timeline: one built straight from Claude Code's projects folder, read in place, with nothing copied.

The backfill's preview (Beads epic goodall-1wj) shows a person what their
Claude Code history on this Mac would give, before any eval copies it. Its
report calls build_preview_timeline with the session files the backfill
chose and a range of time, and reads the file it writes with the same
readers as an eval's timeline (goodall.attribution.timeline).

What it holds is what an eval's timeline holds, by the same rules and the
same column rule, from Claude sessions only: no Codex, no ActivityWatch, no
notes and no work blocks, because none of those are read. Each pointer's
`kept_in` is `claude_projects`, and its path is the transcript's path inside
the projects folder (docs/attribution/timeline.md).

Decisions a reader would otherwise reverse-engineer:

- It never writes in the folder it reads. Transcripts are only opened for
  reading, and a folder to write in that is inside the projects folder is
  refused, so the history Claude Code keeps is left exactly as it was.
- It never writes over an eval's timeline. The file is
  `preview/timeline.sqlite3` inside the folder the caller names, and an
  eval's is `timeline/timeline.sqlite3`, so even a caller that names the log
  directory cannot replace it.
- An entry is kept when any part of it is inside the range, by the same
  rule goodall timeline uses for a work block (read_entries_overlapping):
  both ends count, and so does the whole of the last second.
- Like build_timeline, it never raises: what goes wrong becomes one of the
  result's problems, which name files and never what is in them.

Who calls it: the preview report (`goodall report`, Beads issue
goodall-1wj.5). Standard library only.
"""

from collections.abc import Collection
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from goodall.attribution import timeline, timeline_claude
from goodall.attribution.timeline import BuildResult
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, TimelineEntry
from goodall.capture.verbatim_copies import make_folders

# The folder, inside the one the caller names, that holds a preview's timeline.
PREVIEW_FOLDER_NAME = "preview"


def preview_timeline_file_in(output_folder: Path) -> Path:
    """Where a preview's timeline is, inside the folder the caller names."""
    return output_folder / PREVIEW_FOLDER_NAME / timeline.TIMELINE_FILE_NAME


def build_preview_timeline(
    projects_folder: Path,
    session_files: Collection[Path] | None,
    started_at: datetime,
    ended_at: datetime,
    output_folder: Path,
    now: datetime,
) -> BuildResult:
    """Build a preview timeline from Claude Code's projects folder, read in place, and write it in `output_folder`.

    - `projects_folder` is Claude Code's projects folder
      (`$CLAUDE_CONFIG_DIR/projects`, or `~/.claude/projects`). Nothing in it
      is written or changed.
    - `session_files` are the Claude sessions' own transcripts to read
      (`<projects folder>/<project>/<session id>.jsonl`), such as the ones
      the backfill chose; each one's subagents are read with it. None reads
      every session in the folder.
    - `started_at` and `ended_at`, with a time zone, are the range: only
      entries at least partly inside it are kept.
    - `output_folder` must exist and be outside `projects_folder`. The
      timeline is written to `preview/timeline.sqlite3` inside it, readable
      only by this account, replacing an earlier preview there.
    - `now` is when it was built, kept in the file's `metadata`.

    Returns what building did: `timeline_file` is where the file is, `built`
    whether it was written, and `problems` a sentence for each transcript
    that could not be read and for anything left out. Read the file with
    goodall.attribution.timeline.read_entries_overlapping and read_metadata.
    Never raises.
    """
    result = BuildResult(preview_timeline_file_in(output_folder))
    try:
        if is_inside(output_folder, projects_folder):
            result.problems.append(
                "The preview timeline was not built, because the folder named to hold it is inside the folder it "
                "reads, and a preview never writes there. Name a folder outside Claude Code's projects folder."
            )
            return result
        gathered = timeline_claude.entries_from_projects_folder(
            projects_folder, IN_CLAUDE_PROJECTS, PurePosixPath(), session_files
        )
        result.problems.extend(gathered.problems)
        in_range = []
        for entry in gathered.entries:
            if overlaps(entry, started_at, ended_at):
                in_range.append(entry)
        entries = timeline.checked_entries(in_range, result)
        if entries is None:
            return result
        metadata = timeline.built_metadata(gathered, now)
        folder = make_folders(output_folder, [PREVIEW_FOLDER_NAME])
        timeline.write_timeline_file(folder, metadata, [], entries)
    except Exception as error:
        # Every error is caught for the same reason as in build_timeline: the
        # transcripts may be in shapes nobody has seen, and a report should
        # say the preview could not be built rather than stop. Only the kind
        # of error is said, because its message can quote a transcript.
        result.problems.append(f"The preview timeline could not be built ({type(error).__name__}).")
        return result
    result.built = True
    result.entry_count = len(entries)
    return result


def is_inside(folder: Path, other_folder: Path) -> bool:
    """True when `folder` is `other_folder` or inside it, once both are resolved."""
    resolved = folder.resolve()
    other_resolved = other_folder.resolve()
    return resolved == other_resolved or other_resolved in resolved.parents


def overlaps(entry: TimelineEntry, started_at: datetime, ended_at: datetime) -> bool:
    """True when any part of the entry is between the two moments, the whole of the last second included."""
    entry_ended_at = entry.started_at
    if entry.duration_seconds is not None:
        entry_ended_at = entry.started_at + timedelta(seconds=entry.duration_seconds)
    return entry.started_at < ended_at + timedelta(seconds=1) and entry_ended_at >= started_at

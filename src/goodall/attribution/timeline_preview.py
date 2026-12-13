"""A preview timeline: one built straight from the source applications' own folders, read in place, nothing copied.

The backfill's preview (Beads epic goodall-1wj) shows a person what their
Claude Code, Codex and Antigravity history on this Mac would give, before
any eval copies it. Its report calls build_preview_timeline with the
session files, Codex threads and Antigravity conversations the backfill
chose and a range of time, and reads the file it writes with the same
readers as an eval's timeline (goodall.attribution.timeline).

What it holds is what an eval's timeline holds, by the same rules and the
same column rule, from Claude sessions and Codex threads, plus coarse
entries from Antigravity conversations, one per step, which an eval's
timeline does not hold yet (goodall.attribution.timeline_preview_antigravity): no
ActivityWatch, no notes and no work blocks, because none of those are read.
A Claude entry's pointer has `kept_in` `claude_projects` and the
transcript's path inside the projects folder; a Codex entry's has
`codex_home` and the rollout file's path inside Codex's own folder; an
Antigravity entry's has `gemini_folder` and the transcript's path inside
`~/.gemini` (docs/attribution/timeline.md).

Decisions a reader would otherwise reverse-engineer:

- It never writes in a folder it reads. Transcripts and rollout files are
  only opened for reading, and a folder to write in that is inside the
  projects folder, Codex's folder or `~/.gemini` is refused, so the history each
  application keeps is left exactly as it was.
- It never writes over an eval's timeline. The file is
  `preview/timeline.sqlite3` inside the folder the caller names, and an
  eval's is `timeline/timeline.sqlite3`, so even a caller that names the log
  directory cannot replace it.
- An entry is kept when any part of it is inside the range, by the same
  rule goodall timeline uses for a work block (read_entries_overlapping):
  both ends count, and so does the whole of the last second.
- Like build_timeline, it never raises: what goes wrong becomes one of the
  result's problems, which name files and never what is in them.

Who calls it: the preview report (`goodall report`, Beads issues
goodall-1wj.5 and goodall-1wj.14) and the metadata export's preview.
Standard library only.
"""

from collections.abc import Callable, Collection
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from goodall.attribution import timeline, timeline_claude, timeline_codex, timeline_preview_antigravity
from goodall.attribution.timeline import BuildResult
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, IN_CODEX_HOME, IN_GEMINI_FOLDER, TimelineEntry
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
    codex_folder: Path | None = None,
    codex_threads: Collection[str] | None = None,
    gemini_folder: Path | None = None,
    antigravity_conversations: Collection[tuple[str, str]] | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> BuildResult:
    """Build a preview timeline from the source applications' folders, read in place, and write it in `output_folder`.

    - `projects_folder` is Claude Code's projects folder
      (`$CLAUDE_CONFIG_DIR/projects`, or `~/.claude/projects`). Nothing in it
      is written or changed.
    - `session_files` are the Claude sessions' own transcripts to read
      (`<projects folder>/<project>/<session id>.jsonl`), such as the ones
      the backfill chose; each one's subagents are read with it. None reads
      every session in the folder.
    - `started_at` and `ended_at`, with a time zone, are the range: only
      entries at least partly inside it are kept.
    - `codex_folder` is Codex's own folder (goodall.capture.codex_family.codex_home:
      CODEX_HOME, or `~/.codex`). Nothing in it is written or changed. None
      reads no Codex thread.
    - `codex_threads` are the ids of the Codex threads to read, such as the
      ones the backfill chose (Inventory.listed_thread_histories). None
      reads every thread in `codex_folder`. A compressed rollout file is
      read only on a Python with compression.zstd (3.14 and later);
      elsewhere it is passed over, and a problem says how many there were.
    - `gemini_folder` is Antigravity's folder (goodall.capture.antigravity_family.gemini_folder:
      `~/.gemini`). Nothing in it is written or changed. None reads no
      Antigravity conversation.
    - `antigravity_conversations` are the conversations to read, each as
      (application folder name, conversation id), such as the ones the
      backfill found (Inventory.antigravity). None reads every conversation
      in `gemini_folder`.
    - `on_progress`, when given, is called with (Claude transcripts looked at,
      transcripts to read) as they are read (goodall-kei4). Codex threads and
      Antigravity conversations report nothing: they are few and quick.
    - `output_folder` must exist and be outside `projects_folder`,
      `codex_folder` and `gemini_folder`. The timeline is written to `preview/timeline.sqlite3`
      inside it, readable only by this account, replacing an earlier
      preview there.
    - `now` is when it was built, kept in the file's `metadata`.

    Returns what building did: `timeline_file` is where the file is, `built`
    whether it was written, and `problems` a sentence for each transcript or
    rollout file that could not be read and for anything left out. Read the
    file with goodall.attribution.timeline.read_entries_overlapping and
    read_metadata.
    Never raises.
    """
    result = BuildResult(preview_timeline_file_in(output_folder))
    try:
        folders_read = [projects_folder]
        if codex_folder is not None:
            folders_read.append(codex_folder)
        if gemini_folder is not None:
            folders_read.append(gemini_folder)
        for folder_read in folders_read:
            if is_inside(output_folder, folder_read):
                result.problems.append(
                    "The preview timeline was not built, because the folder named to hold it is inside a folder it "
                    "reads, and a preview never writes there. Name a folder outside Claude Code's projects folder, "
                    "Codex's folder and Antigravity's."
                )
                return result
        gathered = timeline_claude.entries_from_projects_folder(
            projects_folder, IN_CLAUDE_PROJECTS, PurePosixPath(), session_files, on_progress
        )
        if codex_folder is not None:
            gathered.add(
                timeline_codex.entries_from_codex_folder(codex_folder, IN_CODEX_HOME, PurePosixPath(), codex_threads)
            )
        if gemini_folder is not None:
            gathered.add(
                timeline_preview_antigravity.entries_from_gemini_folder(
                    gemini_folder, IN_GEMINI_FOLDER, PurePosixPath(), antigravity_conversations
                )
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
        # transcripts and rollout files may be in shapes nobody has seen, and
        # a report should say the preview could not be built rather than
        # stop. Only the kind of error is said, because its message can
        # quote a transcript.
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

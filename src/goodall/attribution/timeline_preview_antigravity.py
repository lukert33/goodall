"""Timeline entries from Antigravity's conversations, read in place from `~/.gemini`: a coarse stand-in.

Reads a folder laid out like `~/.gemini`: an application folder for each of
Antigravity's source applications (`antigravity/`, `antigravity-cli/`,
`antigravity-ide/`), each holding `brain/<conversation id>/`. Today only a
preview timeline (goodall.attribution.timeline_preview) reads it, from the
person's own `~/.gemini`, never written, for `goodall report` and the
metadata export's preview (Beads issue goodall-r6f9). An eval's timeline
does not read the copies a work block makes in the log directory yet:
that, and real rules for who wrote each step, are goodall-fs9.36.

Who calls it: goodall.attribution.timeline_preview. The rules below are
numbered in docs/attribution/timeline.md; change both together and raise
TIMELINE_RULES_VERSION (goodall.attribution.timeline_entries).

How a conversation's steps become entries:

1. A conversation's steps are in its whole transcript,
   `.system_generated/logs/transcript_full.jsonl`, and in its chunks,
   `.system_generated/logs/chunks/transcript_full/*.jsonl`, which hold the
   same steps in pieces. The whole transcript is read first, then each
   chunk in order of its name, and a step is read once, from the first
   file that holds its `step_index`: `agy` writes the whole transcript only
   after a turn ends, so a step may be in a chunk alone.
2. Each step with a time (its `created_at`) is one entry of kind `entry`,
   at a moment (no duration), its position the line's number counting from
   1. A line with no time, or that is not JSON, is in no entry, and is
   counted.
3. Its actor and actor label rule are empty: no versioned rule decides who
   wrote an Antigravity step yet (AGENTS.md, invariant 3), so none is
   guessed from its `source`.
4. Its line type is the step's `type` when that is one Antigravity is known
   to write (ANTIGRAVITY_STEP_TYPES), and empty otherwise.
5. Its source application is the application folder's
   (SOURCE_APPLICATIONS_BY_ANTIGRAVITY_FOLDER), since a step does not name
   the application that wrote it.

Nothing else is read from a step: no text a person or a model wrote, no
tool's name and no model is kept, or shown in a problem.
"""

import stat
from collections.abc import Collection
from pathlib import Path, PurePosixPath

from goodall.attribution.timeline_entries import (
    ANTIGRAVITY_STEP_TYPES,
    KIND_ENTRY,
    OTHER_SOURCE_APPLICATION,
    SOURCE_ANTIGRAVITY,
    SOURCE_APPLICATIONS_BY_ANTIGRAVITY_FOLDER,
    RawRecordPointer,
    SourceEntries,
    TimelineEntry,
)
from goodall.attribution.transcript_lines import UnreadableLine, numbered_records
from goodall.capture import antigravity_family
from goodall.capture.source_applications import zoned_time
from goodall.capture.verbatim_copies import describe_error, status_or_none


def entries_from_gemini_folder(
    gemini_folder: Path,
    kept_in: str,
    path_inside: PurePosixPath,
    conversations: Collection[tuple[str, str]] | None = None,
) -> SourceEntries:
    """Every entry from the conversations in a folder laid out like `~/.gemini`, in no particular order.

    - `gemini_folder` holds the application folders. Nothing in it is written.
    - `kept_in` and `path_inside` make each entry's pointer: the folder the
      raw record is kept in, and where `gemini_folder` is inside it. A
      pointer's path is `path_inside` followed by the transcript's path
      inside `gemini_folder`.
    - `conversations`, when given, are the conversations to read, each as
      (application folder name, conversation id); every other is passed
      over. None reads every conversation.

    Never raises for anything on the disk: a file or folder that cannot be
    read becomes a problem naming it, and the rest are still read. An
    application folder that is a symbolic link is not followed.
    """
    gathered = SourceEntries()
    for application_folder_name in antigravity_family.APPLICATION_FOLDER_NAMES:
        application_folder = gemini_folder / application_folder_name
        try:
            folder_status = status_or_none(application_folder)
            if folder_status is None:
                continue
            if stat.S_ISLNK(folder_status.st_mode):
                gathered.problems.append(
                    f"The Antigravity folder {application_folder} is a symbolic link, which goodall does not follow."
                )
                continue
            conversation_ids = antigravity_family.list_conversations(application_folder)
        except OSError as error:
            gathered.problems.append(f"The Antigravity folder {application_folder}: {describe_error(error)}.")
            continue
        source_application = SOURCE_APPLICATIONS_BY_ANTIGRAVITY_FOLDER.get(
            application_folder_name, OTHER_SOURCE_APPLICATION
        )
        for conversation in conversation_ids:
            if conversations is not None and (application_folder_name, conversation) not in conversations:
                continue
            gathered.add(
                entries_from_conversation(
                    application_folder, conversation, source_application, kept_in, path_inside / application_folder_name
                )
            )
    return gathered


def entries_from_conversation(
    application_folder: Path,
    conversation: str,
    source_application: str,
    kept_in: str,
    path_inside: PurePosixPath,
) -> SourceEntries:
    """The entries of one conversation, each step read once (rule 1). Never raises for anything on the disk."""
    gathered = SourceEntries()
    try:
        record_files = antigravity_family.record_files_of(application_folder, conversation)
    except OSError as error:
        gathered.problems.append(
            f"The Antigravity conversation folder {application_folder / 'brain' / conversation}: "
            f"{describe_error(error)}."
        )
        return gathered
    steps_read: set[int] = set()
    for record_file in record_files:
        raw_record = RawRecordPointer(kept_in, path_inside / record_file.as_posix())
        try:
            entries_from_transcript(
                application_folder / record_file, raw_record, source_application, steps_read, gathered
            )
        except FileNotFoundError:
            # The whole transcript is not written yet, or the conversation has its database alone.
            continue
        except OSError as error:
            gathered.problems.append(
                f"The Antigravity transcript {application_folder / record_file}: {describe_error(error)}."
            )
    return gathered


def entries_from_transcript(
    transcript: Path,
    raw_record: RawRecordPointer,
    source_application: str,
    steps_read: set[int],
    gathered: SourceEntries,
) -> None:
    """Add to `gathered` an entry for each step in one transcript file not already in `steps_read` (rules 1 to 5).

    Raises OSError when the file cannot be read. A step with no
    `step_index` cannot be matched across files, so it is read wherever it is.
    """
    for line_number, record in numbered_records(transcript):
        if isinstance(record, UnreadableLine):
            gathered.without_a_time += 1
            continue
        started_at = zoned_time(record, "created_at")
        if started_at is None:
            gathered.without_a_time += 1
            continue
        step_index = record.get("step_index")
        # Trap: True is an int to Python.
        if isinstance(step_index, int) and not isinstance(step_index, bool):
            if step_index in steps_read:
                continue
            steps_read.add(step_index)
        step_type = record.get("type")
        line_type = None
        if isinstance(step_type, str) and step_type in ANTIGRAVITY_STEP_TYPES:
            line_type = step_type
        gathered.entries.append(
            TimelineEntry(
                started_at=started_at,
                duration_seconds=None,
                source=SOURCE_ANTIGRAVITY,
                kind=KIND_ENTRY,
                actor=None,
                raw_record=raw_record,
                position=line_number,
                source_application=source_application,
                line_type=line_type,
            )
        )

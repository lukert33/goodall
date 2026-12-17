"""Claude Code's file-edit backups: how a backup is named, which backups a transcript names, and which one to choose.

Claude Code backs up a file before its agent changes it, and goodall copies
those backups with the Claude session (goodall.capture.claude_family). Two
readers need to find the backup that held a file at a given moment:

- goodall.attribution.timeline_claude, to point a change to the agent's
  memory at the backup holding the memory's text before it (timeline rule 7,
  docs/attribution/timeline.md).
- goodall.analysis.analysis_layers.document_fidelity.delegated_edits, to
  read a delegated edit's before-state and the versions after it (its rules
  c to e, docs/analysis/analysis-layers/document_fidelity.md).

The mapping lives here, in attribution, so that both share one copy: the
analysis layers may import attribution, and attribution imports none of
them (invariant 8, ADR 0033). Standard library only. Nothing here reads a
backup's text; it only finds the file.

What the mapping relies on. It was worked out from the development account's
own Claude Code 2.1 transcripts and file-history folders on 2026-11-30, by
reading their structure and never their text:

- Claude Code keeps a Claude session's backups in
  `file-history/<session id>/` in its config folder, which
  goodall.capture.claude_family copies to
  `claude-config/<config folder, dashed>/file-history/<session id>/` in the
  log directory. A backup is named `<file key>@v<version>`. The file key is
  the first 16 hex digits of the SHA-256 of the file's absolute path: it
  held for every backup named in 345 transcripts whose file an edit tool
  had named. file_key_for computes it from a tool call's own path, so a
  file is named the same whether or not a backup of it exists.
- A `file-history-snapshot` line follows each prompt the person sends. Its
  `snapshot.trackedFileBackups` maps each file the agent has edited in the
  Claude session to the latest backup: `backupFileName`, `version` and
  `backupTime`. When the file changed since its last backup, a new version
  is taken at that moment; otherwise the old entry is repeated, with its
  own older time. `backupFileName` is null when there is no copy to keep
  (the file did not exist).
- Version 1 is taken just before the agent's first edit of the file in the
  Claude session, and is in no snapshot line. So it is at or before every
  edit of that file in the session. A file the agent created has none.
- Subagents' transcripts hold no snapshot lines. A subagent's edit is read
  against the snapshots of the Claude session whose folder holds it.

So the backup chosen for a change is exact for the first change of a file
in each turn, and for later changes in the same turn it is the file as the
turn began.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from goodall.capture import claude_family
from goodall.capture.verbatim_copies import list_folders

# The folder, in each copy of a Claude config folder, holding file-edit backups.
FILE_HISTORY_FOLDER_NAME = "file-history"

# How many hex digits of the SHA-256 of a file's path Claude Code names its backups with.
FILE_KEY_LENGTH = 16

# The transcript line that names the latest backup of each file the agent has edited.
SNAPSHOT_LINE_TYPE = "file-history-snapshot"


@dataclass(frozen=True)
class NamedBackup:
    """A backup a `file-history-snapshot` line names: which file, which version, and when Claude Code took it."""

    file_key: str
    version: int
    backup_at: datetime


def file_key_for(file_path: str) -> str:
    """The name Claude Code gives a file's backups: the first 16 hex digits of the SHA-256 of its path.

    It names one file across changes and backups without holding its path,
    which ADR 0019 keeps out of derived data. See the module docstring for
    how the rule was checked.
    """
    return hashlib.sha256(file_path.encode("utf-8")).hexdigest()[:FILE_KEY_LENGTH]


def backups_named_in(record: dict[str, object]) -> list[NamedBackup]:
    """Every backup one `file-history-snapshot` line names; one with no file, version or zoned time is passed over.

    Any other line names none. The paths the snapshot is keyed by are never read.
    """
    named: list[NamedBackup] = []
    if record.get("type") != SNAPSHOT_LINE_TYPE:
        return named
    snapshot = record.get("snapshot")
    if not isinstance(snapshot, dict):
        return named
    tracked_file_backups = snapshot.get("trackedFileBackups")
    if not isinstance(tracked_file_backups, dict):
        return named
    for backup in tracked_file_backups.values():
        if not isinstance(backup, dict):
            continue
        backup_file_name = backup.get("backupFileName")
        version = backup.get("version")
        backup_time = backup.get("backupTime")
        if not isinstance(backup_file_name, str) or "@" not in backup_file_name:
            continue
        if not isinstance(version, int) or isinstance(version, bool) or not isinstance(backup_time, str):
            continue
        try:
            backup_at = datetime.fromisoformat(backup_time)
        except ValueError:
            continue
        if backup_at.tzinfo is None:
            continue
        file_key = backup_file_name.partition("@")[0]
        named.append(NamedBackup(file_key, version, backup_at))
    return named


def choose_before_backup(
    named_backups: list[NamedBackup], file_key: str, changed_at: datetime, first_backup_kept: bool
) -> int | None:
    """The version of the latest backup of this file taken at or before a change; None when there is none.

    `named_backups` are those the Claude session's snapshot lines name.
    `first_backup_kept` says whether version 1, which no snapshot names,
    is in the copy: it was taken at the first change of the file, so it is
    at or before every change and is chosen when no named backup is. Two
    backups at one moment: the higher version is the later.
    """
    chosen: NamedBackup | None = None
    for named_backup in named_backups:
        if named_backup.file_key != file_key or named_backup.backup_at > changed_at:
            continue
        if chosen is None or (named_backup.backup_at, named_backup.version) > (chosen.backup_at, chosen.version):
            chosen = named_backup
    if chosen is not None:
        return chosen.version
    if first_backup_kept:
        return 1
    return None


def choose_after_backup(named_backups: list[NamedBackup], file_key: str, last_changed_at: datetime) -> int | None:
    """The version of the file's next backup: the earliest named with a time after the last change; or None.

    A snapshot that names an older backup again keeps that backup's own
    time, so only a backup taken after the changes can be chosen. Two
    backups at one moment: the lower version is the earlier.
    """
    chosen: NamedBackup | None = None
    for named_backup in named_backups:
        if named_backup.file_key != file_key or named_backup.backup_at <= last_changed_at:
            continue
        if chosen is None or (named_backup.backup_at, named_backup.version) < (chosen.backup_at, chosen.version):
            chosen = named_backup
    if chosen is None:
        return None
    return chosen.version


def claude_session_transcript(path: PurePosixPath) -> tuple[str, PurePosixPath] | None:
    """The Claude session a copied transcript belongs to, and that session's own transcript, by path in the logs.

    A session's transcript is `transcripts/<project folder>/<session id>.jsonl`;
    a subagent's is under `transcripts/<project folder>/<session id>/`
    (goodall.capture.claude_family). None for a path of neither shape.
    """
    parts = path.parts
    if len(parts) < 3 or parts[0] != claude_family.TRANSCRIPTS_FOLDER_NAME:
        return None
    project_folder_name = parts[1]
    if len(parts) == 3:
        claude_session = PurePosixPath(parts[2]).stem
    else:
        claude_session = parts[2]
    session_transcript = PurePosixPath(parts[0], project_folder_name, f"{claude_session}.jsonl")
    return claude_session, session_transcript


def find_backup(log_directory: Path, claude_session: str, file_key: str, version: int) -> PurePosixPath | None:
    """Where the log directory keeps this backup, by its path inside the log directory; None when it is in no copy.

    Every copy of a Claude config folder is looked in, in order by name,
    since the timeline cannot know which config folder a session used.
    """
    copies_folder = log_directory / claude_family.CLAUDE_CONFIG_COPIES_FOLDER_NAME
    try:
        config_copy_names = list_folders(copies_folder)
    except OSError:
        return None
    for config_copy_name in config_copy_names:
        backup = PurePosixPath(
            claude_family.CLAUDE_CONFIG_COPIES_FOLDER_NAME,
            config_copy_name,
            FILE_HISTORY_FOLDER_NAME,
            claude_session,
            f"{file_key}@v{version}",
        )
        if (log_directory / backup).is_file():
            return backup
    return None

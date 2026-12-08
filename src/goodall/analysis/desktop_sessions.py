"""What the Claude desktop app's own session files say about each Claude Code session, read in place.

The desktop app keeps one small JSON file for each Code tab session it
knows of, at
`~/Library/Application Support/Claude/claude-code-sessions/<id>/<id>/local_<id>.json`.
The preview report (goodall.analysis.preview_report) reads two things from
them: which sessions another agent or the app started rather than the
person, and which sessions the app knows of whose transcript is no longer
on this Mac.

Who calls it: goodall.analysis.preview_report. Standard library only.

Decisions a reader would otherwise reverse-engineer:

- Only the fields named in `DesktopSession` are read: the transcript's
  session id (`cliSessionId`), the folder (`cwd`), two times, and whether
  three markers are there. The file also holds the session's title and
  other text a person or a model wrote; none of it is kept or shown.
- A session counts as started by another agent or the app when its file
  has a `spawnedFrom` or `remoteControlSpawn` object, or
  `steeredByRemoteClient` is true. These are the markers the owner named
  after the authorship spike of 8 December 2026 (Beads issue
  goodall-1wj.5). Trap: `spawnedFrom` is also written for a fork the
  person made (it then holds `userFork`); this version counts that as
  started by another, as the spike's rule does.
- A session with no file is not known to be started by another, so the
  report counts it as the person's and says how many sessions had a file.
  Sessions started in a terminal never have one.
- A file that cannot be read, or is not a JSON object, is passed over and
  becomes a problem naming the file, never what is in it.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

# Where the desktop app keeps its session files, inside the home folder.
DESKTOP_SESSIONS_FOLDER = Path("Library") / "Application Support" / "Claude" / "claude-code-sessions"


@dataclass(frozen=True)
class DesktopSession:
    """What one desktop session file says, by the fields goodall reads.

    - `session_id` is the session's transcript id (`cliSessionId`).
    - `cwd` is the folder it worked in, None when the file names none.
    - `created_at` and `last_activity_at` are None when missing.
    - `started_by_another` is true when the file marks the session as
      started by another agent or the app (see the module docstring).
    """

    session_id: str
    cwd: Path | None
    created_at: datetime | None
    last_activity_at: datetime | None
    started_by_another: bool


def desktop_sessions_folder() -> Path:
    """Where the desktop app keeps its session files for this account."""
    return Path.home() / DESKTOP_SESSIONS_FOLDER


def read_desktop_sessions(folder: Path, problems: list[str]) -> dict[str, DesktopSession]:
    """Every desktop session file in `folder`, keyed by its transcript's session id.

    A folder that is not there gives none, without a problem: a Mac with no
    desktop app has none. Each file that cannot be read adds a sentence to
    `problems`.
    """
    sessions: dict[str, DesktopSession] = {}
    if not folder.is_dir():
        return sessions
    for session_file in sorted(folder.glob("*/*/local_*.json")):
        try:
            document = json.loads(session_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            problems.append(f"The desktop app's session file {session_file} could not be read.")
            continue
        if not isinstance(document, dict):
            problems.append(f"The desktop app's session file {session_file} is not in the shape goodall knows.")
            continue
        session_id = document.get("cliSessionId")
        if not isinstance(session_id, str) or session_id == "":
            continue
        cwd = document.get("cwd")
        sessions[session_id] = DesktopSession(
            session_id=session_id,
            cwd=Path(cwd) if isinstance(cwd, str) and Path(cwd).is_absolute() else None,
            created_at=time_from_milliseconds(document.get("createdAt")),
            last_activity_at=time_from_milliseconds(document.get("lastActivityAt")),
            started_by_another=is_started_by_another(document),
        )
    return sessions


def is_started_by_another(document: dict[str, object]) -> bool:
    """True when a desktop session file marks its session as started by another agent or the app."""
    if isinstance(document.get("spawnedFrom"), dict):
        return True
    if isinstance(document.get("remoteControlSpawn"), dict):
        return True
    return document.get("steeredByRemoteClient") is True


def time_from_milliseconds(value: object) -> datetime | None:
    """A time the desktop app wrote as milliseconds since 1970, or None when it is not one."""
    # A bool is an int in Python, and never a time.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None

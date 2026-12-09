"""Which Claude Code sessions the Claude desktop app's own files mark as started by another agent or the app.

The desktop app keeps one small JSON file for each Code tab session it
knows of, at
`~/Library/Application Support/Claude/claude-code-sessions/<id>/<id>/local_<id>.json`.
The preview report's steer section (goodall.analysis.preview_report) needs
one thing from them that the backfill inventory
(goodall.capture.backfill_inventory, which reads the same files for a
session's folder and times) does not keep: whether the session was
started by another agent or the app rather than the person.

Who calls it: goodall.analysis.preview_report. Standard library only.

Decisions a reader would otherwise reverse-engineer:

- Only `cliSessionId` and whether three markers are there are read. The
  file also holds the session's title and other text a person or a model
  wrote; none of it is kept or shown.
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
- The markers live here rather than in the inventory because only the
  report uses them, and the inventory keeps no more than a listing needs.
"""

import json
from pathlib import Path


def read_sessions_started_by_another(folder: Path, problems: list[str]) -> dict[str, bool]:
    """For each session id a desktop file in `folder` names, whether the file marks it as started by another.

    A folder that is not there gives none, without a problem: a Mac with no
    desktop app has none. Each file that cannot be read adds a sentence to
    `problems`.
    """
    started_by_another: dict[str, bool] = {}
    if not folder.is_dir():
        return started_by_another
    for session_file in sorted(folder.glob("*/*/local_*.json")):
        try:
            document = json.loads(session_file.read_bytes())
        except (OSError, ValueError, RecursionError):
            problems.append(f"The desktop app's session file {session_file} could not be read.")
            continue
        if not isinstance(document, dict):
            problems.append(f"The desktop app's session file {session_file} is not in the shape goodall knows.")
            continue
        session_id = document.get("cliSessionId")
        if not isinstance(session_id, str) or session_id == "":
            continue
        started_by_another[session_id] = is_started_by_another(document)
    return started_by_another


def is_started_by_another(document: dict[str, object]) -> bool:
    """True when a desktop session file marks its session as started by another agent or the app."""
    if isinstance(document.get("spawnedFrom"), dict):
        return True
    if isinstance(document.get("remoteControlSpawn"), dict):
        return True
    return document.get("steeredByRemoteClient") is True

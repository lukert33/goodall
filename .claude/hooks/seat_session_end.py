#!/usr/bin/env python3
"""Claude Code hook: free the seat of an agent session that ended without handing off.

Why this exists. A seat is held by one agent session at a time (ADR 0032).
An agent session normally ends with a handoff, which frees its seat. When a
window is simply closed, nothing frees it, and the seat would refuse every
later session until the owner released it by hand. This hook frees it and
has the seat's record say that no handoff note was left, so the next holder
knows not to trust the last note.

Who calls it. Claude Code, through `.claude/settings.json`, as a SessionEnd
hook, with the hook's JSON on standard input.

What it does. It starts `tools/seat.py session-end` with this session's id
and returns at once. The seat command does nothing when the session holds no
seat, which is the case after a handoff.

Design decisions a reader would otherwise have to reverse-engineer:

- It does not wait. Claude Code gives a hook very little time as a session
  closes, and the seat command asks Beads several questions. The command is
  started as a process of its own (`start_new_session=True`), so it carries
  on after this hook and Claude Code have gone.
- Nothing can be reported: the session is over, and nobody is reading. If
  the seat command fails, the seat stays held, and the next agent session
  that wants it is told how the owner can release it.
- A session that is resumed later is given its seat back by the seat
  command, when the seat is still free and nothing was written in between.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling that runs before the `goodall` package is importable.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SEAT_COMMAND = Path(__file__).resolve().parent.parent.parent / "tools" / "seat.py"


def session_id_from_hook_input() -> str:
    """The ending session's id, or "" when the input cannot be read."""
    try:
        hook_input = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        return ""
    if not isinstance(hook_input, dict):
        return ""
    session = hook_input.get("session_id")
    if not isinstance(session, str):
        return ""
    return session


def main() -> int:
    session = session_id_from_hook_input()
    if not session:
        return 0

    try:
        subprocess.Popen(
            [sys.executable, str(SEAT_COMMAND), "session-end", "--session", session],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass  # Nobody is left to tell. The seat stays held until the owner releases it.
    return 0


if __name__ == "__main__":
    sys.exit(main())

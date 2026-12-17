#!/usr/bin/env python3
"""Claude Code hook: give an agent session its seat as the session starts.

Why this exists. Every agent session that works on goodall holds one seat
(ADR 0032), and the agent needs the seat's charter and the last handoff note
before it does anything. The seat command (`tools/seat.py`) knows how to
wake a seat; this hook runs it at the right moment and hands what it prints
to the agent.

Who calls it. Claude Code, through `.claude/settings.json`, as a SessionStart
hook, with the hook's JSON on standard input. That is at the start of a new
session and again after a resume, a `/clear` or a compaction.

What it does. It runs `tools/seat.py session-start` with this session's id.
The seat command then does one of three things: wakes the seat named in the
GOODALL_SEAT environment variable, which is how a session is launched as a
seat; gives back the seat this session already holds; or, for a session started
without GOODALL_SEAT, prints the roster and tells the agent it is a
consulting session (ADR 0042), with what that allows.

Design decisions a reader would otherwise have to reverse-engineer:

- The hook holds no logic about seats. It only passes things along, so that
  an agent in another tool gets the same behavior by running the seat
  command itself.
- It always exits 0. A seat that is held, or a Beads database that will not
  open, is something to tell the person about, never a reason to stop a
  session from starting.
- When `bd` is not on the PATH and no seat was asked for, the account is
  one where nobody develops goodall, such as an eval account (a standard
  account that cannot install Beads). The hook says in one line that the
  session holds no seat and that nothing needs installing, instead of
  reporting a Beads failure. A seat asked for with GOODALL_SEAT still fails
  loudly, because then the person did want one.
- When the seat command fails, the person is told through `systemMessage`
  and the agent through `additionalContext`, because the person chose the
  seat and the agent must know not to work as it.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling that runs before the `goodall` package is importable.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SEAT_COMMAND = Path(__file__).resolve().parent.parent.parent / "tools" / "seat.py"
# Longer than one Beads call in tools/seat.py (BEADS_TIMEOUT_SECONDS), so a
# busy Beads database slows a session's start instead of leaving it with no
# seat; .claude/settings.json gives the hook longer still. A test holds both.
SEAT_COMMAND_TIMEOUT_SECONDS = 150

# Used only when Claude Code sends no session id, which it always should.
SESSION_ID_WHEN_NONE_IS_GIVEN = "no-session-id"


def read_hook_input() -> dict[str, object]:
    """Read the JSON Claude Code sends on standard input; {} if unreadable."""
    try:
        hook_input = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(hook_input, dict):
        return {}
    return hook_input


def run_seat_command(session: str, seat_key: str, working_directory: str) -> tuple[bool, str]:
    """Run `seat.py session-start` and return (succeeded, what it said)."""
    arguments = [sys.executable, str(SEAT_COMMAND), "session-start", "--session", session]
    if seat_key:
        arguments += ["--seat", seat_key]
    try:
        completed = subprocess.run(
            arguments,
            capture_output=True,
            text=True,
            cwd=working_directory,
            timeout=SEAT_COMMAND_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"The seat command could not be run: {error}"
    if completed.returncode != 0:
        return False, completed.stderr.strip()
    return True, completed.stdout.strip()


NO_BEADS_MESSAGE = (
    "Beads (`bd`) is not installed in this account, so this session holds no seat. An eval account "
    "needs no seat, and nothing needs installing: do not install Beads or use sudo."
)


def main() -> int:
    hook_input = read_hook_input()

    session = hook_input.get("session_id")
    if not isinstance(session, str) or not session:
        session = SESSION_ID_WHEN_NONE_IS_GIVEN
    working_directory = hook_input.get("cwd")
    if not isinstance(working_directory, str) or not Path(working_directory).is_dir():
        working_directory = str(Path.cwd())
    seat_key = os.environ.get("GOODALL_SEAT", "").strip()

    if not seat_key and shutil.which("bd") is None:
        output_without_beads = {
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": NO_BEADS_MESSAGE}
        }
        print(json.dumps(output_without_beads))
        return 0

    succeeded, text = run_seat_command(session, seat_key, working_directory)

    output: dict[str, object] = {}
    if succeeded:
        context = text
    else:
        output["systemMessage"] = text
        context = (
            "This agent session could not be given a seat (ADR 0032). What the seat command said:\n\n"
            f"{text}\n\n"
            "Tell the person in your first reply. If a seat was refused, do not work as this seat."
        )
    output["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": context}
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())

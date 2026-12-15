#!/usr/bin/env python3
"""A stand-in for the `tmux` command, for the tests of the factory's runner.

The runner (`tools/factory/factory_runner.py`, ADR 0035) starts each seat's agent
session in a tmux session of its own, and asks tmux whether that session is
still there. Its tests must not start a real agent, so they put this script
on PATH under the name `tmux`. It starts nothing: it keeps the names of the
sessions it was asked to start in one JSON file, named by the
FAKE_TMUX_STATE environment variable, and answers from that file.

It answers only the commands the runner uses, the way tmux 3.5a does
(checked against its manual on 2026-12-04; tmux was not installed on the
Mac this was written on, so the checks were not made by hand):

    tmux new-session -d -s <name> -c <folder> <shell command>
    tmux has-session -t <name>       exit 0 when the session exists, 1 when not
    tmux kill-session -t <name>

Like the real one, `-t` takes the start of a name when no session has the
whole of it (tried by hand on 2026-12-15), so a session whose name begins
with another's is found, and ended, in its place.

A test ends a session, the way an agent finishing its work does, by taking
its name out of the file.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def value_after(arguments: list[str], option: str) -> str:
    return arguments[arguments.index(option) + 1]


def session_called(target: str, sessions: dict[str, dict[str, str]]) -> str | None:
    """The session `-t <target>` means: the one with that name, else the only one whose name begins with it."""
    if target in sessions:
        return target
    matches = [name for name in sessions if name.startswith(target)]
    if len(matches) == 1:
        return matches[0]
    return None


def main(arguments: list[str]) -> int:
    state_path = Path(os.environ["FAKE_TMUX_STATE"])
    state: dict[str, dict[str, dict[str, str]]] = {"sessions": {}}
    if state_path.exists():
        state = json.loads(state_path.read_text())
    sessions = state["sessions"]
    command = arguments[0]

    if command == "has-session":
        name = value_after(arguments, "-t")
        if session_called(name, sessions) is not None:
            return 0
        print(f"can't find session: {name}", file=sys.stderr)
        return 1

    if command == "new-session":
        name = value_after(arguments, "-s")
        if name in sessions:
            print(f"duplicate session: {name}", file=sys.stderr)
            return 1
        sessions[name] = {"folder": value_after(arguments, "-c"), "shell_command": arguments[-1]}

    elif command == "kill-session":
        name = value_after(arguments, "-t")
        session = session_called(name, sessions)
        if session is None:
            print(f"can't find session: {name}", file=sys.stderr)
            return 1
        del sessions[session]

    else:
        print(f"fake tmux: no such command {command}", file=sys.stderr)
        return 1

    state_path.write_text(json.dumps(state))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

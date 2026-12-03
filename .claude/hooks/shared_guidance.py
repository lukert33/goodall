#!/usr/bin/env python3
"""Claude Code hook: say so when the owner's cross-project guidance is missing.

Why this exists. AGENTS.md imports `~/repos/workways/AGENTS.md`, the project
owner's private notes on how they like to work with agents in every project.
That file lives in a separate private repository, so it is on a machine only
if someone cloned it there. Claude Code's documentation does not promise
any warning for an import it cannot find, so the agent could work without
that guidance while everyone believes it has it. This hook makes the gap
visible.

What it cannot see. The first time a project imports a file from outside
itself, Claude Code asks the person to approve it. If they decline, the
import stays off although the file exists, and this hook stays quiet.

Who calls it. Claude Code, through `.claude/settings.json`, as a SessionStart
hook. When the file is missing it prints one JSON object on standard output:

- `systemMessage` is shown to the person at the keyboard.
- `hookSpecificOutput.additionalContext` goes to the agent, which is asked to
  repeat it, in case the person missed the first.

When the file is there it prints nothing.

Design decisions a reader would otherwise have to reverse-engineer:

- It always exits 0. A missing file is worth a warning, never a reason to
  stop a session: a contributor who is not the owner cannot get the file.
- It checks only that the file exists. Whether the clone is up to date is
  the owner's business, and asking the remote would mean a network call at
  the start of every session.
- The path is also written in AGENTS.md, as the import itself. A test
  (`tests/repository/test_shared_guidance_hook.py`) keeps the two the same.
- Standard library only. This file is repository tooling that runs before
  the `goodall` package is importable.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SHARED_GUIDANCE = "~/repos/workways/AGENTS.md"
SHARED_GUIDANCE_REPOSITORY = "git@github.com:lukert33/workways.git"


def message_for_person() -> str:
    return (
        f"AGENTS.md imports {SHARED_GUIDANCE}, the owner's cross-project guidance, and that file is not "
        "on this machine, so this session runs without it. If you are the owner, run "
        f"`git clone {SHARED_GUIDANCE_REPOSITORY} ~/repos/workways` and start a new session. "
        "The repository is private: anyone else can carry on without it."
    )


def message_for_agent() -> str:
    return (
        f"AGENTS.md imports {SHARED_GUIDANCE}, but that file is not on this machine, so the section "
        '"The owner\'s ways of working across projects" is empty for this session. Tell the person so in '
        f"your first reply, and that the owner can fix it with `git clone {SHARED_GUIDANCE_REPOSITORY} "
        "~/repos/workways` followed by a new session. Then carry on with the guidance in AGENTS.md itself."
    )


def main() -> int:
    if Path(SHARED_GUIDANCE).expanduser().is_file():
        return 0

    output = {
        "systemMessage": message_for_person(),
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message_for_agent()},
    }
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())

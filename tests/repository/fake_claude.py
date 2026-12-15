#!/usr/bin/env python3
"""A stand-in for the `claude` command, for the tests of the factory.

The factory (`tools/factory.py`) asks an agent for each judgment it needs:
which seat an issue belongs to, and whether a pull request should merge. It
asks by running Claude Code in print mode, with the question on standard
input. Its tests must not start a real agent, so they put this script on PATH
under the name `claude`.

The answers are in a JSON file named by the FAKE_CLAUDE_ANSWERS environment
variable: an object whose keys are pieces of text and whose values are what
the agent says. The first key found in the question decides the answer, so a
test keys each answer by an issue id. A question no key matches fails, the
way `claude` does when it cannot reach its service.

Every call is added, as one line of JSON, to the file named by
FAKE_CLAUDE_CALLS, so a test can check what was asked, from which folder, and
with which options. The reply has the shape of `claude -p --output-format
json` (checked by hand against Claude Code 2.1.326 on 2026-12-04).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main(arguments: list[str]) -> int:
    question = sys.stdin.read()

    calls_file = os.environ.get("FAKE_CLAUDE_CALLS", "")
    if calls_file:
        call = {
            "arguments": arguments,
            "question": question,
            "working_directory": str(Path.cwd().resolve()),
            "seat": os.environ.get("GOODALL_SEAT", ""),
        }
        with open(calls_file, "a") as calls:
            calls.write(json.dumps(call) + "\n")

    if os.environ.get("FAKE_CLAUDE_SIGNED_OUT"):
        # What `claude -p --output-format json` does when its login has expired (checked 2026-12-15):
        # exit 1, nothing on standard error, the reason in the JSON on standard output.
        reply = {"type": "result", "is_error": True, "result": "Failed to authenticate: OAuth token has expired"}
        print(json.dumps(reply))
        return 1

    answers: dict[str, str] = json.loads(Path(os.environ["FAKE_CLAUDE_ANSWERS"]).read_text())
    for piece_of_text, answer in answers.items():
        if piece_of_text in question:
            reply = {
                "type": "result",
                "is_error": False,
                "result": answer,
                "session_id": "fake-session",
                # Claude Code names each model that did work, with what it cost, under this key.
                "modelUsage": {os.environ.get("FAKE_CLAUDE_MODEL", "claude-fake-judge-1"): {"costUSD": 0.01}},
            }
            print(json.dumps(reply))
            return 0

    print("fake claude: no answer was prepared for this question", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""A stand-in for macOS's `osascript`, for the tests of the factory.

The factory tells the owner, with a macOS notification, when something new
waits on them (`tools/factory/factory_owner.py`). A test must not put a real
notification on the screen of whoever runs it, so `FactoryWorkspace` puts
this script on PATH under the name `osascript`. It writes each call's
arguments as one JSON line to the file named by FAKE_OSASCRIPT_CALLS.
When FAKE_OSASCRIPT_COMPLAINT is set, it fails as `osascript` does when it
cannot run a script: that text on standard error and exit code 1.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main(arguments: list[str]) -> int:
    with Path(os.environ["FAKE_OSASCRIPT_CALLS"]).open("a") as calls:
        calls.write(json.dumps(arguments) + "\n")
    complaint = os.environ.get("FAKE_OSASCRIPT_COMPLAINT", "")
    if complaint:
        print(complaint, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

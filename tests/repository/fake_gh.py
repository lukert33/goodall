#!/usr/bin/env python3
"""A stand-in for the `gh` command, for the tests of the factory's merge review.

The merge review (`tools/factory_review.py`, ADR 0035) reads a pull request
from GitHub and posts each seat's verdict on it as a comment. Its tests
must not touch GitHub, so they put this script on PATH under the name `gh`.
It keeps its pull requests in one JSON file, named by the FAKE_GH_STATE
environment variable, and answers only the commands the review uses:

    gh pr view <number or address> --json <fields>
    gh pr comment <number> --body-file <file>
    gh pr list --state open --json <fields> --limit <n>

`gh pr view` prints the fields a test stored for the pull request, in the
shape the real `gh` gives (checked by hand against gh on 2026-12-04). A
comment is kept in the file, so a test can read what was posted.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main(arguments: list[str]) -> int:
    state_path = Path(os.environ["FAKE_GH_STATE"])
    state: dict[str, dict[str, object]] = json.loads(state_path.read_text())
    pull_requests = state["pull_requests"]

    if arguments[:2] == ["pr", "list"]:
        # Every open pull request, with every field stored; the real `gh` prints only those asked for.
        listed = []
        for pull_request in pull_requests.values():
            assert isinstance(pull_request, dict)
            if pull_request.get("state", "OPEN") == "OPEN":
                listed.append(pull_request)
        print(json.dumps(listed))
        return 0

    if arguments[:2] not in (["pr", "view"], ["pr", "comment"]):
        print(f"fake gh: no such command {' '.join(arguments[:2])}", file=sys.stderr)
        return 1

    # A pull request is named by its number or by its address, which ends in the number.
    number = arguments[2].rstrip("/").split("/")[-1]
    pull_request = pull_requests.get(number)
    if pull_request is None:
        print(f"GraphQL: Could not resolve to a PullRequest with the number of {number}.", file=sys.stderr)
        return 1

    if arguments[1] == "view":
        print(json.dumps(pull_request))
        return 0

    body = Path(arguments[arguments.index("--body-file") + 1]).read_text()
    comments = state.setdefault("comments", {})
    posted = comments.setdefault(number, [])
    assert isinstance(posted, list)
    posted.append(body)
    state_path.write_text(json.dumps(state))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

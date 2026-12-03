#!/usr/bin/env python3
"""A stand-in for the `bd` command, for the tests of the seat command.

The seat command (`tools/seat.py`) keeps each seat's name, its handoff notes
and whether it is held on one Beads issue. Its tests must not touch the real
Beads database, so they put this script on PATH under the name `bd`. It keeps
its issues in one JSON file, named by the FAKE_BD_STATE environment variable,
and answers only the handful of `bd` commands the seat command uses, in the
shapes the real `bd` gives (checked by hand against bd on 2026-12-03).

A file named `bd-fails` beside the state file makes every call fail, the way
`bd` does when it cannot open its database. A file named `bd-push-fails`
makes only `bd dolt push` fail, the way it does with no network.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def option_values(arguments: list[str], name: str) -> list[str]:
    """Every value given for a repeatable option: `--set-metadata a=1 --set-metadata b=2`."""
    values: list[str] = []
    for index, argument in enumerate(arguments):
        if argument == name and index + 1 < len(arguments):
            values.append(arguments[index + 1])
    return values


def main(arguments: list[str]) -> int:
    state_path = Path(os.environ["FAKE_BD_STATE"])
    if (state_path.parent / "bd-fails").exists():
        print("Error: failed to open database", file=sys.stderr)
        return 1

    state: dict[str, dict[str, object]] = {"issues": {}, "comments": {}}
    if state_path.exists():
        state = json.loads(state_path.read_text())
    issues = state["issues"]
    comments = state["comments"]
    command = arguments[0]

    if command == "show":
        issue = issues.get(arguments[1])
        if issue is None:
            print(f"Issue {arguments[1]} not found", file=sys.stderr)
            print(json.dumps({"error": "no issues found matching the provided IDs"}))
            return 1
        print(json.dumps([issue]))
        return 0

    if command == "create":
        issue_id = option_values(arguments, "--id")[0]
        issues[issue_id] = {
            "id": issue_id,
            "title": arguments[1],
            "status": option_values(arguments, "-s")[0],
            "issue_type": option_values(arguments, "-t")[0],
            "labels": option_values(arguments, "-l"),
            "description": option_values(arguments, "-d")[0],
        }
        comments[issue_id] = []
        print(issue_id)

    elif command == "update":
        issue = issues[arguments[1]]
        assert isinstance(issue, dict)
        for title in option_values(arguments, "--title"):
            issue["title"] = title
        metadata = issue.setdefault("metadata", {})
        for pair in option_values(arguments, "--set-metadata"):
            key, _, value = pair.partition("=")
            metadata[key] = value
        for key in option_values(arguments, "--unset-metadata"):
            metadata.pop(key, None)

    elif command == "comments" and arguments[1] == "add":
        issue_comments = comments[arguments[2]]
        assert isinstance(issue_comments, list)
        text = Path(option_values(arguments, "-f")[0]).read_text()
        issue_comments.append({"text": text, "created_at": f"2026-12-03T10:00:{len(issue_comments):02d}Z"})

    elif command == "comments":
        print(json.dumps(comments.get(arguments[1], [])))
        return 0

    elif command == "list":
        assignee = option_values(arguments, "--assignee")[0]
        status = option_values(arguments, "--status")[0]
        matching = []
        for issue in issues.values():
            assert isinstance(issue, dict)
            if issue.get("assignee") == assignee and issue.get("status") == status:
                matching.append(issue)
        print(json.dumps(matching))
        return 0

    elif command == "dolt" and arguments[1] == "push":
        if (state_path.parent / "bd-push-fails").exists():
            print("fatal: could not reach the remote", file=sys.stderr)
            return 1
        pushes = state.setdefault("pushes", {})
        pushes[str(len(pushes))] = "dolt push"

    else:
        print(f"fake bd: no such command {command}", file=sys.stderr)
        return 1

    state_path.write_text(json.dumps(state))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

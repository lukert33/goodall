#!/usr/bin/env python3
"""A stand-in for the `bd` command, for the tests of the seat command and the factory.

The seat command (`tools/seat.py`) keeps each seat's name, its handoff notes
and whether it is held on one Beads issue, and the factory (`tools/factory.py`)
reads each seat's queue from Beads and keeps its calibration log there. Their
tests must not touch the real Beads database, so they put this script on PATH
under the name `bd`. It keeps its issues in one JSON file, named by the
FAKE_BD_STATE environment variable, and answers only the handful of `bd`
commands those two use, in the shapes the real `bd` gives (checked by hand
against bd on 2026-12-03 and 2026-12-04).

An issue is ready here when its status is `open`. The real `bd ready` also
leaves out an issue that another open issue blocks; a test that needs a
blocked issue gives it the status `blocked`.

A file named `bd-fails` beside the state file makes every call fail, the way
`bd` does when it cannot open its database. A file named `bd-push-fails`
makes only `bd dolt push` fail, the way it does with no network. A file named
`bd-show-fails-once` makes the next `bd show` fail with "not found" even though the issue
exists, then removes itself: the transient failure seen on 2026-12-04 (goodall-yjt.14).
A file named `bd-update-fails-once` makes the next `bd update` fail with a lock timeout, then removes
itself (goodall-30q). A file named `bd-slow` holding a number of seconds makes every call wait that long before it
answers, the way `bd` does while another process holds its database lock (goodall-g6t.2).
`bd create` with an `--id` that exists fails the way the real one does, and
so does `bd close` on an issue whose assignee is not the actor (goodall-brl).

`bd where` prints the folder `beads` beside the state file, which holds a stand-in Dolt journal that is a
link to the state file: the factory's views notice a write by the journal's size (goodall-g6t.3).

Every call is also appended, as one JSON list of its arguments, to `bd-calls.jsonl` beside the state
file, so a test can count how many times the factory asked Beads (goodall-g6t.1). `bd show` takes
many ids, as the real one does: an id that does not exist is left out of the answer, and with
`--include-comments` each issue carries its comments under `comments` (checked by hand against bd
on 2026-12-08).
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Who the real bd takes a command to come from when it is given no --actor: git's user name.
ACTOR_WHEN_NONE_IS_GIVEN = "Test Person"


def option_values(arguments: list[str], name: str) -> list[str]:
    """Every value given for a repeatable option: `--set-metadata a=1 --set-metadata b=2`."""
    values: list[str] = []
    for index, argument in enumerate(arguments):
        if argument == name and index + 1 < len(arguments):
            values.append(arguments[index + 1])
    return values


def first_option_value(arguments: list[str], names: list[str]) -> str:
    """The value of an option that has a short and a long name, or "" when it is absent."""
    for name in names:
        values = option_values(arguments, name)
        if values:
            return values[0]
    return ""


def ready_issues(issues: dict[str, object], arguments: list[str]) -> list[dict[str, object]]:
    """What `bd ready` lists: open issues, narrowed by assignee and label, most urgent first."""
    assignee = first_option_value(arguments, ["-a", "--assignee"])
    only_unassigned = "-u" in arguments or "--unassigned" in arguments
    wanted_labels = option_values(arguments, "-l") + option_values(arguments, "--label")

    matching: list[dict[str, object]] = []
    for issue in issues.values():
        assert isinstance(issue, dict)
        if issue.get("status") != "open":
            continue
        if only_unassigned and issue.get("assignee"):
            continue
        if assignee and issue.get("assignee") != assignee:
            continue
        labels = issue.get("labels") or []
        assert isinstance(labels, list)
        if not all(label in labels for label in wanted_labels):
            continue
        matching.append(issue)

    def priority_of(issue: dict[str, object]) -> int:
        priority = issue.get("priority", 2)
        assert isinstance(priority, int)
        return priority

    # sorted() is stable, so issues of one priority keep the order they were made in.
    return sorted(matching, key=priority_of)


def main(arguments: list[str]) -> int:
    state_path = Path(os.environ["FAKE_BD_STATE"])
    with (state_path.parent / "bd-calls.jsonl").open("a") as call_log:
        call_log.write(json.dumps(arguments) + "\n")
    slow_file = state_path.parent / "bd-slow"
    if slow_file.exists():
        time.sleep(float(slow_file.read_text()))
    if (state_path.parent / "bd-fails").exists():
        print("Error: failed to open database", file=sys.stderr)
        return 1

    state: dict[str, dict[str, object]] = {"issues": {}, "comments": {}}
    if state_path.exists():
        state = json.loads(state_path.read_text())
    issues = state["issues"]
    comments = state["comments"]
    command = arguments[0]

    if command == "where":
        # The real `bd where` prints the Beads folder first. The workspace puts a stand-in database there
        # whose journal is this state file, so its size changes when, and only when, something is written
        # (goodall-g6t.3).
        print(state_path.parent / "beads")
        return 0

    if command == "update":
        update_fails_once = state_path.parent / "bd-update-fails-once"
        if update_fails_once.exists():
            update_fails_once.unlink()
            print("Error: timed out waiting for the database lock", file=sys.stderr)
            return 1

    if command == "show":
        fail_once = state_path.parent / "bd-show-fails-once"
        if fail_once.exists():
            fail_once.unlink()
            print(f"Issue {arguments[1]} not found", file=sys.stderr)
            return 1
        ids = [argument for argument in arguments[1:] if not argument.startswith("--")]
        if len(ids) > 1 or "--include-comments" in arguments:
            shown: list[dict[str, object]] = []
            for issue_id in ids:
                found = issues.get(issue_id)
                if found is None:
                    continue
                assert isinstance(found, dict)
                one = dict(found)
                if "--include-comments" in arguments:
                    one["comments"] = comments.get(issue_id, [])
                shown.append(one)
            for issue_id in ids:
                if issue_id not in issues:
                    print(f"Issue {issue_id} not found", file=sys.stderr)
            if not shown:
                print(json.dumps({"error": "no issues found matching the provided IDs"}))
                return 1
            print(json.dumps(shown))
            return 0
        issue = issues.get(arguments[1])
        if issue is None:
            print(f"Issue {arguments[1]} not found", file=sys.stderr)
            print(json.dumps({"error": "no issues found matching the provided IDs"}))
            return 1
        print(json.dumps([issue]))
        return 0

    if command == "create":
        # With no --id, bd makes one up. Here it is the next number, so a test can tell the order.
        issue_id = first_option_value(arguments, ["--id"]) or f"goodall-made-{len(issues) + 1}"
        if issue_id in issues:
            print(f"Error: issue {issue_id} already exists", file=sys.stderr)
            return 1
        description = first_option_value(arguments, ["-d"])
        body_file = first_option_value(arguments, ["--body-file"])
        if body_file:
            description = Path(body_file).read_text()
        labels: list[str] = []
        for value in option_values(arguments, "-l"):
            labels += value.split(",")
        new_issue: dict[str, object] = {
            "id": issue_id,
            "title": arguments[1],
            "status": first_option_value(arguments, ["-s"]) or "open",
            "issue_type": first_option_value(arguments, ["-t"]) or "task",
            "priority": int(first_option_value(arguments, ["-p"]) or 2),
            "labels": labels,
            "description": description,
            "created_at": "2026-12-04T12:00:00Z",
        }
        assignee = first_option_value(arguments, ["-a"])
        if assignee:
            new_issue["assignee"] = assignee
        external_reference = first_option_value(arguments, ["--external-ref"])
        if external_reference:
            new_issue["external_ref"] = external_reference
        metadata_text = first_option_value(arguments, ["--metadata"])
        if metadata_text:
            new_issue["metadata"] = json.loads(metadata_text)
        issues[issue_id] = new_issue
        comments[issue_id] = []
        print(issue_id)

    elif command == "close":
        issue = issues[arguments[1]]
        assert isinstance(issue, dict)
        # The real bd closes an issue that has an assignee only for that assignee, or with --force
        # (checked by hand against bd on 2026-12-08). Its actor is --actor, or else git's user name.
        actor = first_option_value(arguments, ["--actor"]) or ACTOR_WHEN_NONE_IS_GIVEN
        issue_assignee = issue.get("assignee")
        if issue_assignee and issue_assignee != actor and "--force" not in arguments:
            print(
                f'cannot close {arguments[1]}: assignee is "{issue_assignee}", actor is "{actor}"; '
                "reclaim or use --force to override",
                file=sys.stderr,
            )
            return 1
        # The real bd also refuses to close an issue with open children, unless --force is given
        # (seen 2026-12-08 on goodall-acp.10: "cannot close ...: 2 open child issue(s)").
        open_children = [
            child
            for child in issues.values()
            if isinstance(child, dict) and child.get("parent") == arguments[1] and child.get("status") == "open"
        ]
        if open_children and "--force" not in arguments:
            print(f"cannot close {arguments[1]}: {len(open_children)} open child issue(s)", file=sys.stderr)
            return 1
        issue["status"] = "closed"
        issue["close_reason"] = first_option_value(arguments, ["--reason"])

    elif command == "ready":
        print(json.dumps(ready_issues(issues, arguments)))
        return 0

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
        new_description = first_option_value(arguments, ["--body-file"])
        if new_description:
            issue["description"] = Path(new_description).read_text()
        assignee = first_option_value(arguments, ["-a", "--assignee"])
        if assignee:
            issue["assignee"] = assignee
        status = first_option_value(arguments, ["-s", "--status"])
        if status:
            issue["status"] = status
        external_reference = first_option_value(arguments, ["--external-ref"])
        if external_reference:
            issue["external_ref"] = external_reference
        priority = first_option_value(arguments, ["-p", "--priority"])
        if priority:
            issue["priority"] = int(priority)
        labels = issue.setdefault("labels", [])
        for label in option_values(arguments, "--add-label"):
            if label not in labels:
                labels.append(label)
        for label in option_values(arguments, "--remove-label"):
            if label in labels:
                labels.remove(label)

    elif command == "comments" and arguments[1] == "add":
        issue_comments = comments.setdefault(arguments[2], [])
        assert isinstance(issue_comments, list)
        text = Path(option_values(arguments, "-f")[0]).read_text()
        issue_comments.append({"text": text, "created_at": f"2026-12-03T10:00:{len(issue_comments):02d}Z"})

    elif command == "comments":
        if arguments[1] not in issues:
            # The real bd says this on standard output, as JSON, and nothing on standard error.
            print(json.dumps({"error": f'resolving {arguments[1]}: no issue found matching "{arguments[1]}"'}))
            return 1
        print(json.dumps(comments.get(arguments[1], [])))
        return 0

    elif command == "list":
        assignee = first_option_value(arguments, ["--assignee"])
        status = first_option_value(arguments, ["--status"])
        metadata_key = first_option_value(arguments, ["--has-metadata-key"])
        external_reference = first_option_value(arguments, ["--external-ref"])
        label = first_option_value(arguments, ["--label"])
        wanted_ids = first_option_value(arguments, ["--id"])
        matching = []
        for issue in issues.values():
            assert isinstance(issue, dict)
            if wanted_ids and issue.get("id") not in wanted_ids.split(","):
                continue
            issue_labels = issue.get("labels") or []
            assert isinstance(issue_labels, list)
            if label and label not in issue_labels:
                continue
            if assignee and issue.get("assignee") != assignee:
                continue
            if status and issue.get("status") != status:
                continue
            metadata = issue.get("metadata") or {}
            assert isinstance(metadata, dict)
            if metadata_key and metadata_key not in metadata:
                continue
            if external_reference and issue.get("external_ref") != external_reference:
                continue
            # The real `bd list` says how many comments an issue has, without the comments.
            comments_on_it = comments.get(str(issue.get("id")), [])
            assert isinstance(comments_on_it, list)
            matching.append({**issue, "comment_count": len(comments_on_it)})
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

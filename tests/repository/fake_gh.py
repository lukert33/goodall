#!/usr/bin/env python3
"""A stand-in for the `gh` command, for the tests of the factory's merge review.

The merge review (`tools/factory/factory_review.py`, ADR 0035) reads a pull request
from GitHub and posts each seat's verdict on it as a comment. Its tests
must not touch GitHub, so they put this script on PATH under the name `gh`.
It keeps its pull requests in one JSON file, named by the FAKE_GH_STATE
environment variable, and answers only the commands the review uses:

    gh issue list --state open|closed --json <fields> --limit <n>
    gh pr view <number or address> --json <fields>
    gh pr comment <number> --body-file <file>
    gh pr list --state open|merged [--base <branch>] [--head <branch>] --json <fields> --limit <n>
    gh pr edit <number or address> --base <branch>
    gh api user --jq .login
    gh api repos/<owner>/<repo>/pulls/<number>/comments --paginate --jq '.[]'
    gh api repos/<owner>/<repo>/pulls/<number>/reviews --paginate --jq '.[]'

`gh pr view` prints the fields a test stored for the pull request, in the
shape the real `gh` gives (checked by hand against gh on 2026-12-04). A
comment is kept in the file, so a test can read what was posted.

`gh api` answers for the signed-in account (`login` in the state, "owner"
when none is stored) and for a pull request's inline review comments and
reviews, kept under `review_comments` and `reviews` in GitHub's REST shape
and printed one object to a line, as `--jq '.[]'` prints them (checked by
hand against gh 2.104.0 on 2026-12-08). A file named `gh-pr-list-fails` makes every `gh pr list` fail.
A file named `gh-api-fails` beside
the state makes every `gh api` call fail. Every call is appended to `gh-calls.jsonl` beside the state.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main(arguments: list[str]) -> int:
    state_path = Path(os.environ["FAKE_GH_STATE"])
    # One line for each call, so a test can count how often the factory asked GitHub (goodall-icaz).
    with (state_path.parent / "gh-calls.jsonl").open("a") as calls_file:
        calls_file.write(json.dumps(arguments) + "\n")
    state: dict[str, dict[str, object]] = json.loads(state_path.read_text())
    pull_requests = state["pull_requests"]

    if arguments[:2] == ["pr", "list"]:
        # A file named `gh-pr-list-fails` beside the state makes this one call fail, as GitHub being unreachable does.
        if (state_path.parent / "gh-pr-list-fails").exists():
            print("HTTP 502: Bad Gateway", file=sys.stderr)
            return 1
        # Every pull request in the state asked for (open when none), with every field stored; the real `gh`
        # prints only those asked for. `--base <branch>` keeps those whose base is that branch.
        wanted_state = "OPEN"
        if "--state" in arguments:
            wanted_state = arguments[arguments.index("--state") + 1].upper()
        wanted_base = arguments[arguments.index("--base") + 1] if "--base" in arguments else None
        wanted_head = arguments[arguments.index("--head") + 1] if "--head" in arguments else None
        listed = []
        for pull_request in pull_requests.values():
            assert isinstance(pull_request, dict)
            if pull_request.get("state", "OPEN") != wanted_state:
                continue
            if wanted_base is not None and pull_request.get("baseRefName") != wanted_base:
                continue
            if wanted_head is not None and pull_request.get("headRefName") != wanted_head:
                continue
            listed.append(pull_request)
        print(json.dumps(listed))
        return 0

    if arguments[:2] == ["issue", "list"]:
        # The issues a test stored under `issues` (open when no --state), with every field stored. A file named
        # `gh-issues-fail` beside the state makes the call fail, as GitHub being unreachable does.
        if (state_path.parent / "gh-issues-fail").exists():
            print("HTTP 502: Bad Gateway", file=sys.stderr)
            return 1
        wanted_issue_state = "OPEN"
        if "--state" in arguments:
            wanted_issue_state = arguments[arguments.index("--state") + 1].upper()
        listed_issues = []
        for github_issue in state.get("issues", {}).values():
            assert isinstance(github_issue, dict)
            if github_issue.get("state", "OPEN") == wanted_issue_state:
                listed_issues.append(github_issue)
        print(json.dumps(listed_issues))
        return 0

    if arguments[:1] == ["api"]:
        return answer_api(state, state_path, arguments[1])

    if arguments[:2] not in (["pr", "view"], ["pr", "comment"], ["pr", "edit"]):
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

    if arguments[1] == "edit":
        assert isinstance(pull_request, dict)
        pull_request["baseRefName"] = arguments[arguments.index("--base") + 1]
        state_path.write_text(json.dumps(state))
        return 0

    body = Path(arguments[arguments.index("--body-file") + 1]).read_text()
    comments = state.setdefault("comments", {})
    posted = comments.setdefault(number, [])
    assert isinstance(posted, list)
    posted.append(body)
    state_path.write_text(json.dumps(state))
    return 0


def answer_api(state: dict[str, dict[str, object]], state_path: Path, path: str) -> int:
    if (state_path.parent / "gh-api-fails").exists():
        print("HTTP 502: Bad Gateway", file=sys.stderr)
        return 1
    if path == "user":
        print(state.get("login") or "owner")
        return 0
    pieces = path.split("/")
    if len(pieces) != 6 or pieces[0] != "repos" or pieces[3] != "pulls" or pieces[5] not in ("comments", "reviews"):
        print(f"fake gh: no such api path {path}", file=sys.stderr)
        return 1
    pull_request = state["pull_requests"].get(pieces[4])
    if pull_request is None:
        print("HTTP 404: Not Found", file=sys.stderr)
        return 1
    assert isinstance(pull_request, dict)
    field = "review_comments" if pieces[5] == "comments" else "reviews"
    for item in pull_request.get(field) or []:
        print(json.dumps(item))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

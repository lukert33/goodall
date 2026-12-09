"""Tests for putting a pull request on hold (goodall-mew).

A hold is the Beads label `on-hold` on the issue linked to a pull request,
or on any open issue that mentions the pull request's address. A held pull
request is not sent back for the owner's comments, not offered for review,
and not listed as waiting. Lifting the hold sends back what came meanwhile.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process, with stand-ins for Beads, GitHub, tmux and the agent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"
SEEN = "2026-12-04T10:00:00Z"
LATER = "2026-12-04T11:00:00Z"
HOLD_NOTE = "Note to agents: do not ask me to review this until I say otherwise."


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    workspace.git("push", "origin", "main:refs/heads/factory/goodall-aaa")
    workspace.add_issue(
        "goodall-aaa",
        assignee="capture",
        status="in_progress",
        external_ref=PULL_REQUEST,
        labels=["ready-for-agent"],
        priority=2,
        metadata={"factory_attempts": "1", "factory_feedback_seen_at": SEEN},
    )
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefName="factory/goodall-aaa")
    return workspace


def owner_comment_items(workspace: FactoryWorkspace) -> list[dict[str, str]]:
    result = workspace.factory("waiting", "--json")
    assert result.returncode == 0, result.stderr
    listed = json.loads(result.stdout)["waiting"]
    return [item for item in listed if item["kind"] in ("owner_comment", "pull_request")]


def review_requests(workspace: FactoryWorkspace) -> list[str]:
    found: list[str] = []
    for issue_id, issue in workspace.state()["issues"].items():
        assert isinstance(issue, dict)
        if "review" in (issue.get("labels") or []):
            found.append(issue_id)
    return found


def test_an_owner_comment_on_a_held_pull_request_is_not_sent_back(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, HOLD_NOTE, LATER)
    workspace.factory("hold", "goodall-aaa", "--reason", "the owner asked")

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    issue = workspace.issue("goodall-aaa")
    assert issue["priority"] == 2
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] == SEEN
    assert "on-hold" in workspace.labels("goodall-aaa")
    assert "the owner asked" in workspace.comment_texts("goodall-aaa")[0]


def test_lifting_the_hold_sends_back_what_came_meanwhile(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)
    workspace.factory("hold", "goodall-aaa")
    workspace.factory("tick")

    unheld = workspace.factory("unhold", "goodall-aaa")
    workspace.factory("tick")

    assert unheld.returncode == 0, unheld.stderr
    assert "on-hold" not in workspace.labels("goodall-aaa")
    assert workspace.issue("goodall-aaa")["priority"] == 0
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] == LATER


def test_a_held_pull_request_is_left_out_of_the_waiting_list(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, "Please rename the flag.", "2026-12-04T11:00:00Z")
    assert owner_comment_items(workspace)

    workspace.factory("hold", "goodall-aaa")

    assert owner_comment_items(workspace) == []


def test_a_hold_on_an_issue_that_mentions_the_pull_request_holds_it(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-bbb", status="open", labels=["on-hold"], description=f"Waits on {PULL_REQUEST}.")
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)

    workspace.factory("tick")

    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] == SEEN
    assert workspace.issue("goodall-aaa")["priority"] == 2


def test_review_asks_no_one_about_a_held_pull_request(workspace: FactoryWorkspace) -> None:
    workspace.factory("hold", "goodall-aaa")

    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    assert "on hold" in result.stdout
    assert review_requests(workspace) == []


def test_the_steps_for_a_sent_back_issue_say_how_to_set_a_hold(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, HOLD_NOTE, LATER)
    workspace.factory("tick")
    session = workspace.metadata("goodall-seat-capture")["factory_session"]

    taken = workspace.factory("take", "goodall-aaa", "--seat", "capture", "--session", session)

    assert taken.returncode == 0, taken.stderr
    assert "factory.py hold goodall-aaa" in taken.stdout

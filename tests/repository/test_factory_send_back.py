"""Tests for sending feedback on a pull request back to the seat that wrote it (ADR 0035).

A no verdict from a reviewing seat, or a comment from the owner, on an open
pull request a seat wrote puts the issue back at the top of that seat's
queue, so the seat changes the same branch. These tests hold the rules a
reader would otherwise have to reverse-engineer: what counts as feedback
(every comment has the owner's login, so the body tells them apart), that
the same feedback is sent once, and that an issue that keeps coming back is
parked.

These are outside-in tests: each one runs `python3 tools/factory.py tick`
as a separate process, with stand-ins for Beads, GitHub, tmux and the agent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"
SEEN = "2026-12-04T10:00:00Z"
LATER = "2026-12-04T11:00:00Z"
NO_VERDICT = "**Verdict from the analysis seat (Quill), as a reviewer: no**\n\nIt breaks the export.\n"
YES_VERDICT = "**Verdict from the analysis seat (Quill), as a reviewer: yes**\n\nIt works.\n"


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


def review_requests(workspace: FactoryWorkspace) -> list[str]:
    found: list[str] = []
    for issue_id, issue in workspace.state()["issues"].items():
        assert isinstance(issue, dict)
        if "review" in (issue.get("labels") or []):
            found.append(issue_id)
    return found


def session_issue(workspace: FactoryWorkspace) -> str:
    return workspace.metadata("goodall-seat-capture").get("factory_issue", "")


def test_a_no_verdict_puts_the_issue_back_at_the_top_of_the_authors_queue(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    issue = workspace.issue("goodall-aaa")
    assert issue["external_ref"] == PULL_REQUEST
    assert issue["priority"] == 0
    assert "ready-for-agent" in workspace.labels("goodall-aaa")
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] == LATER
    # The seat is free, so the same pass starts it on the issue.
    assert session_issue(workspace) == "goodall-aaa"
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"
    assert "sent back" in result.stdout


def test_the_issue_says_which_feedback_it_was_sent_back_for(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    workspace.factory("tick")

    comments = workspace.comment_texts("goodall-aaa")
    assert len(comments) == 1
    assert "It breaks the export." in comments[0]
    assert "#issuecomment-1" in comments[0]


def test_an_owner_comment_puts_the_issue_back_in_the_queue(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)

    workspace.factory("tick")

    assert session_issue(workspace) == "goodall-aaa"
    assert "Please rename the flag." in workspace.comment_texts("goodall-aaa")[0]


def test_a_yes_verdict_does_nothing(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, YES_VERDICT, LATER)

    workspace.factory("tick")

    assert session_issue(workspace) == ""
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"


@pytest.mark.parametrize(
    "body",
    [
        "**All three verdicts are in.** Under the merge rule (ADR 0035) this pull request goes to the owner.",
        'This pull request always waits for the owner (AGENTS.md, "Git"), so no seat was asked.',
        "**Reply from the capture seat:** Renamed the flag.",
    ],
)
def test_the_factorys_own_comments_and_a_seats_replies_are_not_owner_comments(
    workspace: FactoryWorkspace, body: str
) -> None:
    workspace.add_pull_request_comment(7, body, LATER)

    workspace.factory("tick")

    assert session_issue(workspace) == ""


def test_a_comment_from_a_bot_is_not_an_owner_comment(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, "Coverage is 91%.", LATER, login="codecov[bot]")

    workspace.factory("tick")

    assert session_issue(workspace) == ""


def test_feedback_from_before_the_factory_last_looked_is_not_sent_again(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, "An old comment.", "2026-12-04T09:00:00Z")

    workspace.factory("tick")

    assert session_issue(workspace) == ""


def test_the_same_feedback_is_sent_back_once(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")
    # The session takes the issue, finishes and hands off.
    workspace.update_issue("goodall-aaa", status="in_progress")
    workspace.add_seat_comment("capture", "# Handoff\n\nChanged the branch.")
    workspace.end_tmux_session("goodall-capture")

    workspace.factory("tick")

    assert session_issue(workspace) == ""
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"
    assert len(workspace.comment_texts("goodall-aaa")) == 1


def test_new_feedback_after_a_send_back_sends_it_back_again(workspace: FactoryWorkspace) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="0")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")
    workspace.update_issue("goodall-aaa", status="in_progress")
    workspace.add_seat_comment("capture", "# Handoff\n\nChanged the branch.")
    workspace.end_tmux_session("goodall-capture")
    workspace.add_pull_request_comment(7, "Still wrong.", "2026-12-04T12:00:00Z")

    # The first pass settles the finished session; the next one sees the feedback.
    workspace.factory("tick")
    workspace.factory("tick")

    assert session_issue(workspace) == "goodall-aaa"
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"


def test_an_issue_that_keeps_coming_back_is_parked(workspace: FactoryWorkspace) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="2")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    result = workspace.factory("tick")

    assert session_issue(workspace) == ""
    assert sorted(workspace.labels("goodall-aaa")) == ["parked", "ready-for-human"]
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert "parked" in result.stdout


def test_the_first_look_at_a_pull_request_sends_nothing_and_remembers_the_time(workspace: FactoryWorkspace) -> None:
    workspace.update_issue("goodall-aaa", metadata={"factory_attempts": "1"})
    workspace.add_pull_request_comment(7, NO_VERDICT, "2020-01-01T00:00:00Z")

    workspace.factory("tick")

    assert session_issue(workspace) == ""
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] > SEEN


def test_a_merged_pull_request_is_left_alone(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=[], headRefName="factory/goodall-aaa", state="MERGED")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    workspace.factory("tick")

    assert session_issue(workspace) == ""


def test_the_session_is_told_to_change_the_same_branch_and_reply_to_each_comment(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    workspace.factory("tick")

    session = workspace.metadata("goodall-seat-capture")["factory_session"]
    task = (workspace.working_directory / ".git" / "goodall-factory" / "sessions" / f"{session}.task.md").read_text()
    assert PULL_REQUEST in task
    assert "git push origin HEAD:factory/goodall-aaa" in task
    assert "Open no new pull request" in task
    assert "**Reply from the capture seat:**" in task
    assert "python3 tools/factory.py review 7" in task
    assert "#issuecomment-1" in task
    worktree = Path(workspace.tmux_sessions()["goodall-capture"]["folder"])
    assert workspace.git("rev-parse", "HEAD", folder=worktree) == workspace.git("rev-parse", "origin/main")


def test_a_fresh_round_of_reviews_can_be_asked_for_and_given_after_a_send_back(workspace: FactoryWorkspace) -> None:
    verdict_file = workspace.base_directory / "verdict.json"
    verdict_file.write_text(json.dumps({"verdict": "yes", "confidence": 0.9, "reason": "Fine.", "assumptions": []}))
    workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))
    assert len(review_requests(workspace)) == 2
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)
    workspace.factory("tick")

    asked = workspace.factory("review", "7")
    again = workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))

    assert asked.returncode == 0, asked.stderr
    assert len(review_requests(workspace)) == 4
    assert again.returncode == 0, again.stderr

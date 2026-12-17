"""Tests for sending feedback on a pull request back to the seat that wrote it (ADR 0035).

A no verdict from a reviewing seat, or a comment from the owner, on an open
pull request a seat wrote puts the issue back at the top of that seat's
queue, so the seat changes the same branch. The owner's comments on any
pull request, and the three kinds of comment, are tested in
`test_factory_owner_comments.py`. These tests hold the rules a
reader would otherwise have to reverse-engineer: what counts as feedback
(every comment has the owner's login, so the body tells them apart), that
the same feedback is sent once, and that an issue that keeps coming back is
parked.

These are outside-in tests: each one runs `python3 tools/factory.py tick`
as a separate process, with stand-ins for Beads, GitHub, tmux and the agent.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"
SEEN = "2026-12-04T10:00:00Z"
LATER = "2026-12-04T11:00:00Z"
NO_VERDICT = "**Verdict from the analysis seat (Quill), as a reviewer: no**\n\nIt breaks the export.\n"
YES_VERDICT = "**Verdict from the analysis seat (Quill), as a reviewer: yes**\n\nIt works.\n"
DECISION = "Whether the export may copy window titles."
WAITS_FOR_THE_OWNER_VERDICT = (
    "**Verdict from the analysis seat (Quill), as a reviewer: no**\n\n"
    "It changes what goodall copies.\n\n"
    "Asked of the author: nothing. The change waits for the owner.\n"
    f"Waits for the owner to decide: {DECISION}\n"
)
FIX_AND_WAITS_VERDICT = (
    "**Verdict from the analysis seat (Quill), as a reviewer: no**\n\n"
    "The second case has no test.\n\n"
    "Asked of the author: the changes the reason names.\n"
    f"Waits for the owner to decide: {DECISION}\n"
)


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


def session_started(workspace: FactoryWorkspace) -> bool:
    """Whether the factory started the capture seat, which it does when the seat's queue holds an issue."""
    return bool(workspace.metadata("goodall-seat-capture").get("factory_session"))


def take_it(workspace: FactoryWorkspace) -> subprocess.CompletedProcess[str]:
    """What the capture seat's session runs to take the issue that was sent back."""
    session = workspace.metadata("goodall-seat-capture")["factory_session"]
    taken = workspace.factory("take", "goodall-aaa", "--seat", "capture", "--session", session)
    assert taken.returncode == 0, taken.stderr
    return taken


def test_a_no_verdict_puts_the_issue_back_at_the_top_of_the_authors_queue(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    issue = workspace.issue("goodall-aaa")
    assert issue["external_ref"] == PULL_REQUEST
    assert issue["priority"] == 0
    assert "ready-for-agent" in workspace.labels("goodall-aaa")
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] == LATER
    # The seat is free, so the same pass starts it, and taking the issue counts as an attempt.
    assert session_started(workspace)
    take_it(workspace)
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

    assert session_started(workspace)
    assert "Please rename the flag." in workspace.comment_texts("goodall-aaa")[0]


def test_a_yes_verdict_does_nothing(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, YES_VERDICT, LATER)

    workspace.factory("tick")

    assert not session_started(workspace)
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

    assert not session_started(workspace)


def test_a_comment_from_a_bot_is_not_an_owner_comment(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, "Coverage is 91%.", LATER, login="codecov[bot]")

    workspace.factory("tick")

    assert not session_started(workspace)


def test_a_no_verdict_from_before_the_factory_last_looked_is_not_sent_again(workspace: FactoryWorkspace) -> None:
    """The owner's comments go by whether an issue names them instead (`test_factory_owner_comments.py`)."""
    workspace.add_pull_request_comment(7, NO_VERDICT, "2026-12-04T09:00:00Z")

    workspace.factory("tick")

    assert not session_started(workspace)


def test_the_same_feedback_is_sent_back_once(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")
    # The session takes the issue, finishes and hands off.
    take_it(workspace)
    workspace.add_seat_comment("capture", "# Handoff\n\nChanged the branch.")
    workspace.end_tmux_session("goodall-capture")

    workspace.factory("tick")

    assert not session_started(workspace)
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"
    assert len(workspace.comment_texts("goodall-aaa")) == 1


def test_new_feedback_after_a_send_back_sends_it_back_again(workspace: FactoryWorkspace) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="0")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")
    take_it(workspace)
    workspace.add_seat_comment("capture", "# Handoff\n\nChanged the branch.")
    workspace.end_tmux_session("goodall-capture")
    workspace.add_pull_request_comment(7, "Still wrong.", "2026-12-04T12:00:00Z")

    # The first pass settles the finished session; the next one sees the feedback.
    workspace.factory("tick")
    workspace.factory("tick")

    assert session_started(workspace)
    assert workspace.issue("goodall-aaa")["status"] == "open"
    take_it(workspace)
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"


def test_an_issue_that_keeps_coming_back_is_parked(workspace: FactoryWorkspace) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="2")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    result = workspace.factory("tick")

    assert not session_started(workspace)
    assert sorted(workspace.labels("goodall-aaa")) == ["needs-human-input", "parked"]
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert "parked" in result.stdout


def test_the_first_look_at_a_pull_request_sends_no_old_verdict_and_remembers_the_time(
    workspace: FactoryWorkspace,
) -> None:
    workspace.update_issue("goodall-aaa", metadata={"factory_attempts": "1"})
    workspace.add_pull_request_comment(7, NO_VERDICT, "2020-01-01T00:00:00Z")

    workspace.factory("tick")

    assert not session_started(workspace)
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] > SEEN


def test_a_merged_pull_request_is_left_alone(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=[], headRefName="factory/goodall-aaa", state="MERGED")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)

    workspace.factory("tick")

    assert not session_started(workspace)


def test_the_session_is_told_to_change_the_same_branch_and_reply_to_each_comment(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")

    steps = take_it(workspace).stdout

    assert PULL_REQUEST in steps
    assert "git push origin HEAD:factory/goodall-aaa" in steps
    assert "Open no new pull request" in steps
    assert "**Reply from the capture seat:**" in steps
    assert "python3 tools/factory.py review 7" in steps
    assert "#issuecomment-1" in steps
    worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa-2"
    assert str(worktree) in steps
    assert workspace.git("rev-parse", "HEAD", folder=worktree) == workspace.git("rev-parse", "origin/main")


def test_a_sent_back_issue_with_no_attempt_count_leaves_the_first_worktree_alone(
    workspace: FactoryWorkspace,
) -> None:
    # goodall-r0ts: an issue whose attempt count was cleared (an unparked issue, or one first taken by
    # hand) came back with its first worktree still on this Mac, so `take` asked for that same name.
    workspace.update_issue("goodall-aaa", metadata={"factory_feedback_seen_at": SEEN})
    first_worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa"
    workspace.git("worktree", "add", "-b", "factory/goodall-aaa", str(first_worktree), "origin/main")
    (first_worktree / "unpushed.txt").write_text("Work the first attempt never pushed.\n")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")

    steps = take_it(workspace).stdout

    second_worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa-2"
    assert str(second_worktree) in steps
    assert workspace.git("branch", "--show-current", folder=second_worktree) == "factory/goodall-aaa-2"
    assert (first_worktree / "unpushed.txt").read_text() == "Work the first attempt never pushed.\n"
    assert workspace.git("branch", "--show-current", folder=first_worktree) == "factory/goodall-aaa"


def test_a_leftover_worktree_does_not_count_as_a_failed_attempt(workspace: FactoryWorkspace) -> None:
    # goodall-r0ts, sent back: numbering the folder past a leftover one must not raise the count of
    # attempts, or the next owner comment parks an issue whose count was cleared on purpose.
    workspace.update_issue("goodall-aaa", metadata={"factory_feedback_seen_at": SEEN})
    first_worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa"
    workspace.git("worktree", "add", "-b", "factory/goodall-aaa", str(first_worktree), "origin/main")
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")

    take_it(workspace)

    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.metadata("goodall-aaa")["factory_worktree_number"] == "2"

    # The session changes the branch and hands off, and then the owner comments on the pull request.
    workspace.add_seat_comment("capture", "# Handoff\n\nChanged the branch.")
    workspace.end_tmux_session("goodall-capture")
    workspace.add_pull_request_comment(7, "Still wrong.", "2026-12-04T12:00:00Z")
    # The first pass settles the finished session; the next one sees the comment.
    workspace.factory("tick")
    workspace.factory("tick")

    assert "parked" not in workspace.labels("goodall-aaa")
    assert session_started(workspace)
    assert workspace.issue("goodall-aaa")["status"] == "open"


def test_while_peer_reviews_are_paused_a_sent_back_seat_is_not_told_to_ask_for_reviews(
    workspace: FactoryWorkspace,
) -> None:
    workspace.setting_changes["PEER_REVIEWS_PAUSED"] = True
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    workspace.factory("tick")

    steps = take_it(workspace).stdout

    assert "git push origin HEAD:factory/goodall-aaa" in steps
    assert "**Reply from the capture seat:**" in steps
    assert "python3 tools/factory.py review" not in steps
    assert "python3 tools/factory.py verdict" not in steps
    assert "4. When it is done, ask what is next" in steps
    assert "go on to step 4" in steps


def test_a_session_still_running_can_take_back_its_own_issue_when_feedback_arrives(
    workspace: FactoryWorkspace,
) -> None:
    """Answering a request for changes no longer waits for the session to end and another to start."""
    workspace.add_issue("goodall-bbb", assignee="capture", labels=["ready-for-agent"])
    workspace.factory("tick")
    session = workspace.metadata("goodall-seat-capture")["factory_session"]
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)

    workspace.factory("tick")
    asked = workspace.factory("next", "--seat", "capture", "--session", session)

    assert workspace.metadata("goodall-seat-capture")["factory_session"] == session
    assert "goodall-aaa (sent back with feedback on its pull request)" in asked.stdout
    assert asked.stdout.index("goodall-aaa") < asked.stdout.index("goodall-bbb")
    take_it(workspace)
    assert workspace.metadata("goodall-seat-capture")["factory_taken"] == "goodall-aaa"


def test_feedback_on_an_issue_the_running_session_took_earlier_is_sent_back_at_once(
    workspace: FactoryWorkspace,
) -> None:
    workspace.add_issue("goodall-bbb", assignee="capture", labels=["ready-for-agent"])
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_taken="goodall-aaa,goodall-bbb")
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)

    workspace.factory("tick")

    assert workspace.issue("goodall-aaa")["status"] == "open"


def test_feedback_on_the_issue_a_running_session_took_last_waits(workspace: FactoryWorkspace) -> None:
    """It most likely still has that issue in hand, and may be replying on the pull request this minute."""
    workspace.add_issue("goodall-bbb", assignee="capture", labels=["ready-for-agent"])
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_taken="goodall-aaa")
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)

    workspace.factory("tick")

    assert workspace.issue("goodall-aaa")["status"] == "in_progress"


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


def test_a_send_back_closes_the_review_requests_of_the_round_it_ends(workspace: FactoryWorkspace) -> None:
    """goodall-jep: an open request of an ended round could never give a verdict, and was still queued."""
    verdict_file = workspace.base_directory / "verdict.json"
    verdict_file.write_text(json.dumps({"verdict": "yes", "confidence": 0.9, "reason": "Fine.", "assumptions": []}))
    workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))
    open_before = [
        issue_id for issue_id in review_requests(workspace) if workspace.issue(issue_id)["status"] != "closed"
    ]
    assert len(open_before) == 2
    workspace.add_pull_request_comment(7, "Please rename the flag.", LATER)

    workspace.factory("tick")

    for issue_id in open_before:
        assert workspace.issue(issue_id)["status"] == "closed"


# --- A verdict that waits for the owner ----------------------------------------------


def test_a_no_verdict_that_asks_for_nothing_waits_for_the_owner_and_is_not_sent_back(
    workspace: FactoryWorkspace,
) -> None:
    """goodall-k8h.1 was parked for a verdict that asked its seat for nothing, and the owner was not told."""
    workspace.add_pull_request_comment(7, WAITS_FOR_THE_OWNER_VERDICT, LATER)

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert not session_started(workspace)
    issue = workspace.issue("goodall-aaa")
    assert issue["status"] == "in_progress"
    assert issue["priority"] == 2
    assert sorted(workspace.labels("goodall-aaa")) == ["needs-human-input", "ready-for-agent"]
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.metadata("goodall-aaa")["factory_feedback_seen_at"] == LATER
    (comment,) = workspace.comment_texts("goodall-aaa")
    assert DECISION in comment
    assert "#issuecomment-1" in comment
    assert "waits for the owner" in result.stdout


def test_a_verdict_that_waits_for_the_owner_is_not_parked_when_the_attempts_are_used(
    workspace: FactoryWorkspace,
) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="2")
    workspace.add_pull_request_comment(7, WAITS_FOR_THE_OWNER_VERDICT, LATER)

    workspace.factory("tick")

    assert "parked" not in workspace.labels("goodall-aaa")
    assert "needs-human-input" in workspace.labels("goodall-aaa")


def test_the_owner_is_told_of_a_waiting_decision_once(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request_comment(7, WAITS_FOR_THE_OWNER_VERDICT, LATER)

    workspace.factory("tick")
    workspace.factory("tick")

    assert len(workspace.comment_texts("goodall-aaa")) == 1


def test_a_verdict_that_asks_for_a_fix_and_waits_for_the_owner_is_sent_back_and_the_owners_part_listed(
    workspace: FactoryWorkspace,
) -> None:
    workspace.add_pull_request_comment(7, FIX_AND_WAITS_VERDICT, LATER)

    workspace.factory("tick")

    assert session_started(workspace)
    assert workspace.issue("goodall-aaa")["status"] == "open"
    assert "needs-human-input" in workspace.labels("goodall-aaa")
    comments = "\n".join(workspace.comment_texts("goodall-aaa"))
    assert "The second case has no test." in comments
    assert f"decide: {DECISION}" in comments


def test_a_verdict_posted_by_the_factory_round_trips_through_the_send_back(workspace: FactoryWorkspace) -> None:
    """The lines `verdict` writes are the lines the send-back reads."""
    verdict_file = workspace.base_directory / "verdict.json"
    verdict = {
        "verdict": "no",
        "confidence": 0.9,
        "reason": "It changes what goodall copies.",
        "assumptions": [],
        "asks_for_changes": False,
        "owner_decision": DECISION,
    }
    verdict_file.write_text(json.dumps(verdict))
    given = workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))
    assert given.returncode == 0, given.stderr
    (posted,) = workspace.pull_request_comments(7)
    workspace.add_pull_request_comment(7, posted, LATER)

    workspace.factory("tick")

    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert "needs-human-input" in workspace.labels("goodall-aaa")


def test_a_no_verdict_from_another_account_does_not_send_the_issue_back(workspace: FactoryWorkspace) -> None:
    """The repository is public: a stranger's comment that begins like a verdict is not one."""
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER, login="a-stranger")

    workspace.factory("tick")

    assert not session_started(workspace)
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"


def test_a_verdict_from_another_account_does_not_label_the_issue_needs_human_input(
    workspace: FactoryWorkspace,
) -> None:
    workspace.add_pull_request_comment(7, WAITS_FOR_THE_OWNER_VERDICT, LATER, login="a-stranger")

    workspace.factory("tick")

    assert "needs-human-input" not in workspace.labels("goodall-aaa")


MOST_BD_PROCESSES_FOR_ONE_TICK = 45  # one more seat reads one more record (ADR 0044)


def test_one_tick_starts_few_bd_processes(workspace: FactoryWorkspace) -> None:
    """A pass reads each seat's record and queue once, not ten times (goodall-fogy)."""
    workspace.add_pull_request_comment(7, NO_VERDICT, LATER)
    # A running factory finds every seat's issue already made.
    for seat_key in [
        "analysis",
        "attribution-and-export",
        "capture",
        "factory",
        "foundations",
        "outreach",
        "setup-and-surfaces",
    ]:
        workspace.add_issue(f"goodall-seat-{seat_key}", title=f"The {seat_key} seat (not yet named)", status="deferred")
    workspace.add_log_entry(
        kind="event", event="issue_taken", run=SEEN, at=SEEN, seat="capture", issue_id="goodall-aaa", attempt=1
    )
    workspace.forget_bd_calls()

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    calls = workspace.bd_calls()
    names = "\n".join(" ".join(call[:2]) for call in calls)
    assert len(calls) < MOST_BD_PROCESSES_FOR_ONE_TICK, names

"""Tests for sending a pull request that cannot merge back to its seat (goodall-3cf).

On 2026-12-08 two pull requests sat in the owner's list while each conflicted
with main and had no quality gate on its head. These tests hold that a tick
sends such a pull request back to the seat that wrote it, once for each head
commit, logs it, and lists it under the seat, not the owner, in `waiting`.
They also hold the two cases that must not send anything back: GitHub still
working out whether it merges, and gates still running.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process, against stand-ins for Beads, GitHub and tmux.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"
SEEN = "2026-12-04T10:00:00Z"
OLD = "2020-01-01T00:00:00Z"
PASSING = [{"__typename": "CheckRun", "name": "gates", "status": "COMPLETED", "conclusion": "SUCCESS"}]
FAILING = [{"__typename": "CheckRun", "name": "gates", "status": "COMPLETED", "conclusion": "FAILURE"}]
RUNNING = [{"__typename": "CheckRun", "name": "gates", "status": "IN_PROGRESS", "conclusion": ""}]
OLD_COMMIT = [{"committedDate": OLD}]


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
    return workspace


def add_pull_request(workspace: FactoryWorkspace, **fields: object) -> None:
    details: dict[str, object] = {
        "headRefName": "factory/goodall-aaa",
        "baseRefName": "main",
        "headRefOid": "abc123",
        "mergeable": "MERGEABLE",
        "statusCheckRollup": PASSING,
        "commits": OLD_COMMIT,
    }
    details.update(fields)
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], **details)


def waiting(workspace: FactoryWorkspace) -> list[dict[str, str]]:
    result = workspace.factory("waiting", "--json")
    assert result.returncode == 0, result.stderr
    found: list[dict[str, str]] = json.loads(result.stdout)["waiting"]
    return found


def send_backs(workspace: FactoryWorkspace) -> list[dict[str, object]]:
    return [entry for entry in workspace.log_entries() if entry.get("kind") == "send_back"]


def a_pull_request_the_seats_sent_to_the_owner(workspace: FactoryWorkspace) -> None:
    workspace.add_log_entry(
        kind="merge_outcome", pull_request=PULL_REQUEST, issue_id="goodall-aaa", outcome="to_owner",
        reasons=["It changes what goodall copies."], decided_at="2026-12-07T10:00:00Z",
    )  # fmt: skip


def test_a_conflicting_pull_request_is_sent_back_once_and_listed_under_its_seat(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, mergeable="CONFLICTING")
    a_pull_request_the_seats_sent_to_the_owner(workspace)

    first = workspace.factory("tick")
    second = workspace.factory("tick")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    issue = workspace.issue("goodall-aaa")
    assert issue["priority"] == 0
    assert issue["external_ref"] == PULL_REQUEST
    assert workspace.metadata("goodall-aaa")["factory_send_back_branch"] == "factory/goodall-aaa"
    comments = workspace.comment_texts("goodall-aaa")
    assert len(comments) == 1
    assert comments[0].startswith("[factory] Sent back")
    assert "conflicts with main" in comments[0]
    assert "never rebase" in comments[0]
    assert len(send_backs(workspace)) == 1
    items = waiting(workspace)
    assert len(items) == 1
    assert items[0]["waiting_on"] == "capture"
    assert "conflicts with main" in items[0]["what"]


def test_an_unmergeable_send_back_closes_the_open_review_requests_of_its_round(workspace: FactoryWorkspace) -> None:
    """goodall-jep: a request left open in a round the send-back ended could give no verdict."""
    add_pull_request(workspace, mergeable="CONFLICTING")
    verdict_file = workspace.base_directory / "verdict.json"
    verdict_file.write_text(json.dumps({"verdict": "yes", "confidence": 0.9, "reason": "Fine.", "assumptions": []}))
    workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))
    requests: list[str] = []
    for issue_id, issue in workspace.state()["issues"].items():
        assert isinstance(issue, dict)
        if "review" in (issue.get("labels") or []) and issue["status"] != "closed":
            requests.append(issue_id)
    assert requests

    workspace.factory("tick")

    assert send_backs(workspace)
    for issue_id in requests:
        assert workspace.issue(issue_id)["status"] == "closed"


def test_gates_that_are_absent_on_an_old_head_send_it_back(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, statusCheckRollup=[])

    workspace.factory("tick")

    assert len(send_backs(workspace)) == 1
    assert "no quality gate" in workspace.comment_texts("goodall-aaa")[0]


def test_gates_that_failed_send_it_back(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, statusCheckRollup=FAILING)

    workspace.factory("tick")

    assert len(send_backs(workspace)) == 1
    assert "failed" in workspace.comment_texts("goodall-aaa")[0]


def test_a_new_head_commit_that_is_still_broken_is_sent_back_again(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, mergeable="CONFLICTING")
    workspace.factory("tick")
    workspace.update_issue("goodall-aaa", status="in_progress")
    add_pull_request(workspace, mergeable="CONFLICTING", headRefOid="def456")

    workspace.factory("tick")

    assert len(send_backs(workspace)) == 2


def test_a_conflict_sends_back_an_issue_whose_attempts_are_used_instead_of_parking_it(
    workspace: FactoryWorkspace,
) -> None:
    # goodall-jjxv: a conflict comes from other work merging into the base, not from a failed attempt,
    # and AGENTS.md says a seat fixes one at once, so it must not wait on the owner.
    workspace.set_metadata("goodall-aaa", factory_attempts="2")
    add_pull_request(workspace, mergeable="CONFLICTING")

    workspace.factory("tick")

    assert "parked" not in workspace.labels("goodall-aaa")
    assert len(send_backs(workspace)) == 1


def test_taking_an_issue_sent_back_for_a_conflict_alone_does_not_count_an_attempt(workspace: FactoryWorkspace) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="2")
    add_pull_request(workspace, mergeable="CONFLICTING")
    workspace.factory("tick")

    session = workspace.metadata("goodall-seat-capture")["factory_session"]
    taken = workspace.factory("take", "goodall-aaa", "--seat", "capture", "--session", session)

    assert taken.returncode == 0, taken.stderr
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"
    assert "factory_conflict_send_back" not in workspace.metadata("goodall-aaa")


def test_failed_gates_still_park_an_issue_whose_attempts_are_used(workspace: FactoryWorkspace) -> None:
    workspace.set_metadata("goodall-aaa", factory_attempts="2")
    add_pull_request(workspace, mergeable="CONFLICTING", statusCheckRollup=FAILING)

    workspace.factory("tick")

    assert "parked" in workspace.labels("goodall-aaa")
    assert send_backs(workspace) == []


def test_a_mergeable_state_github_has_not_worked_out_is_not_a_conflict(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, mergeable="UNKNOWN")

    workspace.factory("tick")

    assert send_backs(workspace) == []
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"


def test_gates_that_are_still_running_or_not_yet_reported_on_a_new_head_wait(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, statusCheckRollup=RUNNING)
    workspace.factory("tick")
    add_pull_request(workspace, statusCheckRollup=[], commits=[{"committedDate": "2999-01-01T00:00:00Z"}])

    workspace.factory("tick")

    assert send_backs(workspace) == []


def run(started_at: str, status: str, conclusion: str) -> dict[str, str]:
    return {
        "__typename": "CheckRun",
        "workflowName": "Quality gates",
        "name": "gates",
        "startedAt": started_at,
        "status": status,
        "conclusion": conclusion,
    }


def test_a_cancelled_run_that_a_newer_passing_run_replaced_is_not_a_failure(workspace: FactoryWorkspace) -> None:
    older_cancelled = run("2026-12-10T06:32:00Z", "COMPLETED", "CANCELLED")
    newer_passing = run("2026-12-10T06:33:00Z", "COMPLETED", "SUCCESS")
    add_pull_request(workspace, statusCheckRollup=[older_cancelled, newer_passing])

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_cancelled_run_that_a_newer_run_still_in_progress_replaced_waits(workspace: FactoryWorkspace) -> None:
    older_cancelled = run("2026-12-10T06:32:00Z", "COMPLETED", "CANCELLED")
    newer_running = run("2026-12-10T06:33:00Z", "IN_PROGRESS", "")
    add_pull_request(workspace, statusCheckRollup=[newer_running, older_cancelled])

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_run_cancelled_with_nothing_replacing_it_waits_instead_of_being_sent_back(
    workspace: FactoryWorkspace,
) -> None:
    """goodall-lrg4: GitHub cancelled a queued macOS job; a cancel never shows the code failed."""
    only_cancelled = run("2026-12-15T15:47:56Z", "COMPLETED", "CANCELLED")
    add_pull_request(workspace, statusCheckRollup=[only_cancelled])

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_cancelled_run_beside_a_failing_check_still_sends_it_back(workspace: FactoryWorkspace) -> None:
    cancelled = run("2026-12-15T15:47:56Z", "COMPLETED", "CANCELLED")
    failing = dict(run("2026-12-15T15:47:56Z", "COMPLETED", "FAILURE"), name="other")
    add_pull_request(workspace, statusCheckRollup=[cancelled, failing])

    workspace.factory("tick")

    assert len(send_backs(workspace)) == 1


def test_a_newer_failing_run_still_sends_it_back_even_after_an_older_pass(workspace: FactoryWorkspace) -> None:
    older_passing = run("2026-12-10T06:32:00Z", "COMPLETED", "SUCCESS")
    newer_failing = run("2026-12-10T06:33:00Z", "COMPLETED", "FAILURE")
    add_pull_request(workspace, statusCheckRollup=[older_passing, newer_failing])

    workspace.factory("tick")

    assert len(send_backs(workspace)) == 1


def test_a_head_committed_long_ago_but_pushed_just_now_has_time_for_its_gates(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, statusCheckRollup=[], updatedAt="2999-01-01T00:00:00Z")

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_pull_request_that_can_merge_with_passing_gates_still_waits_on_the_owner(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace)
    a_pull_request_the_seats_sent_to_the_owner(workspace)

    workspace.factory("tick")
    items = waiting(workspace)

    assert send_backs(workspace) == []
    assert len(items) == 1
    assert items[0]["waiting_on"] == "owner"


def test_the_owner_is_not_told_of_a_pull_request_that_waits_on_its_seat(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, mergeable="CONFLICTING")
    a_pull_request_the_seats_sent_to_the_owner(workspace)

    workspace.factory("tick")

    assert workspace.notifications() == []


def an_author_verdict_on(workspace: FactoryWorkspace, head: str) -> None:
    workspace.add_log_entry(
        kind="verdict", pull_request=PULL_REQUEST, issue_id="goodall-aaa", seat="capture", role="author",
        verdict="yes", confidence=0.9, reason="Fine.", assumptions=[], head=head,
        decided_at="2026-12-07T10:00:00Z",
    )  # fmt: skip


def a_merged_pull_request(workspace: FactoryWorkspace, base: str, merged_at: str = "2026-12-08T10:00:00Z") -> None:
    workspace.add_pull_request(
        8, files=["src/goodall/capture/other.py"], state="MERGED", baseRefName=base,
        headRefName="factory/goodall-bbb", mergedAt=merged_at,
    )  # fmt: skip


def test_a_pull_request_merged_into_a_branch_after_its_verdict_sends_that_branch_back(
    workspace: FactoryWorkspace,
) -> None:
    add_pull_request(workspace, headRefOid="newhead")
    an_author_verdict_on(workspace, "oldhead")
    a_merged_pull_request(workspace, base="factory/goodall-aaa")

    first = workspace.factory("tick")
    second = workspace.factory("tick")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert workspace.issue("goodall-aaa")["priority"] == 0
    comments = workspace.comment_texts("goodall-aaa")
    assert len(comments) == 1
    assert "https://github.com/example/goodall/pull/8" in comments[0]
    assert "author's verdict" in comments[0]
    assert "out of date" in comments[0]
    assert len(send_backs(workspace)) == 1
    assert workspace.metadata("goodall-aaa")["factory_unmergeable_sent_for"] == "newhead"


def test_a_pull_request_merged_into_main_does_not_send_a_branch_back(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, headRefOid="newhead")
    an_author_verdict_on(workspace, "oldhead")
    a_merged_pull_request(workspace, base="main")

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_pull_request_merged_into_another_branch_does_not_send_this_one_back(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, headRefOid="newhead")
    an_author_verdict_on(workspace, "oldhead")
    a_merged_pull_request(workspace, base="factory/goodall-zzz")

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_merge_before_the_authors_verdict_is_already_covered_by_it(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, headRefOid="newhead")
    an_author_verdict_on(workspace, "oldhead")
    a_merged_pull_request(workspace, base="factory/goodall-aaa", merged_at="2026-12-06T10:00:00Z")

    workspace.factory("tick")

    assert send_backs(workspace) == []


def test_a_branch_whose_head_is_the_one_verdicts_were_given_on_is_not_sent_back(workspace: FactoryWorkspace) -> None:
    add_pull_request(workspace, headRefOid="oldhead")
    an_author_verdict_on(workspace, "oldhead")
    a_merged_pull_request(workspace, base="factory/goodall-aaa")

    workspace.factory("tick")

    assert send_backs(workspace) == []

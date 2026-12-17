"""Tests for the factory's runner (ADRs 0035 and 0036).

The owner's commands: `start`, `stop`, `status`, `tick`, `looked` and
`ask-handoff`. A session's commands: `next` and `take`.

The runner starts one agent session, in a tmux session of its own, for each
free seat whose queue is not empty. The session works the queue by its own
judgment: it asks what is next, takes an issue, and hands off when it
decides to or is told to. Afterwards the runner settles each issue the
session took. These tests hold the script around the agent: when a session
is started, what it is told, how it is told to hand off, and the stops that
keep the factory from running away.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process. Beads, the agent and tmux are stand-ins (see
`factory_workspace.py`), so no agent session is ever started. `git` is real,
in a small repository made for each test.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from factory_workspace import SYSTEM_PYTHON, FactoryWorkspace

HANDOFF_NOTE = "# Handoff\n\nThe pull request is open. Nothing else is in hand."
NO_HANDOFF_MARKER = (
    "[seat] no-handoff session={session} at=2020-01-01T00:00:00Z how=ended\n"
    "Agent session {session} ended without a handoff note."
)
LONG_AGO = "2020-01-01T00:00:00Z"


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def add_queued_issue(workspace: FactoryWorkspace, issue_id: str, seat_key: str, **fields: object) -> None:
    """Add an issue that is in a seat's queue: assigned to it and labeled ready-for-agent."""
    workspace.add_issue(issue_id, assignee=seat_key, labels=["ready-for-agent"], **fields)


def add_blocked_issue(workspace: FactoryWorkspace, issue_id: str, seat_key: str, blocked_by: str) -> None:
    """A queued issue that depends on an open one. The stand-in `bd ready` leaves out a status `blocked`."""
    workspace.add_issue(blocked_by)
    workspace.add_issue(
        issue_id,
        assignee=seat_key,
        labels=["ready-for-agent"],
        status="blocked",
        dependencies=[{"issue_id": issue_id, "depends_on_id": blocked_by, "type": "blocks"}],
    )


def factory_folder(workspace: FactoryWorkspace) -> Path:
    """Where the runner keeps its own files: inside the repository's `.git`, shared by every worktree."""
    return workspace.working_directory / ".git" / "goodall-factory"


def session_in_flight(workspace: FactoryWorkspace, seat_key: str) -> str:
    return workspace.metadata(f"goodall-seat-{seat_key}").get("factory_session", "")


def hours_ago(hours: float) -> str:
    """A time in the past, written the way the seat command writes one."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 60 * 60))


def ask_what_is_next(workspace: FactoryWorkspace, seat_key: str) -> subprocess.CompletedProcess[str]:
    """What the seat's agent session runs between issues."""
    return workspace.factory("next", "--seat", seat_key, "--session", session_in_flight(workspace, seat_key))


def take(workspace: FactoryWorkspace, seat_key: str, issue_id: str) -> subprocess.CompletedProcess[str]:
    """What the seat's agent session runs to make an issue its own."""
    return workspace.factory("take", issue_id, "--seat", seat_key, "--session", session_in_flight(workspace, seat_key))


def start_and_take(workspace: FactoryWorkspace, seat_key: str, issue_id: str) -> subprocess.CompletedProcess[str]:
    """One pass, which starts the seat's session, and the session taking an issue."""
    workspace.factory("tick")
    taken = take(workspace, seat_key, issue_id)
    assert taken.returncode == 0, taken.stderr
    return taken


def finish_session(workspace: FactoryWorkspace, seat_key: str, issue_id: str, with_pull_request: bool) -> None:
    """What a well-behaved agent session leaves behind: a linked pull request, a handoff note, a free seat."""
    if with_pull_request:
        workspace.update_issue(issue_id, status="in_progress", external_ref="https://github.com/example/goodall/pull/7")
    workspace.add_seat_comment(seat_key, HANDOFF_NOTE)
    workspace.end_tmux_session(f"goodall-{seat_key}")


# --- Starting a seat on its queue ---------------------------------------------


def test_tick_starts_a_free_seat_whose_queue_is_not_empty(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    session = workspace.tmux_sessions()["goodall-capture"]
    shell_command = session["shell_command"]
    assert "GOODALL_SEAT=capture" in shell_command
    assert "claude -p" in shell_command
    assert "--permission-mode auto" in shell_command
    assert f"--session-id {session_in_flight(workspace, 'capture')}" in shell_command
    # The session chooses what to take, so nothing is taken for it.
    assert "factory_attempts" not in workspace.metadata("goodall-aaa")
    assert workspace.issue("goodall-aaa")["status"] == "open"
    assert "goodall-aaa" in result.stdout
    assert "capture" in result.stdout


def test_a_session_starts_in_a_worktree_of_its_own_at_origin_main(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    # A commit that is on origin's main and not yet in the local main.
    workspace.git("commit", "--no-verify", "--allow-empty", "-m", "Newer than the local main")
    newest_commit = workspace.git("rev-parse", "HEAD")
    workspace.git("push", "origin", "main")
    workspace.git("reset", "--hard", "HEAD~1")

    workspace.factory("tick")

    session = session_in_flight(workspace, "capture")
    tmux_session = workspace.tmux_sessions()["goodall-capture"]
    worktrees = workspace.working_directory / ".claude" / "worktrees"
    worktree = Path(tmux_session["folder"])
    assert worktree == worktrees / f"factory-session-capture-{session[:8]}"
    assert workspace.git("rev-parse", "HEAD", folder=worktree) == newest_commit
    # It is on no branch: each issue it takes gets a worktree and a branch of its own.
    assert workspace.git("branch", "--show-current", folder=worktree) == ""
    assert f"--add-dir {worktrees}" in tmux_session["shell_command"]


def test_a_session_is_told_to_work_its_queue_by_its_own_judgment(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")

    workspace.factory("tick")

    session = session_in_flight(workspace, "capture")
    task = (factory_folder(workspace) / "sessions" / f"{session}.task.md").read_text()
    assert f"python3 tools/factory.py next --seat capture --session {session}" in task
    assert f"python3 tools/factory.py take <issue id> --seat capture --session {session}" in task
    assert "subagent" in task
    assert "your judgment" in task
    assert f"python3 tools/seat.py handoff capture --session {session}" in task
    assert "merge" in task  # it is told to merge nothing
    assert "only this one" not in task
    # An issue's worktree may be cut from a branch older than the factory's newest commands.
    assert "Run the factory's commands from the folder this session started in" in task
    assert f"{session}.task.md" in workspace.tmux_sessions()["goodall-capture"]["shell_command"]


def test_a_failed_write_of_the_in_flight_record_leaves_no_session_the_factory_does_not_know(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.make_next_bd_update_fail()

    workspace.factory("tick")

    # Either no session was started, or the one that was is recorded, so its `next` and `take` work.
    started = "goodall-capture" in workspace.tmux_sessions()
    assert not started or session_in_flight(workspace, "capture")
    # The next pass starts the seat on its queue.
    workspace.factory("tick")
    assert session_in_flight(workspace, "capture")
    assert ask_what_is_next(workspace, "capture").returncode == 0


def test_tick_starts_no_seat_when_the_agent_cannot_sign_in(workspace: FactoryWorkspace) -> None:
    """A seat's session would fail to sign in the same way (goodall-3y8n)."""
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.add_issue("goodall-bbb")  # unrouted, so the router asks the agent
    workspace.extra_environment["FAKE_CLAUDE_SIGNED_OUT"] = "1"

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert "claude auth login" in result.stdout
    assert workspace.tmux_sessions() == {}


def test_tick_starts_one_session_for_each_seat_with_work(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    add_queued_issue(workspace, "goodall-bbb", "analysis")

    workspace.factory("tick")

    assert sorted(workspace.tmux_sessions()) == ["goodall-analysis", "goodall-capture"]


@pytest.mark.parametrize(
    "fields",
    [
        {"labels": ["ready-for-agent", "parked"]},
        {"labels": ["ready-for-agent"], "issue_type": "epic"},
        {"labels": ["ready-for-agent"], "status": "blocked"},
    ],
)
def test_tick_starts_nothing_for_an_issue_that_is_not_in_the_queue(
    workspace: FactoryWorkspace, fields: dict[str, object]
) -> None:
    workspace.add_issue("goodall-aaa", assignee="capture", **fields)

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert workspace.tmux_sessions() == {}


def test_tick_starts_nothing_for_a_seat_that_is_held(workspace: FactoryWorkspace) -> None:
    """One agent session for each seat (ADR 0032): the owner may be working in it."""
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.hold_seat("capture", "the-owners-own-session")

    result = workspace.factory("tick")

    assert workspace.tmux_sessions() == {}
    assert "held" in result.stdout


def test_tick_starts_no_second_session_while_one_is_running(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    add_queued_issue(workspace, "goodall-bbb", "capture")
    workspace.factory("tick")
    first_session = session_in_flight(workspace, "capture")

    workspace.factory("tick")

    assert session_in_flight(workspace, "capture") == first_session


# --- What a session asks the factory: what is next, and to take an issue --------


def test_next_shows_the_queue_most_urgent_first(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-later", "capture", priority=3, title="Tidy the docstrings")
    add_queued_issue(workspace, "goodall-urgent", "capture", priority=0, title="Copy Codex's records")
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert result.returncode == 0, result.stderr
    assert "Copy Codex's records" in result.stdout
    assert result.stdout.index("goodall-urgent") < result.stdout.index("goodall-later")
    assert "python3 tools/factory.py take goodall-urgent --seat capture" in result.stdout


def test_next_says_which_issues_are_reviews_and_which_were_sent_back(workspace: FactoryWorkspace) -> None:
    add_review_request(workspace, "goodall-review", "capture")
    add_queued_issue(
        workspace,
        "goodall-back",
        "capture",
        priority=0,
        external_ref="https://github.com/example/goodall/pull/7",
        metadata={"factory_send_back_branch": "factory/goodall-back"},
    )
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert "goodall-review (a review request)" in result.stdout
    assert "goodall-back (sent back with feedback on its pull request)" in result.stdout


def add_sent_back_issue(workspace: FactoryWorkspace, pull_request_state: str, base: str = "main") -> None:
    """A sent-back issue linked to pull request 7, which GitHub says is in this state."""
    workspace.install_gh()
    workspace.add_pull_request(7, [], state=pull_request_state, baseRefName=base)
    add_queued_issue(
        workspace,
        "goodall-back",
        "capture",
        external_ref="https://github.com/example/goodall/pull/7",
        metadata={"factory_send_back_branch": "factory/goodall-back"},
    )


def test_next_leaves_out_and_closes_a_sent_back_issue_whose_pull_request_merged(workspace: FactoryWorkspace) -> None:
    add_sent_back_issue(workspace, "MERGED")
    add_queued_issue(workspace, "goodall-fresh", "capture", priority=3)
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert "goodall-back" not in result.stdout
    assert "goodall-fresh" in result.stdout
    assert workspace.issue("goodall-back")["status"] == "closed"


def test_take_refuses_a_sent_back_issue_whose_pull_request_merged(workspace: FactoryWorkspace) -> None:
    add_sent_back_issue(workspace, "MERGED")
    add_queued_issue(workspace, "goodall-fresh", "capture")
    workspace.factory("tick")

    result = take(workspace, "capture", "goodall-back")

    assert result.returncode == 1
    assert "not in the capture seat's queue" in result.stderr


def test_a_sent_back_issue_whose_pull_request_is_open_stays_in_the_queue(workspace: FactoryWorkspace) -> None:
    add_sent_back_issue(workspace, "OPEN")
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert "goodall-back (sent back with feedback on its pull request)" in result.stdout
    assert workspace.issue("goodall-back")["status"] == "open"


def test_a_sent_back_issue_whose_pull_request_merged_into_another_branch_stays_in_the_queue(
    workspace: FactoryWorkspace,
) -> None:
    add_sent_back_issue(workspace, "MERGED", base="factory/goodall-base")
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert "goodall-back" in result.stdout
    assert workspace.issue("goodall-back")["status"] == "open"


def test_next_says_to_hand_off_when_the_queue_is_empty(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")

    result = ask_what_is_next(workspace, "capture")

    assert "Your queue is empty" in result.stdout
    assert "python3 tools/seat.py handoff capture" in result.stdout


def test_next_is_refused_for_a_session_the_factory_did_not_start(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.hold_seat("capture", "the-owners-own-session")

    result = workspace.factory("next", "--seat", "capture", "--session", "the-owners-own-session")

    assert result.returncode == 1
    assert "bd update <issue id> -a capture -s in_progress" in result.stderr


def test_take_makes_the_issue_the_seats_and_gives_it_a_worktree_cut_from_origin_main(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", title="Copy Codex's records")
    workspace.git("commit", "--no-verify", "--allow-empty", "-m", "Newer than the local main")
    newest_commit = workspace.git("rev-parse", "HEAD")
    workspace.git("push", "origin", "main")
    workspace.git("reset", "--hard", "HEAD~1")

    result = start_and_take(workspace, "capture", "goodall-aaa")

    issue = workspace.issue("goodall-aaa")
    assert issue["status"] == "in_progress"
    assert issue["assignee"] == "capture"
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.metadata("goodall-seat-capture")["factory_taken"] == "goodall-aaa"
    worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa"
    assert workspace.git("rev-parse", "HEAD", folder=worktree) == newest_commit
    assert workspace.git("branch", "--show-current", folder=worktree) == "factory/goodall-aaa"
    assert str(worktree) in result.stdout
    assert "Copy Codex's records" in result.stdout
    assert "bd update goodall-aaa --external-ref" in result.stdout
    assert "python3 tools/factory.py verdict <the pull request's number> --seat capture --file <file>" in result.stdout
    assert "python3 tools/factory.py next --seat capture" in result.stdout


def test_every_take_tells_the_session_how_to_mark_a_comment_it_posts_on_a_pull_request(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    add_review_request(workspace, "goodall-review", "capture")

    plain = start_and_take(workspace, "capture", "goodall-aaa")
    review = take(workspace, "capture", "goodall-review")

    for result in (plain, review):
        assert "**Reply from the capture seat:**" in result.stdout
        assert "Seat: <your name> (capture)" in result.stdout


def test_while_peer_reviews_are_paused_a_seat_opens_its_pull_request_and_moves_on(
    workspace: FactoryWorkspace,
) -> None:
    workspace.setting_changes["PEER_REVIEWS_PAUSED"] = True
    add_queued_issue(workspace, "goodall-aaa", "capture")

    result = start_and_take(workspace, "capture", "goodall-aaa")

    assert "bd update goodall-aaa --external-ref" in result.stdout
    assert "tools/factory.py verdict" not in result.stdout
    assert "tools/factory.py review" not in result.stdout
    assert "4. When it is done, ask what is next: `python3 tools/factory.py next --seat capture" in result.stdout
    assert "go on to step 4" in result.stdout


def test_a_session_may_take_a_second_issue(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")

    result = take(workspace, "capture", "goodall-bbb")

    assert result.returncode == 0, result.stderr
    assert workspace.metadata("goodall-seat-capture")["factory_taken"] == "goodall-aaa,goodall-bbb"
    assert workspace.issue("goodall-bbb")["status"] == "in_progress"
    worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-bbb"
    assert workspace.git("branch", "--show-current", folder=worktree) == "factory/goodall-bbb"


def test_take_refuses_an_issue_that_is_not_in_the_seats_queue(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    add_queued_issue(workspace, "goodall-theirs", "analysis")
    workspace.add_issue("goodall-noticed")
    workspace.factory("tick")

    for issue_id in ["goodall-theirs", "goodall-noticed"]:
        result = take(workspace, "capture", issue_id)

        assert result.returncode == 1
        assert "is not in the capture seat's queue" in result.stderr
        assert "python3 tools/factory.py next" in result.stderr
        assert workspace.issue(issue_id)["status"] == "open"


def test_take_is_refused_for_a_session_the_factory_did_not_start(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.hold_seat("capture", "the-owners-own-session")

    result = workspace.factory("take", "goodall-aaa", "--seat", "capture", "--session", "the-owners-own-session")

    assert result.returncode == 1
    assert "bd update <issue id> -a capture -s in_progress" in result.stderr
    assert workspace.issue("goodall-aaa")["status"] == "open"


def test_take_pushes_beads(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    pushes_before = workspace.pushes()

    take(workspace, "capture", "goodall-aaa")

    assert workspace.pushes() == pushes_before + 1


# --- Being told to hand off ---------------------------------------------------


def test_next_says_to_hand_off_once_the_owner_has_asked(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")

    asked = workspace.factory("ask-handoff", "capture")
    result = ask_what_is_next(workspace, "capture")

    assert asked.returncode == 0, asked.stderr
    assert "Hand off now" in result.stdout
    assert "The owner asked" in result.stdout
    assert "python3 tools/seat.py handoff capture" in result.stdout
    assert "factory.py take" not in result.stdout


def test_take_is_refused_once_a_handoff_is_asked_for(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.factory("ask-handoff", "capture")

    result = take(workspace, "capture", "goodall-aaa")

    assert result.returncode == 1
    assert "Hand off" in result.stderr
    assert workspace.issue("goodall-aaa")["status"] == "open"


def test_asking_a_seat_with_no_factory_session_to_hand_off_says_what_to_do(workspace: FactoryWorkspace) -> None:
    workspace.hold_seat("capture", "the-owners-own-session")

    held = workspace.factory("ask-handoff", "capture")
    free = workspace.factory("ask-handoff", "analysis")

    assert held.returncode == 1
    assert "ask it for a handoff in its own conversation" in held.stderr
    assert free.returncode == 1
    assert "nothing to hand off" in free.stderr


def test_next_says_to_hand_off_once_the_factory_is_stopped(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("start")
    workspace.factory("tick")

    workspace.factory("stop")
    result = ask_what_is_next(workspace, "capture")

    assert "Hand off now" in result.stdout
    assert "The factory was stopped" in result.stdout


def test_a_session_is_asked_to_hand_off_after_three_hours(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(4))

    result = workspace.factory("tick")
    answer = ask_what_is_next(workspace, "capture")

    assert "goodall-capture" in workspace.tmux_sessions()
    assert "three hours" in result.stdout
    assert "Hand off now" in answer.stdout
    assert "three hours" in answer.stdout


def test_a_session_under_three_hours_is_not_asked_to_hand_off(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(2))

    workspace.factory("tick")
    answer = ask_what_is_next(workspace, "capture")

    assert "Hand off now" not in answer.stdout
    assert "goodall-aaa" in answer.stdout


def test_a_session_still_running_after_six_hours_is_asked_once_more_and_given_time_to_answer(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(7))

    first = workspace.factory("tick")
    second = workspace.factory("tick")
    answer = ask_what_is_next(workspace, "capture")

    assert "six hours" in first.stdout
    assert "goodall-capture" in workspace.tmux_sessions()
    assert "six hours" not in second.stdout  # it is asked once, not on every pass
    assert "Hand off now" in answer.stdout
    assert "will be stopped" in answer.stdout


def test_a_session_that_does_not_answer_the_last_request_is_stopped(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    take(workspace, "capture", "goodall-bbb")
    workspace.update_issue("goodall-aaa", external_ref="https://github.com/example/goodall/pull/7")
    session = session_in_flight(workspace, "capture")
    workspace.hold_seat("capture", session)
    workspace.set_metadata(
        "goodall-seat-capture", factory_started_at=hours_ago(7), factory_last_handoff_asked_at=hours_ago(1)
    )

    result = workspace.factory("tick")

    assert "goodall-capture" not in workspace.tmux_sessions()
    assert "six hours" in result.stdout
    # Only the issue it had not finished is a failed attempt.
    assert "finished goodall-aaa" in result.stdout
    assert "attempt 1 at goodall-bbb failed" in result.stdout
    assert workspace.issue("goodall-bbb")["status"] == "open"
    # The seat is freed, and its record says no note was left, so it is skipped until the owner looks.
    assert "held_session" not in workspace.metadata("goodall-seat-capture")
    comments = workspace.comment_texts("goodall-seat-capture")
    assert "[seat] no-handoff" in comments[-2]
    assert comments[-1].startswith("[seat] factory-note")
    assert session_in_flight(workspace, "capture") == ""
    assert "factory_last_handoff_asked_at" not in workspace.metadata("goodall-seat-capture")


# --- Settling what a session did ---------------------------------------------


def test_a_session_that_linked_a_pull_request_and_handed_off_succeeded(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    result = workspace.factory("tick")

    assert session_in_flight(workspace, "capture") == ""
    assert "factory_taken" not in workspace.metadata("goodall-seat-capture")
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert workspace.labels("goodall-aaa") == ["ready-for-agent"]
    assert "goodall-aaa" in result.stdout
    assert "pull request" in result.stdout


def test_each_issue_a_session_took_is_settled_by_itself(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    add_queued_issue(workspace, "goodall-ccc", "capture", priority=3)
    start_and_take(workspace, "capture", "goodall-aaa")
    take(workspace, "capture", "goodall-bbb")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    result = workspace.factory("tick")

    assert "finished goodall-aaa" in result.stdout
    assert "attempt 1 at goodall-bbb failed" in result.stdout
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert workspace.issue("goodall-bbb")["status"] == "open"
    # The one it never took is untouched.
    assert "factory_attempts" not in workspace.metadata("goodall-ccc")


def test_a_session_that_took_nothing_and_handed_off_fails_no_issue(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.add_seat_comment("capture", HANDOFF_NOTE)
    workspace.end_tmux_session("goodall-capture")

    result = workspace.factory("tick")

    assert "took no issue" in result.stdout
    assert "failed" not in result.stdout
    assert "factory_attempts" not in workspace.metadata("goodall-aaa")


def decline_the_queue(workspace: FactoryWorkspace, seat_key: str) -> None:
    """A session that judged it should take nothing: it hands off, and the next pass settles it."""
    workspace.factory("tick")
    workspace.add_seat_comment(seat_key, HANDOFF_NOTE)
    workspace.end_tmux_session(f"goodall-{seat_key}")
    workspace.factory("tick")


def test_a_seat_whose_session_took_nothing_is_not_started_again_on_the_same_queue(
    workspace: FactoryWorkspace,
) -> None:
    """Seen on 2026-12-07: a seat was started every minute on a queue each session declined. A runaway."""
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.add_seat_comment("capture", HANDOFF_NOTE)
    workspace.end_tmux_session("goodall-capture")

    settled = workspace.factory("tick")
    later = workspace.factory("tick")

    assert workspace.tmux_sessions() == {}
    assert "will not be started again until its queue changes or main moves" in settled.stdout
    assert "python3 tools/factory.py looked capture" in settled.stdout
    assert "capture" not in later.stdout  # it is said once, not on every pass


def test_a_seat_that_declined_its_queue_is_started_again_when_the_queue_changes(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    decline_the_queue(workspace, "capture")
    add_queued_issue(workspace, "goodall-bbb", "capture")

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_a_seat_that_declined_its_queue_is_started_again_when_main_moves(workspace: FactoryWorkspace) -> None:
    """A session often declines because its issues wait on a pull request; that merging moves main."""
    add_queued_issue(workspace, "goodall-aaa", "capture")
    decline_the_queue(workspace, "capture")
    workspace.git("commit", "--no-verify", "--allow-empty", "-m", "A pull request merged")
    workspace.git("push", "origin", "main")

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_looked_starts_a_seat_that_declined_its_queue(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    decline_the_queue(workspace, "capture")

    workspace.factory("looked", "capture")
    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_status_says_when_a_seat_waits_because_its_session_declined_the_queue(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    decline_the_queue(workspace, "capture")

    in_words = workspace.factory("status")
    as_json = json.loads(workspace.factory("status", "--json").stdout)

    assert "waiting: its last agent session took nothing from this queue" in in_words.stdout
    seats = {seat["seat"]: seat for seat in as_json["seats"]}
    assert seats["capture"]["state"] == "waiting"


def test_a_seat_whose_queue_holds_only_blocked_issues_is_not_started(workspace: FactoryWorkspace) -> None:
    add_blocked_issue(workspace, "goodall-aaa", "capture", blocked_by="goodall-open")

    workspace.factory("tick")

    assert "goodall-capture" not in workspace.tmux_sessions()


def test_status_says_which_open_issues_block_a_seat_with_nothing_ready(workspace: FactoryWorkspace) -> None:
    add_blocked_issue(workspace, "goodall-aaa", "capture", blocked_by="goodall-open")

    in_words = workspace.factory("status")
    as_json = json.loads(workspace.factory("status", "--json").stdout)

    assert "0 in its queue, all blocked by goodall-open" in in_words.stdout
    seats = {seat["seat"]: seat for seat in as_json["seats"]}
    assert seats["capture"]["blocked_by"] == ["goodall-open"]
    assert seats["analysis"]["blocked_by"] == []


def test_status_ignores_a_blocker_that_is_closed(workspace: FactoryWorkspace) -> None:
    add_blocked_issue(workspace, "goodall-aaa", "capture", blocked_by="goodall-done")
    workspace.update_issue("goodall-done", status="closed")

    as_json = json.loads(workspace.factory("status", "--json").stdout)

    seats = {seat["seat"]: seat for seat in as_json["seats"]}
    assert seats["capture"]["blocked_by"] == []


def test_a_seat_whose_session_took_an_issue_is_started_again_at_once(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_the_seat_is_started_again_when_its_queue_still_holds_work(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    first_session = session_in_flight(workspace, "capture")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    workspace.factory("tick")

    assert session_in_flight(workspace, "capture") not in ["", first_session]


def test_a_session_that_ends_with_no_pull_request_failed_and_the_issue_is_tried_again(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    first_session = session_in_flight(workspace, "capture")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)

    result = workspace.factory("tick")
    second_take = take(workspace, "capture", "goodall-aaa")

    assert "failed" in result.stdout
    assert session_in_flight(workspace, "capture") not in ["", first_session]
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"
    # The second attempt starts clean, beside what the first one left, and is told there was a first.
    worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa-2"
    assert workspace.git("branch", "--show-current", folder=worktree) == "factory/goodall-aaa-2"
    assert "An earlier agent session tried this issue" in second_take.stdout


def test_two_failed_attempts_park_the_issue_for_the_owner(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)
    start_and_take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)

    result = workspace.factory("tick")

    assert sorted(workspace.labels("goodall-aaa")) == ["needs-human-input", "parked"]
    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert workspace.tmux_sessions() == {}
    (comment,) = workspace.comment_texts("goodall-aaa")
    assert "two agent sessions" in comment
    assert "parked" in result.stdout


def end_with_no_note(workspace: FactoryWorkspace, seat_key: str) -> str:
    """What a session that dies leaves behind: the seat hook's no-handoff marker, and no tmux session.

    Returns the session's id.
    """
    session = session_in_flight(workspace, seat_key)
    marker = NO_HANDOFF_MARKER.format(session=session).replace(LONG_AGO, hours_ago(0))
    workspace.add_seat_comment(seat_key, marker)
    workspace.end_tmux_session(f"goodall-{seat_key}")
    return session


def test_a_session_that_left_no_handoff_note_is_started_again_and_its_finished_issue_stands(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    workspace.update_issue("goodall-aaa", external_ref="https://github.com/example/pull/7")
    dead_session = end_with_no_note(workspace, "capture")

    result = workspace.factory("tick")

    assert "finished goodall-aaa" in result.stdout
    assert "failed" not in result.stdout
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert "no handoff note" in result.stdout
    assert "once more" in result.stdout
    assert session_in_flight(workspace, "capture") not in ["", dead_session]
    assert "goodall-capture" in workspace.tmux_sessions()


def worktree_of_issue(workspace: FactoryWorkspace, issue_id: str) -> Path:
    return workspace.working_directory / ".claude" / "worktrees" / f"factory-{issue_id}"


def test_status_names_the_worktree_where_an_ended_session_left_an_uncommitted_file(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    worktree = worktree_of_issue(workspace, "goodall-aaa")
    (worktree / "notes.txt").write_text("not committed\n")
    end_with_no_note(workspace, "capture")

    result = workspace.factory("tick")

    as_json = json.loads(workspace.factory("status", "--json").stdout)
    (seat_entry,) = [entry for entry in as_json["seats"] if entry["seat"] == "capture"]
    assert seat_entry["loose_work"] == [str(worktree)]
    assert str(worktree) in workspace.factory("status").stdout
    assert str(worktree) in result.stdout
    assert "no handoff note" in result.stdout


def test_status_names_the_worktree_where_an_ended_session_left_an_unpushed_commit(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    worktree = worktree_of_issue(workspace, "goodall-aaa")
    (worktree / "work.txt").write_text("committed, not pushed\n")
    workspace.git("add", "work.txt", folder=worktree)
    workspace.git("commit", "--no-verify", "-m", "Work that was never pushed", folder=worktree)
    end_with_no_note(workspace, "capture")

    workspace.factory("tick")

    as_json = json.loads(workspace.factory("status", "--json").stdout)
    (seat_entry,) = [entry for entry in as_json["seats"] if entry["seat"] == "capture"]
    assert seat_entry["loose_work"] == [str(worktree)]


def test_status_does_not_name_a_worktree_whose_work_is_all_committed_and_pushed(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    worktree = worktree_of_issue(workspace, "goodall-aaa")
    (worktree / "work.txt").write_text("committed and pushed\n")
    workspace.git("add", "work.txt", folder=worktree)
    workspace.git("commit", "--no-verify", "-m", "Work that was pushed", folder=worktree)
    workspace.git("push", "origin", "factory/goodall-aaa", folder=worktree)
    end_with_no_note(workspace, "capture")

    workspace.factory("tick")

    as_json = json.loads(workspace.factory("status", "--json").stdout)
    (seat_entry,) = [entry for entry in as_json["seats"] if entry["seat"] == "capture"]
    assert seat_entry["loose_work"] == []


def test_a_session_started_again_is_told_where_the_dead_sessions_record_and_work_are(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    dead_session = end_with_no_note(workspace, "capture")

    workspace.factory("tick")

    session = session_in_flight(workspace, "capture")
    task = (factory_folder(workspace) / "sessions" / f"{session}.task.md").read_text()
    assert f"{dead_session}, ended with no handoff note" in task
    assert str(factory_folder(workspace) / "sessions" / f"{dead_session}.output.jsonl") in task
    worktrees = workspace.working_directory / ".claude" / "worktrees"
    assert str(worktrees / "factory-goodall-aaa") in task
    assert str(worktrees / f"factory-session-capture-{dead_session[:8]}") in task
    assert "goodall-aaa" in task


def test_an_issue_the_dead_session_did_not_finish_is_a_failed_attempt_and_back_in_the_queue(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    end_with_no_note(workspace, "capture")

    result = workspace.factory("tick")
    taken_again = take(workspace, "capture", "goodall-aaa")

    assert "attempt 1 at goodall-aaa failed" in result.stdout
    assert taken_again.returncode == 0, taken_again.stderr
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"


def test_a_seat_is_skipped_when_the_session_started_again_also_leaves_no_note(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    end_with_no_note(workspace, "capture")
    workspace.factory("tick")
    take(workspace, "capture", "goodall-aaa")
    end_with_no_note(workspace, "capture")

    result = workspace.factory("tick")
    later = workspace.factory("tick")

    assert workspace.tmux_sessions() == {}
    assert "second agent session in a row" in result.stdout
    assert "python3 tools/factory.py looked capture" in result.stdout
    # Two failed attempts park the issue, as for any other failure.
    assert "parked" in workspace.labels("goodall-aaa")
    assert "skipped" in later.stdout
    assert workspace.tmux_sessions() == {}


def test_a_session_started_again_that_hands_off_lets_a_later_death_be_started_again(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    workspace.factory("tick")
    end_with_no_note(workspace, "capture")
    workspace.factory("tick")
    take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)
    workspace.factory("tick")  # settles the session that handed off, and starts the next
    third_session = end_with_no_note(workspace, "capture")

    workspace.factory("tick")

    assert session_in_flight(workspace, "capture") not in ["", third_session]


def test_looked_lets_a_skipped_seat_be_started_again(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.add_seat_comment("capture", NO_HANDOFF_MARKER.format(session="an-earlier-session"))
    workspace.factory("tick")
    assert workspace.tmux_sessions() == {}

    looked = workspace.factory("looked", "capture")
    workspace.factory("tick")

    assert looked.returncode == 0, looked.stderr
    assert "goodall-capture" in workspace.tmux_sessions()


def test_a_seat_is_skipped_again_when_a_later_session_leaves_no_note(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.add_seat_comment("capture", NO_HANDOFF_MARKER.format(session="an-earlier-session"))
    workspace.factory("looked", "capture")
    later_marker = NO_HANDOFF_MARKER.format(session="a-later-session").replace(LONG_AGO, "2099-01-01T00:00:00Z")
    workspace.add_seat_comment("capture", later_marker)

    workspace.factory("tick")

    assert workspace.tmux_sessions() == {}


def test_tick_pushes_beads_when_it_changed_something(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")

    workspace.factory("tick")
    pushes_after_starting = workspace.pushes()
    workspace.factory("tick")

    assert pushes_after_starting == 1
    assert workspace.pushes() == 1


def test_tick_routes_unassigned_issues_before_it_starts_seats(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer(
        "goodall-aaa", {"seat": "capture", "label": "ready-for-agent", "confidence": 0.95, "reason": "Its area."}
    )

    result = workspace.factory("tick")

    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert "goodall-capture" in workspace.tmux_sessions()
    assert "capture: started" in result.stdout


# --- Starting and stopping a run ----------------------------------------------


def test_start_refuses_without_tmux_and_says_how_to_install_it(workspace: FactoryWorkspace) -> None:
    (workspace.fake_bin / "tmux").unlink()
    # Only the stand-ins are on PATH, so a tmux that happens to be installed is not found.
    workspace.extra_environment["PATH"] = str(workspace.fake_bin)

    result = workspace.factory("start")

    assert result.returncode == 1
    assert "brew install tmux" in result.stderr


def test_start_begins_a_run_in_a_tmux_session_of_its_own(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("start")

    assert result.returncode == 0, result.stderr
    loop = workspace.tmux_sessions()["factory-loop"]
    assert loop["folder"] == str(workspace.working_directory)
    assert "factory.py" in loop["shell_command"]
    assert loop["shell_command"].endswith(" run")
    run = json.loads((factory_folder(workspace) / "run.json").read_text())
    assert run["started_at"].endswith("Z")
    assert "python3 tools/factory.py stop" in result.stdout


def test_the_factory_seats_session_starts_beside_the_loop(workspace: FactoryWorkspace) -> None:
    """The loop once ran in `goodall-factory`, the name the factory seat's own session needs (goodall-6hme)."""
    add_queued_issue(workspace, "goodall-aaa", "factory")
    workspace.factory("start")

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert "not started" not in result.stdout
    assert session_in_flight(workspace, "factory")
    assert sorted(workspace.tmux_sessions()) == ["factory-loop", "goodall-factory"]


def test_stop_does_not_take_the_loop_for_the_factory_seats_session(workspace: FactoryWorkspace) -> None:
    workspace.factory("start")

    result = workspace.factory("stop")

    assert result.returncode == 0, result.stderr
    assert "still running" not in result.stdout


def test_a_seats_session_still_running_is_not_taken_for_the_loop(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "factory")
    workspace.factory("start")
    workspace.factory("tick")
    workspace.end_tmux_session("factory-loop")

    result = workspace.factory("status", "--json")

    assert json.loads(result.stdout)["running"] is False


def test_start_refuses_when_a_run_is_already_going(workspace: FactoryWorkspace) -> None:
    workspace.factory("start")

    result = workspace.factory("start")

    assert result.returncode == 1
    assert "already" in result.stderr
    assert "python3 tools/factory.py stop" in result.stderr


def test_stop_ends_the_run_and_leaves_running_sessions_to_finish(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("start")
    workspace.factory("tick")

    result = workspace.factory("stop")

    assert result.returncode == 0, result.stderr
    assert (factory_folder(workspace) / "stop-requested").exists()
    assert "goodall-capture" in workspace.tmux_sessions()
    assert "goodall-capture" in result.stdout
    assert "asked to hand off" in result.stdout


def test_the_loop_ends_at_once_when_a_stop_was_asked_for(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("start")
    workspace.factory("stop")

    result = workspace.factory("run")

    assert result.returncode == 0, result.stderr
    assert "goodall-capture" not in workspace.tmux_sessions()
    assert not (factory_folder(workspace) / "run.json").exists()


def test_start_after_a_stop_begins_a_new_run(workspace: FactoryWorkspace) -> None:
    workspace.factory("start")
    workspace.factory("stop")
    workspace.end_tmux_session("factory-loop")

    result = workspace.factory("start")

    assert result.returncode == 0, result.stderr
    assert not (factory_folder(workspace) / "stop-requested").exists()


def test_the_loop_turns_itself_off_after_five_failed_passes_in_a_row(workspace: FactoryWorkspace) -> None:
    """A failure retried over and over is a runaway (ADR 0035)."""
    workspace.factory("start")
    workspace.make_bd_fail()

    result = workspace.factory("run", "--seconds-between-passes", "0")

    assert result.returncode == 1
    assert result.stderr.count("This pass failed") == 5
    assert "turned itself off" in result.stderr


def test_stop_with_no_run_says_so(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("stop")

    assert result.returncode == 0
    assert "not running" in result.stdout


# --- Status -------------------------------------------------------------------


def test_status_says_what_each_seat_is_doing(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    add_queued_issue(workspace, "goodall-ccc", "capture", priority=3)
    add_queued_issue(workspace, "goodall-ddd", "analysis")
    workspace.hold_seat("analysis", "the-owners-own-session")
    workspace.factory("start")
    start_and_take(workspace, "capture", "goodall-aaa")
    take(workspace, "capture", "goodall-bbb")

    result = workspace.factory("status", "--json")

    status = json.loads(result.stdout)
    assert status["running"] is True
    assert status["run_started_at"].endswith("Z")
    seats = {seat["seat"]: seat for seat in status["seats"]}
    assert seats["capture"] == {
        "seat": "capture",
        "state": "working",
        "issue_id": "goodall-bbb",
        "issue_title": "The title of goodall-bbb",
        "issues": [
            {"issue_id": "goodall-aaa", "issue_title": "The title of goodall-aaa"},
            {"issue_id": "goodall-bbb", "issue_title": "The title of goodall-bbb"},
        ],
        "handoff_asked": "",
        "tmux_session": "goodall-capture",
        "queue_length": 1,
        "blocked_by": [],
        "queue": [{"issue_id": "goodall-ccc", "issue_title": "The title of goodall-ccc"}],
        "held_since": seats["capture"]["held_since"],
        "held_worktree": seats["capture"]["held_worktree"],
        "held_session": seats["capture"]["held_session"],
        "started_by_factory": True,
        "started_at": seats["capture"]["started_at"],
        "attempts": 1,
        "retried_after_api_error": False,
        "model": "",
        "session": session_in_flight(workspace, "capture"),
        "loose_work": [],
    }
    assert seats["analysis"]["state"] == "held"
    assert seats["analysis"]["queue_length"] == 1
    assert seats["foundations"]["state"] == "free"
    assert seats["foundations"]["queue_length"] == 0


def test_status_says_since_when_who_and_where_a_seat_is_held(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-ddd", "analysis", priority=2)
    add_queued_issue(workspace, "goodall-eee", "analysis", priority=1)
    workspace.hold_seat("analysis", "the-owners-own-session")

    in_words = workspace.factory("status")
    as_json = json.loads(workspace.factory("status", "--json").stdout)

    seats = {one_seat["seat"]: one_seat for one_seat in as_json["seats"]}
    analysis = seats["analysis"]
    assert analysis["held_since"] == "2026-12-04T09:00:00Z"
    assert analysis["held_worktree"] == "/somewhere"
    assert analysis["held_session"] == "the-owners-own-session"
    assert analysis["started_by_factory"] is False
    assert analysis["queue"] == [
        {"issue_id": "goodall-eee", "issue_title": "The title of goodall-eee"},
        {"issue_id": "goodall-ddd", "issue_title": "The title of goodall-ddd"},
    ]
    assert analysis["queue_length"] == 2
    assert seats["foundations"]["held_since"] == ""
    assert seats["foundations"]["queue"] == []
    assert "held by an agent session the factory did not start, since 2026-12-04T09:00:00Z" in in_words.stdout
    assert "held for " in in_words.stdout


def test_status_says_when_a_session_the_factory_started_began_and_its_attempts(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    start_and_take(workspace, "capture", "goodall-aaa")

    as_json = json.loads(workspace.factory("status", "--json").stdout)

    seats = {one_seat["seat"]: one_seat for one_seat in as_json["seats"]}
    capture = seats["capture"]
    assert capture["started_by_factory"] is True
    assert capture["started_at"].endswith("Z")
    assert capture["attempts"] == 1
    assert seats["analysis"]["started_at"] == ""
    assert seats["analysis"]["attempts"] == 0


def test_status_in_words_says_how_to_watch_a_session(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")

    result = workspace.factory("status")

    assert "The factory is not running" in result.stdout
    assert "working, and has taken no issue yet" in result.stdout
    assert "tmux attach -t goodall-capture" in result.stdout


def test_status_in_words_names_each_issue_by_its_title(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    take(workspace, "capture", "goodall-bbb")

    result = workspace.factory("status")

    assert (
        'has taken goodall-aaa ("The title of goodall-aaa") and goodall-bbb ("The title of goodall-bbb")'
        in result.stdout
    )


def test_status_says_when_a_session_has_been_asked_to_hand_off(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    workspace.factory("ask-handoff", "capture")

    in_words = workspace.factory("status")
    as_json = json.loads(workspace.factory("status", "--json").stdout)

    assert "It has been asked to hand off" in in_words.stdout
    seats = {seat["seat"]: seat for seat in as_json["seats"]}
    assert seats["capture"]["handoff_asked"] == "owner"


@pytest.mark.skipif(not SYSTEM_PYTHON.exists(), reason="needs the Mac's own python3")
def test_tick_runs_under_the_macs_own_python(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")

    result = workspace.factory("tick", python=SYSTEM_PYTHON)

    assert result.returncode == 0, result.stderr
    assert "goodall-capture" in workspace.tmux_sessions()


# --- The merge review ----------------------------------------------------------


def add_review_request(workspace: FactoryWorkspace, issue_id: str, seat_key: str) -> None:
    workspace.add_issue(
        issue_id,
        assignee=seat_key,
        priority=0,
        labels=["ready-for-agent", "review"],
        title="Review pull request 7 for the merge rule",
    )


def test_a_review_request_comes_before_building(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-build", "capture", priority=1)
    add_review_request(workspace, "goodall-review", "capture")
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert result.stdout.index("goodall-review") < result.stdout.index("goodall-build")


def test_a_session_that_takes_a_review_request_is_told_to_review_and_open_no_pull_request(
    workspace: FactoryWorkspace,
) -> None:
    add_review_request(workspace, "goodall-review", "capture")

    result = start_and_take(workspace, "capture", "goodall-review")

    assert "It is a review request" in result.stdout
    assert "Open no pull request" in result.stdout
    assert "--external-ref" not in result.stdout
    assert "python3 tools/factory.py next --seat capture" in result.stdout


def test_a_session_that_gave_its_verdict_on_a_review_and_handed_off_succeeded(workspace: FactoryWorkspace) -> None:
    add_review_request(workspace, "goodall-review", "capture")
    start_and_take(workspace, "capture", "goodall-review")
    workspace.update_issue("goodall-review", status="closed")
    finish_session(workspace, "capture", "goodall-review", with_pull_request=False)

    result = workspace.factory("tick")

    assert "finished goodall-review" in result.stdout
    assert "failed" not in result.stdout


def test_a_session_that_took_a_review_and_gave_no_verdict_failed(workspace: FactoryWorkspace) -> None:
    add_review_request(workspace, "goodall-review", "capture")
    start_and_take(workspace, "capture", "goodall-review")
    finish_session(workspace, "capture", "goodall-review", with_pull_request=False)

    result = workspace.factory("tick")

    assert "it ended without giving its verdict" in result.stdout


def test_tick_says_when_a_calibration_is_due(workspace: FactoryWorkspace) -> None:
    for number in range(20):
        workspace.add_log_entry(kind="triage", issue_id=f"goodall-{number}", seat="capture", confidence=0.9)

    result = workspace.factory("tick")

    assert "python3 tools/factory.py calibrate" in result.stdout


# --- A session that ended on an API error ---------------------------------------


def write_session_output(workspace: FactoryWorkspace, session: str, lines: list[dict[str, object]]) -> None:
    """What Claude Code's print mode leaves in the session's output file."""
    output_file = factory_folder(workspace) / "sessions" / f"{session}.output.jsonl"
    output_file.write_text("\n".join(json.dumps(line) for line in lines) + "\n")


API_ERROR_RESULT: dict[str, object] = {
    "type": "result",
    "subtype": "success",
    "is_error": True,
    "terminal_reason": "api_error",
    "result": "API Error: 529 overloaded",
}
INIT_LINE: dict[str, object] = {"type": "system", "subtype": "init", "model": "claude-fake-1"}


def end_on_an_api_error(workspace: FactoryWorkspace, seat_key: str, lines: list[dict[str, object]]) -> str:
    """End the seat's session with no handoff note and the given output. Returns the session's id."""
    session = end_with_no_note(workspace, seat_key)
    write_session_output(workspace, session, lines)
    return session


def test_a_session_that_ended_on_an_api_error_does_not_count_an_attempt_and_is_started_again(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    dead_session = end_on_an_api_error(workspace, "capture", [INIT_LINE, API_ERROR_RESULT])

    result = workspace.factory("tick")
    taken_again = take(workspace, "capture", "goodall-aaa")

    assert "API error" in result.stdout
    assert "failed" not in result.stdout
    assert session_in_flight(workspace, "capture") not in ["", dead_session]
    assert taken_again.returncode == 0, taken_again.stderr
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.labels("goodall-aaa") == ["ready-for-agent"]


def test_a_retry_after_an_api_error_reuses_the_folder_numbered_past_a_leftover_branch(
    workspace: FactoryWorkspace,
) -> None:
    # goodall-r0ts: the folder's number is kept apart from the count of attempts, which the API error
    # brought back down, so the retry finds the folder the first try was given.
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.git("branch", "factory/goodall-aaa")
    start_and_take(workspace, "capture", "goodall-aaa")
    end_on_an_api_error(workspace, "capture", [INIT_LINE, API_ERROR_RESULT])

    workspace.factory("tick")
    taken_again = take(workspace, "capture", "goodall-aaa")

    assert taken_again.returncode == 0, taken_again.stderr
    assert "factory-goodall-aaa-2" in taken_again.stdout
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.metadata("goodall-aaa")["factory_worktree_number"] == "2"


def test_a_session_with_output_and_no_result_line_is_retried_like_an_api_error(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    end_on_an_api_error(workspace, "capture", [INIT_LINE])

    result = workspace.factory("tick")

    assert "no result" in result.stdout
    assert "failed" not in result.stdout
    assert "goodall-capture" in workspace.tmux_sessions()


def test_status_says_when_a_seat_is_being_retried_for_an_api_error(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    end_on_an_api_error(workspace, "capture", [INIT_LINE, API_ERROR_RESULT])
    workspace.factory("tick")

    as_json = json.loads(workspace.factory("status", "--json").stdout)
    (seat_entry,) = [entry for entry in as_json["seats"] if entry["seat"] == "capture"]

    assert seat_entry["retried_after_api_error"] is True
    assert "API error" in workspace.factory("status").stdout


def test_a_second_api_error_in_a_row_counts_an_attempt_as_usual(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    end_on_an_api_error(workspace, "capture", [INIT_LINE, API_ERROR_RESULT])
    workspace.factory("tick")
    take(workspace, "capture", "goodall-aaa")
    end_on_an_api_error(workspace, "capture", [INIT_LINE, API_ERROR_RESULT])

    result = workspace.factory("tick")

    assert "attempt 1 at goodall-aaa failed" in result.stdout


def test_an_issue_with_a_pull_request_stands_when_its_session_ended_on_an_api_error(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    workspace.update_issue("goodall-aaa", external_ref="https://github.com/example/pull/7")
    end_on_an_api_error(workspace, "capture", [INIT_LINE, API_ERROR_RESULT])

    result = workspace.factory("tick")

    assert "finished goodall-aaa" in result.stdout
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"


def test_a_session_that_left_no_note_gets_one_written_for_it_from_what_git_and_beads_show(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    worktree = worktree_of_issue(workspace, "goodall-aaa")
    (worktree / "work.txt").write_text("committed, not pushed\n")
    workspace.git("add", "work.txt", folder=worktree)
    workspace.git("commit", "--no-verify", "-m", "Work that was never pushed", folder=worktree)
    (worktree / "notes.txt").write_text("not committed\n")
    dead_session = end_with_no_note(workspace, "capture")
    output_file = factory_folder(workspace) / "sessions" / f"{dead_session}.output.jsonl"
    output_file.write_text(
        json.dumps({"type": "result", "result": "I ran out of turns before opening the pull request."}) + "\n"
    )
    head_before = workspace.git("rev-parse", "HEAD", folder=worktree)

    workspace.factory("tick")

    note = workspace.comment_texts("goodall-seat-capture")[-1]
    first_line = note.splitlines()[0]
    assert first_line.startswith("[seat] factory-note")
    assert f"session={dead_session}" in first_line
    assert "written by the factory" in note
    assert str(worktree) in note
    assert "factory/goodall-aaa" in note
    assert "Work that was never pushed" in note
    assert "notes.txt" in note
    assert "goodall-aaa" in note
    assert "I ran out of turns before opening the pull request." in note
    assert workspace.git("rev-parse", "HEAD", folder=worktree) == head_before
    assert "notes.txt" in workspace.git("status", "--porcelain", folder=worktree)


def test_a_session_that_left_a_note_of_its_own_gets_no_factory_note(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    workspace.factory("tick")

    comments = workspace.comment_texts("goodall-seat-capture")
    assert [comment for comment in comments if comment.startswith("[seat] factory-note")] == []


def test_take_marks_the_issue_in_progress_before_it_makes_the_worktree(
    workspace: FactoryWorkspace, tmp_path: Path
) -> None:
    """goodall-4dsz: a prune between the two steps removed a fresh, clean worktree and its branch."""
    add_queued_issue(workspace, "goodall-aaa", "capture")
    real_git = shutil.which("git")
    seen_file = tmp_path / "state-when-the-worktree-was-made.json"
    wrapper = workspace.fake_bin / "git"
    wrapper.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "worktree" ] && [ "$2" = "add" ]; then\n'
        f'  cp "$FAKE_BD_STATE" "{seen_file}"\n'
        "fi\n"
        f'exec "{real_git}" "$@"\n'
    )
    wrapper.chmod(0o755)

    start_and_take(workspace, "capture", "goodall-aaa")

    state = json.loads(seen_file.read_text())
    issue_then = state["issues"]["goodall-aaa"]
    assert issue_then["status"] == "in_progress"
    assert issue_then["assignee"] == "capture"
    assert state["issues"]["goodall-seat-capture"]["metadata"]["factory_taken"] == "goodall-aaa"


def test_a_take_numbers_its_attempt_past_a_branch_an_earlier_attempt_left(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.git("branch", "factory/goodall-aaa")

    workspace.factory("tick")
    result = take(workspace, "capture", "goodall-aaa")

    assert result.returncode == 0, result.stderr
    assert "factory/goodall-aaa-2" in result.stdout
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.metadata("goodall-aaa")["factory_worktree_number"] == "2"


def test_a_take_whose_worktree_cannot_be_made_leaves_the_issue_unclaimed(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    # An origin that cannot be reached stops the fetch that comes before the worktree is made.
    workspace.git("remote", "set-url", "origin", str(workspace.base_directory / "gone.git"))

    result = take(workspace, "capture", "goodall-aaa")

    assert result.returncode == 1
    assert "was not taken" in result.stderr
    assert "git fetch origin main" in result.stderr
    issue = workspace.issue("goodall-aaa")
    assert issue["status"] == "open"
    assert not workspace.metadata("goodall-seat-capture").get("factory_taken")
    assert "factory_attempts" not in workspace.metadata("goodall-aaa")

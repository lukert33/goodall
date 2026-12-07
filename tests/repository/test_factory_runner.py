"""Tests for the factory's runner: `start`, `stop`, `status`, `tick` and `looked` (ADR 0035).

The runner starts one agent session, in a tmux session of its own, for each
free seat whose queue is not empty, and afterwards settles what that session
did. These tests hold the script around the agent: when a session is
started, what it is started with, and the stops that keep the factory from
running away.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process. Beads, the agent and tmux are stand-ins (see
`factory_workspace.py`), so no agent session is ever started. `git` is real,
in a small repository made for each test.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import SYSTEM_PYTHON, FactoryWorkspace

HANDOFF_NOTE = "# Handoff\n\nThe pull request is open. Nothing else is in hand."
NO_HANDOFF_MARKER = (
    "[seat] no-handoff session={session} at=2020-01-01T00:00:00Z how=ended\n"
    "Agent session {session} ended without a handoff note."
)


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def add_queued_issue(workspace: FactoryWorkspace, issue_id: str, seat_key: str, **fields: object) -> None:
    """Add an issue that is in a seat's queue: assigned to it and labeled ready-for-agent."""
    workspace.add_issue(issue_id, assignee=seat_key, labels=["ready-for-agent"], **fields)


def factory_folder(workspace: FactoryWorkspace) -> Path:
    """Where the runner keeps its own files: inside the repository's `.git`, shared by every worktree."""
    return workspace.working_directory / ".git" / "goodall-factory"


def session_in_flight(workspace: FactoryWorkspace, seat_key: str) -> str:
    return workspace.metadata(f"goodall-seat-{seat_key}").get("factory_session", "")


def finish_session(workspace: FactoryWorkspace, seat_key: str, issue_id: str, with_pull_request: bool) -> None:
    """What a well-behaved agent session leaves behind: a linked pull request, a handoff note, a free seat."""
    if with_pull_request:
        workspace.update_issue(issue_id, status="in_progress", external_ref="https://github.com/example/goodall/pull/7")
    workspace.add_seat_comment(seat_key, HANDOFF_NOTE)
    workspace.end_tmux_session(f"goodall-{seat_key}")


# --- Starting a seat on its queue ---------------------------------------------


def test_tick_starts_a_free_seat_on_the_top_of_its_queue(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    session = workspace.tmux_sessions()["goodall-capture"]
    shell_command = session["shell_command"]
    assert "GOODALL_SEAT=capture" in shell_command
    assert "claude -p" in shell_command
    assert "--permission-mode auto" in shell_command
    assert f"--session-id {session_in_flight(workspace, 'capture')}" in shell_command
    assert workspace.metadata("goodall-seat-capture")["factory_issue"] == "goodall-aaa"
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert "goodall-aaa" in result.stdout
    assert "capture" in result.stdout


def test_a_session_works_in_its_own_worktree_cut_from_origin_main(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    # A commit that is on origin's main and not yet in the local main.
    workspace.git("commit", "--no-verify", "--allow-empty", "-m", "Newer than the local main")
    newest_commit = workspace.git("rev-parse", "HEAD")
    workspace.git("push", "origin", "main")
    workspace.git("reset", "--hard", "HEAD~1")

    workspace.factory("tick")

    worktree = Path(workspace.tmux_sessions()["goodall-capture"]["folder"])
    assert worktree == workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-aaa"
    assert workspace.git("rev-parse", "HEAD", folder=worktree) == newest_commit
    assert workspace.git("branch", "--show-current", folder=worktree) == "factory/goodall-aaa"


def test_a_session_is_told_to_do_one_issue_and_hand_off(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", title="Copy Codex's records")

    workspace.factory("tick")

    session = session_in_flight(workspace, "capture")
    task = (factory_folder(workspace) / "sessions" / f"{session}.task.md").read_text()
    assert "goodall-aaa" in task
    assert "Copy Codex's records" in task
    assert "bd update goodall-aaa -a capture -s in_progress" in task
    assert "one issue" in task
    assert f"python3 tools/seat.py handoff capture --session {session}" in task
    assert "merge" in task  # it is told to merge nothing
    assert f"{session}.task.md" in workspace.tmux_sessions()["goodall-capture"]["shell_command"]


def test_tick_takes_the_most_urgent_issue_and_only_that_one(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-later", "capture", priority=3)
    add_queued_issue(workspace, "goodall-urgent", "capture", priority=0)

    workspace.factory("tick")

    assert workspace.metadata("goodall-seat-capture")["factory_issue"] == "goodall-urgent"
    assert "factory_attempts" not in workspace.metadata("goodall-later")


def test_tick_starts_one_session_for_each_seat_with_work(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    add_queued_issue(workspace, "goodall-bbb", "analysis")

    workspace.factory("tick")

    assert sorted(workspace.tmux_sessions()) == ["goodall-analysis", "goodall-capture"]


@pytest.mark.parametrize(
    "fields",
    [
        {"labels": ["needs-triage"]},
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
    assert "factory_attempts" not in workspace.metadata("goodall-bbb")


# --- Settling what a session did ---------------------------------------------


def test_a_session_that_linked_a_pull_request_and_handed_off_succeeded(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    result = workspace.factory("tick")

    assert session_in_flight(workspace, "capture") == ""
    assert workspace.issue("goodall-aaa")["status"] == "in_progress"
    assert workspace.labels("goodall-aaa") == ["ready-for-agent"]
    assert "goodall-aaa" in result.stdout
    assert "pull request" in result.stdout


def test_the_seat_goes_on_to_its_next_issue_after_a_success(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    workspace.factory("tick")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    workspace.factory("tick")

    assert workspace.metadata("goodall-seat-capture")["factory_issue"] == "goodall-bbb"


def test_a_session_that_ends_with_no_pull_request_failed_and_the_issue_is_tried_again(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    first_session = session_in_flight(workspace, "capture")
    workspace.update_issue("goodall-aaa", status="in_progress")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)

    result = workspace.factory("tick")

    assert "failed" in result.stdout
    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "2"
    second_session = session_in_flight(workspace, "capture")
    assert second_session not in ["", first_session]
    # The second attempt starts clean, beside what the first one left.
    worktree = Path(workspace.tmux_sessions()["goodall-capture"]["folder"])
    assert worktree.name == "factory-goodall-aaa-2"
    assert workspace.git("branch", "--show-current", folder=worktree) == "factory/goodall-aaa-2"


def test_two_failed_attempts_park_the_issue_for_the_owner(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)
    workspace.factory("tick")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)

    result = workspace.factory("tick")

    assert sorted(workspace.labels("goodall-aaa")) == ["parked", "ready-for-human"]
    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert workspace.tmux_sessions() == {}
    (comment,) = workspace.comment_texts("goodall-aaa")
    assert "two agent sessions" in comment
    assert "parked" in result.stdout


def test_a_session_that_left_no_handoff_note_failed_and_its_seat_is_skipped(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    session = session_in_flight(workspace, "capture")
    workspace.update_issue("goodall-aaa", status="in_progress", external_ref="https://github.com/example/pull/7")
    workspace.add_seat_comment("capture", NO_HANDOFF_MARKER.format(session=session))
    workspace.end_tmux_session("goodall-capture")

    result = workspace.factory("tick")

    assert workspace.metadata("goodall-aaa")["factory_attempts"] == "1"
    assert workspace.tmux_sessions() == {}
    assert "no handoff note" in result.stdout
    assert "python3 tools/factory.py looked capture" in result.stdout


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
    later_marker = NO_HANDOFF_MARKER.format(session="a-later-session").replace(
        "2020-01-01T00:00:00Z", "2099-01-01T00:00:00Z"
    )
    workspace.add_seat_comment("capture", later_marker)

    workspace.factory("tick")

    assert workspace.tmux_sessions() == {}


def test_a_session_still_running_after_three_hours_is_stopped_and_failed(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    session = session_in_flight(workspace, "capture")
    workspace.hold_seat("capture", session)
    workspace.set_metadata("goodall-seat-capture", factory_started_at="2020-01-01T00:00:00Z")

    result = workspace.factory("tick")

    assert "goodall-capture" not in workspace.tmux_sessions()
    assert "three hours" in result.stdout
    # The seat is freed, and its record says no note was left, so it is skipped until the owner looks.
    assert "held_session" not in workspace.metadata("goodall-seat-capture")
    assert "[seat] no-handoff" in workspace.comment_texts("goodall-seat-capture")[-1]
    assert session_in_flight(workspace, "capture") == ""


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

    workspace.factory("tick")

    assert workspace.metadata("goodall-seat-capture")["factory_issue"] == "goodall-aaa"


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
    loop = workspace.tmux_sessions()["goodall-factory"]
    assert loop["folder"] == str(workspace.working_directory)
    assert "factory.py" in loop["shell_command"]
    assert loop["shell_command"].endswith(" run")
    run = json.loads((factory_folder(workspace) / "run.json").read_text())
    assert run["started_at"].endswith("Z")
    assert "python3 tools/factory.py stop" in result.stdout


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
    workspace.end_tmux_session("goodall-factory")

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
    add_queued_issue(workspace, "goodall-aaa", "capture")
    add_queued_issue(workspace, "goodall-bbb", "capture")
    add_queued_issue(workspace, "goodall-ccc", "analysis")
    workspace.hold_seat("analysis", "the-owners-own-session")
    workspace.factory("start")
    workspace.factory("tick")

    result = workspace.factory("status", "--json")

    status = json.loads(result.stdout)
    assert status["running"] is True
    assert status["run_started_at"].endswith("Z")
    seats = {seat["seat"]: seat for seat in status["seats"]}
    assert seats["capture"] == {
        "seat": "capture",
        "state": "working",
        "issue_id": "goodall-aaa",
        "issue_title": "The title of goodall-aaa",
        "tmux_session": "goodall-capture",
        "queue_length": 2,
    }
    assert seats["analysis"]["state"] == "held"
    assert seats["analysis"]["queue_length"] == 1
    assert seats["foundations"]["state"] == "free"
    assert seats["foundations"]["queue_length"] == 0


def test_status_in_words_says_how_to_watch_a_session(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")

    result = workspace.factory("status")

    assert "The factory is not running" in result.stdout
    assert "tmux attach -t goodall-capture" in result.stdout


def test_status_in_words_names_the_issue_by_its_title(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")

    result = workspace.factory("status")

    assert 'working on goodall-aaa ("The title of goodall-aaa")' in result.stdout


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


def test_a_building_session_is_told_to_give_its_own_verdict_on_its_pull_request(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")

    workspace.factory("tick")

    session = session_in_flight(workspace, "capture")
    task = (factory_folder(workspace) / "sessions" / f"{session}.task.md").read_text()
    assert "python3 tools/factory.py verdict <the pull request's number> --seat capture --file <file>" in task


def test_a_review_request_comes_before_building(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-build", "capture", priority=1)
    add_review_request(workspace, "goodall-review", "capture")

    workspace.factory("tick")

    assert workspace.metadata("goodall-seat-capture")["factory_issue"] == "goodall-review"


def test_a_reviewing_session_is_told_to_review_and_open_no_pull_request(workspace: FactoryWorkspace) -> None:
    add_review_request(workspace, "goodall-review", "capture")

    workspace.factory("tick")

    session = session_in_flight(workspace, "capture")
    task = (factory_folder(workspace) / "sessions" / f"{session}.task.md").read_text()
    assert "It is a review request" in task
    assert "Open no pull request" in task
    assert "--external-ref" not in task
    assert f"python3 tools/seat.py handoff capture --session {session}" in task


def test_a_reviewing_session_that_gave_its_verdict_and_handed_off_succeeded(workspace: FactoryWorkspace) -> None:
    add_review_request(workspace, "goodall-review", "capture")
    workspace.factory("tick")
    workspace.update_issue("goodall-review", status="closed")
    finish_session(workspace, "capture", "goodall-review", with_pull_request=False)

    result = workspace.factory("tick")

    assert "finished goodall-review" in result.stdout
    assert "failed" not in result.stdout


def test_a_reviewing_session_that_gave_no_verdict_failed(workspace: FactoryWorkspace) -> None:
    add_review_request(workspace, "goodall-review", "capture")
    workspace.factory("tick")
    finish_session(workspace, "capture", "goodall-review", with_pull_request=False)

    result = workspace.factory("tick")

    assert "it ended without giving its verdict" in result.stdout


def test_tick_says_when_a_calibration_is_due(workspace: FactoryWorkspace) -> None:
    for number in range(20):
        workspace.add_log_entry(kind="triage", issue_id=f"goodall-{number}", seat="capture", confidence=0.9)

    result = workspace.factory("tick")

    assert "python3 tools/factory.py calibrate" in result.stdout

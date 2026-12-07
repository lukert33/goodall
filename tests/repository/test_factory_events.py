"""Tests for the factory's event entries (goodall-44k, ADR 0035).

The runner writes an entry to the factory's log whenever something happens
to a run or to a session, so the owner can read a run's history afterwards
and decide what to change before the next one. These tests drive
`python3 tools/factory.py` as a separate process, with the same stand-ins
for Beads, the agent and tmux as `test_factory_runner.py`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace
from test_factory_runner import (
    add_queued_issue,
    finish_session,
    hours_ago,
    session_in_flight,
    start_and_take,
)

pytest_plugins = ["test_factory_runner"]


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def events(workspace: FactoryWorkspace) -> list[dict[str, object]]:
    return [entry for entry in workspace.log_entries() if entry.get("kind") == "event"]


def event_names(workspace: FactoryWorkspace) -> list[object]:
    return [entry["event"] for entry in events(workspace)]


def test_a_session_that_finished_its_issue_leaves_entries_listing_it_start_to_end(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    session = session_in_flight(workspace, "capture")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=True)

    workspace.factory("tick")

    started, taken, ended, settled = events(workspace)[:4]
    assert started["event"] == "session_started"
    assert started["seat"] == "capture"
    assert started["session"] == session
    assert "worktree" in started
    assert taken["event"] == "issue_taken"
    assert taken["issue_id"] == "goodall-aaa"
    assert taken["attempt"] == 1
    assert taken["branch"] == "factory/goodall-aaa"
    assert settled["event"] == "issue_settled"
    assert settled["outcome"] == "succeeded"
    assert ended["event"] == "session_ended"
    assert ended["left_a_handoff_note"] is True
    for entry in (started, taken, settled, ended):
        assert entry["version"] == 1
        assert str(entry["at"]).endswith("Z")


def test_a_failed_session_records_why_it_failed(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)

    workspace.factory("tick")

    (settled,) = [entry for entry in events(workspace) if entry["event"] == "issue_settled"]
    assert settled["outcome"] == "failed"
    assert settled["reason"] == "it ended with no pull request linked to the issue"
    assert settled["attempt"] == 1


def test_a_parked_issue_is_recorded(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    for _attempt in range(2):
        start_and_take(workspace, "capture", "goodall-aaa")
        finish_session(workspace, "capture", "goodall-aaa", with_pull_request=False)
    workspace.factory("tick")

    (parked,) = [entry for entry in events(workspace) if entry["event"] == "issue_parked"]
    assert parked["issue_id"] == "goodall-aaa"
    assert parked["seat"] == "capture"


def test_a_session_stopped_at_the_limit_is_recorded(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    start_and_take(workspace, "capture", "goodall-aaa")
    workspace.set_metadata(
        "goodall-seat-capture",
        factory_started_at=hours_ago(7),
        factory_handoff_asked="six hours",
        factory_last_handoff_asked_at=hours_ago(1),
    )

    workspace.factory("tick")

    assert "session_stopped" in event_names(workspace)
    (ended,) = [entry for entry in events(workspace) if entry["event"] == "session_ended"]
    assert ended["was_stopped"] is True
    assert ended["left_a_handoff_note"] is False


def test_a_seat_skipped_for_no_note_is_recorded_once_and_the_owner_looking_is_recorded(
    workspace: FactoryWorkspace,
) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture", priority=1)
    add_queued_issue(workspace, "goodall-bbb", "capture", priority=2)
    start_and_take(workspace, "capture", "goodall-aaa")
    workspace.update_issue("goodall-aaa", status="in_progress", external_ref="https://example.com/pull/7")
    workspace.end_tmux_session("goodall-capture")
    workspace.factory("tick")  # the first session to leave no note: the seat is started once more
    workspace.end_tmux_session("goodall-capture")
    workspace.factory("tick")  # the second in a row: the seat is skipped
    workspace.factory("tick")

    workspace.factory("looked", "capture")

    names = event_names(workspace)
    assert names.count("seat_skipped") == 1
    assert names.count("owner_looked") == 1
    started_again = [
        entry for entry in events(workspace) if entry["event"] == "session_started" and entry["restart_of"]
    ]
    assert len(started_again) == 1


def test_asking_to_hand_off_and_a_run_starting_and_stopping_are_recorded(workspace: FactoryWorkspace) -> None:
    workspace.factory("start")
    workspace.factory("stop")

    (run_started, stop_asked) = events(workspace)
    assert run_started["event"] == "run_started"
    assert stop_asked["event"] == "run_stop_asked"
    assert stop_asked["run"] == run_started["run"] != ""


def test_a_session_started_in_a_run_names_the_run(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.start_a_run("2026-01-01T00:00:00Z")

    workspace.factory("tick")

    (started,) = [entry for entry in events(workspace) if entry["event"] == "session_started"]
    assert started["run"] == "2026-01-01T00:00:00Z"


def test_events_never_change_the_calibration_counts(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    before = workspace.factory("calibrate", "--json")

    workspace.factory("tick")

    assert events(workspace)
    assert workspace.factory("calibrate", "--json").stdout == before.stdout

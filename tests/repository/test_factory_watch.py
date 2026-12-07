"""Tests for the factory's live terminal view: `python3 tools/factory.py watch` (goodall-k6q).

The owner tunes the factory by watching it, so the view answers four
questions: which seats are idle, what has failed in this run, what the
router has not yet routed, and what waits on the owner and with which
command. It shows and takes no commands.

These are outside-in tests: each one runs the command as a separate process,
against stand-ins for Beads and tmux (see `factory_workspace.py`). `--redraws 1`
draws once and exits, so a test needs no terminal.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def hours_ago(hours: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 60 * 60))


def watch_once(workspace: FactoryWorkspace) -> str:
    result = workspace.factory("watch", "--redraws", "1")
    assert result.returncode == 0, result.stderr
    return result.stdout


def queue_an_issue(workspace: FactoryWorkspace, issue_id: str, seat_key: str, **fields: object) -> None:
    workspace.add_issue(issue_id, assignee=seat_key, labels=["ready-for-agent"], **fields)


def test_a_free_seat_with_an_empty_queue_is_said_to_be_idle(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture")

    screen = watch_once(workspace)

    assert "analysis: idle" in screen
    assert "capture: free" in screen
    assert "idle" not in screen.split("capture:")[1].splitlines()[0]


def test_a_queue_is_listed_by_id_and_title_in_the_order_the_runner_takes_them(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture", title="Second to take", priority=2)
    queue_an_issue(workspace, "goodall-bbb", "capture", title="First to take", priority=1)

    screen = watch_once(workspace)

    assert screen.index("goodall-bbb") < screen.index("goodall-aaa")
    assert "goodall-bbb  First to take" in screen
    assert "goodall-aaa  Second to take" in screen


def test_a_working_seat_shows_its_issue_how_long_and_which_attempt(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture", title="Record the thing")
    workspace.factory("start")
    workspace.factory("tick")
    workspace.factory(
        "take",
        "goodall-aaa",
        "--seat",
        "capture",
        "--session",
        workspace.metadata("goodall-seat-capture")["factory_session"],
    )
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(2))

    screen = watch_once(workspace)

    line = next(line for line in screen.splitlines() if line.strip().startswith("capture:"))
    assert "working" in line
    assert 'goodall-aaa ("Record the thing")' in line
    assert "2 hours" in line
    assert "attempt 1" in line


def test_a_seat_held_by_a_session_the_factory_did_not_start_says_so(workspace: FactoryWorkspace) -> None:
    workspace.hold_seat("analysis", "the-owners-own-session")

    screen = watch_once(workspace)

    line = next(line for line in screen.splitlines() if line.strip().startswith("analysis:"))
    assert "held" in line
    assert "not started by the factory" in line


def test_ready_issues_not_yet_routed_are_counted(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-xxx", labels=[])
    workspace.add_issue("goodall-yyy", labels=[])

    screen = watch_once(workspace)

    assert "Ready and not yet routed: 2" in screen


def test_one_line_counts_the_ready_issues_those_in_a_queue_and_those_waiting_on_the_owner(
    workspace: FactoryWorkspace,
) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture")
    workspace.add_issue("goodall-bbb", assignee="capture", labels=["needs-human-hands"])
    workspace.add_issue("goodall-ccc", labels=[])

    screen = watch_once(workspace)

    assert "3 ready issues: 1 in a queue, 1 waiting on you." in screen


def test_failures_in_this_run_are_listed_and_earlier_runs_are_not(workspace: FactoryWorkspace) -> None:
    workspace.start_a_run("2026-12-07T08:00:00Z")
    workspace.add_log_entry(
        kind="event", event="issue_settled", run="2026-12-07T08:00:00Z", at="2026-12-07T09:00:00Z",
        seat="capture", issue_id="goodall-aaa", attempt=1, outcome="failed", reason="it ended with no pull request",
    )  # fmt: skip
    workspace.add_log_entry(
        kind="event", event="session_stopped", run="2026-12-07T08:00:00Z", at="2026-12-07T09:30:00Z",
        seat="analysis",
    )  # fmt: skip
    workspace.add_log_entry(
        kind="event", event="issue_settled", run="2026-12-06T08:00:00Z", at="2026-12-06T09:00:00Z",
        seat="setup-and-surfaces", issue_id="goodall-old", attempt=1, outcome="failed", reason="old",
    )  # fmt: skip

    screen = watch_once(workspace)

    assert "goodall-aaa" in screen
    assert "attempt 1 failed" in screen
    assert "analysis: stopped at the limit" in screen
    assert "goodall-old" not in screen


def test_a_session_running_close_to_the_limit_is_flagged(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("start")
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(5.5))

    screen = watch_once(workspace)

    assert "capture: running close to the limit" in screen


def test_what_waits_on_the_owner_comes_with_the_command_to_type(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-ppp", title="A stuck issue", labels=["parked", "ready-for-human"])
    workspace.add_seat_comment(
        "analysis", "[seat] no-handoff session=s1 at=2020-01-01T00:00:00Z how=ended\nEnded without a note."
    )

    screen = watch_once(workspace)

    assert "Waiting on you" in screen
    assert 'goodall-ppp ("A stuck issue") is parked' in screen
    assert "bd show goodall-ppp" in screen
    assert "analysis is skipped until you look: python3 tools/factory.py looked analysis" in screen


def test_a_due_calibration_waits_on_the_owner(workspace: FactoryWorkspace) -> None:
    for number in range(1, 21):
        workspace.add_log_entry(
            kind="triage", issue_id=f"goodall-{number}", seat="capture", label="ready-for-agent",
            label_applied=True, confidence=0.5, reason="r", decided_at="2026-12-04T10:00:00Z",
        )  # fmt: skip

    screen = watch_once(workspace)

    assert "A calibration is due: python3 tools/factory.py calibrate" in screen


def test_nothing_waiting_on_the_owner_is_said_plainly(workspace: FactoryWorkspace) -> None:
    screen = watch_once(workspace)

    assert "Waiting on you: nothing" in screen


def test_a_redraw_that_fails_says_so_and_the_view_goes_on(workspace: FactoryWorkspace) -> None:
    workspace.make_bd_fail()

    result = workspace.factory("watch", "--redraws", "2", "--seconds-between-redraws", "0")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("Could not redraw") == 2
    assert "Trying again" in result.stdout

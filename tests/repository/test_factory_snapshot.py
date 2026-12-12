"""Tests that the factory's views ask Beads a small, fixed number of times (goodall-g6t.1).

Every `bd` call takes Beads' database lock, and the views used to make about 58 of them per redraw,
growing with the seats, the queues and the log. These tests count the calls the stand-in `bd` saw
(`FactoryWorkspace.bd_calls`) for one redraw of `watch`, one load of the history page and one
`status --json`, with a small and then a much larger record, and fail when either is above the limit or
the two differ.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

MOST_BD_CALLS_FOR_ONE_VIEW = 8
SEAT_KEYS = [
    "analysis",
    "attribution-and-export",
    "capture",
    "factory",
    "foundations",
    "outreach",
    "setup-and-surfaces",
]


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    return workspace


def add_logged_issue(workspace: FactoryWorkspace, name: str) -> None:
    """An issue, and a log entry that names it."""
    workspace.add_issue(f"goodall-{name}", title=f"Issue {name}", external_ref=f"https://example.test/{name}")
    workspace.add_log_entry(
        kind="event", event="issue_taken", run="2026-12-07T08:00:00Z", at="2026-12-07T09:00:00Z",
        seat="capture", issue_id=f"goodall-{name}", attempt=1,
    )  # fmt: skip


def fill(workspace: FactoryWorkspace, queued_per_seat: int, logged: int) -> None:
    """Seats, queued issues, an unrouted issue, and a log whose entries each name a different issue."""
    for seat_key in SEAT_KEYS:
        workspace.seat_issue(seat_key)
        for number in range(queued_per_seat):
            workspace.add_issue(
                f"goodall-{seat_key[:3]}{number}", assignee=seat_key, labels=["ready-for-agent"], priority=number % 3
            )
    for number in range(logged):
        add_logged_issue(workspace, f"logged{number}")
    workspace.add_issue("goodall-unrouted", labels=[])


def load_the_page(workspace: FactoryWorkspace) -> None:
    """Load the history page once, in a process of its own, the way a request does."""
    script = (
        f"import sys; sys.path.insert(0, {str(FACTORY_COMMAND.parent)!r}); "
        f"sys.path.insert(0, {str(FACTORY_COMMAND.parent.parent)!r}); "
        "import factory_history; print(len(factory_history.make_current_page()))"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=workspace.environment(), check=False
    )
    assert result.returncode == 0, result.stderr


def calls_for(workspace: FactoryWorkspace, view: str) -> int:
    workspace.forget_bd_calls()
    if view == "watch":
        assert workspace.factory("watch", "--redraws", "1").returncode == 0
    elif view == "status":
        assert workspace.factory("status", "--json").returncode == 0
    else:
        load_the_page(workspace)
    return len(workspace.bd_calls())


@pytest.mark.parametrize("view", ["watch", "status", "page"])
def test_a_view_asks_beads_at_most_eight_times_however_much_there_is(workspace: FactoryWorkspace, view: str) -> None:
    fill(workspace, queued_per_seat=1, logged=2)
    few = calls_for(workspace, view)
    for number in range(12):
        workspace.add_issue(f"goodall-more{number}", assignee="capture", labels=["ready-for-agent"])
    for number in range(30):
        add_logged_issue(workspace, f"extra{number}")

    many = calls_for(workspace, view)

    assert few <= MOST_BD_CALLS_FOR_ONE_VIEW, json.dumps(workspace.bd_calls())
    assert many == few


def test_the_log_is_read_once_per_redraw(workspace: FactoryWorkspace) -> None:
    fill(workspace, queued_per_seat=1, logged=3)
    workspace.forget_bd_calls()

    assert workspace.factory("watch", "--redraws", "1").returncode == 0

    reads_of_the_log = [call for call in workspace.bd_calls() if "goodall-factory" in call]
    assert len(reads_of_the_log) == 1, json.dumps(workspace.bd_calls())

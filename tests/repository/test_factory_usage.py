"""Tests for the usage stop: the factory starts no new seat session once weekly usage passes the stop (goodall-y44a).

Seats run on the owner's subscription, so the real limit is the seven-day usage window. Each session's
stream-json output carries `rate_limit_event` lines with the window's utilization; the factory reads the
newest one. These tests hold what the owner sees: no new session while the reading is past the setting, a
resume when the reading is under it, stale or missing, and the pause named in `status` and `waiting`.

Outside-in: each test runs `python3 tools/factory.py` as a separate process, against the stand-ins in
`factory_workspace.py`, with output files written the way a session writes them.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_usage  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    # The stop these tests are written for, whatever the owner has it set to today.
    workspace.setting_changes["USAGE_STOP_AT"] = 0.9
    workspace.install_tmux()
    workspace.make_repository()
    workspace.add_issue("goodall-aaa", assignee="capture", labels=["ready-for-agent"])
    return workspace


def rate_limit_line(utilization: float, resets_in_seconds: int = 86400) -> str:
    resets_at = int(time.time()) + resets_in_seconds
    window = {"utilization": utilization, "resetsAt": resets_at, "status": "allowed"}
    info = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.1}, "seven_day": window}}
    return json.dumps({"type": "rate_limit_event", "rate_limit_info": info})


def write_session_output(workspace: FactoryWorkspace, name: str, lines: list[str], age_in_seconds: int = 60) -> None:
    folder = workspace.working_directory / ".git" / "goodall-factory" / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.output.jsonl"
    path.write_text("\n".join(lines) + "\n")
    then = time.time() - age_in_seconds
    os.utime(path, (then, then))


def status(workspace: FactoryWorkspace) -> dict[str, object]:
    result = workspace.factory("status", "--json")
    assert result.returncode == 0, result.stderr
    current: dict[str, object] = json.loads(result.stdout)
    return current


def test_tick_starts_no_session_while_usage_is_past_the_setting(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.93)])

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert workspace.tmux_sessions() == {}
    assert "usage" in result.stdout
    assert "93%" in result.stdout


def test_tick_starts_a_session_while_usage_is_under_the_setting(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.5)])

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_the_newest_reading_in_the_newest_file_counts(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "old", [rate_limit_line(0.95)], age_in_seconds=3000)
    write_session_output(workspace, "new", [rate_limit_line(0.4), rate_limit_line(0.45)], age_in_seconds=10)

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_tick_starts_sessions_when_no_session_has_reported_usage(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()
    assert result.returncode == 0, result.stderr


def test_a_reading_from_a_window_that_has_reset_is_not_trusted(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.97, resets_in_seconds=-60)])

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_a_reading_older_than_the_fresh_limit_is_not_trusted(workspace: FactoryWorkspace) -> None:
    too_old = factory_usage.FRESH_FOR_SECONDS + 600
    write_session_output(workspace, "s1", [rate_limit_line(0.97)], age_in_seconds=too_old)

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_status_json_shows_the_reading_and_that_starts_are_paused(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.93)])

    usage = status(workspace)["usage"]

    assert isinstance(usage, dict)
    assert usage["paused"] is True
    assert usage["utilization"] == 0.93
    assert usage["stop_at"] == 0.9
    assert usage["resets_at"]


def test_status_json_says_when_no_reading_is_known(workspace: FactoryWorkspace) -> None:
    usage = status(workspace)["usage"]

    assert isinstance(usage, dict)
    assert usage["paused"] is False
    assert usage["utilization"] is None


def test_status_in_words_names_the_pause_and_the_missing_reading(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.93)])
    paused = workspace.factory("status").stdout
    assert "paused" in paused
    assert "93%" in paused

    write_session_output(workspace, "s1", [], age_in_seconds=10)
    unknown = workspace.factory("status").stdout
    assert "no recent usage reading" in unknown


def test_waiting_lists_the_pause(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.93)])

    result = workspace.factory("waiting", "--json")

    kinds = [item["kind"] for item in json.loads(result.stdout)["waiting"]]
    assert "usage_paused" in kinds


def test_waiting_lists_no_pause_under_the_setting(workspace: FactoryWorkspace) -> None:
    write_session_output(workspace, "s1", [rate_limit_line(0.3)])

    result = workspace.factory("waiting", "--json")

    kinds = [item["kind"] for item in json.loads(result.stdout)["waiting"]]
    assert "usage_paused" not in kinds

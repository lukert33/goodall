"""Tests for showing what each working session did last (goodall-g6t.5).

Each session the factory starts writes its output as JSON lines to a file. These tests write made-up
output there and look at what `factory.py watch` and the history page's event stream show of it. The
unit tests drive `factory_activity` with files of their own.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace
from test_factory_live import start_viewing, stop
from test_factory_watch import queue_an_issue, watch_once

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_activity  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    return workspace


def tool_line(name: str, **arguments: object) -> str:
    message = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": arguments}]}}
    return json.dumps(message)


def text_line(text: str) -> str:
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})


def result_line(content: str) -> str:
    message = {"type": "user", "message": {"content": [{"type": "tool_result", "content": content}]}}
    return json.dumps(message)


def start_a_working_seat(workspace: FactoryWorkspace) -> Path:
    """Start the capture seat's session as the factory would; returns the file its output goes to."""
    queue_an_issue(workspace, "goodall-aaa", "capture", title="Record the thing")
    workspace.factory("start")
    workspace.factory("tick")
    session = workspace.metadata("goodall-seat-capture")["factory_session"]
    workspace.factory("take", "goodall-aaa", "--seat", "capture", "--session", session)
    return workspace.working_directory / ".git" / "goodall-factory" / "sessions" / f"{session}.output.jsonl"


def write_output(output_file: Path, lines: list[str], minutes_ago: float = 0) -> None:
    output_file.write_text("\n".join(lines) + "\n")
    then = time.time() - minutes_ago * 60
    os.utime(output_file, (then, then))


def test_watch_shows_the_last_step_of_a_working_seat_and_how_long_ago(workspace: FactoryWorkspace) -> None:
    output_file = start_a_working_seat(workspace)
    write_output(output_file, [tool_line("Read", file_path="/repo/a.py"), tool_line("Bash", command="git status")], 3)

    screen = watch_once(workspace)

    # The table's last-step column is 80-column wide, so the end of the sentence is cut with "…".
    assert "Bash: git status" in screen
    assert "quiet" not in screen


def test_watch_marks_a_session_with_no_output_for_ten_minutes_as_quiet_among_the_failures(
    workspace: FactoryWorkspace,
) -> None:
    output_file = start_a_working_seat(workspace)
    write_output(output_file, [tool_line("Bash", command="uv run pytest")], minutes_ago=14)

    screen = watch_once(workspace)

    failures = screen.split("Failures in this run")[1].split("Waiting on you")[0]
    assert "capture: quiet, no output for 14 minutes (last step: Bash: uv run pytest)" in failures


def test_watch_shows_no_tool_result_or_file_content(workspace: FactoryWorkspace) -> None:
    output_file = start_a_working_seat(workspace)
    write_output(
        output_file,
        [tool_line("Read", file_path="/repo/a.py"), result_line("SECRET-FILE-CONTENT"), text_line("x" * 500)],
    )

    screen = watch_once(workspace)

    assert "SECRET-FILE-CONTENT" not in screen
    assert "x" * 100 not in screen


def test_watch_starts_no_bd_command_to_read_the_activity(workspace: FactoryWorkspace) -> None:
    output_file = start_a_working_seat(workspace)
    write_output(output_file, [tool_line("Bash", command="ls")])
    workspace.forget_bd_calls()

    watch_once(workspace)

    # One read of Beads is three calls, and the activity adds none.
    assert len(workspace.bd_calls()) <= 6


def test_the_history_page_streams_a_new_step_within_three_seconds(workspace: FactoryWorkspace) -> None:
    output_file = start_a_working_seat(workspace)
    write_output(output_file, [tool_line("Read", file_path="/repo/a.py")])
    process, port = start_viewing(workspace, workspace.working_directory)
    try:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        connection.request("GET", "/events")
        response = connection.getresponse()
        activities: list[str] = []

        def collect() -> None:
            event_name = ""
            try:
                while True:
                    raw = response.fp.readline()
                    if not raw:
                        return
                    line = raw.decode().rstrip("\n")
                    if line.startswith("event: "):
                        event_name = line[len("event: ") :]
                    elif line.startswith("data: ") and event_name == "activity":
                        activities.append(json.loads(line[len("data: ") :])["html"])
            except (OSError, ValueError):
                return

        threading.Thread(target=collect, daemon=True).start()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not any("Read: /repo/a.py" in html for html in activities):
            time.sleep(0.05)
        assert any("Read: /repo/a.py" in html for html in activities)

        with output_file.open("a") as appended:
            appended.write(tool_line("Bash", command="git diff") + "\n")

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not any("Bash: git diff" in html for html in activities):
            time.sleep(0.05)
        assert any("Bash: git diff" in html for html in activities)
        connection.close()
    finally:
        stop(process)


def test_only_the_end_of_a_very_large_file_is_read(tmp_path: Path) -> None:
    output_file = tmp_path / "big.output.jsonl"
    filler = text_line("filler " * 10) + "\n"
    with output_file.open("w") as written:
        for _ in range(60_000):  # about 10 MB
            written.write(filler)
        written.write(tool_line("Bash", command="the last thing") + "\n")

    started = time.monotonic()
    activity = factory_activity.read_activity(output_file)

    assert time.monotonic() - started < 0.5
    assert activity.steps[-1].summary == "Bash: the last thing"
    assert len(activity.steps) == factory_activity.STEPS_KEPT


def test_a_summary_is_one_truncated_line(tmp_path: Path) -> None:
    output_file = tmp_path / "s.output.jsonl"
    output_file.write_text(tool_line("Bash", command="echo first\necho second " + "y" * 300) + "\nnot json at all\n")

    activity = factory_activity.read_activity(output_file)

    assert activity.steps[-1].summary == "Bash: echo first"
    long_one = factory_activity.one_short_line("y" * 300)
    assert len(long_one) == factory_activity.SUMMARY_LENGTH


def test_a_session_that_has_written_nothing_is_quiet_from_the_time_it_started() -> None:
    nothing = factory_activity.Activity()

    assert factory_activity.is_quiet(nothing, started_at_epoch=1000.0, now=1000.0 + 11 * 60)
    assert not factory_activity.is_quiet(nothing, started_at_epoch=1000.0, now=1000.0 + 5 * 60)
    assert not factory_activity.is_quiet(nothing, started_at_epoch=None, now=5000.0)

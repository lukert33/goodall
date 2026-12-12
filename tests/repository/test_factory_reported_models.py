"""Tests for the factory showing and recording which model did each piece of work (goodall-oof).

The model comes from what a session itself reports: Claude Code writes a
`system` line with subtype `init` first in its stream-json output, naming the
model it is really running (an alias such as "opus" follows Claude Code to a
newer model, so the name asked for is no evidence). These tests write made-up
session output where the runner keeps it, and run `python3 tools/factory.py`
as a separate process.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace
from test_factory_runner import (
    HANDOFF_NOTE,
    add_queued_issue,
    session_in_flight,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PULL_REQUEST = "https://github.com/example/goodall/pull/7"

pytest_plugins = ["test_factory_runner"]


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def write_session_output(workspace: FactoryWorkspace, session: str, model: str) -> None:
    """What Claude Code has written so far, as the runner's `tee` keeps it: an init line, then a message."""
    sessions_folder = workspace.working_directory / ".git" / "goodall-factory" / "sessions"
    lines = [
        {"type": "system", "subtype": "hook_started", "session_id": session},
        {"type": "system", "subtype": "init", "session_id": session, "model": model, "tools": []},
        {"type": "assistant", "message": {"model": model, "content": []}},
    ]
    (sessions_folder / f"{session}.output.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n")


def seat_status(workspace: FactoryWorkspace, seat_key: str) -> dict[str, object]:
    status = json.loads(workspace.factory("status", "--json").stdout)
    for seat in status["seats"]:
        if seat["seat"] == seat_key:
            found: dict[str, object] = seat
            return found
    raise AssertionError(f"status shows no {seat_key} seat")


def test_status_shows_the_model_a_working_seat_reports(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    write_session_output(workspace, session_in_flight(workspace, "capture"), "claude-opus-5-5")

    assert seat_status(workspace, "capture")["model"] == "claude-opus-5-5"
    in_words = workspace.factory("status").stdout
    assert "capture: working" in in_words
    assert "Model claude-opus-5-5." in in_words


def test_status_says_the_model_is_not_known_before_the_session_reports_one(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")

    assert seat_status(workspace, "capture")["model"] == ""
    assert "Model not known." in workspace.factory("status").stdout


def test_status_says_the_model_is_not_known_for_a_seat_the_factory_did_not_start(workspace: FactoryWorkspace) -> None:
    workspace.hold_seat("analysis", "the-owners-own-session")

    assert seat_status(workspace, "analysis")["model"] == ""
    assert ", model not known" in workspace.factory("status").stdout


def test_a_free_seat_has_no_model(workspace: FactoryWorkspace) -> None:
    assert seat_status(workspace, "capture")["model"] == ""
    assert "model" not in workspace.factory("status").stdout.split("- capture:")[1].splitlines()[0]


def test_the_model_is_recorded_on_the_seats_issue_and_on_the_events_that_follow(workspace: FactoryWorkspace) -> None:
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    write_session_output(workspace, session_in_flight(workspace, "capture"), "claude-opus-5-5")
    start_and_take_after_start(workspace, "capture", "goodall-aaa")

    assert workspace.metadata("goodall-seat-capture")["factory_model"] == "claude-opus-5-5"

    workspace.add_seat_comment("capture", HANDOFF_NOTE)
    workspace.end_tmux_session("goodall-capture")
    workspace.factory("tick")

    events = [entry for entry in workspace.log_entries() if entry.get("kind") == "event"]
    by_name = {entry["event"]: entry for entry in events}
    assert by_name["issue_taken"]["model"] == "claude-opus-5-5"
    assert by_name["session_ended"]["model"] == "claude-opus-5-5"
    assert "factory_model" not in workspace.metadata("goodall-seat-capture")


def start_and_take_after_start(workspace: FactoryWorkspace, seat_key: str, issue_id: str) -> None:
    taken = workspace.factory("take", issue_id, "--seat", seat_key, "--session", session_in_flight(workspace, seat_key))
    assert taken.returncode == 0, taken.stderr


def test_a_routing_entry_names_the_model_that_made_it(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer(
        "goodall-aaa",
        {"seat": "capture", "label": "ready-for-agent", "confidence": 0.9, "reason": "It is capture's area."},
    )

    workspace.factory("route")

    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "triage"]
    assert entry["version"] == 3  # version 3 added the labels the issue had before it was routed
    # The fake `claude` reports this one, whatever was asked for.
    assert entry["model"] == "claude-fake-judge-1"


def test_a_verdict_names_the_model_of_the_seat_that_gave_it(workspace: FactoryWorkspace) -> None:
    workspace.install_gh()
    add_queued_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("tick")
    write_session_output(workspace, session_in_flight(workspace, "capture"), "claude-opus-5-5")
    workspace.update_issue("goodall-aaa", status="in_progress", external_ref=PULL_REQUEST)
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"])
    verdict_file = workspace.base_directory / "verdict.json"
    verdict_file.write_text(json.dumps({"verdict": "yes", "confidence": 0.9, "reason": "It works.", "assumptions": []}))

    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))

    assert result.returncode == 0, result.stderr
    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert entry["version"] == 3
    assert entry["model"] == "claude-opus-5-5"


def test_a_verdict_from_a_seat_the_factory_did_not_start_has_no_model(workspace: FactoryWorkspace) -> None:
    workspace.install_gh()
    workspace.add_issue("goodall-aaa", assignee="capture", status="in_progress", external_ref=PULL_REQUEST)
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"])
    verdict_file = workspace.base_directory / "verdict.json"
    verdict_file.write_text(json.dumps({"verdict": "yes", "confidence": 0.9, "reason": "It works.", "assumptions": []}))

    workspace.factory("verdict", "7", "--seat", "capture", "--file", str(verdict_file))

    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert entry["model"] == ""


def test_an_older_entry_is_upgraded_in_memory_with_no_model() -> None:
    program = (
        'import json, sys; sys.path.insert(0, ".."); import factory_log;'
        "print(json.dumps(factory_log.upgrade_entry({'version': 1, 'kind': 'triage', 'issue_id': 'goodall-aaa'})))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", program],
        cwd=REPOSITORY_ROOT / "tools" / "factory",
        capture_output=True,
        text=True,
        check=True,
    )
    upgraded = json.loads(completed.stdout)
    assert upgraded["version"] == 3
    assert upgraded["model"] == ""
    assert upgraded["labels_before"] is None  # not recorded, which is not the same as none
    assert upgraded["confidence_needed"] == 0.8
    assert upgraded["issue_id"] == "goodall-aaa"


def test_an_older_verdict_is_upgraded_in_memory_and_a_no_read_as_asking_for_changes() -> None:
    """Before version 3 a verdict could not say it asked for nothing, so every no was sent back."""
    program = (
        'import json, sys; sys.path.insert(0, ".."); import factory_log;'
        "print(json.dumps([factory_log.upgrade_entry({'version': version, 'kind': 'verdict', 'verdict': answer})"
        " for version, answer in [(1, 'no'), (2, 'yes')]]))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", program],
        cwd=REPOSITORY_ROOT / "tools" / "factory",
        capture_output=True,
        text=True,
        check=True,
    )
    older_no, older_yes = json.loads(completed.stdout)
    assert older_no["version"] == 3
    assert older_no["model"] == ""
    assert older_no["asks_for_changes"] is True
    assert older_no["owner_decision"] == ""
    assert older_yes["asks_for_changes"] is False

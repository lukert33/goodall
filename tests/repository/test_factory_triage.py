"""Tests for seat-led triage (ADR 0037, which builds on ADRs 0035 and 0036).

A seat's queue also holds its ready issues labeled needs-agent-triage, below
building and reviews. A session that takes one is told to convene subagents
and work out whether the issue is ready, and `python3 tools/factory.py
triaged` records what it decided: the label changes, the description grows,
and the decision goes in the calibration log as a decision of its own kind.

These are outside-in tests: each runs `python3 tools/factory.py` as a
separate process, with the stand-ins in `factory_workspace.py`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace
from test_factory_runner import (
    add_queued_issue,
    ask_what_is_next,
    finish_session,
    session_in_flight,
    start_and_take,
    take,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "factory"))

import factory_runner  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def add_triage_issue(workspace: FactoryWorkspace, issue_id: str, seat_key: str, **fields: object) -> None:
    workspace.add_issue(
        issue_id,
        assignee=seat_key,
        labels=["needs-agent-triage"],
        description="What the filer wrote.",
        **fields,
    )


def write_triage_file(workspace: FactoryWorkspace, **fields: object) -> Path:
    content: dict[str, object] = {
        "outcome": "ready-for-agent",
        "confidence": 0.85,
        "reasoning": "The code it touches is one function and its tests exist.",
        "description_addition": "Done looks like: the function returns the sorted list.",
    }
    content.update(fields)
    triage_file = workspace.base_directory / "triage.json"
    triage_file.write_text(json.dumps(content))
    return triage_file


def triaged(workspace: FactoryWorkspace, seat_key: str, issue_id: str, triage_file: Path):  # type: ignore[no-untyped-def]
    return workspace.factory(
        "triaged",
        issue_id,
        "--seat",
        seat_key,
        "--session",
        session_in_flight(workspace, seat_key),
        "--file",
        str(triage_file),
    )


# --- The queue and `take` --------------------------------------------------------


def test_triage_comes_below_building_and_says_what_kind_it_is(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture", priority=0, title="Something unclear")
    add_queued_issue(workspace, "goodall-build", "capture", priority=3)
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert result.stdout.index("goodall-build") < result.stdout.index("goodall-vague")
    assert "goodall-vague (triage: work out whether it is ready)" in result.stdout
    assert "take goodall-build --seat capture" in result.stdout


def test_a_seat_with_only_triage_in_its_queue_is_started(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")

    workspace.factory("tick")

    assert "goodall-capture" in workspace.tmux_sessions()


def test_a_parked_triage_issue_is_in_no_queue(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    workspace.update_issue("goodall-vague", labels=["needs-agent-triage", "parked"])
    add_queued_issue(workspace, "goodall-build", "capture")
    workspace.factory("tick")

    result = ask_what_is_next(workspace, "capture")

    assert "goodall-vague" not in result.stdout


def test_take_on_a_triage_issue_gives_the_steps_for_triage_and_no_worktree(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture", title="Something unclear")
    workspace.factory("tick")

    result = take(workspace, "capture", "goodall-vague")

    assert result.returncode == 0, result.stderr
    issue = workspace.issue("goodall-vague")
    assert issue["status"] == "in_progress"
    assert workspace.metadata("goodall-vague")["factory_triage_attempts"] == "1"
    assert "factory_attempts" not in workspace.metadata("goodall-vague")
    assert workspace.metadata("goodall-seat-capture")["factory_taken"] == "goodall-vague"
    assert not (workspace.working_directory / ".claude" / "worktrees" / "factory-goodall-vague").exists()
    assert "triage" in result.stdout
    assert "one reads the code" in result.stdout
    assert "find the reason it is not ready" in result.stdout
    assert "holds no seat" in result.stdout
    assert "python3 tools/factory.py triaged goodall-vague --seat capture" in result.stdout
    assert "python3 tools/factory.py verdict" not in result.stdout


# --- `triaged` ---------------------------------------------------------------------


def test_triaged_ready_for_agent_relabels_adds_to_the_description_and_logs_the_decision(
    workspace: FactoryWorkspace,
) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")

    result = triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace))

    assert result.returncode == 0, result.stderr
    assert workspace.labels("goodall-vague") == ["ready-for-agent"]
    assert workspace.issue("goodall-vague")["status"] == "open"
    description = str(workspace.issue("goodall-vague")["description"])
    assert description.startswith("What the filer wrote.")
    assert "Done looks like: the function returns the sorted list." in description
    (entry,) = [e for e in workspace.log_entries() if e.get("kind") == "seat_triage"]
    assert entry["issue_id"] == "goodall-vague"
    assert entry["seat"] == "capture"
    assert entry["label_before"] == "needs-agent-triage"
    assert entry["label_after"] == "ready-for-agent"
    assert entry["confidence"] == 0.85
    assert "one function" in str(entry["reasoning"])
    assert entry["model"] == factory_runner.model_for("capture")


def test_the_issue_triaged_to_ready_is_back_in_the_queue_to_build(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")
    triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace))

    result = ask_what_is_next(workspace, "capture")

    assert "goodall-vague:" in result.stdout
    assert "triage" not in result.stdout.split("goodall-vague")[1].splitlines()[0]


@pytest.mark.parametrize("outcome", ["needs-human-input", "needs-human-hands"])
def test_triaged_to_a_human_label_leaves_the_issue_assigned_and_in_no_queue(
    workspace: FactoryWorkspace, outcome: str
) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")

    result = triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace, outcome=outcome))

    assert result.returncode == 0, result.stderr
    assert workspace.labels("goodall-vague") == [outcome]
    assert workspace.issue("goodall-vague")["assignee"] == "capture"
    assert workspace.issue("goodall-vague")["status"] == "open"


def test_triaged_split_closes_the_original_and_names_the_children(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    workspace.add_issue("goodall-part-one", labels=["needs-agent-triage"])
    workspace.add_issue("goodall-part-two", labels=["needs-agent-triage"])
    start_and_take(workspace, "capture", "goodall-vague")

    result = triaged(
        workspace,
        "capture",
        "goodall-vague",
        write_triage_file(workspace, outcome="split", children=["goodall-part-one", "goodall-part-two"]),
    )

    assert result.returncode == 0, result.stderr
    assert workspace.issue("goodall-vague")["status"] == "closed"
    assert "needs-agent-triage" not in workspace.labels("goodall-vague")
    # The children wait for the router like any issue a session files.
    assert "assignee" not in workspace.issue("goodall-part-one")
    (entry,) = [e for e in workspace.log_entries() if e.get("kind") == "seat_triage"]
    assert entry["label_after"] == "split"
    assert entry["children"] == ["goodall-part-one", "goodall-part-two"]


def test_triaged_split_closes_the_original_even_when_the_children_were_filed_under_it(
    workspace: FactoryWorkspace,
) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    workspace.add_issue("goodall-part-one", labels=["needs-agent-triage"], parent="goodall-vague")
    workspace.add_issue("goodall-part-two", labels=["needs-agent-triage"], parent="goodall-vague")
    start_and_take(workspace, "capture", "goodall-vague")

    result = triaged(
        workspace,
        "capture",
        "goodall-vague",
        write_triage_file(workspace, outcome="split", children=["goodall-part-one", "goodall-part-two"]),
    )

    assert result.returncode == 0, result.stderr
    assert workspace.issue("goodall-vague")["status"] == "closed"
    assert [e for e in workspace.log_entries() if e.get("kind") == "seat_triage"]


def test_triaged_split_needs_children_that_exist(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")

    result = triaged(
        workspace, "capture", "goodall-vague", write_triage_file(workspace, outcome="split", children=["goodall-nope"])
    )

    assert result.returncode == 1
    assert "goodall-nope" in result.stderr
    assert workspace.labels("goodall-vague") == ["needs-agent-triage"]


@pytest.mark.parametrize(
    "fields",
    [
        {"outcome": "wontfix"},
        {"confidence": 1.5},
        {"reasoning": ""},
        {"outcome": "ready-for-agent", "description_addition": ""},
    ],
)
def test_triaged_refuses_a_file_that_is_not_complete(workspace: FactoryWorkspace, fields: dict[str, object]) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")

    result = triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace, **fields))

    assert result.returncode == 1
    assert result.stderr.strip()
    assert workspace.labels("goodall-vague") == ["needs-agent-triage"]
    assert not [e for e in workspace.log_entries() if e.get("kind") == "seat_triage"]


def test_triaged_refuses_an_issue_the_session_did_not_take_for_triage(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    add_queued_issue(workspace, "goodall-build", "capture")
    workspace.factory("tick")

    result = triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace))

    assert result.returncode == 1
    assert "take goodall-vague" in result.stderr


def test_a_triage_decision_is_one_the_owner_marks_like_any_other(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")
    triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace))

    marked = workspace.factory("calibrate", "--agree", "1")
    shown = workspace.factory("calibrate", "--json")

    assert marked.returncode == 0, marked.stderr
    assert "1 marked agree" in marked.stdout
    assert shown.returncode == 0, shown.stderr


# --- Settling ---------------------------------------------------------------------


def test_a_triage_that_changed_the_label_is_done_and_not_a_failed_build(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")
    triaged(workspace, "capture", "goodall-vague", write_triage_file(workspace))
    finish_session(workspace, "capture", "goodall-vague", with_pull_request=False)

    result = workspace.factory("tick")

    assert "finished goodall-vague" in result.stdout
    assert "failed" not in result.stdout
    assert "factory_attempts" not in workspace.metadata("goodall-vague")


def test_a_triage_that_left_the_label_unchanged_is_a_failed_attempt(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")
    finish_session(workspace, "capture", "goodall-vague", with_pull_request=False)

    result = workspace.factory("tick")

    assert "attempt 1 at goodall-vague failed" in result.stdout
    assert workspace.issue("goodall-vague")["status"] == "open"
    assert workspace.labels("goodall-vague") == ["needs-agent-triage"]


def test_two_failed_triage_attempts_park_the_issue_for_the_owner(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    start_and_take(workspace, "capture", "goodall-vague")
    finish_session(workspace, "capture", "goodall-vague", with_pull_request=False)
    start_and_take(workspace, "capture", "goodall-vague")
    finish_session(workspace, "capture", "goodall-vague", with_pull_request=False)

    result = workspace.factory("tick")

    assert sorted(workspace.labels("goodall-vague")) == ["needs-human-input", "parked"]
    assert workspace.issue("goodall-vague")["assignee"] == "capture"
    assert "parked" in result.stdout

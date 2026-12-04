"""Tests for the factory's calibration: `python3 tools/factory.py calibrate` (ADR 0034).

The factory applies triage labels and gives verdicts without the owner, and
writes each decision to one log. Every twenty decisions the owner is shown
the five the factory was least sure of, and marks each agree or disagree.
These tests hold which decisions are shown, how a mark is kept, and what
the owner is told about the shadow period.

These are outside-in tests: each one runs the command as a separate
process, against stand-ins for Beads and GitHub (see `factory_workspace.py`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_gh()
    return workspace


def add_triage_decisions(workspace: FactoryWorkspace, confidences: list[float]) -> None:
    """Add one triage decision for each confidence. Decision 1 is the first."""
    already = len(workspace.comment_texts("goodall-factory"))
    for position, confidence in enumerate(confidences):
        number = already + position + 1
        workspace.add_log_entry(
            kind="triage",
            issue_id=f"goodall-{number}",
            seat="capture",
            label="ready-for-agent",
            label_applied=True,
            confidence=confidence,
            reason=f"The reason for decision {number}.",
            decided_at="2026-12-04T10:00:00Z",
        )


def numbers_shown(workspace: FactoryWorkspace) -> list[int]:
    report = json.loads(workspace.factory("calibrate", "--json").stdout)
    return [decision["number"] for decision in report["to_mark"]]


def test_nothing_is_due_before_twenty_decisions(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.5] * 19)

    result = workspace.factory("calibrate")

    assert result.returncode == 0, result.stderr
    assert "No calibration is due" in result.stdout
    assert "19" in result.stdout


def test_nothing_is_due_when_the_factory_has_decided_nothing(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("calibrate")

    assert result.returncode == 0, result.stderr
    assert "No calibration is due" in result.stdout


def test_twenty_decisions_show_the_five_the_factory_was_least_sure_of(workspace: FactoryWorkspace) -> None:
    confidences = [0.9] * 20
    for number, confidence in [(3, 0.5), (7, 0.2), (11, 0.6), (15, 0.4), (19, 0.3), (20, 0.7)]:
        confidences[number - 1] = confidence
    add_triage_decisions(workspace, confidences)

    result = workspace.factory("calibrate")

    assert numbers_shown(workspace) == [7, 19, 15, 3, 11]
    assert "Decision 7" in result.stdout
    assert "goodall-7" in result.stdout
    assert "The reason for decision 7." in result.stdout
    assert "0.20" in result.stdout
    assert "--agree" in result.stdout
    assert "Decision 20" not in result.stdout


def test_a_verdict_is_as_sure_as_its_least_sure_assumption(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.5] * 19)
    workspace.add_log_entry(
        kind="verdict",
        pull_request=PULL_REQUEST,
        issue_id="goodall-aaa",
        seat="capture",
        role="author",
        verdict="yes",
        confidence=0.9,
        reason="It does what the issue asks.",
        assumptions=[{"assumption": "Codex writes one file for each session.", "confidence": 0.1}],
        decided_at="2026-12-04T10:00:00Z",
    )

    result = workspace.factory("calibrate")

    assert numbers_shown(workspace)[0] == 20
    assert PULL_REQUEST in result.stdout
    assert "Codex writes one file for each session." in result.stdout


def test_the_owners_marks_are_kept_in_the_log(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.1, 0.2, 0.3, 0.4, 0.5] + [0.9] * 15)

    result = workspace.factory("calibrate", "--agree", "1", "3", "--disagree", "2")

    assert result.returncode == 0, result.stderr
    marks = [entry for entry in workspace.log_entries() if entry["kind"] == "mark"]
    assert [(mark["decision"], mark["mark"]) for mark in marks] == [(1, "agree"), (3, "agree"), (2, "disagree")]
    assert str(marks[0]["marked_at"]).endswith("Z")
    assert workspace.pushes() == 1


def test_a_marked_decision_is_not_shown_again(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.1, 0.2, 0.3, 0.4, 0.5] + [0.9] * 15)

    workspace.factory("calibrate", "--agree", "1", "--disagree", "2")

    assert numbers_shown(workspace) == [3, 4, 5]


def test_five_marks_finish_a_batch_of_twenty(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.1, 0.2, 0.3, 0.4, 0.5] + [0.9] * 15)

    workspace.factory("calibrate", "--agree", "1", "2", "3", "4", "5")
    result = workspace.factory("calibrate")

    assert "No calibration is due" in result.stdout


def test_the_next_twenty_decisions_are_a_batch_of_their_own(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.1, 0.2, 0.3, 0.4, 0.5] + [0.9] * 15)
    workspace.factory("calibrate", "--agree", "1", "2", "3", "4", "5")
    # The marks are entries in the log too, and are not counted as decisions.
    add_triage_decisions(workspace, [0.9] * 15 + [0.15, 0.25, 0.35, 0.45, 0.55])

    assert numbers_shown(workspace) == [36, 37, 38, 39, 40]


@pytest.mark.parametrize("number", ["0", "21", "nine"])
def test_marking_a_decision_that_does_not_exist_is_refused(workspace: FactoryWorkspace, number: str) -> None:
    add_triage_decisions(workspace, [0.5] * 20)

    result = workspace.factory("calibrate", "--agree", number)

    assert result.returncode != 0
    assert [entry for entry in workspace.log_entries() if entry["kind"] == "mark"] == []


def test_marking_a_decision_twice_is_refused(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.5] * 20)
    workspace.factory("calibrate", "--agree", "4")

    result = workspace.factory("calibrate", "--disagree", "4")

    assert result.returncode == 1
    assert "already" in result.stderr


def test_calibrate_json_has_a_stable_shape(workspace: FactoryWorkspace) -> None:
    add_triage_decisions(workspace, [0.5] + [0.9] * 19)
    workspace.factory("calibrate", "--disagree", "1")

    report = json.loads(workspace.factory("calibrate", "--json").stdout)

    assert report["decisions"] == 20
    assert report["marked"] == {"agree": 0, "disagree": 1}
    assert report["shadow_period"] == {"pull_requests_reviewed": 0, "pull_requests_needed": 10, "pull_requests": []}
    assert report["to_mark"][0] == {
        "number": 2,
        "kind": "triage",
        "confidence": 0.9,
        "summary": "goodall-2: assigned to capture, labeled ready-for-agent. The reason for decision 2.",
    }


def test_calibrate_compares_the_seats_with_what_the_owner_did(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], state="MERGED")
    workspace.add_pull_request(8, files=["src/goodall/capture/hook.py"], state="OPEN")
    workspace.add_pull_request(9, files=["AGENTS.md"], state="OPEN")
    workspace.add_log_entry(kind="merge_outcome", pull_request=PULL_REQUEST, outcome="would_merge", reasons=[])
    workspace.add_log_entry(
        kind="merge_outcome",
        pull_request="https://github.com/example/goodall/pull/8",
        outcome="to_owner",
        reasons=["The capture seat said no: The second case has no test."],
    )
    # A pull request that always waits for the owner was not reviewed, so it is not one of the ten.
    workspace.add_log_entry(
        kind="merge_outcome",
        pull_request="https://github.com/example/goodall/pull/9",
        outcome="waits_for_owner",
        reasons=["It changes AGENTS.md, which always waits for the owner."],
    )

    result = workspace.factory("calibrate")

    assert "Shadow period: 2 of 10 pull requests" in result.stdout
    assert f"{PULL_REQUEST}: the seats would have merged it. On GitHub it is merged." in result.stdout
    assert "pull/8: the seats would have sent it to you" in result.stdout
    assert "The second case has no test." in result.stdout
    assert "pull/9" not in result.stdout

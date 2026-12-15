"""Tests for the factory's router: `python3 tools/factory.py route` (ADR 0035).

The router gives each ready issue with no assignee to the seat whose charter
covers it, applies a triage label, and writes the decision to the
calibration log. Choosing the seat is an agent's judgment; everything around
it is a plain script, and that script is what these tests hold.

These are outside-in tests: each one runs the command as a separate process.
Beads and the agent are stand-ins (see `factory_workspace.py`). The charters
are the real ones in `docs/seats/`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import REPOSITORY_ROOT, SYSTEM_PYTHON, FactoryWorkspace


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    return FactoryWorkspace(tmp_path)


def routing_answer(seat: str, label: str = "ready-for-agent", confidence: float = 0.9) -> dict[str, object]:
    return {"seat": seat, "label": label, "confidence": confidence, "reason": f"It is {seat}'s area."}


def test_route_assigns_an_unassigned_ready_issue_to_the_seat_the_agent_chose(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture"))

    result = workspace.factory("route")

    assert result.returncode == 0, result.stderr
    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert "goodall-aaa" in result.stdout
    assert "capture" in result.stdout


def test_route_applies_the_label_the_agent_chose_in_place_of_needs_agent_triage(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa", labels=["needs-agent-triage", "onboarding"])
    workspace.answer("goodall-aaa", routing_answer("setup-and-surfaces", label="ready-for-agent"))

    workspace.factory("route")

    assert workspace.labels("goodall-aaa") == ["onboarding", "ready-for-agent"]


def test_route_keeps_needs_agent_triage_when_the_agent_cannot_say_the_issue_is_ready(
    workspace: FactoryWorkspace,
) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("analysis", label="needs-agent-triage", confidence=0.4))

    workspace.factory("route")

    assert workspace.issue("goodall-aaa")["assignee"] == "analysis"
    assert workspace.labels("goodall-aaa") == ["needs-agent-triage"]


def test_route_does_not_queue_an_issue_the_agent_called_ready_without_being_sure(workspace: FactoryWorkspace) -> None:
    """`ready-for-agent` puts an issue in a seat's queue, where an agent session will build it."""
    workspace.add_issue("goodall-aaa", labels=["needs-agent-triage"])
    workspace.answer("goodall-aaa", routing_answer("capture", label="ready-for-agent", confidence=0.6))

    result = workspace.factory("route")

    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert workspace.labels("goodall-aaa") == ["needs-agent-triage"]
    (entry,) = workspace.log_entries()
    assert entry["label"] == "needs-agent-triage"
    assert entry["label_the_agent_chose"] == "ready-for-agent"
    assert "the agent chose ready-for-agent" in result.stdout


@pytest.mark.parametrize(
    "label_a_person_gave",
    ["needs-human-hands", "needs-human-input", "needs-human-factory-judgment", "wontfix", "parked"],
)
def test_route_keeps_a_triage_label_a_person_gave(workspace: FactoryWorkspace, label_a_person_gave: str) -> None:
    workspace.add_issue("goodall-aaa", labels=[label_a_person_gave])
    workspace.answer("goodall-aaa", routing_answer("capture", label="ready-for-agent"))

    workspace.factory("route")

    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert workspace.labels("goodall-aaa") == [label_a_person_gave]
    assert workspace.log_entries()[0]["label_applied"] is False


def test_route_leaves_alone_issues_that_are_assigned_not_ready_or_epics(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-assigned", assignee="capture")
    workspace.add_issue("goodall-blocked", status="blocked")
    workspace.add_issue("goodall-epic", issue_type="epic")

    result = workspace.factory("route")

    assert result.returncode == 0, result.stderr
    assert workspace.agent_calls() == []
    assert workspace.issue("goodall-assigned")["assignee"] == "capture"
    assert "assignee" not in workspace.issue("goodall-blocked")
    assert "assignee" not in workspace.issue("goodall-epic")
    assert "Nothing to route" in result.stdout


def test_route_writes_each_decision_to_the_calibration_log(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.add_issue("goodall-bbb")
    workspace.answer("goodall-aaa", routing_answer("capture", confidence=0.95))
    workspace.answer("goodall-bbb", routing_answer("analysis", label="needs-human-hands", confidence=0.55))

    workspace.factory("route")

    first, second = workspace.log_entries()
    assert first["version"] == 3
    assert first["kind"] == "triage"
    assert first["issue_id"] == "goodall-aaa"
    assert first["seat"] == "capture"
    assert first["label"] == "ready-for-agent"
    assert first["label_applied"] is True
    assert first["confidence"] == 0.95
    assert first["reason"] == "It is capture's area."
    assert str(first["decided_at"]).endswith("Z")
    assert second["issue_id"] == "goodall-bbb"
    assert second["label"] == "needs-human-hands"
    # The line under the JSON is for a person reading the log in Beads.
    assert "goodall-aaa" in workspace.comment_texts("goodall-factory")[0].splitlines()[1]


def test_route_records_the_labels_an_issue_had_before_it_was_routed(workspace: FactoryWorkspace) -> None:
    """The owner judges a routing decision better knowing what the issue was labeled before (goodall-cat)."""
    workspace.add_issue("goodall-aaa", labels=["needs-agent-triage", "onboarding"])
    workspace.add_issue("goodall-bbb")
    workspace.answer("goodall-aaa", routing_answer("capture"))
    workspace.answer("goodall-bbb", routing_answer("capture"))

    workspace.factory("route")

    first, second = workspace.log_entries()
    assert first["labels_before"] == ["needs-agent-triage", "onboarding"]
    assert second["labels_before"] == []


def test_the_calibration_log_is_an_issue_that_never_shows_as_ready_work(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture"))

    workspace.factory("route")
    second_pass = workspace.factory("route")

    assert workspace.issue("goodall-factory")["status"] == "deferred"
    assert "Nothing to route" in second_pass.stdout


def test_route_asks_the_agent_about_one_issue_with_every_charter(workspace: FactoryWorkspace) -> None:
    workspace.add_issue(
        "goodall-aaa", title="Copy Codex's records", description="Sweep ~/.codex into the log directory."
    )
    workspace.answer("goodall-aaa", routing_answer("capture"))

    workspace.factory("route")

    (call,) = workspace.agent_calls()
    question = str(call["question"])
    assert "Copy Codex's records" in question
    assert "Sweep ~/.codex into the log directory." in question
    for seat_key in [
        "analysis",
        "attribution-and-export",
        "capture",
        "factory",
        "foundations",
        "outreach",
        "setup-and-surfaces",
    ]:
        charter = (REPOSITORY_ROOT / "docs" / "seats" / f"{seat_key}.md").read_text().strip()
        assert f'<charter seat="{seat_key}">\n{charter}' in question


def test_route_asks_an_agent_that_holds_no_seat_and_has_no_tools(workspace: FactoryWorkspace) -> None:
    """The judging agent is a helper, like a subagent: it takes no seat and changes nothing.

    It is started outside the repository so that the repository's hooks,
    which would wake a seat, do not run for it.
    """
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture"))

    workspace.factory("route")

    (call,) = workspace.agent_calls()
    arguments = call["arguments"]
    assert isinstance(arguments, list)
    assert "-p" in arguments
    assert arguments[arguments.index("--tools") + 1] == ""
    assert arguments[arguments.index("--output-format") + 1] == "json"
    assert call["seat"] == ""
    working_directory = Path(str(call["working_directory"]))
    assert REPOSITORY_ROOT not in [working_directory, *working_directory.parents]


@pytest.mark.parametrize(
    "bad_answer",
    [
        "I think this belongs to capture.",
        json.dumps({"seat": "marketing", "label": "ready-for-agent", "confidence": 0.9, "reason": "x"}),
        json.dumps({"seat": "capture", "label": "wontfix", "confidence": 0.9, "reason": "x"}),
        json.dumps({"seat": "capture", "label": "ready-for-agent", "confidence": 7, "reason": "x"}),
        json.dumps({"seat": "capture", "label": "ready-for-agent", "confidence": 0.9}),
    ],
)
def test_route_changes_nothing_on_an_answer_it_cannot_use(workspace: FactoryWorkspace, bad_answer: str) -> None:
    workspace.add_issue("goodall-aaa", labels=["needs-agent-triage"])
    workspace.answer("goodall-aaa", bad_answer)

    result = workspace.factory("route")

    assert result.returncode == 0, result.stderr
    assert "assignee" not in workspace.issue("goodall-aaa")
    assert workspace.labels("goodall-aaa") == ["needs-agent-triage"]
    assert workspace.comment_texts("goodall-factory") == []
    assert 'goodall-aaa ("The title of goodall-aaa")' in result.stdout
    assert "not routed" in result.stdout


def test_route_names_each_routed_issue_by_its_title(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture"))

    result = workspace.factory("route")

    assert 'goodall-aaa ("The title of goodall-aaa"): assigned to capture' in result.stdout


def test_route_reads_an_answer_wrapped_in_a_code_block(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", "```json\n" + json.dumps(routing_answer("capture")) + "\n```")

    workspace.factory("route")

    assert workspace.issue("goodall-aaa")["assignee"] == "capture"


def test_route_carries_on_when_the_agent_fails_on_one_issue(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")  # no answer prepared, so the stand-in agent fails
    workspace.add_issue("goodall-bbb")
    workspace.answer("goodall-bbb", routing_answer("foundations"))

    result = workspace.factory("route")

    assert result.returncode == 0, result.stderr
    assert "assignee" not in workspace.issue("goodall-aaa")
    assert workspace.issue("goodall-bbb")["assignee"] == "foundations"


def test_route_stops_asking_about_an_issue_it_failed_to_route_twice(workspace: FactoryWorkspace) -> None:
    """A failure retried over and over is a runaway (ADR 0035)."""
    workspace.add_issue("goodall-aaa")

    workspace.factory("route")
    workspace.factory("route")
    third_pass = workspace.factory("route")

    assert len(workspace.agent_calls()) == 2
    assert workspace.metadata("goodall-aaa")["factory_route_failures"] == "2"
    assert "goodall-aaa" in third_pass.stdout
    assert "left for the owner" in third_pass.stdout


def test_route_does_not_count_an_expired_login_against_the_issues(workspace: FactoryWorkspace) -> None:
    """A login that cannot sign in says nothing about the issue (goodall-3y8n)."""
    workspace.add_issue("goodall-aaa")
    workspace.add_issue("goodall-bbb")

    workspace.extra_environment["FAKE_CLAUDE_SIGNED_OUT"] = "1"

    result = workspace.factory("route")

    assert result.returncode == 0, result.stderr
    assert len(workspace.agent_calls()) == 1  # it stops at the first failure
    assert "factory_route_failures" not in workspace.metadata("goodall-aaa")
    assert "factory_route_failures" not in workspace.metadata("goodall-bbb")
    assert "claude auth login" in result.stdout
    assert "OAuth token has expired" in result.stdout


def test_route_dry_run_asks_the_agent_and_changes_nothing(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa", labels=["needs-agent-triage"])
    workspace.answer("goodall-aaa", routing_answer("capture"))
    state_before = workspace.state()

    result = workspace.factory("route", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert workspace.state() == state_before
    assert "capture" in result.stdout
    assert "Dry run" in result.stdout


def test_route_limit_routes_only_the_most_urgent_issues(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-later", priority=3)
    workspace.add_issue("goodall-urgent", priority=0)
    workspace.answer("goodall-urgent", routing_answer("capture"))

    workspace.factory("route", "--limit", "1")

    assert workspace.issue("goodall-urgent")["assignee"] == "capture"
    assert "assignee" not in workspace.issue("goodall-later")


def test_route_json_has_a_stable_shape(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.add_issue("goodall-bbb")
    workspace.answer("goodall-aaa", routing_answer("capture"))

    result = workspace.factory("route", "--json")

    report = json.loads(result.stdout)
    assert report == {
        "dry_run": False,
        "decisions": [
            {
                "issue_id": "goodall-aaa",
                "issue_title": "The title of goodall-aaa",
                "seat": "capture",
                "label": "ready-for-agent",
                "label_the_agent_chose": "ready-for-agent",
                "label_applied": True,
                "confidence": 0.9,
                "reason": "It is capture's area.",
            }
        ],
        "not_routed": [
            {
                "issue_id": "goodall-bbb",
                "issue_title": "The title of goodall-bbb",
                "problem": report["not_routed"][0]["problem"],
                "left_for_the_owner": False,
            }
        ],
        "warning": "",
        "signed_out_problem": "",
    }


def test_route_pushes_beads_once_after_routing(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.add_issue("goodall-bbb")
    workspace.answer("goodall-aaa", routing_answer("capture"))
    workspace.answer("goodall-bbb", routing_answer("analysis"))

    workspace.factory("route")

    assert workspace.pushes() == 1


def test_route_warns_and_still_succeeds_when_beads_cannot_be_pushed(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture"))
    workspace.make_push_fail()

    result = workspace.factory("route")

    assert result.returncode == 0
    assert workspace.issue("goodall-aaa")["assignee"] == "capture"
    assert "bd dolt push" in result.stderr


def test_route_says_what_to_do_when_beads_cannot_answer(workspace: FactoryWorkspace) -> None:
    workspace.make_bd_fail()

    result = workspace.factory("route")

    assert result.returncode == 1
    assert "bd doctor" in result.stderr


def test_an_unknown_subcommand_is_a_usage_error(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("dance")

    assert result.returncode == 2


@pytest.mark.skipif(not SYSTEM_PYTHON.exists(), reason="needs the Mac's own python3")
def test_route_runs_under_the_macs_own_python(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture"))

    result = workspace.factory("route", python=SYSTEM_PYTHON)

    assert result.returncode == 0, result.stderr
    assert workspace.issue("goodall-aaa")["assignee"] == "capture"


def test_route_refuses_needs_human_input_from_the_agent(workspace: FactoryWorkspace) -> None:
    """Only a seat writes the question and options that `needs-human-input` needs (goodall-1f3)."""
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture", label="needs-human-input"))

    workspace.factory("route")

    assert "assignee" not in workspace.issue("goodall-aaa")
    assert workspace.labels("goodall-aaa") == []


@pytest.mark.parametrize("retired_label", ["ready-for-human", "needs-info", "human-only", "needs-triage"])
def test_route_refuses_a_retired_label_from_the_agent(workspace: FactoryWorkspace, retired_label: str) -> None:
    workspace.add_issue("goodall-aaa")
    workspace.answer("goodall-aaa", routing_answer("capture", label=retired_label))

    workspace.factory("route")

    assert workspace.labels("goodall-aaa") == []

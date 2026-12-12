"""Tests for defaults taken on the owner's behalf (goodall-0oup).

On 2026-12-10 the owner asked "Did I sign off on a time limit?" about choices
a default had made the day before. A seat that triages an issue needing a
choice that is not the owner's alone now writes its recommended default and
labels the issue ready-for-agent, and every such default is listed by
`python3 tools/factory.py waiting` under "Defaults taken for you" until the
owner marks it seen with `defaults-seen`. The coordinator records its own
defaults with `default`. A default for what a person sees or feels is not
allowed: that stays needs-human-input.

These are outside-in tests: each runs `python3 tools/factory.py` as a
separate process, with the stand-ins in `factory_workspace.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace
from test_factory_runner import session_in_flight, take
from test_factory_triage import add_triage_issue, triaged, write_triage_file


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def waiting_text(workspace: FactoryWorkspace) -> str:
    result = workspace.factory("waiting")
    assert result.returncode == 0, result.stderr
    return result.stdout


def waiting_defaults(workspace: FactoryWorkspace) -> list[dict[str, str]]:
    result = workspace.factory("waiting", "--json")
    assert result.returncode == 0, result.stderr
    found: list[dict[str, str]] = json.loads(result.stdout)["waiting"]
    return [item for item in found if item["kind"] == "default"]


def triage_with_a_default(workspace: FactoryWorkspace, issue_id: str = "goodall-vague") -> None:
    add_triage_issue(workspace, issue_id, "capture", title="Pick a log format")
    workspace.factory("tick")
    take(workspace, "capture", issue_id)
    triage_file = write_triage_file(workspace, default="Use JSON lines, one object per line.")
    result = triaged(workspace, "capture", issue_id, triage_file)
    assert result.returncode == 0, result.stderr


def test_a_default_in_a_triage_is_commented_on_the_issue_and_listed_for_the_owner(
    workspace: FactoryWorkspace,
) -> None:
    triage_with_a_default(workspace)

    assert "ready-for-agent" in workspace.labels("goodall-vague")
    assert "needs-human-input" not in workspace.labels("goodall-vague")
    comments = workspace.comment_texts("goodall-vague")
    assert any(
        text.startswith("**Default taken for the owner (capture seat):**") and "JSON lines" in text for text in comments
    )
    text = waiting_text(workspace)
    assert "Defaults taken for you:" in text
    assert "goodall-vague" in text
    assert "Use JSON lines" in text
    assert "defaults-seen goodall-vague" in text


def test_a_default_is_not_something_that_waits_on_the_owner_to_act(workspace: FactoryWorkspace) -> None:
    triage_with_a_default(workspace)

    text = waiting_text(workspace)

    assert "Nothing waits on you." in text
    assert len(waiting_defaults(workspace)) == 1


def test_a_default_stays_listed_until_the_owner_marks_it_seen(workspace: FactoryWorkspace) -> None:
    triage_with_a_default(workspace)
    waiting_text(workspace)

    assert len(waiting_defaults(workspace)) == 1

    result = workspace.factory("defaults-seen", "goodall-vague")

    assert result.returncode == 0, result.stderr
    assert waiting_defaults(workspace) == []
    assert "Defaults taken for you" not in waiting_text(workspace)


def test_marking_one_default_seen_leaves_the_others(workspace: FactoryWorkspace) -> None:
    triage_with_a_default(workspace, "goodall-one")
    workspace.factory("default", "goodall-one", "--by", "coordinator", "--text", "Second default.")
    workspace.add_issue("goodall-two", title="Another")
    workspace.factory("default", "goodall-two", "--by", "coordinator", "--text", "Default two.")

    workspace.factory("defaults-seen", "goodall-two")

    listed = waiting_defaults(workspace)
    assert [item["key"] for item in listed] == ["default goodall-one"]


def test_all_marks_every_default_seen(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-one", title="One")
    workspace.add_issue("goodall-two", title="Two")
    workspace.factory("default", "goodall-one", "--by", "coordinator", "--text", "Default one.")
    workspace.factory("default", "goodall-two", "--by", "coordinator", "--text", "Default two.")

    result = workspace.factory("defaults-seen", "--all")

    assert result.returncode == 0, result.stderr
    assert waiting_defaults(workspace) == []


def test_a_new_default_after_a_seen_one_is_listed_again(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-one", title="One")
    workspace.factory("default", "goodall-one", "--by", "coordinator", "--text", "First.")
    workspace.factory("defaults-seen", "goodall-one")

    workspace.factory("default", "goodall-one", "--by", "coordinator", "--text", "Second.")

    listed = waiting_defaults(workspace)
    assert len(listed) == 1
    assert "Second." in listed[0]["what"]


def test_the_coordinator_records_a_default_with_a_comment_and_a_listing(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-one", title="One")

    result = workspace.factory("default", "goodall-one", "--by", "coordinator", "--text", "Keep the old name.")

    assert result.returncode == 0, result.stderr
    assert any(
        text.startswith("**Default taken for the owner (coordinator):**") and "Keep the old name." in text
        for text in workspace.comment_texts("goodall-one")
    )
    assert "Keep the old name." in waiting_text(workspace)


def test_default_refuses_an_issue_that_does_not_exist(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("default", "goodall-nope", "--by", "coordinator", "--text", "Anything.")

    assert result.returncode == 1
    assert "goodall-nope" in result.stderr


def test_a_default_is_not_a_notification(workspace: FactoryWorkspace) -> None:
    triage_with_a_default(workspace)

    workspace.factory("tick")

    assert workspace.notifications() == []


def test_a_triage_that_needs_the_owner_cannot_carry_a_default(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    workspace.factory("tick")
    take(workspace, "capture", "goodall-vague")
    triage_file = write_triage_file(workspace, outcome="needs-human-input", default="Some default.")

    result = triaged(workspace, "capture", "goodall-vague", triage_file)

    assert result.returncode == 1
    assert "needs-human-input" in result.stderr
    assert "needs-agent-triage" in workspace.labels("goodall-vague")


def test_the_steps_for_triage_name_the_default_and_the_two_guards(workspace: FactoryWorkspace) -> None:
    add_triage_issue(workspace, "goodall-vague", "capture")
    workspace.factory("tick")

    result = take(workspace, "capture", "goodall-vague")

    assert "`default`" in result.stdout
    assert "words shown on a screen" in result.stdout
    assert "what stops or starts recording" in result.stdout
    assert session_in_flight(workspace, "capture")

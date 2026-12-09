"""Tests for bringing a stacked pull request onto its new base when the one below it merges (goodall-y2j2).

On 2026-12-09 every stacked pull request needed the coordinator to retarget it by hand once its base
merged. These tests hold that a tick retargets such a pull request to the base of the merged one, tells the
owning seat on its issue, does it once, and touches nothing else. Each runs `tools/factory.py` as a separate
process against stand-ins for Beads, GitHub and tmux.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"
PASSING = [{"__typename": "CheckRun", "name": "gates", "status": "COMPLETED", "conclusion": "SUCCESS"}]
OLD_COMMIT = [{"committedDate": "2020-01-01T00:00:00Z"}]


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    workspace.add_issue(
        "goodall-aaa",
        assignee="capture",
        status="in_progress",
        external_ref=PULL_REQUEST,
        labels=["ready-for-agent"],
        priority=2,
        metadata={"factory_attempts": "1", "factory_feedback_seen_at": "2026-12-04T10:00:00Z"},
    )
    return workspace


def stack(workspace: FactoryWorkspace, below_state: str = "MERGED", below_base: str = "main") -> None:
    workspace.add_pull_request(
        6, files=["a.py"], state=below_state, headRefName="factory/goodall-bbb", baseRefName=below_base
    )
    workspace.add_pull_request(
        7,
        files=["b.py"],
        headRefName="factory/goodall-aaa",
        baseRefName="factory/goodall-bbb",
        headRefOid="abc123",
        mergeable="MERGEABLE",
        statusCheckRollup=PASSING,
        commits=OLD_COMMIT,
    )


def edits(workspace: FactoryWorkspace) -> list[list[str]]:
    return [call for call in workspace.gh_calls() if call[:2] == ["pr", "edit"]]


def test_a_pull_request_stacked_on_a_merged_one_is_retargeted_once_and_its_seat_told(
    workspace: FactoryWorkspace,
) -> None:
    stack(workspace)

    first = workspace.factory("tick")
    second = workspace.factory("tick")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert workspace.pull_request(7)["baseRefName"] == "main"
    assert len(edits(workspace)) == 1
    comments = workspace.comment_texts("goodall-aaa")
    assert len(comments) == 1
    assert "Retargeted" in comments[0]
    assert "main" in comments[0]


def test_a_pull_request_is_retargeted_to_the_base_of_the_merged_one_below_it(workspace: FactoryWorkspace) -> None:
    stack(workspace, below_base="factory/goodall-ccc")

    workspace.factory("tick")

    assert workspace.pull_request(7)["baseRefName"] == "factory/goodall-ccc"


def test_a_pull_request_stacked_on_an_unmerged_one_is_left_alone(workspace: FactoryWorkspace) -> None:
    stack(workspace, below_state="OPEN")

    workspace.factory("tick")

    assert workspace.pull_request(7)["baseRefName"] == "factory/goodall-bbb"
    assert edits(workspace) == []
    assert workspace.comment_texts("goodall-aaa") == []


def test_a_pull_request_on_main_is_left_alone(workspace: FactoryWorkspace) -> None:
    stack(workspace)
    workspace.add_pull_request(7, files=["b.py"], headRefName="factory/goodall-aaa", baseRefName="main")

    workspace.factory("tick")

    assert edits(workspace) == []

"""Tests of `tools/relabel_triage_labels.py`, the one-time move to the new triage labels (goodall-1f3)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from factory_workspace import REPOSITORY_ROOT, FactoryWorkspace

SCRIPT = REPOSITORY_ROOT / "tools" / "relabel_triage_labels.py"


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    return FactoryWorkspace(tmp_path)


def relabel(workspace: FactoryWorkspace, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *arguments],
        capture_output=True,
        text=True,
        cwd=workspace.working_directory,
        env=workspace.environment(),
        timeout=60,
        check=False,
    )


def add_old_issues(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa", labels=["needs-triage", "seat:capture"])
    workspace.add_issue("goodall-bbb", labels=["needs-info"])
    workspace.add_issue("goodall-ccc", labels=["human-only"])
    workspace.add_issue("goodall-ddd", labels=["ready-for-human"])
    workspace.add_issue("goodall-eee", labels=["ready-for-human", "parked"])
    workspace.add_issue("goodall-fff", labels=["ready-for-human", "needs-triage"])
    workspace.add_issue("goodall-ggg", labels=["ready-for-human"], status="closed")
    workspace.add_issue("goodall-hhh", labels=["ready-for-agent"])


def test_dry_run_prints_every_change_and_changes_nothing(workspace: FactoryWorkspace) -> None:
    add_old_issues(workspace)

    result = relabel(workspace)

    assert result.returncode == 0, result.stderr
    for issue_id in ["aaa", "bbb", "ccc", "ddd", "eee", "fff"]:
        assert f"goodall-{issue_id}" in result.stdout
    assert "goodall-ggg" not in result.stdout
    assert "goodall-hhh" not in result.stdout
    assert "--apply" in result.stdout
    assert workspace.labels("goodall-aaa") == ["needs-triage", "seat:capture"]


def test_apply_moves_each_retired_label_to_its_new_one(workspace: FactoryWorkspace) -> None:
    add_old_issues(workspace)

    result = relabel(workspace, "--apply")

    assert result.returncode == 0, result.stderr
    assert sorted(workspace.labels("goodall-aaa")) == ["needs-agent-triage", "seat:capture"]
    assert workspace.labels("goodall-bbb") == ["needs-human-input"]
    assert workspace.labels("goodall-ccc") == ["needs-human-hands"]
    assert workspace.labels("goodall-ddd") == ["needs-agent-triage"]


def test_apply_sends_a_parked_issue_to_the_owner_as_the_factory_does_now(workspace: FactoryWorkspace) -> None:
    add_old_issues(workspace)

    relabel(workspace, "--apply")

    assert sorted(workspace.labels("goodall-eee")) == ["needs-human-input", "parked"]


def test_apply_gives_an_issue_each_new_label_once_and_leaves_closed_issues_alone(workspace: FactoryWorkspace) -> None:
    add_old_issues(workspace)

    relabel(workspace, "--apply")

    assert workspace.labels("goodall-fff") == ["needs-agent-triage"]
    assert workspace.labels("goodall-ggg") == ["ready-for-human"]
    assert workspace.labels("goodall-hhh") == ["ready-for-agent"]


def test_a_second_run_finds_nothing_to_change(workspace: FactoryWorkspace) -> None:
    add_old_issues(workspace)
    relabel(workspace, "--apply")

    result = relabel(workspace, "--apply")

    assert result.returncode == 0, result.stderr
    assert "No open issue carries a retired triage label." in result.stdout


def test_an_unknown_argument_is_a_usage_error(workspace: FactoryWorkspace) -> None:
    result = relabel(workspace, "--everything")

    assert result.returncode == 2

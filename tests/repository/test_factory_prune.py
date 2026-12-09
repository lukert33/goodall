"""Tests for `factory.py prune`, which removes the worktrees the factory's runner made (goodall-6xc).

The runner makes a worktree and a branch for every session and every attempt at an issue, and used
to remove none. `prune` removes one only when nothing in it can be lost: its work reached origin's
main (or its pull request merged and everything is pushed), it has no uncommitted change, and no
agent session the factory knows of is using it. It lists what it would remove unless told `--yes`.

These are outside-in tests: each one runs `python3 tools/factory.py` as a separate process, in a
small real git repository, with stand-ins for Beads, GitHub and tmux.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    return workspace


def worktree_of(workspace: FactoryWorkspace, issue_id: str) -> Path:
    return workspace.working_directory / ".claude" / "worktrees" / f"factory-{issue_id}"


def make_issue_worktree(workspace: FactoryWorkspace, issue_id: str) -> Path:
    """What `make_worktree` does: a worktree and a branch of their own, cut from origin's main."""
    worktree = worktree_of(workspace, issue_id)
    workspace.git("worktree", "add", "-b", f"factory/{issue_id}", str(worktree), "origin/main")
    return worktree


def commit_in(workspace: FactoryWorkspace, worktree: Path, name: str) -> None:
    (worktree / name).write_text("work\n")
    workspace.git("add", name, folder=worktree)
    workspace.git("commit", "--no-verify", "-m", f"Add {name}", folder=worktree)


def land_on_main(workspace: FactoryWorkspace, branch: str) -> None:
    """Merge the branch into main with a merge commit, as the owner does, and push main."""
    workspace.git("merge", "--no-ff", "-m", f"Merge {branch}", branch)
    workspace.git("push", "origin", "main")
    workspace.git("fetch", "origin", "main")


def test_prune_without_yes_lists_what_it_would_remove_and_removes_nothing(workspace: FactoryWorkspace) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")

    result = workspace.factory("prune")

    assert result.returncode == 0, result.stderr
    assert "goodall-aaa" in result.stdout
    assert "--yes" in result.stdout
    assert worktree.exists()


def test_prune_yes_removes_a_clean_worktree_whose_work_reached_main_and_its_branch(
    workspace: FactoryWorkspace,
) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    commit_in(workspace, worktree, "a.txt")
    land_on_main(workspace, "factory/goodall-aaa")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert not worktree.exists()
    assert "factory/goodall-aaa" not in workspace.git("branch", "--list")


def test_prune_keeps_a_worktree_with_an_uncommitted_change(workspace: FactoryWorkspace) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    (worktree / "notes.txt").write_text("not committed\n")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()
    assert "uncommitted" in result.stdout


def test_prune_keeps_a_worktree_with_commits_not_on_main(workspace: FactoryWorkspace) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    commit_in(workspace, worktree, "a.txt")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()
    assert "goodall-aaa" in result.stdout


def test_prune_removes_a_worktree_whose_pull_request_merged_and_whose_commits_are_pushed(
    workspace: FactoryWorkspace,
) -> None:
    """A squash merge leaves the branch's commits off main, so the merged pull request is the proof."""
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    commit_in(workspace, worktree, "a.txt")
    workspace.git("push", "origin", "factory/goodall-aaa", folder=worktree)
    workspace.add_pull_request(7, files=["a.txt"], headRefName="factory/goodall-aaa", state="MERGED")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert not worktree.exists()


def test_prune_keeps_a_merged_pull_request_worktree_with_commits_never_pushed(workspace: FactoryWorkspace) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    commit_in(workspace, worktree, "a.txt")
    workspace.add_pull_request(7, files=["a.txt"], headRefName="factory/goodall-aaa", state="MERGED")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()


def test_prune_keeps_the_worktree_of_an_issue_a_live_session_took(workspace: FactoryWorkspace) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    workspace.seat_issue("capture")
    workspace.set_metadata("goodall-seat-capture", factory_session="live-session", factory_taken="goodall-aaa")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()
    assert "session" in result.stdout


def test_prune_keeps_a_fresh_worktree_of_an_issue_still_in_progress(workspace: FactoryWorkspace) -> None:
    """goodall-jlnn: a worktree `take` just made has no commits, so its commit is on main and it is clean.

    Only the in-flight record kept it, and a take the record does not name lost the folder and its branch.
    """
    worktree = make_issue_worktree(workspace, "goodall-fresh")
    workspace.add_issue("goodall-fresh", status="in_progress", assignee="capture")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()
    assert "goodall-fresh" in result.stdout
    assert "in progress" in result.stdout


def test_prune_keeps_a_numbered_attempts_worktree_of_an_issue_in_progress(workspace: FactoryWorkspace) -> None:
    worktree = worktree_of(workspace, "goodall-fresh-2")
    workspace.git("worktree", "add", "-b", "factory/goodall-fresh-2", str(worktree), "origin/main")
    workspace.add_issue("goodall-fresh", status="in_progress", assignee="capture")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()


def test_prune_keeps_the_folder_a_live_session_started_in(workspace: FactoryWorkspace) -> None:
    worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-session-capture-abcdef12"
    workspace.git("worktree", "add", "--detach", str(worktree), "origin/main")
    workspace.seat_issue("capture")
    workspace.set_metadata("goodall-seat-capture", factory_session="abcdef12-0000-0000-0000-000000000000")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert worktree.exists()


def test_prune_removes_a_finished_sessions_folder(workspace: FactoryWorkspace) -> None:
    worktree = workspace.working_directory / ".claude" / "worktrees" / "factory-session-capture-abcdef12"
    workspace.git("worktree", "add", "--detach", str(worktree), "origin/main")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert not worktree.exists()


def test_prune_leaves_worktrees_that_are_not_the_factorys(workspace: FactoryWorkspace) -> None:
    other = workspace.working_directory / ".claude" / "worktrees" / "owner-experiment"
    workspace.git("worktree", "add", "-b", "owner-experiment", str(other), "origin/main")

    result = workspace.factory("prune", "--yes")

    assert result.returncode == 0, result.stderr
    assert other.exists()


def test_prune_json_lists_each_worktree_with_what_happened_and_why(workspace: FactoryWorkspace) -> None:
    make_issue_worktree(workspace, "goodall-aaa")
    dirty = make_issue_worktree(workspace, "goodall-bbb")
    (dirty / "notes.txt").write_text("not committed\n")

    result = workspace.factory("prune", "--json")

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["removed"] is False
    by_folder = {Path(item["folder"]).name: item for item in report["worktrees"]}
    assert by_folder["factory-goodall-aaa"]["action"] == "would_remove"
    assert by_folder["factory-goodall-bbb"]["action"] == "keep"
    assert "uncommitted" in by_folder["factory-goodall-bbb"]["reason"]


def test_tick_removes_worktrees_once_a_session_has_ended(workspace: FactoryWorkspace) -> None:
    worktree = make_issue_worktree(workspace, "goodall-aaa")
    workspace.add_issue("goodall-bbb", assignee="capture", labels=["ready-for-agent"])
    workspace.factory("tick")
    workspace.end_tmux_session("goodall-capture")
    workspace.add_seat_comment("capture", "A handoff note.")
    assert worktree.exists()

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert not worktree.exists()

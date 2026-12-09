"""Tests for `.claude/hooks/factory_worktree.py`, the Claude Code hook that
keeps an agent session the factory started inside the folders it was given:
the one it started in, and the worktree of each issue it took.

These are outside-in tests: each one runs the hook script as a separate
process, the way Claude Code does, feeding it the JSON a real PreToolUse hook
receives on standard input. The git repository and its worktrees are real.
Beads is not: `fake_bd.py` is on PATH as `bd`, and holds the seat's record
the way the factory's runner writes it.

The hook is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

HOOK_SCRIPT = Path(__file__).resolve().parent.parent.parent / ".claude" / "hooks" / "factory_worktree.py"

EXIT_ALLOW = 0
EXIT_BLOCK = 2

SESSION = "11111111-2222-3333-4444-555555555555"
EARLIER_SESSION = "99999999-2222-3333-4444-555555555555"


class Workspace(FactoryWorkspace):
    """A repository with the worktrees the runner makes, and the capture seat's session in flight."""

    def __init__(self, base_directory: Path) -> None:
        super().__init__(base_directory)
        self.repository = self.make_repository()
        self.worktrees = self.repository / ".claude" / "worktrees"
        self.session_folder = self.add_worktree(f"factory-session-capture-{SESSION[:8]}")
        self.taken = self.add_worktree("factory-goodall-aaa.43")
        self.not_taken = self.add_worktree("factory-goodall-aaa.36")
        self.seat_issue("capture")
        self.set_metadata("goodall-seat-capture", factory_session=SESSION, factory_taken="goodall-aaa.43")

    def add_worktree(self, name: str) -> Path:
        folder = self.worktrees / name
        self.git("worktree", "add", "--detach", str(folder), "main", folder=self.repository)
        return folder

    def run_hook(
        self,
        tool_name: str,
        tool_input: dict[str, object],
        *,
        seat_key: str = "capture",
        session: str = SESSION,
        working_directory: Path | None = None,
    ) -> "subprocess.CompletedProcess[str]":
        hook_input = {
            "hook_event_name": "PreToolUse",
            "session_id": session,
            "cwd": str(working_directory or self.session_folder),
            "tool_name": tool_name,
            "tool_input": tool_input,
        }
        environment = self.environment()
        if seat_key:
            environment["GOODALL_SEAT"] = seat_key
        return subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=json.dumps(hook_input),
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

    def edit(self, file_path: Path, **options: object) -> "subprocess.CompletedProcess[str]":
        return self.run_hook("Edit", {"file_path": str(file_path)}, **options)  # type: ignore[arg-type]

    def bash(self, command: str, **options: object) -> "subprocess.CompletedProcess[str]":
        return self.run_hook("Bash", {"command": command}, **options)  # type: ignore[arg-type]


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


# --- Edits ------------------------------------------------------------------------


def test_an_edit_in_the_worktree_of_an_issue_the_session_took_is_allowed(workspace: Workspace) -> None:
    result = workspace.edit(workspace.taken / "README.md")

    assert result.returncode == EXIT_ALLOW, result.stderr


def test_an_edit_in_another_issues_worktree_is_refused(workspace: Workspace) -> None:
    result = workspace.edit(workspace.not_taken / "README.md")

    assert result.returncode == EXIT_BLOCK
    assert "factory-goodall-aaa.36" in result.stderr
    assert str(workspace.taken) in result.stderr
    assert "python3 tools/factory.py take" in result.stderr


@pytest.mark.parametrize("tool_name", ["Write", "NotebookEdit"])
def test_the_other_edit_tools_are_refused_too(workspace: Workspace, tool_name: str) -> None:
    path_field = "notebook_path" if tool_name == "NotebookEdit" else "file_path"

    result = workspace.run_hook(tool_name, {path_field: str(workspace.not_taken / "new-file.md")})

    assert result.returncode == EXIT_BLOCK


def test_a_relative_path_is_taken_from_the_working_directory(workspace: Workspace) -> None:
    result = workspace.edit(Path("README.md"), working_directory=workspace.not_taken)

    assert result.returncode == EXIT_BLOCK


def test_an_edit_in_the_folder_the_session_started_in_is_allowed(workspace: Workspace) -> None:
    result = workspace.edit(workspace.session_folder / "notes.md")

    assert result.returncode == EXIT_ALLOW, result.stderr


def test_an_edit_in_the_main_checkout_is_refused(workspace: Workspace) -> None:
    result = workspace.edit(workspace.repository / "README.md")

    assert result.returncode == EXIT_BLOCK
    assert "main checkout" in result.stderr


def test_an_edit_outside_the_repository_is_allowed(workspace: Workspace, tmp_path: Path) -> None:
    """A handoff note or a verdict file is written outside every checkout."""
    result = workspace.edit(tmp_path / "handoff-note.md")

    assert result.returncode == EXIT_ALLOW, result.stderr


def test_a_second_attempt_at_a_taken_issue_has_its_own_worktree(workspace: Workspace) -> None:
    second_attempt = workspace.add_worktree("factory-goodall-aaa.43-2")

    result = workspace.edit(second_attempt / "README.md")

    assert result.returncode == EXIT_ALLOW, result.stderr


def test_an_issue_whose_id_only_starts_like_a_taken_one_is_refused(workspace: Workspace) -> None:
    longer_id = workspace.add_worktree("factory-goodall-aaa.431")

    result = workspace.edit(longer_id / "README.md")

    assert result.returncode == EXIT_BLOCK


def test_an_issue_taken_later_in_the_session_is_allowed_at_once(workspace: Workspace) -> None:
    workspace.set_metadata("goodall-seat-capture", factory_taken="goodall-aaa.43,goodall-aaa.36")

    result = workspace.edit(workspace.not_taken / "README.md")

    assert result.returncode == EXIT_ALLOW, result.stderr


# --- A session started in place of one that left no note -------------------------------


def test_a_session_started_after_one_that_left_no_note_may_carry_on_its_work(workspace: Workspace) -> None:
    """The runner tells it to look in that session's folders and carry the work on."""
    workspace.set_metadata("goodall-seat-capture", factory_restart_of=EARLIER_SESSION)
    workspace.add_issue("goodall-aaa.36", status="in_progress", assignee="capture")
    earlier_session_folder = workspace.add_worktree(f"factory-session-capture-{EARLIER_SESSION[:8]}")

    assert workspace.edit(workspace.not_taken / "README.md").returncode == EXIT_ALLOW
    assert workspace.edit(earlier_session_folder / "notes.md").returncode == EXIT_ALLOW


def test_a_session_started_after_one_that_left_no_note_stays_out_of_other_seats_work(workspace: Workspace) -> None:
    workspace.set_metadata("goodall-seat-capture", factory_restart_of=EARLIER_SESSION)
    workspace.add_issue("goodall-aaa.36", status="in_progress", assignee="foundations")

    result = workspace.edit(workspace.not_taken / "README.md")

    assert result.returncode == EXIT_BLOCK


# --- A seat's open pull requests ---------------------------------------------------------


def test_a_session_may_fix_a_conflict_in_the_worktree_of_its_seats_open_pull_request(workspace: Workspace) -> None:
    """The session prompt asks for it, and the issue was taken by an earlier session."""
    workspace.add_issue(
        "goodall-aaa.36",
        status="in_progress",
        assignee="capture",
        external_ref="https://github.com/example/repository/pull/267",
    )

    assert workspace.edit(workspace.not_taken / "README.md").returncode == EXIT_ALLOW
    commit = workspace.bash(f"cd {workspace.not_taken} && git commit -m 'Merge main'")
    assert commit.returncode == EXIT_ALLOW, commit.stderr


def test_an_in_progress_issue_with_no_pull_request_is_still_refused(workspace: Workspace) -> None:
    workspace.add_issue("goodall-aaa.36", status="in_progress", assignee="capture")

    assert workspace.edit(workspace.not_taken / "README.md").returncode == EXIT_BLOCK


def test_another_seats_open_pull_request_is_still_refused(workspace: Workspace) -> None:
    workspace.add_issue(
        "goodall-aaa.36",
        status="in_progress",
        assignee="foundations",
        external_ref="https://github.com/example/repository/pull/267",
    )

    assert workspace.edit(workspace.not_taken / "README.md").returncode == EXIT_BLOCK


# --- Commits ----------------------------------------------------------------------


def test_a_commit_in_another_issues_worktree_is_refused(workspace: Workspace) -> None:
    result = workspace.bash(f"cd {workspace.not_taken} && git commit -m 'Fix the parser'")

    assert result.returncode == EXIT_BLOCK
    assert "factory-goodall-aaa.36" in result.stderr


def test_a_commit_given_its_folder_with_dash_c_is_refused(workspace: Workspace) -> None:
    result = workspace.bash(f"git -C {workspace.not_taken} commit -m 'Fix the parser'")

    assert result.returncode == EXIT_BLOCK


def test_a_commit_in_a_taken_issues_worktree_is_allowed(workspace: Workspace) -> None:
    result = workspace.bash(f"cd {workspace.taken} && git add -A && git commit -m 'Fix the parser'")

    assert result.returncode == EXIT_ALLOW, result.stderr


def test_reading_another_issues_worktree_is_allowed(workspace: Workspace) -> None:
    result = workspace.bash(f"cd {workspace.not_taken} && git status && git log --oneline -3")

    assert result.returncode == EXIT_ALLOW, result.stderr


# --- Sessions the hook leaves alone ------------------------------------------------------


def test_a_session_with_no_seat_is_left_alone(workspace: Workspace) -> None:
    result = workspace.edit(workspace.not_taken / "README.md", seat_key="")

    assert result.returncode == EXIT_ALLOW


def test_a_session_the_factory_did_not_start_is_left_alone(workspace: Workspace) -> None:
    """The owner opens a session as a seat and points it wherever they like."""
    result = workspace.edit(workspace.not_taken / "README.md", session="a-session-the-owner-opened")

    assert result.returncode == EXIT_ALLOW


def test_an_edit_is_allowed_when_beads_cannot_answer(workspace: Workspace) -> None:
    """A broken check must not stop all work."""
    workspace.make_bd_fail()

    result = workspace.edit(workspace.not_taken / "README.md")

    assert result.returncode == EXIT_ALLOW

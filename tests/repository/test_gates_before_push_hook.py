"""Tests for `.claude/hooks/gates_before_push.py`, the Claude Code hook that
runs the quick quality gates before an agent's `git push`.

These are outside-in tests: each one runs the hook script as a separate
process, the way Claude Code does, feeding it the JSON a real PreToolUse hook
receives on standard input. The git repository is real. `uv` is not: a fake
one is placed first on PATH, records what it was asked to run, and fails the
gates a test names, so no test runs ruff or mypy over a real tree.

The hook is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_SCRIPT = Path(__file__).resolve().parent.parent.parent / ".claude" / "hooks" / "gates_before_push.py"

EXIT_ALLOW = 0
EXIT_BLOCK = 2

# The fake `uv`: writes its arguments to a log, and fails when a file beside
# it names one of the words it was given (`ruff-check`, `ruff-format`, `mypy`).
FAKE_UV_SOURCE = """#!/bin/sh
here="$(dirname "$0")"
echo "$*" >> "$here/uv-calls.log"
gate="$2"
if [ "$2" = "ruff" ]; then gate="ruff-$3"; fi
if [ -f "$here/fails-$gate" ]; then
  echo "problem found by $gate in src/goodall/example.py"
  exit 1
fi
"""


class Workspace:
    """A throwaway git repository that looks like goodall's, plus a fake `uv`."""

    def __init__(self, base_directory: Path) -> None:
        self.repository = base_directory / "repository"
        self.fake_bin = base_directory / "fake-bin"
        self.repository.mkdir()
        self.fake_bin.mkdir()
        fake_uv = self.fake_bin / "uv"
        fake_uv.write_text(FAKE_UV_SOURCE)
        fake_uv.chmod(fake_uv.stat().st_mode | stat.S_IXUSR)

        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Test Person")
        self.git("config", "user.email", "test@example.test")
        (self.repository / "pyproject.toml").write_text('[project]\nname = "goodall"\n')
        self.git("add", "pyproject.toml")
        self.git("commit", "--quiet", "-m", "first commit")
        self.git("switch", "--quiet", "-c", "work-branch")

    def git(self, *arguments: str) -> None:
        subprocess.run(["git", *arguments], cwd=self.repository, check=True, capture_output=True)

    def make_gate_fail(self, gate: str) -> None:
        (self.fake_bin / f"fails-{gate}").write_text("")

    def remove_uv(self) -> None:
        (self.fake_bin / "uv").unlink()

    def uv_calls(self) -> list[str]:
        log = self.fake_bin / "uv-calls.log"
        if not log.exists():
            return []
        return log.read_text().splitlines()

    def run_hook(
        self, command: str, *, working_directory: Path | None = None, with_real_path: bool = True
    ) -> "subprocess.CompletedProcess[str]":
        hook_input = {
            "hook_event_name": "PreToolUse",
            "cwd": str(working_directory or self.repository),
            "tool_name": "Bash",
            "tool_input": {"command": command},
        }
        environment = dict(os.environ)
        rest_of_path = environment.get("PATH", "") if with_real_path else "/usr/bin" + os.pathsep + "/bin"
        environment["PATH"] = str(self.fake_bin) + os.pathsep + rest_of_path
        return subprocess.run(
            [sys.executable, str(HOOK_SCRIPT)],
            input=json.dumps(hook_input),
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


def test_a_push_goes_ahead_when_the_quick_gates_pass(workspace: Workspace) -> None:
    result = workspace.run_hook("git push -u origin work-branch")

    assert result.returncode == EXIT_ALLOW, result.stderr
    assert workspace.uv_calls() == ["run ruff check .", "run ruff format --check .", "run mypy"]


@pytest.mark.parametrize(
    ("gate", "command_to_run"),
    [
        ("ruff-check", "uv run ruff check ."),
        ("ruff-format", "uv run ruff format --check ."),
        ("mypy", "uv run mypy"),
    ],
)
def test_a_push_is_refused_when_a_quick_gate_fails(workspace: Workspace, gate: str, command_to_run: str) -> None:
    workspace.make_gate_fail(gate)

    result = workspace.run_hook("git push")

    assert result.returncode == EXIT_BLOCK
    assert f"`{command_to_run}`" in result.stderr
    assert f"problem found by {gate} in src/goodall/example.py" in result.stderr
    assert "uv run pytest" in result.stderr


def test_every_failing_gate_is_named_at_once(workspace: Workspace) -> None:
    workspace.make_gate_fail("ruff-format")
    workspace.make_gate_fail("mypy")

    result = workspace.run_hook("git push")

    assert "`uv run ruff format --check .`" in result.stderr
    assert "`uv run mypy`" in result.stderr


def test_the_gates_run_in_the_checkout_being_pushed(workspace: Workspace, tmp_path: Path) -> None:
    workspace.make_gate_fail("mypy")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    result = workspace.run_hook(f"cd {workspace.repository} && git push", working_directory=elsewhere)

    assert result.returncode == EXIT_BLOCK


@pytest.mark.parametrize(
    "command",
    ["git status", "git commit -m 'Add a thing'", "bd dolt push", "echo git push", "git log --oneline -5"],
)
def test_other_commands_run_no_gates(workspace: Workspace, command: str) -> None:
    workspace.make_gate_fail("mypy")

    result = workspace.run_hook(command)

    assert result.returncode == EXIT_ALLOW
    assert workspace.uv_calls() == []


def test_a_push_from_a_checkout_with_no_pyproject_runs_no_gates(workspace: Workspace) -> None:
    """A screenshots branch is an orphan with images only: there is nothing to check."""
    workspace.make_gate_fail("mypy")
    workspace.git("rm", "--quiet", "pyproject.toml")

    result = workspace.run_hook("git push")

    assert result.returncode == EXIT_ALLOW
    assert workspace.uv_calls() == []


def test_a_push_goes_ahead_when_uv_cannot_be_run(workspace: Workspace) -> None:
    """A broken check must not stop all work."""
    workspace.remove_uv()

    result = workspace.run_hook("git push", with_real_path=False)

    assert result.returncode == EXIT_ALLOW


def test_input_that_is_not_json_is_allowed() -> None:
    result = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)], input="not json", capture_output=True, text=True, check=False
    )

    assert result.returncode == EXIT_ALLOW

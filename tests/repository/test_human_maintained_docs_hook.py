"""Tests for `.claude/hooks/human_maintained_docs.py`, the Claude Code hook
that keeps agents from changing `docs/strategy-briefs/human-maintained/`.

These are outside-in tests: each one runs the hook script as a separate
process, the way Claude Code does, feeding it the JSON a real PreToolUse hook
receives on standard input. The hook only reads that JSON; it never looks at
the files themselves, so no test needs a repository.

The hook is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_SCRIPT = Path(__file__).resolve().parent.parent.parent / ".claude" / "hooks" / "human_maintained_docs.py"

EXIT_ALLOW = 0
EXIT_BLOCK = 2

BRIEF = "docs/strategy-briefs/human-maintained/mvp-interfaces.md"


def run_hook(
    tool_name: str, tool_input: dict[str, object], working_directory: Path
) -> subprocess.CompletedProcess[str]:
    hook_input = {
        "hook_event_name": "PreToolUse",
        "cwd": str(working_directory),
        "tool_name": tool_name,
        "tool_input": tool_input,
    }
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        check=False,
    )


def run_bash(command: str, working_directory: Path) -> subprocess.CompletedProcess[str]:
    return run_hook("Bash", {"command": command}, working_directory)


# --- The edit tools -----------------------------------------------------------


@pytest.mark.parametrize("tool_name", ["Edit", "Write"])
def test_editing_a_human_maintained_file_is_blocked(tool_name: str, tmp_path: Path) -> None:
    result = run_hook(tool_name, {"file_path": str(tmp_path / BRIEF)}, tmp_path)

    assert result.returncode == EXIT_BLOCK
    assert "docs/strategy-briefs/human-maintained" in result.stderr


def test_the_refusal_says_what_to_do_next(tmp_path: Path) -> None:
    result = run_hook("Edit", {"file_path": str(tmp_path / BRIEF)}, tmp_path)

    assert "Only the owner edits" in result.stderr
    assert "describe the change" in result.stderr


def test_a_relative_path_is_judged_from_the_working_directory(tmp_path: Path) -> None:
    briefs_directory = tmp_path / "docs" / "strategy-briefs"

    result = run_hook("Write", {"file_path": "human-maintained/new-brief.md"}, briefs_directory)

    assert result.returncode == EXIT_BLOCK


def test_a_path_that_leaves_the_folder_again_is_allowed(tmp_path: Path) -> None:
    path = tmp_path / "docs/strategy-briefs/human-maintained/../agent-notes.md"

    result = run_hook("Write", {"file_path": str(path)}, tmp_path)

    assert result.returncode == EXIT_ALLOW


def test_a_notebook_in_the_folder_is_blocked(tmp_path: Path) -> None:
    notebook = tmp_path / "docs/strategy-briefs/human-maintained/figures.ipynb"

    result = run_hook("NotebookEdit", {"notebook_path": str(notebook)}, tmp_path)

    assert result.returncode == EXIT_BLOCK


def test_editing_other_docs_is_allowed(tmp_path: Path) -> None:
    result = run_hook("Edit", {"file_path": str(tmp_path / "docs/surfaces/setup-page.md")}, tmp_path)

    assert result.returncode == EXIT_ALLOW
    assert result.stderr == ""


def test_a_folder_whose_name_only_starts_the_same_is_allowed(tmp_path: Path) -> None:
    path = tmp_path / "docs/strategy-briefs/human-maintained-drafts/idea.md"

    result = run_hook("Write", {"file_path": str(path)}, tmp_path)

    assert result.returncode == EXIT_ALLOW


# --- Bash ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        f"cat {BRIEF}",
        f"head -n 20 {BRIEF}",
        "ls -la docs/strategy-briefs/human-maintained",
        "grep -rn interface docs/strategy-briefs/human-maintained/",
        f"wc -l {BRIEF} 2>/dev/null",
        f"cat {BRIEF} 2>&1 | head -5",
        f"sed -n 1,20p {BRIEF}",
        f"git log --oneline -- {BRIEF}",
        f"git diff main -- {BRIEF}",
        "find docs/strategy-briefs/human-maintained -name '*.md'",
    ],
)
def test_reading_with_bash_is_allowed(command: str, tmp_path: Path) -> None:
    result = run_bash(command, tmp_path)

    assert result.returncode == EXIT_ALLOW, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        f"rm -f {BRIEF}",
        f"mv -f {BRIEF} docs/elsewhere.md",
        f"cp -f notes.md {BRIEF}",
        f"sed -i '' 's/a/b/' {BRIEF}",
        f"sed --in-place 's/a/b/' {BRIEF}",
        f"echo more >> {BRIEF}",
        f"cat notes.md > {BRIEF}",
        f"cat notes.md | tee {BRIEF}",
        "touch docs/strategy-briefs/human-maintained/new.md",
        f"git rm {BRIEF}",
        f"git checkout main -- {BRIEF}",
        f"git add {BRIEF}",
        f"python3 rewrite.py {BRIEF}",
        "find docs/strategy-briefs/human-maintained -name '*.md' -delete",
        "find docs/strategy-briefs/human-maintained -exec rm {} +",
        f"ls docs && rm -f {BRIEF}",
    ],
)
def test_changing_with_bash_is_blocked(command: str, tmp_path: Path) -> None:
    result = run_bash(command, tmp_path)

    assert result.returncode == EXIT_BLOCK
    assert "Only the owner edits" in result.stderr


def test_changing_into_the_folder_is_blocked(tmp_path: Path) -> None:
    """After `cd` the later commands no longer name the folder, so they
    could not be judged."""
    result = run_bash("cd docs/strategy-briefs/human-maintained && rm -f mvp-interfaces.md", tmp_path)

    assert result.returncode == EXIT_BLOCK
    assert "from the repository root" in result.stderr


def test_bash_that_does_not_name_the_folder_is_allowed(tmp_path: Path) -> None:
    result = run_bash("rm -f docs/surfaces/setup-page.md && echo done > notes.txt", tmp_path)

    assert result.returncode == EXIT_ALLOW


def test_only_the_command_that_names_the_folder_is_judged(tmp_path: Path) -> None:
    result = run_bash(f"cat {BRIEF} && echo done > notes.txt", tmp_path)

    assert result.returncode == EXIT_ALLOW, result.stderr


# --- Odd input -----------------------------------------------------------------


def test_other_tools_are_allowed(tmp_path: Path) -> None:
    result = run_hook("Read", {"file_path": str(tmp_path / BRIEF)}, tmp_path)

    assert result.returncode == EXIT_ALLOW


def test_unreadable_input_is_allowed(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)], input="not json", capture_output=True, text=True, check=False
    )

    assert result.returncode == EXIT_ALLOW

"""Tests for `.claude/hooks/shell_hygiene.py`, the Claude Code hook that
refuses two kinds of Bash command that have cost agent sessions time: a `cat`
that waits for input nobody will type, and an in-place `sed` whose script
spans lines.

These are outside-in tests: each one runs the hook script as a separate
process, the way Claude Code does, feeding it the JSON a real PreToolUse hook
receives on standard input. The hook only reads that JSON, so no test needs a
repository.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK_SCRIPT = Path(__file__).resolve().parent.parent.parent / ".claude" / "hooks" / "shell_hygiene.py"

EXIT_ALLOW = 0
EXIT_BLOCK = 2


def run_bash(command: str) -> subprocess.CompletedProcess[str]:
    hook_input = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "command",
    [
        "cat | gh pr create --title 'Add a thing' --body-file -",
        'gh pr create --title "Add a thing" --body "$(cat)"',
        "gh pr comment 7 --body $(cat)",
        "git status && cat | wc -l",
        "cat",
    ],
)
def test_a_cat_with_nothing_to_read_is_refused(command: str) -> None:
    result = run_bash(command)

    assert result.returncode == EXIT_BLOCK
    assert "--body-file" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "cat README.md | head -5",
        "git log --oneline | cat",
        "cat < notes.txt | wc -l",
        "cat <<'EOF' > notes.txt\nA line.\nEOF",
        "gh pr create --title 'Add a thing' --body \"$(cat <<'EOF'\nWhat changed.\nEOF\n)\"",
        "gh pr create --title 'Add a thing' --body-file description.md",
        "echo 'cat | less'",
        "concat | sort",
    ],
)
def test_a_cat_that_has_something_to_read_is_allowed(command: str) -> None:
    result = run_bash(command)

    assert result.returncode == EXIT_ALLOW, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "sed -i '' 's/one/two\\\nthree/' notes.txt",
        "sed -i '' 's/one/two\\nthree/' notes.txt",
        "sed -i.bak '3a\\\nA new line.' notes.txt",
        "sed --in-place -e 's/one/two/' -e '3i\\\nA new line.' notes.txt",
        "cd docs && sed -Ei '' 's/(one)/\\1\\ntwo/' notes.txt",
    ],
)
def test_an_in_place_sed_that_spans_lines_is_refused(command: str) -> None:
    result = run_bash(command)

    assert result.returncode == EXIT_BLOCK
    assert "Edit tool" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "sed -i '' 's/one/two/' notes.txt",
        "sed -n '1,20p' notes.txt",
        "sed 's/one/two\\nthree/' notes.txt",
        "sed -i '' 's/one/two/' notes.txt\ngit diff",
        "grep -n 'sed -i' docs/notes.md",
    ],
)
def test_other_sed_commands_are_allowed(command: str) -> None:
    result = run_bash(command)

    assert result.returncode == EXIT_ALLOW, result.stderr


def test_a_command_with_an_unfinished_quote_is_allowed() -> None:
    """A hook must not refuse what it cannot read."""
    result = run_bash("echo 'unfinished")

    assert result.returncode == EXIT_ALLOW


def test_other_tools_are_allowed() -> None:
    hook_input = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": "cat"}}
    result = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)], input=json.dumps(hook_input), capture_output=True, text=True, check=False
    )

    assert result.returncode == EXIT_ALLOW

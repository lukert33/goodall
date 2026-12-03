"""Tests for `.claude/hooks/shared_guidance.py`, the Claude Code hook that
says so when the owner's cross-project guidance is not on this machine.

AGENTS.md imports `~/repos/workways/AGENTS.md`. These are outside-in tests:
each one runs the hook script as a separate process, the way Claude Code does
at the start of a session, with HOME pointed at a throwaway folder so the
real home folder is never read.

The hook is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
HOOK_SCRIPT = REPOSITORY_ROOT / ".claude" / "hooks" / "shared_guidance.py"

SHARED_GUIDANCE = "~/repos/workways/AGENTS.md"
IMPORT_LINE = "@" + SHARED_GUIDANCE


def run_hook(home: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["HOME"] = str(home)
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(home)}),
        capture_output=True,
        text=True,
        env=environment,
        timeout=30,
        check=False,
    )


def test_a_missing_file_is_reported_to_the_person(tmp_path: Path) -> None:
    result = run_hook(tmp_path)

    assert result.returncode == 0
    output = json.loads(result.stdout)
    assert SHARED_GUIDANCE in output["systemMessage"]
    assert "git clone" in output["systemMessage"]


def test_a_missing_file_is_reported_to_the_agent_too(tmp_path: Path) -> None:
    """The agent would otherwise not know that guidance it was promised is absent."""
    result = run_hook(tmp_path)

    hook_output = json.loads(result.stdout)["hookSpecificOutput"]
    assert hook_output["hookEventName"] == "SessionStart"
    assert SHARED_GUIDANCE in hook_output["additionalContext"]
    assert "Tell the person" in hook_output["additionalContext"]


def test_a_file_that_is_there_says_nothing(tmp_path: Path) -> None:
    shared_guidance = tmp_path / "repos" / "workways" / "AGENTS.md"
    shared_guidance.parent.mkdir(parents=True)
    shared_guidance.write_text("How I like to work.\n")

    result = run_hook(tmp_path)

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_a_folder_in_the_files_place_is_reported(tmp_path: Path) -> None:
    (tmp_path / "repos" / "workways" / "AGENTS.md").mkdir(parents=True)

    result = run_hook(tmp_path)

    assert SHARED_GUIDANCE in json.loads(result.stdout)["systemMessage"]


def test_agents_md_imports_the_file_the_hook_looks_for() -> None:
    """The path is written in two places; this keeps them the same."""
    agents_lines = (REPOSITORY_ROOT / "AGENTS.md").read_text().splitlines()

    assert IMPORT_LINE in agents_lines
    assert f'"{SHARED_GUIDANCE}"' in HOOK_SCRIPT.read_text()


def test_the_import_comes_before_the_generated_beads_sections() -> None:
    """`bd` replaces everything below that heading when it updates."""
    agents_lines = (REPOSITORY_ROOT / "AGENTS.md").read_text().splitlines()

    import_at = agents_lines.index(IMPORT_LINE)
    generated_at = agents_lines.index("## The Beads sections below are generated")
    assert import_at < generated_at

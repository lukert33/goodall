"""Tests for `.claude/hooks/seat_wake.py`, the Claude Code hook that gives an
agent session its seat as the session starts (ADR 0032).

These are outside-in tests: each one runs the hook script as a separate
process, the way Claude Code does, feeding it the JSON a real SessionStart
hook receives. The hook runs the real seat command (`tools/seat.py`), and
Beads is the fake from `tests/repository/fake_bd.py`, so no test touches the real Beads
database. What the seat command itself does is tested in
`tests/repository/test_seat_command.py`; these tests cover only what the hook adds.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
HOOK_SCRIPT = REPOSITORY_ROOT / ".claude" / "hooks" / "seat_wake.py"
SEAT_COMMAND = REPOSITORY_ROOT / "tools" / "seat.py"
FAKE_BD = Path(__file__).resolve().parent / "fake_bd.py"


def environment_with_fake_bd(base_directory: Path, seat: str) -> dict[str, str]:
    fake_bin = base_directory / "fake-bin"
    fake_bin.mkdir(exist_ok=True)
    fake_bd = fake_bin / "bd"
    shutil.copy(FAKE_BD, fake_bd)
    fake_bd.chmod(fake_bd.stat().st_mode | stat.S_IXUSR)

    environment = dict(os.environ)
    environment["PATH"] = str(fake_bin) + os.pathsep + environment["PATH"]
    environment["FAKE_BD_STATE"] = str(base_directory / "bd-state.json")
    environment.pop("GOODALL_SEAT", None)
    if seat:
        environment["GOODALL_SEAT"] = seat
    return environment


def run_hook(base_directory: Path, session: str, seat: str = "") -> dict[str, object]:
    """Run the hook and return the JSON it printed."""
    hook_input = {"hook_event_name": "SessionStart", "session_id": session, "cwd": str(base_directory)}
    completed = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment_with_fake_bd(base_directory, seat),
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    output: dict[str, object] = json.loads(completed.stdout)
    return output


def context_for_agent(output: dict[str, object]) -> str:
    hook_output = output["hookSpecificOutput"]
    assert isinstance(hook_output, dict)
    assert hook_output["hookEventName"] == "SessionStart"
    return str(hook_output["additionalContext"])


def test_a_session_with_no_seat_is_given_the_roster_and_its_own_id(tmp_path: Path) -> None:
    output = run_hook(tmp_path, "session-one")

    context = context_for_agent(output)
    assert "- capture" in context
    assert "--session session-one" in context
    assert "systemMessage" not in output


def test_a_session_launched_as_a_seat_is_given_its_charter(tmp_path: Path) -> None:
    output = run_hook(tmp_path, "session-one", seat="capture")

    assert "# The capture seat" in context_for_agent(output)


def test_the_person_is_told_when_the_seat_they_launched_is_already_held(tmp_path: Path) -> None:
    run_hook(tmp_path, "session-one", seat="capture")

    output = run_hook(tmp_path, "session-two", seat="capture")

    assert "capture seat is already held" in str(output["systemMessage"])
    assert "do not work as this seat" in context_for_agent(output)


def test_the_person_is_told_when_the_seat_they_launched_does_not_exist(tmp_path: Path) -> None:
    output = run_hook(tmp_path, "session-one", seat="reviewer")

    assert "no reviewer seat" in str(output["systemMessage"])


def test_unreadable_input_still_gives_the_roster(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input="not json",
        capture_output=True,
        text=True,
        env=environment_with_fake_bd(tmp_path, ""),
        cwd=tmp_path,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "- capture" in context_for_agent(json.loads(completed.stdout))


def load_module(name: str, path: Path) -> object:
    import importlib.util

    specification = importlib.util.spec_from_file_location(name, path)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    # A @dataclass looks its module up in sys.modules while it is defined.
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


def test_hook_waits_longer_than_one_beads_call_and_claude_code_waits_longer_than_the_hook() -> None:
    # On 2026-12-09 a busy Beads database made one call take over 45 seconds;
    # the hook gave up first and two factory sessions started with no seat and
    # did nothing. Each layer must outwait the one it calls.
    hook = load_module("seat_wake_hook", HOOK_SCRIPT)
    seat_command = load_module("seat_command", SEAT_COMMAND)
    settings = json.loads((REPOSITORY_ROOT / ".claude" / "settings.json").read_text())
    session_start_timeouts = []
    for group in settings["hooks"]["SessionStart"]:
        for hook_entry in group["hooks"]:
            if "seat_wake.py" in hook_entry["command"]:
                session_start_timeouts.append(hook_entry["timeout"])
    assert session_start_timeouts, "settings.json should run seat_wake.py at SessionStart"
    hook_timeout = hook.SEAT_COMMAND_TIMEOUT_SECONDS  # type: ignore[attr-defined]
    beads_timeout = seat_command.BEADS_TIMEOUT_SECONDS  # type: ignore[attr-defined]
    assert hook_timeout > beads_timeout
    for claude_code_timeout in session_start_timeouts:
        assert claude_code_timeout > hook_timeout


def test_an_account_without_beads_is_told_it_needs_no_seat_and_nothing_to_install(tmp_path: Path) -> None:
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    environment = dict(os.environ)
    environment["PATH"] = str(empty_bin)
    environment.pop("GOODALL_SEAT", None)
    hook_input = {"hook_event_name": "SessionStart", "session_id": "session-one", "cwd": str(tmp_path)}

    completed = subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=json.dumps(hook_input),
        capture_output=True,
        text=True,
        env=environment,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    output: dict[str, object] = json.loads(completed.stdout)
    context = context_for_agent(output)
    assert "holds no seat" in context
    assert "do not install" in context.lower()
    assert "could not answer" not in context
    assert "systemMessage" not in output

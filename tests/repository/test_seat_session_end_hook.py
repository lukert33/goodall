"""Tests for `.claude/hooks/seat_session_end.py`, the Claude Code hook that
frees the seat of an agent session that ended without handing off (ADR 0032).

These are outside-in tests: each one runs the hook script as a separate
process, the way Claude Code does, feeding it the JSON a real SessionEnd hook
receives. The hook starts the real seat command (`tools/seat.py`) and does not
wait for it, so each test waits for the seat's record to change. Beads is the
fake from `tests/repository/fake_bd.py`. What the seat command does when a session ends
is tested in `tests/repository/test_seat_command.py`.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
HOOK_SCRIPT = REPOSITORY_ROOT / ".claude" / "hooks" / "seat_session_end.py"
SEAT_COMMAND = REPOSITORY_ROOT / "tools" / "seat.py"
FAKE_BD = Path(__file__).resolve().parent / "fake_bd.py"

SECONDS_TO_WAIT_FOR_THE_SEAT_COMMAND = 20


def environment_with_fake_bd(base_directory: Path) -> dict[str, str]:
    fake_bin = base_directory / "fake-bin"
    fake_bin.mkdir(exist_ok=True)
    fake_bd = fake_bin / "bd"
    shutil.copy(FAKE_BD, fake_bd)
    fake_bd.chmod(fake_bd.stat().st_mode | stat.S_IXUSR)

    environment = dict(os.environ)
    environment["PATH"] = str(fake_bin) + os.pathsep + environment["PATH"]
    environment["FAKE_BD_STATE"] = str(base_directory / "bd-state.json")
    return environment


def wake(base_directory: Path, seat_key: str, session: str) -> None:
    subprocess.run(
        [sys.executable, str(SEAT_COMMAND), "wake", seat_key, "--session", session],
        capture_output=True,
        cwd=base_directory,
        env=environment_with_fake_bd(base_directory),
        timeout=60,
        check=True,
    )


def run_hook(base_directory: Path, hook_input_text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK_SCRIPT)],
        input=hook_input_text,
        capture_output=True,
        text=True,
        cwd=base_directory,
        env=environment_with_fake_bd(base_directory),
        timeout=60,
        check=False,
    )


def holder_of(base_directory: Path, seat_key: str) -> str:
    state = json.loads((base_directory / "bd-state.json").read_text())
    metadata = state["issues"][f"goodall-seat-{seat_key}"].get("metadata") or {}
    return str(metadata.get("held_session", ""))


def wait_until_free(base_directory: Path, seat_key: str) -> bool:
    deadline = time.monotonic() + SECONDS_TO_WAIT_FOR_THE_SEAT_COMMAND
    while time.monotonic() < deadline:
        try:
            if holder_of(base_directory, seat_key) == "":
                return True
        except json.JSONDecodeError:
            pass  # The fake bd is in the middle of writing its file.
        time.sleep(0.1)
    return False


def test_a_session_that_ends_holding_a_seat_leaves_it_free(tmp_path: Path) -> None:
    wake(tmp_path, "capture", "session-one")
    hook_input = {"hook_event_name": "SessionEnd", "session_id": "session-one", "cwd": str(tmp_path), "reason": "other"}

    result = run_hook(tmp_path, json.dumps(hook_input))

    assert result.returncode == 0, result.stderr
    assert wait_until_free(tmp_path, "capture")
    state = json.loads((tmp_path / "bd-state.json").read_text())
    assert "how=ended" in state["comments"]["goodall-seat-capture"][-1]["text"]


def test_the_hook_does_not_wait_for_the_seat_command(tmp_path: Path) -> None:
    """Claude Code gives a hook very little time as a session closes."""
    wake(tmp_path, "capture", "session-one")
    hook_input = {"hook_event_name": "SessionEnd", "session_id": "session-one", "cwd": str(tmp_path)}

    started = time.monotonic()
    result = run_hook(tmp_path, json.dumps(hook_input))
    seconds_taken = time.monotonic() - started

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert seconds_taken < 1.0
    assert wait_until_free(tmp_path, "capture")


def test_another_sessions_seat_is_left_alone(tmp_path: Path) -> None:
    wake(tmp_path, "capture", "session-one")
    hook_input = {"hook_event_name": "SessionEnd", "session_id": "session-two", "cwd": str(tmp_path)}

    result = run_hook(tmp_path, json.dumps(hook_input))

    assert result.returncode == 0, result.stderr
    time.sleep(2)
    assert holder_of(tmp_path, "capture") == "session-one"


def test_unreadable_input_does_nothing(tmp_path: Path) -> None:
    wake(tmp_path, "capture", "session-one")

    result = run_hook(tmp_path, "not json")

    assert result.returncode == 0, result.stderr
    assert holder_of(tmp_path, "capture") == "session-one"

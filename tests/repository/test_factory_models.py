"""Tests for the model each seat's agent session runs on (goodall-vih).

The runner starts a seat's session with `--model`: the alias in
`SEAT_MODEL_DEFAULT` unless the seat is in `SEAT_MODELS`. The session is also
told about its partner, a Fable subagent (`.claude/agents/partner.md`) that
it starts once and keeps talking to with SendMessage. Checked by hand against
Claude Code 2.1.326 on 2026-12-07: `--model opus` is accepted with
`--permission-mode auto`, a print-mode session can start the partner on a
stronger model than its own, and can continue it with SendMessage.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS / "factory"))

import factory_runner  # noqa: E402
import factory_settings  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    workspace.add_issue("goodall-aaa", assignee="capture", labels=["ready-for-agent"])
    return workspace


def test_a_session_is_started_on_its_seats_model(workspace: FactoryWorkspace) -> None:
    # The fixture's seat is capture, which `SEAT_MODELS` may name (a sprint can move it to another model),
    # so the expected model is read from the table rather than assumed to be the default.
    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    shell_command = workspace.tmux_sessions()["goodall-capture"]["shell_command"]
    assert f"--model {factory_runner.model_for('capture')} " in shell_command


def test_the_default_model_is_opus() -> None:
    assert factory_settings.SEAT_MODEL_DEFAULT == "opus"


def test_a_seat_in_the_table_gets_its_own_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_settings, "SEAT_MODELS", {"capture": "sonnet"})

    assert factory_runner.model_for("capture") == "sonnet"
    assert factory_runner.model_for("analysis") == factory_settings.SEAT_MODEL_DEFAULT


def test_the_table_names_only_seats_that_exist_and_models_claude_code_knows() -> None:
    seats = {charter.stem for charter in (TOOLS.parent / "docs" / "seats").glob("*.md")}

    assert set(factory_settings.SEAT_MODELS) <= seats
    assert set(factory_settings.SEAT_MODELS.values()) <= {"opus", "sonnet", "haiku", "fable"}


def test_the_task_names_the_partner_and_how_to_keep_it() -> None:
    task = factory_runner.session_task("capture", "abc")

    assert "partner" in task
    assert "SendMessage" in task
    assert "same one" in task


def test_the_task_says_to_keep_open_pull_requests_mergeable_ahead_of_new_work() -> None:
    # The owner, 2026-12-07: a conflict left waiting blocks a whole feature (goodall-chq).
    task = factory_runner.session_task("capture", "abc")

    assert "Keep your open pull requests mergeable" in task
    assert "ahead of new work" in task


def test_the_partner_agent_runs_on_fable() -> None:
    definition = (TOOLS.parent / ".claude" / "agents" / "partner.md").read_text()

    assert "name: partner" in definition
    assert "model: fable" in definition


def test_the_task_says_the_session_ends_when_it_ends_a_turn_with_nothing_of_its_own_running() -> None:
    # goodall-77e: a session ended its turn to wait on a subagent's background test run. The subagent had
    # already reported, so nothing was left to wake the session, and `claude -p` exited and killed the run.
    task = factory_runner.session_task("capture", "abc")

    assert "ends the moment you end a turn" in task
    assert "in the foreground" in task
    assert "still waiting on something, its work is not done" in task


def test_the_task_says_to_run_subagents_in_the_foreground_and_never_end_a_turn_while_one_runs() -> None:
    # goodall-nh94: a session started a background subagent and ended its turn to wait for it. `claude -p`
    # exited, the subagent was cut off mid-work, and 690 lines were left uncommitted with no handoff note.
    task = factory_runner.session_task("capture", "abc")

    assert "run_in_background: false" in task
    assert "Never end a turn while a subagent or command of your own is still running" in task
    assert "wakes you when it finishes" not in task


def test_the_partner_is_told_to_finish_its_commands_before_it_answers() -> None:
    definition = (TOOLS.parent / ".claude" / "agents" / "partner.md").read_text()

    assert "in the foreground" in definition


def test_the_session_started_event_records_the_model(workspace: FactoryWorkspace) -> None:
    workspace.factory("tick")

    started = [entry for entry in workspace.log_entries() if entry.get("event") == "session_started"]
    assert [entry["model"] for entry in started] == [factory_runner.model_for("capture")]

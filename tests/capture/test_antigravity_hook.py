"""Outside-in tests for `goodall hook antigravity <event>`, the command Antigravity runs for its hooks.

Each test runs the installed `goodall` command in a fresh process, exactly as
Antigravity does: the event's name on the command line after `antigravity`,
the event's details as JSON on standard input, and GOODALL_CONFIG_DIR
pointing at local settings inside tmp_path. It then checks only what
Antigravity and the researcher could observe: the JSON printed, the exit
code, and the heartbeats in the log directory.

Antigravity acts on nothing but the JSON a hook prints: an exit code other
than 0, or output that is not JSON, is taken as a failure and the prompt goes
through anyway. So every test checks that the hook exits 0 and prints one
JSON object. The input is synthetic, with the field names Antigravity 2.35.2
was seen to send in the hook spike of 2026-12-01
(`bd memories antigravity-hook-spike`).
"""

import io
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from deeply_nested_json import nested_too_deep

from goodall.capture import antigravity_hook, records, work_blocks
from goodall.core.terminal import Terminal

CONVERSATION = "1e0d7dfc-3e57-4071-a268-b61dedefea2e"

# The installed `goodall` command, beside the interpreter running the tests.
GOODALL_COMMAND = str(Path(sys.executable).parent / "goodall")


@dataclass(frozen=True)
class EvalAccount:
    """The parts of an eval account the hook touches, all inside tmp_path."""

    config_directory: Path
    log_directory: Path


def make_eval_account(tmp_path: Path, account_mode: str | None = None) -> EvalAccount:
    """Write local settings naming a record repo and a log directory that both exist."""
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    settings_text = (
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    if account_mode is not None:
        settings_text += f'account_mode = "{account_mode}"\n'
    (config_directory / "local-settings.toml").write_text(settings_text)
    return EvalAccount(config_directory=config_directory, log_directory=log_directory)


def start_work_block(log_directory: Path) -> records.WorkBlockRecord:
    """Put a running work block's marker in the log directory, started a minute ago (the hook reads the real clock)."""
    started_at = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    running = records.build_work_block_record("ada-lovelace", "research", started_at, machine)
    assert work_blocks.create_marker(log_directory, running)
    return running


def hook_input(event_name: str, **extra_fields: object) -> str:
    """The JSON Antigravity sends on standard input, with the fields every event shares."""
    fields: dict[str, object] = {
        "conversationId": CONVERSATION,
        "workspacePaths": ["/Users/ada/work"],
        "transcriptPath": f"/Users/ada/.gemini/antigravity/brain/{CONVERSATION}/.system_generated/logs/"
        "transcript_full.jsonl",
        "artifactDirectoryPath": f"/Users/ada/.gemini/antigravity/brain/{CONVERSATION}",
        "modelName": "gemini-4-hydrogen-high",
        "lastUserInput": "Summarize the failing tests.",
        "hookEventName": event_name,
        "cwd": "/Users/ada/work",
    }
    fields.update(extra_fields)
    return json.dumps(fields)


def prompt_input() -> str:
    """What Antigravity sends before the first model call of a turn: the moment a prompt is sent."""
    return hook_input("PreInvocation", invocationNum=0, initialNumSteps=0)


def run_hook(config_directory: Path, arguments: list[str], standard_input: str) -> subprocess.CompletedProcess[str]:
    """Run `goodall hook antigravity ...` as Antigravity would, and return what happened."""
    environment = dict(os.environ)
    environment["GOODALL_CONFIG_DIR"] = str(config_directory)
    return subprocess.run(
        [GOODALL_COMMAND, "hook", "antigravity", *arguments],
        input=standard_input,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )


def answer(completed: subprocess.CompletedProcess[str]) -> dict[str, object]:
    """The one JSON object the hook printed, after checking it exited 0 and wrote nothing else."""
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    printed = json.loads(completed.stdout)
    assert isinstance(printed, dict)
    return printed


def refusal_message(printed: dict[str, object]) -> str:
    """The message a refusal shows, after checking the answer stops Antigravity before the model is called."""
    assert printed["terminationBehavior"] == "terminate"
    steps = printed["injectSteps"]
    assert isinstance(steps, list) and len(steps) == 1
    message = steps[0]["errorMessage"]["userMessage"]
    assert isinstance(message, str)
    return message


def heartbeat_conversations(log_directory: Path, work_block: records.WorkBlockRecord) -> list[str | None]:
    """The Antigravity conversation each heartbeat of `work_block` named, in order."""
    heartbeat_file = work_blocks.WorkBlockFiles(log_directory).heartbeat_file(work_block.id)
    if not heartbeat_file.exists():
        return []
    conversations = []
    for line in heartbeat_file.read_text().splitlines():
        conversations.append(json.loads(line).get("antigravity_conversation_id"))
    return conversations


def test_a_prompt_during_a_work_block_goes_through_and_links_the_conversation(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], prompt_input())

    assert answer(completed) == {}
    assert heartbeat_conversations(eval_account.log_directory, work_block) == [CONVERSATION]


def test_a_prompt_with_no_work_block_is_refused_before_the_model_is_called(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], prompt_input())

    message = refusal_message(answer(completed))
    # The menu bar icon first, since a dedicated eval account may have no
    # shell set up for goodall; the command second.
    assert message.index("Record work block") < message.index("goodall start")
    # Antigravity keeps a refused prompt in the conversation, and Gemini
    # reads it with the next prompt that goes through, so the person is told.
    assert "new conversation" in message


def test_a_prompt_while_recording_is_paused_goes_through(tmp_path: Path) -> None:
    # goodall-t2b1: the person chose to pause, so the prompt is theirs to send.
    eval_account = make_eval_account(tmp_path)
    work_blocks.write_pause(
        eval_account.log_directory,
        "20261116T093000Z-ada-lovelace-0a1b2c3d",
        "research",
        datetime.now(UTC) - timedelta(days=2),
    )

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], prompt_input())

    assert answer(completed) == {}


def test_a_prompt_after_the_person_chose_to_stop_goes_through(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_blocks.write_stopped(eval_account.log_directory, datetime.now(UTC) - timedelta(hours=1))

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], prompt_input())

    assert answer(completed) == {}


def test_a_prompt_goes_through_with_a_notice_when_goodall_is_not_set_up(tmp_path: Path) -> None:
    # A goodall that is not set up or is broken never stops the person's
    # agents (goodall-kbl1).
    completed = run_hook(tmp_path / "no-settings-here", ["PreInvocation"], prompt_input())

    shown = answer(completed)
    assert "terminationBehavior" not in shown
    assert "goodall onboard" in json.dumps(shown)


def test_the_hooks_off_file_lets_every_prompt_through_and_records_nothing(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    (eval_account.config_directory / "hooks-off").touch()

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], prompt_input())

    assert answer(completed) == {}
    assert heartbeat_conversations(eval_account.log_directory, work_block) == []


def test_a_later_model_call_in_the_same_turn_is_never_refused_and_leaves_a_heartbeat(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    later_call = hook_input("PreInvocation", invocationNum=1, initialNumSteps=3)

    during = run_hook(eval_account.config_directory, ["PreInvocation"], later_call)
    work_blocks.remove_marker(eval_account.log_directory, work_block.id)
    # The work block ended while the agent was still working on a prompt that
    # was let through: the turn is allowed to finish.
    after = run_hook(eval_account.config_directory, ["PreInvocation"], later_call)

    assert answer(during) == {}
    assert answer(after) == {}
    assert heartbeat_conversations(eval_account.log_directory, work_block) == [CONVERSATION]


def test_a_model_call_whose_place_in_the_turn_cannot_be_read_is_gated_like_a_prompt(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], hook_input("PreInvocation"))

    assert "goodall start" in refusal_message(answer(completed))


def test_a_prompt_whose_input_cannot_be_read_goes_through_during_a_work_block_with_a_notice(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], "not json at all")

    printed = answer(completed)
    assert "terminationBehavior" not in printed
    steps = printed["injectSteps"]
    assert isinstance(steps, list)
    assert "could not read" in steps[0]["errorMessage"]["userMessage"]
    assert heartbeat_conversations(eval_account.log_directory, work_block) == [None]


def test_a_prompt_whose_input_cannot_be_read_is_still_refused_when_no_work_block_is_active(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], "")

    assert "goodall start" in refusal_message(answer(completed))


def test_input_holding_an_integer_too_long_to_parse_is_unreadable_input(tmp_path: Path) -> None:
    # Valid JSON, but Python's json raises ValueError on an integer of more
    # than 4,300 digits; the hook must still answer Antigravity.
    too_long = '{"x": ' + "9" * 5000 + "}"
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    printed = answer(run_hook(eval_account.config_directory, ["PreInvocation"], too_long))

    steps = printed["injectSteps"]
    assert isinstance(steps, list)
    assert "could not read" in steps[0]["errorMessage"]["userMessage"]
    assert heartbeat_conversations(eval_account.log_directory, work_block) == [None]


def test_input_nested_too_deep_to_parse_is_unreadable_input_for_every_event(tmp_path: Path) -> None:
    # Python's json raises RecursionError on it, not the JSONDecodeError of
    # input that is cut short; the hook must still answer Antigravity.
    too_deep = '{"x": ' + nested_too_deep() + "}"
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    printed = answer(run_hook(eval_account.config_directory, ["PreInvocation"], too_deep))

    assert "terminationBehavior" not in printed
    steps = printed["injectSteps"]
    assert isinstance(steps, list)
    assert "could not read" in steps[0]["errorMessage"]["userMessage"]
    for words in [["SessionStart"], ["PostToolUse"], ["Stop"], []]:
        assert answer(run_hook(eval_account.config_directory, words, too_deep)) == {}, words
    assert heartbeat_conversations(eval_account.log_directory, work_block) == [None] * 5


def test_every_other_event_leaves_a_heartbeat_and_prints_an_empty_answer(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    events = {
        "SessionStart": hook_input("SessionStart"),
        "PostToolUse": hook_input("PostToolUse", toolCall={"id": "1", "name": "read_file", "args": {}}, stepIdx=2),
        "Stop": hook_input("Stop", executionNum=0, terminationReason="NO_TOOL_CALL"),
    }

    for event_name, event_input in events.items():
        assert answer(run_hook(eval_account.config_directory, [event_name], event_input)) == {}, event_name

    assert heartbeat_conversations(eval_account.log_directory, work_block) == [CONVERSATION] * 3


def test_other_events_print_an_empty_answer_whatever_is_wrong(tmp_path: Path) -> None:
    for event_name in ["SessionStart", "PostToolUse", "Stop"]:
        completed = run_hook(tmp_path / "no-settings-here", [event_name], "not json")

        assert answer(completed) == {}, event_name


def test_with_no_event_on_the_command_line_the_event_named_in_the_input_is_used(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, [], prompt_input())

    assert "goodall start" in refusal_message(answer(completed))


def test_in_mixed_account_mode_a_prompt_with_no_work_block_goes_through_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")

    completed = run_hook(eval_account.config_directory, ["PreInvocation"], prompt_input())

    assert answer(completed) == {}
    assert list(eval_account.log_directory.iterdir()) == []


def test_an_unexpected_error_in_the_gate_lets_the_prompt_through_with_a_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(eval_account.config_directory))

    def broken_gate(*arguments: object, **keywords: object) -> object:
        raise RuntimeError("a bug in goodall")

    monkeypatch.setattr(antigravity_hook, "decide_gate", broken_gate)
    standard_output = io.StringIO()
    terminal = Terminal(
        standard_output=standard_output, standard_error=io.StringIO(), standard_input=io.StringIO(prompt_input())
    )

    exit_code = antigravity_hook.run_antigravity_hook("PreInvocation", terminal, lambda: datetime.now(UTC))

    assert exit_code == 0
    shown = json.loads(standard_output.getvalue())
    assert "terminationBehavior" not in shown
    assert "unexpected problem" in json.dumps(shown)

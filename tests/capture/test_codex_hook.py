"""Outside-in tests for `goodall hook codex <event>`, the command Codex runs for its hooks.

Each test runs the installed `goodall` command in a fresh process, exactly as
Codex does: the event's name on the command line after `codex`, the event's
details as JSON on standard input, and GOODALL_CONFIG_DIR pointing at local
settings inside tmp_path. It then checks only what Codex and the researcher
could observe: the exit code, what was printed on each stream, and the
heartbeats in the log directory.

Codex reads a hook's answer the way Claude Code does: exit 2 with a reason
on standard error refuses the prompt, a `systemMessage` in a JSON object on
standard output is shown to the person, and any other text on standard
output is added to the model's context. The input is synthetic, with the
field names codex-cli 0.177.1 was seen to send in the hook spike of
2026-12-17 (`bd memories codex-hooks-spike`).
"""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import records, work_blocks

# A Codex thread id as Codex writes it: a lowercase UUID (version 7).
THREAD = "01a28208-31e1-7ec0-b559-a9e312d23764"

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
    """The JSON Codex sends on standard input, with the fields every event shares."""
    fields: dict[str, object] = {
        "session_id": THREAD,
        "transcript_path": f"/Users/ada/.codex/sessions/2026/12/17/rollout-2026-12-17T03-25-04-{THREAD}.jsonl",
        "cwd": "/Users/ada/work",
        "hook_event_name": event_name,
        "model": "gpt-6-codex",
        "permission_mode": "default",
    }
    fields.update(extra_fields)
    return json.dumps(fields)


def prompt_input() -> str:
    """What Codex sends when the person sends a prompt."""
    return hook_input("UserPromptSubmit", turn_id="01a28208-31f7-78c3-8cb5-ad5f0fbca460", prompt="Fix the tests.")


def run_hook(config_directory: Path, arguments: list[str], standard_input: str) -> subprocess.CompletedProcess[str]:
    """Run `goodall hook codex ...` as Codex would, and return what happened."""
    environment = dict(os.environ)
    environment["GOODALL_CONFIG_DIR"] = str(config_directory)
    return subprocess.run(
        [GOODALL_COMMAND, "hook", "codex", *arguments],
        input=standard_input,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )


def heartbeat_threads(log_directory: Path, work_block: records.WorkBlockRecord) -> list[str | None]:
    """The Codex thread each heartbeat of `work_block` named, in order."""
    heartbeat_file = work_blocks.WorkBlockFiles(log_directory).heartbeat_file(work_block.id)
    if not heartbeat_file.exists():
        return []
    threads = []
    for line in heartbeat_file.read_text().splitlines():
        threads.append(json.loads(line).get("codex_thread_id"))
    return threads


def shown_notice(completed: subprocess.CompletedProcess[str]) -> str:
    """The notice a prompt that went through showed the person, after checking nothing else was printed."""
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    printed = json.loads(completed.stdout)
    assert list(printed) == ["systemMessage"]
    message = printed["systemMessage"]
    assert isinstance(message, str)
    return message


def test_a_prompt_during_a_work_block_goes_through_and_links_the_thread(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    assert completed.returncode == 0, completed.stderr
    # Plain text on standard output would be added to the model's context.
    assert completed.stdout == ""
    assert completed.stderr == ""
    assert heartbeat_threads(eval_account.log_directory, work_block) == [THREAD]


def test_a_prompt_with_no_work_block_is_refused_with_the_reason_on_standard_error(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    # Codex refuses a prompt on exit 2 only when standard error says why;
    # exit 2 with nothing on it lets the prompt through.
    assert completed.returncode == 2
    assert completed.stdout == ""
    message = completed.stderr
    assert message.index("Record work block") < message.index("goodall start")
    assert "hooks-off" in message
    # A refused prompt leaves no trace in Codex's thread, so unlike
    # Antigravity's refusal this one does not ask for a new conversation.
    assert "new conversation" not in message


def test_a_prompt_while_recording_is_paused_goes_through_silently(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_blocks.write_pause(
        eval_account.log_directory,
        "20261116T093000Z-ada-lovelace-0a1b2c3d",
        "research",
        datetime.now(UTC) - timedelta(days=2),
    )

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")


def test_a_prompt_in_mixed_account_mode_with_no_work_block_goes_through_silently(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")


def test_a_prompt_goes_through_with_a_notice_when_goodall_is_not_set_up(tmp_path: Path) -> None:
    # A goodall that is not set up or is broken never stops the person's
    # agents (goodall-kbl1).
    completed = run_hook(tmp_path / "no-settings-here", ["UserPromptSubmit"], prompt_input())

    assert "goodall onboard" in shown_notice(completed)


def test_unreadable_input_during_a_work_block_goes_through_with_a_notice_and_a_heartbeat(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], "not json")

    assert "Codex" in shown_notice(completed)
    assert heartbeat_threads(eval_account.log_directory, work_block) == [None]


def test_input_holding_an_integer_too_long_to_parse_goes_through_with_a_notice(tmp_path: Path) -> None:
    # Valid JSON, but Python's json raises ValueError on an integer of more
    # than 4,300 digits. A traceback would let the prompt through with no
    # notice, by the fail-open wrapper.
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], '{"x": ' + "9" * 5000 + "}")

    assert "Codex" in shown_notice(completed)
    assert heartbeat_threads(eval_account.log_directory, work_block) == [None]


def test_valid_input_with_no_thread_id_goes_through_with_a_notice_and_a_heartbeat(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    fields = json.loads(prompt_input())
    del fields["session_id"]

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], json.dumps(fields))

    assert "Codex" in shown_notice(completed)
    assert heartbeat_threads(eval_account.log_directory, work_block) == [None]


def test_a_prompt_goes_through_with_a_notice_when_local_settings_are_broken_without_quoting_them(
    tmp_path: Path,
) -> None:
    eval_account = make_eval_account(tmp_path)
    # A secret pasted by mistake, unquoted, so the file is not valid TOML.
    settings_file = eval_account.config_directory / "local-settings.toml"
    settings_file.write_text(settings_file.read_text() + "contributor_token = sk-ant-api03-pastedbymistake\n")

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    assert "goodall doctor" in shown_notice(completed)
    assert "pastedbymistake" not in completed.stdout


def test_a_prompt_goes_through_with_a_notice_when_the_log_directory_cannot_be_reached_without_naming_it(
    tmp_path: Path,
) -> None:
    eval_account = make_eval_account(tmp_path)
    start_work_block(eval_account.log_directory)
    # As when the external drive holding the log directory is unplugged.
    eval_account.log_directory.rename(tmp_path / "unplugged")

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    assert "log directory" in shown_notice(completed)
    assert str(eval_account.log_directory) not in completed.stdout


def test_unreadable_input_with_no_work_block_is_still_refused(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], "not json")

    assert completed.returncode == 2
    assert completed.stderr != ""


@pytest.mark.parametrize("event_name", ["SessionStart", "PostToolUse", "Stop", "SessionEnd"])
def test_other_events_leave_a_heartbeat_and_print_nothing(tmp_path: Path, event_name: str) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)

    completed = run_hook(eval_account.config_directory, [event_name], hook_input(event_name))

    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")
    assert heartbeat_threads(eval_account.log_directory, work_block) == [THREAD]


def test_other_events_with_no_work_block_write_nothing_and_never_refuse(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, ["Stop"], hook_input("Stop"))

    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")
    assert list(eval_account.log_directory.iterdir()) == []


def test_the_event_is_taken_from_the_input_when_the_command_names_none(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(eval_account.config_directory, [], prompt_input())

    assert completed.returncode == 2


def test_the_hooks_off_file_lets_every_prompt_through(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    (eval_account.config_directory / "hooks-off").touch()

    completed = run_hook(eval_account.config_directory, ["UserPromptSubmit"], prompt_input())

    assert (completed.returncode, completed.stdout, completed.stderr) == (0, "", "")

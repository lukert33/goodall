"""Tests for the hook commands goodall writes into Claude Code's, Antigravity's and Codex's settings.

Each command is run the way the app runs it, through a shell, with a stand-in
goodall program in tmp_path that does what a test needs: refuse, crash, hang
up early, or be missing altogether. What is checked is what the app acts on:
the exit code for Claude Code and Codex, the JSON printed for Antigravity.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from goodall.capture.hook_commands import (
    WATCHDOG_SECONDS,
    GoodallHookCommand,
    antigravity_hook_command,
    claude_code_hook_command,
    codex_hook_command,
    read_hook_command,
)

# The installed goodall, beside the interpreter running the tests.
GOODALL_COMMAND = str(Path(sys.executable).parent / "goodall")


def stand_in_goodall(folder: Path, body: str) -> Path:
    """A program named goodall in `folder` that runs the shell `body`, and notes that it ran."""
    program = folder / "bin" / "goodall"
    program.parent.mkdir(parents=True)
    program.write_text(f'#!/bin/sh\ntouch "{folder}/ran"\n{body}\n')
    program.chmod(0o755)
    return program


def run_as_the_app(
    command: str, config_directory: Path, standard_input: str = "{}"
) -> subprocess.CompletedProcess[str]:
    """Run one hook command through a shell, as Claude Code and Antigravity do."""
    environment = dict(os.environ)
    environment["GOODALL_CONFIG_DIR"] = str(config_directory)
    return subprocess.run(
        ["/bin/sh", "-c", command],
        input=standard_input,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )


def test_a_claude_code_hook_lets_the_prompt_through_when_goodall_is_missing(tmp_path: Path) -> None:
    missing_program = tmp_path / "removed" / "goodall"

    completed = run_as_the_app(claude_code_hook_command(str(missing_program), "UserPromptSubmit"), tmp_path)

    assert completed.returncode == 0
    assert completed.stdout == completed.stderr == ""


def test_an_antigravity_hook_lets_the_prompt_through_when_goodall_is_missing(tmp_path: Path) -> None:
    missing_program = tmp_path / "removed" / "goodall"

    completed = run_as_the_app(antigravity_hook_command(str(missing_program), "PreInvocation"), tmp_path)

    assert completed.returncode == 0
    assert json.loads(completed.stdout) == {}


@pytest.mark.parametrize("exit_code", [1, 3, 126, 127])
def test_a_claude_code_hook_turns_any_failure_but_a_refusal_into_success(tmp_path: Path, exit_code: int) -> None:
    program = stand_in_goodall(tmp_path, f"echo 'Traceback: broken install' >&2; exit {exit_code}")

    completed = run_as_the_app(claude_code_hook_command(str(program), "UserPromptSubmit"), tmp_path)

    assert completed.returncode == 0


def test_a_claude_code_hook_passes_on_goodalls_refusal_and_its_words(tmp_path: Path) -> None:
    program = stand_in_goodall(tmp_path, "echo 'Goodall is not recording.' >&2; exit 2")

    completed = run_as_the_app(claude_code_hook_command(str(program), "UserPromptSubmit"), tmp_path)

    assert completed.returncode == 2
    assert completed.stderr == "Goodall is not recording.\n"


def test_a_claude_code_hook_passes_on_what_goodall_prints_and_reads_and_its_arguments(tmp_path: Path) -> None:
    program = stand_in_goodall(tmp_path, 'cat > "$(dirname "$0")/input"; echo "$@"; exit 0')

    completed = run_as_the_app(
        claude_code_hook_command(str(program), "UserPromptSubmit"), tmp_path, standard_input='{"prompt": "hi"}'
    )

    assert completed.returncode == 0
    assert completed.stdout == "hook UserPromptSubmit\n"
    assert (program.parent / "input").read_text() == '{"prompt": "hi"}'


DASH = Path("/bin/dash")


@pytest.mark.skipif(not DASH.exists(), reason="dash is not installed here")
def test_goodall_reads_the_apps_input_when_the_hook_shell_is_dash(tmp_path: Path) -> None:
    # Linux's /bin/sh is dash, which gives a command started with `&` no
    # input at all unless its input comes from another descriptor.
    program = stand_in_goodall(tmp_path, 'cat > "$(dirname "$0")/input"; echo "{}"')
    claude_code = claude_code_hook_command(str(program), "UserPromptSubmit")
    antigravity = antigravity_hook_command(str(program), "PreInvocation")

    for command in [claude_code, antigravity]:
        under_dash = str(DASH) + command.removeprefix("/bin/sh")
        (program.parent / "input").unlink(missing_ok=True)
        completed = run_as_the_app(under_dash, tmp_path, standard_input='{"prompt": "hi"}')
        assert completed.returncode == 0
        assert (program.parent / "input").read_text() == '{"prompt": "hi"}'


def test_an_antigravity_hook_answers_with_an_empty_object_when_goodall_fails(tmp_path: Path) -> None:
    program = stand_in_goodall(tmp_path, "exit 1")

    completed = run_as_the_app(antigravity_hook_command(str(program), "PreInvocation"), tmp_path)

    assert completed.returncode == 0
    assert json.loads(completed.stdout) == {}


def test_an_antigravity_hook_passes_on_goodalls_answer(tmp_path: Path) -> None:
    program = stand_in_goodall(tmp_path, 'echo "{\\"terminationBehavior\\": \\"terminate\\"}"')

    completed = run_as_the_app(antigravity_hook_command(str(program), "PreInvocation"), tmp_path)

    assert json.loads(completed.stdout) == {"terminationBehavior": "terminate"}


def test_the_hooks_off_file_turns_every_hook_off_without_running_goodall(tmp_path: Path) -> None:
    program = stand_in_goodall(tmp_path, "exit 2")
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    (config_directory / "hooks-off").touch()

    claude_code = run_as_the_app(claude_code_hook_command(str(program), "UserPromptSubmit"), config_directory)
    antigravity = run_as_the_app(antigravity_hook_command(str(program), "PreInvocation"), config_directory)

    assert claude_code.returncode == 0
    assert json.loads(antigravity.stdout) == {}
    assert not (tmp_path / "ran").exists()


def test_a_program_path_with_spaces_and_quotes_survives_the_command(tmp_path: Path) -> None:
    folder = tmp_path / "Ada's goodall"
    folder.mkdir()
    program = stand_in_goodall(folder, "exit 2")

    completed = run_as_the_app(claude_code_hook_command(str(program), "UserPromptSubmit"), tmp_path)

    assert completed.returncode == 2


def test_the_real_goodall_still_refuses_a_prompt_through_the_command(tmp_path: Path) -> None:
    # Goodall not set up would let the prompt through, so set it up with no
    # work block active, the one case the gate is closed.
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )

    completed = run_as_the_app(claude_code_hook_command(GOODALL_COMMAND, "UserPromptSubmit"), config_directory)

    assert completed.returncode == 2
    assert completed.stderr.startswith("Goodall is not recording, so this prompt was not sent.")


def test_a_codex_hook_lets_the_prompt_through_when_goodall_is_missing(tmp_path: Path) -> None:
    missing_program = tmp_path / "removed" / "goodall"

    completed = run_as_the_app(codex_hook_command(str(missing_program), "UserPromptSubmit"), tmp_path)

    assert completed.returncode == 0
    assert completed.stdout == completed.stderr == ""


def test_the_real_goodall_refuses_a_codex_prompt_through_the_command(tmp_path: Path) -> None:
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )

    completed = run_as_the_app(codex_hook_command(GOODALL_COMMAND, "UserPromptSubmit"), config_directory)

    # Codex refuses only on exit 2 with words on standard error.
    assert completed.returncode == 2
    assert completed.stderr.startswith("Goodall is not recording, so this prompt was not sent.")


def test_each_command_goodall_writes_is_read_back_as_fail_open() -> None:
    claude_code = read_hook_command(claude_code_hook_command("/usr/local/goodall/bin/goodall", "Stop"))
    antigravity = read_hook_command(antigravity_hook_command("/usr/local/goodall/bin/goodall", "Stop"))

    assert claude_code == GoodallHookCommand("/usr/local/goodall/bin/goodall", "Stop", False, True)
    assert antigravity == GoodallHookCommand("/usr/local/goodall/bin/goodall", "Stop", True, True)
    codex = read_hook_command(codex_hook_command("/usr/local/goodall/bin/goodall", "Stop"))
    assert codex == GoodallHookCommand("/usr/local/goodall/bin/goodall", "Stop", False, True, for_codex=True)


def test_an_older_bare_command_is_read_back_as_not_fail_open() -> None:
    assert read_hook_command("/Users/ada/.local/bin/goodall hook Stop") == GoodallHookCommand(
        "/Users/ada/.local/bin/goodall", "Stop", False, False
    )
    assert read_hook_command("goodall hook antigravity PreInvocation") == GoodallHookCommand(
        "goodall", "PreInvocation", True, False
    )


def test_a_wrapped_command_with_a_script_goodall_did_not_write_is_not_fail_open() -> None:
    command = "/bin/sh -c 'exec \"$@\"' goodall-hook /usr/local/goodall/bin/goodall hook Stop"

    assert read_hook_command(command) == GoodallHookCommand("/usr/local/goodall/bin/goodall", "Stop", False, False)


@pytest.mark.parametrize(
    "command",
    [
        "",
        "echo hi",
        "/usr/bin/other hook Stop",
        "goodall status",
        "goodall hook a b",
        "goodall hook codex",
        "goodall hook codex Stop extra",
        "/bin/sh -c 'echo' x y",
        "'",
    ],
)
def test_anything_else_is_not_a_goodall_hook_command(command: str) -> None:
    assert read_hook_command(command) is None


def test_a_goodall_that_hangs_is_stopped_and_the_prompt_goes_through(tmp_path: Path) -> None:
    # One process that hangs, as goodall is: the hook path starts no programs.
    program = stand_in_goodall(tmp_path, "exec sleep 60")

    started = time.monotonic()
    claude_code = run_as_the_app(claude_code_hook_command(str(program), "UserPromptSubmit"), tmp_path)
    antigravity = run_as_the_app(antigravity_hook_command(str(program), "PreInvocation"), tmp_path)
    took = time.monotonic() - started

    assert claude_code.returncode == 0
    assert json.loads(antigravity.stdout) == {}
    # Two hooks, each stopped by the watchdog; well inside either app's timeout.
    assert took < 2 * WATCHDOG_SECONDS + 4


def test_an_antigravity_hook_never_prints_half_an_answer_when_goodall_fails_part_way(tmp_path: Path) -> None:
    program = stand_in_goodall(tmp_path, 'printf "{\\"injectSteps\\": ["; exit 1')

    completed = run_as_the_app(antigravity_hook_command(str(program), "PreInvocation"), tmp_path)

    assert json.loads(completed.stdout) == {}

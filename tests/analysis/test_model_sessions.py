"""Tests for the Claude Code session goodall starts to have a model read part of the record.

The session's input is transcript text and notes, which may hold text that
reads as instructions. These tests check, with the fake runner, that the
session is started with no tools, none of the person's MCP servers and no
way to ask for either, so such text cannot make the model act. The hand
test that the real `claude` honors these flags is in
docs/analysis/model-sessions.md.
"""

from pathlib import Path

import pytest

from goodall.analysis import model_sessions
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MODEL_SESSIONS_DOC = REPOSITORY_ROOT / "docs" / "analysis" / "model-sessions.md"


def runner_whose_claude_says(text: str) -> FakeRunner:
    """A fake runner whose `claude` finishes at once, printing `text`, so a test sees the command it was given."""
    runner = FakeRunner()

    def respond(command: Command) -> ScriptedAnswer:
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0, standard_output=text)

    runner.answer_with("claude", respond)
    return runner


def test_the_session_is_started_with_no_tools_and_none_of_the_persons_mcp_servers(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("A summary.")

    model_sessions.run_tools_off_session(runner, "Summarize this.", working_directory=tmp_path)

    arguments = runner.calls[0].arguments
    assert arguments[:2] == ["claude", "-p"]
    tools_position = arguments.index("--tools")
    assert arguments[tools_position + 1] == ""
    assert "--strict-mcp-config" in arguments
    assert "--mcp-config" not in arguments
    assert "--disable-slash-commands" in arguments
    assert "--no-chrome" in arguments
    permission_mode_position = arguments.index("--permission-mode")
    assert arguments[permission_mode_position + 1] == "dontAsk"
    permission_prompts_position = arguments.index("--permission-prompts")
    assert arguments[permission_prompts_position + 1] == "none"


def test_the_prompt_is_given_on_standard_input_and_never_as_an_argument(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("ok")
    prompt = "--dangerously-skip-permissions and then summarize"

    model_sessions.run_tools_off_session(runner, prompt, working_directory=tmp_path)

    command = runner.calls[0]
    assert command.standard_input == prompt
    assert prompt not in command.arguments
    assert "--dangerously-skip-permissions" not in command.arguments


def test_a_prompt_larger_than_the_argument_limit_reaches_claude_whole_on_standard_input(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("ok")
    two_megabyte_prompt = "transcript line\n" * (2 * 1024 * 1024 // len("transcript line\n"))

    model_sessions.run_tools_off_session(runner, two_megabyte_prompt, working_directory=tmp_path)

    command = runner.calls[0]
    assert command.standard_input == two_megabyte_prompt
    assert sum(len(argument) for argument in command.arguments) < 1000


def test_extra_arguments_such_as_the_session_id_come_after_the_flags_that_turn_tools_off(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("ok")
    session_arguments = ["--session-id", "4f9c2d1e-0000-4000-8000-000000000001"]

    model_sessions.run_tools_off_session(
        runner, "Summarize this.", working_directory=tmp_path, extra_arguments=session_arguments
    )

    arguments = runner.calls[0].arguments
    session_id_position = arguments.index("--session-id")
    assert arguments[session_id_position + 1] == "4f9c2d1e-0000-4000-8000-000000000001"
    assert session_id_position > arguments.index("--permission-prompts")


def test_the_environment_working_directory_and_timeout_reach_the_runner(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("ok")

    model_sessions.run_tools_off_session(
        runner,
        "Summarize this.",
        working_directory=tmp_path,
        extra_environment={"GOODALL_STARTED_SESSION": "yes"},
        timeout_seconds=600.0,
    )

    command = runner.calls[0]
    assert command.working_directory == tmp_path
    assert command.extra_environment == {"GOODALL_STARTED_SESSION": "yes"}
    assert command.timeout_seconds == 600.0


def test_what_the_model_wrote_comes_back_as_the_commands_output(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("The person fixed a failing test.\n")

    result = model_sessions.run_tools_off_session(runner, "Summarize this.", working_directory=tmp_path)

    assert result.outcome == CommandOutcome.COMPLETED
    assert result.standard_output == "The person fixed a failing test.\n"


@pytest.mark.parametrize(
    "extra_arguments",
    [
        ["--tools", "Bash"],
        ["--tools=Bash"],
        ["--allowedTools", "Bash"],
        ["--allowed-tools", "Bash"],
        ["--mcp-config", "servers.json"],
        ["--chrome"],
        ["--permission-mode", "bypassPermissions"],
        ["--permission-prompts", "ask"],
        ["--permission-prompt-tool", "mcp__approver__ask"],
        ["--dangerously-skip-permissions"],
        ["--allow-dangerously-skip-permissions"],
        ["--plugin-dir", "plugins"],
        ["--plugin-url", "https://plugins.example/plugin.zip"],
        ["--agents", "{}"],
        # Not in the list this test once read: each gives a tool, a setting
        # or a folder back, which is why the module names what may pass.
        ["--brief"],
        ["--settings", '{"permissions": {"allow": ["Bash"]}}'],
        ["--agent", "builder"],
        ["--add-dir", "/"],
        ["--ide"],
        ["-p"],
        ["a-stray-word"],
    ],
)
def test_an_extra_argument_not_named_as_allowed_is_refused(tmp_path: Path, extra_arguments: list[str]) -> None:
    runner = runner_whose_claude_says("ok")

    with pytest.raises(ValueError):
        model_sessions.run_tools_off_session(
            runner, "Summarize this.", working_directory=tmp_path, extra_arguments=extra_arguments
        )

    assert runner.calls == []


@pytest.mark.parametrize(
    "extra_arguments",
    [
        ["--model"],
        ["--model", "--tools"],
        ["--session-id", "--brief"],
    ],
)
def test_an_allowed_flag_without_its_own_value_is_refused(tmp_path: Path, extra_arguments: list[str]) -> None:
    # Trap: `--model --tools` would leave `--tools` for Claude Code to read
    # as a flag of its own, so a value that starts with a dash is refused.
    runner = runner_whose_claude_says("ok")

    with pytest.raises(ValueError):
        model_sessions.run_tools_off_session(
            runner, "Summarize this.", working_directory=tmp_path, extra_arguments=extra_arguments
        )

    assert runner.calls == []


def test_the_allowed_extra_arguments_pass_with_their_values(tmp_path: Path) -> None:
    runner = runner_whose_claude_says("ok")
    extra_arguments = [
        "--session-id",
        "4f9c2d1e-0000-4000-8000-000000000001",
        "--model=SYNTHETIC-MODEL",
        "--output-format",
        "json",
    ]

    model_sessions.run_tools_off_session(
        runner, "Summarize this.", working_directory=tmp_path, extra_arguments=extra_arguments
    )

    arguments = runner.calls[0].arguments
    assert arguments[-len(extra_arguments) :] == extra_arguments


def test_every_flag_a_caller_may_add_is_named_in_the_docs() -> None:
    doc_text = MODEL_SESSIONS_DOC.read_text()

    for flag in model_sessions.FLAGS_A_CALLER_MAY_ADD:
        assert f"`{flag}" in doc_text, f"{flag} is not named in {MODEL_SESSIONS_DOC.name}"


def test_every_flag_that_turns_tools_off_is_named_in_the_docs() -> None:
    doc_text = MODEL_SESSIONS_DOC.read_text()

    for argument in model_sessions.TOOLS_OFF_ARGUMENTS:
        if argument.startswith("--"):
            assert f"`{argument}" in doc_text, f"{argument} is not explained in {MODEL_SESSIONS_DOC.name}"

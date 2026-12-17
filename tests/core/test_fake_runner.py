"""Tests for the fake runner (goodall.core.fake_runner) that every other test hands to goodall.

The fake is what keeps tests away from the real world, so its promises are
tested on their own: a command it was not told about fails the test and
names the command, scripted answers come back as results, every call is
recorded, and git runs for real.
"""

from pathlib import Path

import pytest

from goodall.core.fake_runner import FakeBackgroundPrograms, FakeRunner, PretendProgram, ScriptedAnswer
from goodall.core.runner import BackgroundOutcome, BackgroundState, BackgroundStop, Command, CommandOutcome, OutputMode


def test_a_command_the_fake_was_not_told_about_fails_the_test_and_names_the_command() -> None:
    runner = FakeRunner()

    with pytest.raises(AssertionError, match="`op item get 'API key'`"):
        runner.run(Command(["op", "item", "get", "API key"]))


def test_a_scripted_answer_comes_back_as_a_result_and_every_call_is_recorded() -> None:
    runner = FakeRunner()
    runner.answer(["gh", "auth", "status"], exit_code=1, standard_error="You are not logged in\n")
    command = Command(["gh", "auth", "status"])

    first_result = runner.run(command)
    second_result = runner.run(command)

    assert first_result.exit_code == 1
    assert first_result.problem == "`gh auth status` exited with code 1: You are not logged in"
    assert second_result == first_result
    assert runner.calls == [command, command]


def test_a_command_whose_output_is_discarded_gets_none_of_the_scripted_output() -> None:
    # The fake keeps the real runner's promise, so a test cannot pass only
    # because the fake handed goodall output the real runner would discard.
    runner = FakeRunner()
    runner.answer(["op", "read", "op://Eval/item/credential"], standard_output="pretend-secret-value\n")

    result = runner.run(Command(["op", "read", "op://Eval/item/credential"], output=OutputMode.DISCARD))

    assert result.succeeded
    assert result.standard_output == ""


def test_a_handed_over_command_gets_none_of_the_scripted_output_but_keeps_its_exit_code() -> None:
    # What a program prints to a terminal handed over to it goes to the
    # person, never to goodall, as with the real runner.
    runner = FakeRunner()
    runner.answer(["/usr/bin/sudo", "true"], exit_code=1, standard_output="Password:", standard_error="Sorry")

    result = runner.run(Command(["/usr/bin/sudo", "true"], output=OutputMode.HAND_OVER))

    assert result.exit_code == 1
    assert result.standard_output == ""
    assert result.standard_error == ""
    assert runner.calls[0].output == OutputMode.HAND_OVER


def test_a_command_can_be_scripted_as_missing_or_as_never_finishing() -> None:
    runner = FakeRunner()
    runner.answer_not_found(["gh", "--version"])
    runner.answer_timed_out(["/usr/bin/id", "-Gn"])

    not_found = runner.run(Command(["gh", "--version"]))
    timed_out = runner.run(Command(["/usr/bin/id", "-Gn"], timeout_seconds=3))

    assert not_found.outcome == CommandOutcome.NOT_FOUND
    assert not_found.problem == "`gh` was not found"
    # Reported at once, as the real runner would after the command's own timeout.
    assert timed_out.outcome == CommandOutcome.TIMED_OUT
    assert timed_out.problem == "`/usr/bin/id -Gn` timed out after 3 seconds"


def test_git_runs_for_real_so_tests_verify_gits_actual_behavior(tmp_path: Path) -> None:
    runner = FakeRunner()

    result = runner.run(Command(["git", "init", "--quiet"], working_directory=tmp_path))

    assert result.succeeded
    assert (tmp_path / ".git").is_dir()
    assert runner.calls == [Command(["git", "init", "--quiet"], working_directory=tmp_path)]


def test_only_the_programs_a_test_lists_are_installed() -> None:
    runner = FakeRunner(installed_programs=["git", "gh"])

    gh_location = runner.find_program("gh")
    git_location = runner.find_program("git")

    assert gh_location is not None
    assert runner.find_program("op") is None
    # git is real, so it is found where it really is.
    assert git_location is not None
    assert git_location.is_file()


# ---------------------------------------------------------------------------
# Background programs
# ---------------------------------------------------------------------------


def test_a_background_program_the_fake_was_not_told_about_fails_the_test_and_names_it() -> None:
    runner = FakeRunner()

    with pytest.raises(AssertionError, match="`receiver --port 4318`"):
        runner.start_background(Command(["receiver", "--port", "4318"]))


def test_a_simulated_background_program_is_found_again_by_a_later_commands_runner() -> None:
    # Each goodall command gets a runner of its own, so the simulated
    # programs live in a registry the test hands to every one of them.
    background = FakeBackgroundPrograms()
    starting_runner = FakeRunner(background=background)
    pretend = PretendProgram(ready_line='{"port": 4318}')
    # Scripted by the start of its arguments, since the rest (a folder
    # named after a work block, say) is not known in advance.
    starting_runner.answer_background(["receiver"], lambda: pretend)

    start = starting_runner.start_background(Command(["receiver", "/logs/telemetry/one", "--port", "0"]))

    assert start.outcome == BackgroundOutcome.STARTED
    assert start.ready_line == '{"port": 4318}'
    assert start.program is not None
    assert start.program.arguments == ("receiver", "/logs/telemetry/one", "--port", "0")
    assert starting_runner.calls == [Command(["receiver", "/logs/telemetry/one", "--port", "0"])]
    later_runner = FakeRunner(background=background)
    assert later_runner.check_background(start.program) == BackgroundState.RUNNING
    assert later_runner.stop_background(start.program) == BackgroundStop.STOPPED
    assert not pretend.is_running()
    assert later_runner.check_background(start.program) == BackgroundState.ENDED
    assert later_runner.stop_background(start.program) == BackgroundStop.ALREADY_ENDED


def test_a_simulated_background_program_can_end_by_itself_or_never_come_up() -> None:
    runner = FakeRunner()
    pretend = PretendProgram(ready_line="ready")
    runner.answer_background(["receiver"], lambda: pretend)
    runner.answer_background(["broken"], lambda: PretendProgram(exit_code=1, standard_error="port in use\n"))

    start = runner.start_background(Command(["receiver"]))
    assert start.program is not None
    pretend.end()
    broken = runner.start_background(Command(["broken"]))

    assert runner.check_background(start.program) == BackgroundState.ENDED
    assert broken.outcome == BackgroundOutcome.EXITED
    assert broken.program is None
    assert broken.problem == "`broken` exited with code 1: port in use"


def test_a_whole_program_can_be_scripted_with_a_function_that_may_write_the_file_the_command_names(
    tmp_path: Path,
) -> None:
    output_file = tmp_path / "answer.json"

    def pretend_curl(command: Command) -> ScriptedAnswer:
        output_file.write_bytes(b"[]")
        return ScriptedAnswer(CommandOutcome.COMPLETED, exit_code=0, standard_output="not kept\n")

    runner = FakeRunner()
    runner.answer_with("curl", pretend_curl)
    # An answer scripted for the exact arguments still wins.
    runner.answer(["curl", "--version"], standard_output="curl 8\n")

    written = runner.run(Command(["curl", "--output", str(output_file), "http://127.0.0.1:1/"], OutputMode.DISCARD))
    exact = runner.run(Command(["curl", "--version"]))

    assert output_file.read_bytes() == b"[]"
    # The fake keeps the real runner's promise: discarded output never comes back.
    assert (written.succeeded, written.standard_output) == (True, "")
    assert exact.standard_output == "curl 8\n"
    assert len(runner.calls) == 2
    with pytest.raises(AssertionError, match="did not script"):
        runner.run(Command(["gh", "auth", "status"]))


def test_the_fake_runner_records_the_standard_input_a_command_was_given() -> None:
    fake_runner = FakeRunner()
    fake_runner.answer(["model", "-p"], standard_output="ok")

    fake_runner.run(Command(["model", "-p"], standard_input="a long prompt"))

    assert fake_runner.calls[0].standard_input == "a long prompt"

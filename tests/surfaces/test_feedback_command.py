"""Outside-in tests for `goodall feedback`: GitHub's new-issue page, opened in the browser.

The fake runner stands in for `open`, so no real browser starts. The address is
kept in browser history and server logs, so these tests hold that it names
the project's form chooser and carries nothing from the person's record.
"""

import io
import json

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal

NEW_ISSUE_ADDRESS = "https://github.com/lukert33/goodall/issues/new/choose"


def run_feedback(runner: FakeRunner, arguments: list[str]) -> tuple[int, str, str]:
    output = io.StringIO()
    errors = io.StringIO()
    exit_code = cli.main(["feedback", *arguments], terminal=Terminal(output, errors, io.StringIO()), runner=runner)
    return exit_code, output.getvalue(), errors.getvalue()


def test_feedback_opens_the_new_issue_page_and_says_nothing_was_attached() -> None:
    runner = FakeRunner()
    runner.answer(["open", NEW_ISSUE_ADDRESS])
    exit_code, output, _errors = run_feedback(runner, [])
    assert exit_code == exit_codes.SUCCESS
    assert [call.arguments for call in runner.calls] == [["open", NEW_ISSUE_ADDRESS]]
    assert "Nothing from your record was attached" in output
    assert NEW_ISSUE_ADDRESS in output


def test_feedback_address_has_no_query_and_no_path_from_the_person() -> None:
    runner = FakeRunner()
    runner.answer(["open", NEW_ISSUE_ADDRESS])
    run_feedback(runner, [])
    address = runner.calls[0].arguments[1]
    assert "?" not in address
    assert "#" not in address
    assert "/Users/" not in address


def test_feedback_json_gives_the_address_and_that_it_opened() -> None:
    runner = FakeRunner()
    runner.answer(["open", NEW_ISSUE_ADDRESS])
    exit_code, output, _errors = run_feedback(runner, ["--json"])
    assert exit_code == exit_codes.SUCCESS
    assert json.loads(output) == {"url": NEW_ISSUE_ADDRESS, "opened": True}


def test_feedback_that_cannot_open_the_page_exits_1_and_gives_the_address() -> None:
    runner = FakeRunner()
    runner.answer_not_found(["open", NEW_ISSUE_ADDRESS])
    exit_code, output, errors = run_feedback(runner, [])
    assert exit_code == exit_codes.ERROR
    assert NEW_ISSUE_ADDRESS in errors
    assert output == ""


def test_feedback_json_when_the_page_cannot_open_says_so_and_exits_1() -> None:
    runner = FakeRunner()
    runner.answer_not_found(["open", NEW_ISSUE_ADDRESS])
    exit_code, output, _errors = run_feedback(runner, ["--json"])
    assert exit_code == exit_codes.ERROR
    document = json.loads(output)
    assert document["opened"] is False
    assert document["url"] == NEW_ISSUE_ADDRESS
    assert document["failures"][0]["kind"] == "feedback_page_not_opened"

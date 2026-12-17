"""Tests of `goodall insights`, driven the way an agent runs it: the words of approved sessions for chosen days.

The history is the synthetic one in tests/claude_code_history.py, inside
`tmp_path`, with HOME, CLAUDE_CONFIG_DIR and CODEX_HOME pointed there and
local time set to UTC. The approval page is replaced by a fake person
(`PersonOnThePage`) who answers as each test says, so no browser opens
and nothing waits: the page's own tests are tests/surfaces/test_insights_approval_page.py.

Every agent app's mark is taken out of the environment first, because
these tests may themselves run inside Claude Code or Codex.
"""

import io
import json
import os
import stat
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from antigravity_history import MADE_UP_CONTENT, write_antigravity_conversation
from claude_code_history import (
    RecordWriter,
    SyntheticHistory,
    encoded_project_folder_name,
    set_up_goodall,
    write_synthetic_history,
)
from goodall.analysis import insights_command
from goodall.capture.work_blocks import WorkBlockFiles
from goodall.command_line.cli import main
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal
from goodall.export import sessions_given
from goodall.surfaces import insights_approval_page
from goodall.surfaces.insights_approval_page import ApprovalAnswer, ApprovalRequest

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
WHOLE_HISTORY = ["--since", "2026-11-29", "--until", "2026-12-07"]

# Made-up words in the synthetic history: prompts and replies, which are given...
PROMPT_ON_NOVEMBER_30 = "Please add a greeting function to the example module."
PROMPT_ON_DECEMBER_1 = "Write a long example essay."
REPLY_ON_NOVEMBER_30 = "I added the greeting function."
LIBRARY_PROMPT = "Please list the example files."
# ...and a tool's input and output, which never are.
TOOL_TEXTS = ("config.yml", "The example file was updated.", "example.txt")

AGENT_MARKS = (
    "CLAUDECODE",
    "CLAUDE_CODE_SESSION_ID",
    "CODEX_THREAD_ID",
    "CODEX_SESSION_ID",
    "CODEX_SANDBOX",
    "ANTIGRAVITY_AGENT",
    "ANTIGRAVITY_TRAJECTORY_ID",
)


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SyntheticHistory]:
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    written = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(written.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(written.claude_config_folder))
    monkeypatch.setenv("CODEX_HOME", str(written.codex_home))
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(written.home / "goodall-config"))
    for mark in AGENT_MARKS:
        monkeypatch.delenv(mark, raising=False)
    yield written
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def log_directory(history: SyntheticHistory) -> Path:
    """An eval set up on this account: local settings naming a log directory."""
    return set_up_goodall(history.home)


class PersonOnThePage:
    """Stands in for insights_approval_page.ask: keeps each request, and answers as told.

    `answer` is "approve" (everything stays ticked), "cancel", "no answer",
    "not opened", "stopped" (Control-C), or a function from the request to an answer.
    """

    def __init__(self, answer: Any = "approve") -> None:
        self.answer = answer
        self.requests: list[ApprovalRequest] = []

    def ask(self, terminal: Terminal, runner: object, request: ApprovalRequest, wait_minutes: int) -> ApprovalAnswer:
        self.requests.append(request)
        if callable(self.answer):
            answered: ApprovalAnswer = self.answer(request)
            return answered
        if self.answer == "cancel":
            return ApprovalAnswer("cancelled", (), ())
        if self.answer == "no answer":
            return insights_approval_page.NO_ANSWER
        if self.answer == "not opened":
            return insights_approval_page.PAGE_NOT_OPENED
        if self.answer == "stopped":
            return insights_approval_page.STOPPED
        sources = tuple(app.source for app in request.apps)
        folders = tuple(project.folder for project in request.projects)
        return ApprovalAnswer("approved", sources, folders)


@pytest.fixture
def person(monkeypatch: pytest.MonkeyPatch) -> PersonOnThePage:
    on_the_page = PersonOnThePage()
    monkeypatch.setattr(insights_approval_page, "ask", on_the_page.ask)
    return on_the_page


def run_insights(arguments: list[str]) -> tuple[int, str, str]:
    """Run goodall insights; return its exit code, its standard output, and everything it said on both streams."""
    output = io.StringIO()
    errors = io.StringIO()
    exit_code = main(
        ["insights", *arguments], terminal=Terminal(output, errors), runner=FakeRunner(), clock=lambda: NOW
    )
    return exit_code, output.getvalue(), output.getvalue() + errors.getvalue()


def given_record(log_directory: Path) -> list[tuple[str, str]]:
    given = []
    for session in sessions_given.read_sessions_given(log_directory).sessions:
        given.append((session.app_family, session.session_id))
    return given


# From end to end


def test_approved_words_are_given_with_tool_calls_named_and_their_input_and_output_left_out(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    exit_code, output, errors = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS, errors
    assert PROMPT_ON_NOVEMBER_30 in output
    assert REPLY_ON_NOVEMBER_30 in output
    assert LIBRARY_PROMPT in output
    assert "Tool call" in output and "Edit" in output
    assert "which the person approved on goodall's page" in output
    assert output.startswith("Transcripts of ")
    assert "ran over these transcripts first" in output
    for tool_text in TOOL_TEXTS:
        assert tool_text not in output
    assert len(person.requests) == 1


def test_the_page_is_asked_about_the_days_apps_and_projects_found(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    run_insights(WHOLE_HISTORY)

    request = person.requests[0]
    assert request.first_day.isoformat() == "2026-11-29"
    assert request.last_day.isoformat() == "2026-12-07"
    assert request.asking_app_name is None
    assert [app.source for app in request.apps] == ["claude"]
    assert [project.folder for project in request.projects] == ["~/work/example-app", "~/work/example-library"]
    assert [project.sessions for project in request.projects] == [4, 1]


def test_each_session_given_is_recorded_in_the_log_directory_and_no_other(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    run_insights(WHOLE_HISTORY)

    recorded = given_record(log_directory)
    assert ("claude", history.sessions["main_checkout"].id) in recorded
    assert ("claude", history.sessions["second_repository"].id) in recorded
    # Not in a repository, so never on the page, so never given.
    assert ("claude", history.sessions["plain_folder"].id) not in recorded


def test_only_turns_inside_the_chosen_days_are_given(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    exit_code, output, _ = run_insights(["--since", "2026-12-01", "--until", "2026-12-01"])

    assert exit_code == exit_codes.SUCCESS
    assert PROMPT_ON_DECEMBER_1 in output
    assert PROMPT_ON_NOVEMBER_30 not in output


def test_an_unticked_project_and_an_unticked_app_are_left_out(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    person.answer = lambda request: ApprovalAnswer("approved", ("claude",), ("~/work/example-library",))

    _, output, _ = run_insights(WHOLE_HISTORY)

    assert LIBRARY_PROMPT in output
    assert PROMPT_ON_NOVEMBER_30 not in output
    assert ("claude", history.sessions["main_checkout"].id) not in given_record(log_directory)


def test_the_words_are_redacted_by_the_shared_policy(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    write_claude_session(history, "Write to ada@example.com about the garden.")

    _, output, _ = run_insights(WHOLE_HISTORY)

    assert "ada@example.com" not in output
    assert "[EMAIL_1]" in output
    assert str(history.home) not in output


def test_the_person_s_term_list_is_used_when_the_record_repo_has_one(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    record_repo = history.home / "records"
    record_repo.mkdir()
    (record_repo / "redaction-terms.txt").write_text("greeting function\n", encoding="utf-8")

    _, output, _ = run_insights(WHOLE_HISTORY)

    assert "greeting function" not in output
    assert "[TERM_1]" in output


def test_as_json_the_document_holds_the_words_in_the_promised_shape(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    exit_code, output, _ = run_insights([*WHOLE_HISTORY, "--json"])

    assert exit_code == exit_codes.SUCCESS
    document = json.loads(output)
    assert document["insights_version"] == 1
    assert document["outcome"] == "given"
    assert document["first_day"] == "2026-11-29"
    assert document["asking_app"] is None
    session = document["sessions"][0]
    assert set(session) == {"app_family", "session_id", "project", "turns"}
    texts = []
    for given in document["sessions"]:
        for turn in given["turns"]:
            texts.append(turn["text"])
    assert PROMPT_ON_NOVEMBER_30 in texts


def test_goodall_report_json_is_the_same_before_and_after_insights(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    def report() -> str:
        output = io.StringIO()
        main(["report", *WHOLE_HISTORY, "--json"], terminal=Terminal(output, io.StringIO()), runner=FakeRunner())
        return output.getvalue()

    before = report()
    run_insights(WHOLE_HISTORY)

    assert report() == before
    assert PROMPT_ON_NOVEMBER_30 not in before


# Who asked


def test_claude_code_running_it_is_named_on_the_page_its_own_session_is_left_out_and_nothing_refuses(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage, monkeypatch: pytest.MonkeyPatch
) -> None:
    asking_session = history.sessions["second_repository"].id
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", asking_session)

    exit_code, output, _ = run_insights([*WHOLE_HISTORY, "--json"])

    assert exit_code == exit_codes.SUCCESS
    assert person.requests[0].asking_app_name == "Claude Code"
    assert json.loads(output)["asking_app"] == "Claude Code"
    assert ("claude", asking_session) not in given_record(log_directory)
    assert ["~/work/example-app"] == [project.folder for project in person.requests[0].projects]


# The size limit


def test_an_unnamed_agent_gets_at_most_eight_thousand_bytes_and_is_told_what_was_cut(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    write_claude_session(history, "A long made-up prompt about the garden. " * 400)

    exit_code, output, _ = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS
    assert len(output.encode("utf-8")) <= 8000
    assert "Cut to fit" in output
    assert "so it provided the newest turns and left out older ones" in output
    assert "ask again for fewer days" in output


def test_claude_code_gets_up_to_twenty_five_thousand_characters(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_claude_session(history, "A long made-up prompt about the garden. " * 400)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", history.sessions["plain_folder"].id)

    _, output, _ = run_insights(WHOLE_HISTORY)

    assert 8000 < len(output) <= 25000
    assert "Cut to fit" not in output


# Antigravity


def test_antigravity_is_given_when_every_project_stays_ticked(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 15, 0, tzinfo=UTC)])

    _, output, _ = run_insights(WHOLE_HISTORY)

    request = person.requests[0]
    assert [app.source for app in request.apps] == ["claude", "antigravity"]
    assert MADE_UP_CONTENT in output


def test_only_antigravity_in_the_days_is_refused_before_the_page(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 20, 15, 0, tzinfo=UTC)])

    exit_code, _, output = run_insights(["--since", "2026-12-20", "--until", "2026-12-20"])

    assert exit_code == exit_codes.ERROR
    assert person.requests == []
    assert "Antigravity" in output
    assert MADE_UP_CONTENT not in output


# What stops it, each before any words are given


def test_both_days_are_needed(history: SyntheticHistory, log_directory: Path, person: PersonOnThePage) -> None:
    exit_code, _, output = run_insights(["--since", "2026-12-01"])

    assert exit_code == exit_codes.USAGE_ERROR
    assert "--until" in output
    assert person.requests == []


def test_with_no_eval_set_up_it_refuses_and_says_to_onboard(history: SyntheticHistory, person: PersonOnThePage) -> None:
    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.ERROR
    assert "goodall onboard" in output
    assert person.requests == []


@pytest.mark.parametrize("marker_text", ["", "not a work block record"])
def test_a_work_block_marker_even_a_damaged_one_refuses(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage, marker_text: str
) -> None:
    marker = WorkBlockFiles(log_directory).marker
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(marker_text, encoding="utf-8")

    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.ERROR
    assert "goodall pause" in output
    assert person.requests == []
    assert PROMPT_ON_NOVEMBER_30 not in output


def test_an_agent_app_folder_that_cannot_be_listed_means_a_sandbox_and_refuses(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    os.chmod(history.projects_folder, 0)
    try:
        exit_code, _, output = run_insights(WHOLE_HISTORY)
    finally:
        os.chmod(history.projects_folder, stat.S_IRWXU)

    assert exit_code == exit_codes.ERROR
    assert "sandbox" in output
    assert person.requests == []


def test_a_log_directory_that_cannot_be_written_refuses_before_the_page(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    os.chmod(log_directory, stat.S_IRUSR | stat.S_IXUSR)
    try:
        exit_code, _, output = run_insights(WHOLE_HISTORY)
    finally:
        os.chmod(log_directory, stat.S_IRWXU)

    assert exit_code == exit_codes.ERROR
    assert "sandbox" in output
    assert person.requests == []


def test_an_agent_app_that_is_not_installed_is_passed_over_quietly(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    assert not (history.home / ".gemini").exists()

    exit_code, _, _ = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS


def test_a_page_that_could_not_open_gives_nothing_and_says_to_run_outside_the_sandbox(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    person.answer = "not opened"

    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.ERROR
    assert "sandbox" in output
    assert PROMPT_ON_NOVEMBER_30 not in output
    assert given_record(log_directory) == []


def test_cancel_gives_nothing_records_nothing_and_is_not_an_error(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    person.answer = "cancel"

    exit_code, output, _ = run_insights([*WHOLE_HISTORY, "--json"])

    assert exit_code == exit_codes.SUCCESS
    document = json.loads(output)
    assert document["outcome"] == "cancelled"
    assert "sessions" not in document
    assert given_record(log_directory) == []


def test_no_answer_in_time_gives_nothing_and_says_to_ask_again(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    person.answer = "no answer"

    exit_code, _, output = run_insights([*WHOLE_HISTORY, "--wait-minutes", "5"])

    assert exit_code == exit_codes.ERROR
    assert "5 minutes" in output
    assert PROMPT_ON_NOVEMBER_30 not in output


def test_a_work_block_started_while_the_page_waited_gives_nothing_after_approve(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    """ADR 0048: no words while a work block runs, and the page can wait an hour for an answer."""

    def start_a_work_block_then_approve(request: ApprovalRequest) -> ApprovalAnswer:
        marker = WorkBlockFiles(log_directory).marker
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("", encoding="utf-8")
        sources = tuple(app.source for app in request.apps)
        folders = tuple(project.folder for project in request.projects)
        return ApprovalAnswer("approved", sources, folders)

    person.answer = start_a_work_block_then_approve

    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.ERROR
    assert "goodall pause" in output
    assert PROMPT_ON_NOVEMBER_30 not in output
    assert given_record(log_directory) == []


def test_control_c_on_the_page_says_it_was_stopped_and_nothing_was_given(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    person.answer = "stopped"

    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert "stopped" in output
    assert "No transcript was provided" in " ".join(output.split())
    assert "minutes" not in output
    assert exit_code == exit_codes.SUCCESS
    assert given_record(log_directory) == []


def test_no_session_in_the_days_opens_no_page_and_is_not_an_error(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    exit_code, output, _ = run_insights(["--since", "2027-01-01", "--until", "2027-01-31"])

    assert exit_code == exit_codes.SUCCESS
    one_line = " ".join(output.split())
    assert "No session" not in one_line
    assert "No agent app transcript from a project could be found on this Mac from 2027-01-01 to 2027-01-31" in one_line
    assert "so none was provided." in one_line
    assert "may have its transcript only on the provider's servers" in one_line
    assert "run goodall insights again with a different --since and --until" in one_line
    assert "words" not in one_line
    assert person.requests == []


def test_a_record_that_cannot_be_written_stops_it_before_any_word_is_printed(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot_write(*arguments: object) -> None:
        raise PermissionError("made-up refusal")

    monkeypatch.setattr(insights_command, "record_sessions_given", cannot_write)

    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.ERROR
    assert PROMPT_ON_NOVEMBER_30 not in output
    assert "sessions-given.jsonl" in output


def write_claude_session(history: SyntheticHistory, prompt: str) -> None:
    """One more Claude session in example-library on 2026-12-03, holding `prompt`."""
    cwd = history.home / "work" / "example-library"
    session_id = "88888888-8888-4888-8888-888888888888"
    writer = RecordWriter(session_id, cwd, "cli", datetime(2026, 12, 3, 9, 0, tzinfo=UTC) + timedelta(0))
    writer.typed_prompt(prompt)
    writer.reply("I read the example.")
    writer.write(history.projects_folder / encoded_project_folder_name(cwd) / f"{session_id}.jsonl")


def test_what_the_page_says_while_waiting_stays_out_of_the_json_on_standard_output(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    def remind_then_approve(
        terminal: Terminal, runner: object, request: ApprovalRequest, minutes: int
    ) -> ApprovalAnswer:
        terminal.show_paragraph("Still waiting for your answer on the page goodall opened.")
        return PersonOnThePage().ask(terminal, runner, request, minutes)

    insights_approval_page.ask = remind_then_approve  # type: ignore[assignment]

    exit_code, output, everything = run_insights([*WHOLE_HISTORY, "--json"])

    assert exit_code == exit_codes.SUCCESS
    assert json.loads(output)["outcome"] == "given"
    assert "Still waiting" in everything


def test_a_log_directory_that_is_not_there_is_said_and_not_made(
    history: SyntheticHistory, log_directory: Path, person: PersonOnThePage
) -> None:
    log_directory.rmdir()

    exit_code, _, output = run_insights(WHOLE_HISTORY)

    assert exit_code == exit_codes.ERROR
    assert "log directory" in output
    assert not log_directory.exists()
    assert person.requests == []

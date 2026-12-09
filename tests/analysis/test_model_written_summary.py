"""Outside-in tests for the model-written part of a work block summary, driven through `cli.main`.

`goodall analyze work_block_summary --work-block <id>` has the model the
person named read one work block and keeps what it wrote as a run of the
judgmental layer `work_block_summary` (ADRs 0026, 0027 and 0038). The
person's Claude Code is played by the fake runner: it records what goodall
started and writes a transcript where Claude Code would, so the copy of
goodall's own session can be checked too. Everything here is invented
(tests/work_block_account.py).
"""

import io
import json
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

import pytest

from goodall.analysis import analysis_layers, model_written_summary
from goodall.attribution import work_block_summary
from goodall.attribution.timeline_entries import RawRecordPointer, TimelineEntry
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome, CommandResult
from goodall.core.terminal import Terminal
from work_block_account import (
    MISTAKE_TEXT,
    NOTE_TEXT,
    PROMPT_TEXT,
    REPLY_TEXT,
    Account,
    make_account,
    write_work_block,
)

STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
MODEL = "sonnet"
MODEL_USED = "claude-sonnet-5-5"
SUMMARY_TEXT = "Ada asked for a watering schedule; the agent added one and a test, and one test run failed."

TOOLS_OFF = [
    "--tools",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-chrome",
    "--permission-mode",
    "dontAsk",
    "--permission-prompts",
    "none",
]


@dataclass
class PretendClaude:
    """The person's Claude Code, as the fake runner plays it: what it was given, and what it says back."""

    summary: str = SUMMARY_TEXT
    exit_code: int = 0
    is_error: bool = False
    commands: list[Command] = field(default_factory=list)

    def respond(self, command: Command) -> ScriptedAnswer:
        self.commands.append(command)
        session_id = argument_after(command.arguments, "--session-id")
        write_headless_transcript(session_id, command.standard_input or "", self.summary)
        result = {
            "type": "result",
            "subtype": "error_during_execution" if self.is_error else "success",
            "is_error": self.is_error,
            "result": self.summary,
            "session_id": session_id,
            "modelUsage": {MODEL_USED: {"inputTokens": 1200, "outputTokens": 80}},
        }
        return ScriptedAnswer(
            outcome=CommandOutcome.COMPLETED, exit_code=self.exit_code, standard_output=json.dumps(result)
        )


@dataclass(frozen=True)
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str
    commands: list[Command]

    @property
    def everything_printed(self) -> str:
        return self.standard_output + "\n" + self.standard_error


def argument_after(arguments: list[str], flag: str) -> str:
    return arguments[arguments.index(flag) + 1]


def write_headless_transcript(session_id: str, prompt: str, summary: str) -> None:
    """Write the session file Claude Code would, where CLAUDE_CONFIG_DIR says (tests/conftest.py points it away)."""
    projects = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-private-tmp-goodall-summary"
    projects.mkdir(parents=True, exist_ok=True)
    timestamp = "2026-12-08T12:00:01.000Z"
    lines = [
        {
            "type": "user",
            "entrypoint": "sdk-cli",
            "sessionId": session_id,
            "timestamp": timestamp,
            "message": {"role": "user", "content": prompt},
        },
        {
            "type": "assistant",
            "entrypoint": "sdk-cli",
            "sessionId": session_id,
            "timestamp": timestamp,
            "message": {"role": "assistant", "content": [{"type": "text", "text": summary}]},
        },
    ]
    (projects / f"{session_id}.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))


def run_goodall(arguments: list[str], claude: PretendClaude, now: datetime = NOW) -> GoodallRun:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    runner = FakeRunner()
    runner.answer_with("claude", claude.respond)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), list(runner.calls))


def turn_on_remote_model(account: Account, model: str = MODEL) -> None:
    settings_file = Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"
    settings_file.write_text(settings_file.read_text() + f'remote_model = "{model}"\n')


def summary_runs(account: Account) -> list[Path]:
    layer_folder = account.log_directory / "analyses" / "work_block_summary"
    if not layer_folder.is_dir():
        return []
    runs = []
    for entry in sorted(layer_folder.iterdir()):
        if entry.is_dir() and not entry.name.startswith("."):
            runs.append(entry)
    return runs


def read_metadata(database_file: Path) -> dict[str, str]:
    connection = sqlite3.connect(database_file)
    try:
        rows = connection.execute("SELECT key, value FROM metadata").fetchall()
    finally:
        connection.close()
    return dict(rows)


def ask(account: Account, work_block_id: str, claude: PretendClaude, now: datetime = NOW) -> GoodallRun:
    return run_goodall(["analyze", "work_block_summary", "--work-block", work_block_id, "--json"], claude, now)


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    return make_account(tmp_path, monkeypatch)


@pytest.fixture
def work_block_id(account: Account) -> str:
    return write_work_block(account, STARTED_AT, with_note=True, with_mistake=True)


def test_asking_for_a_summary_keeps_a_run_naming_its_model_and_what_was_sent(
    account: Account, work_block_id: str
) -> None:
    turn_on_remote_model(account)
    claude = PretendClaude()

    run = ask(account, work_block_id, claude)

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    [run_folder] = summary_runs(account)
    assert (run_folder / "summary.md").read_text(encoding="utf-8") == SUMMARY_TEXT
    metadata = read_metadata(run_folder / "work_block_summary.sqlite3")
    assert metadata["layer"] == "work_block_summary"
    assert metadata["kind"] == "judgmental"
    assert metadata["work_block_id"] == work_block_id
    assert metadata["model_asked"] == MODEL
    assert metadata["models_used"] == MODEL_USED
    session_id = argument_after(claude.commands[0].arguments, "--session-id")
    assert metadata["agent_session_id"] == session_id
    assert metadata["prompts_sent"] == "1"
    assert metadata["replies_sent"] == "1"
    assert metadata["notes_sent"] == "1"
    document = json.loads(run.standard_output)
    assert document["layer"] == "work_block_summary"
    assert document["kind"] == "judgmental"
    assert document["work_block_id"] == work_block_id
    assert document["models_used"] == [MODEL_USED]
    assert document["output"] == str(run_folder / "summary.md")
    assert document["failures"] == []


def test_what_was_sent_is_listed_by_event_address_in_the_run(account: Account, work_block_id: str) -> None:
    turn_on_remote_model(account)

    ask(account, work_block_id, PretendClaude())

    [run_folder] = summary_runs(account)
    connection = sqlite3.connect(run_folder / "work_block_summary.sqlite3")
    try:
        rows = connection.execute("SELECT kept_in, path, position, content_block, kind FROM sent_events").fetchall()
    finally:
        connection.close()
    kinds = sorted(row[4] for row in rows)
    assert "typed_prompt" in kinds
    assert "message_text" in kinds
    assert "note" in kinds
    for kept_in, path, _, _, _ in rows:
        assert kept_in in ("log_directory", "record_repo")
        assert not Path(path).is_absolute()


def test_with_use_of_a_remote_model_provider_off_nothing_is_started(account: Account, work_block_id: str) -> None:
    claude = PretendClaude()

    run = ask(account, work_block_id, claude)

    assert run.exit_code == exit_codes.ERROR
    assert claude.commands == []
    assert summary_runs(account) == []
    assert not (account.log_directory / "goodall-started-sessions").exists()
    failure = json.loads(run.standard_output)["failures"][0]
    assert failure["kind"] == "remote_model_off"
    assert "remote_model" in failure["what_to_do_next"]


def test_the_session_is_started_with_tools_off_on_its_own_id_with_the_prompt_on_standard_input(
    account: Account, work_block_id: str
) -> None:
    turn_on_remote_model(account)
    claude = PretendClaude()

    ask(account, work_block_id, claude)

    [command] = claude.commands
    assert command.arguments[:2] == ["claude", "-p"]
    assert command.arguments[2 : 2 + len(TOOLS_OFF)] == TOOLS_OFF
    assert argument_after(command.arguments, "--model") == MODEL
    assert argument_after(command.arguments, "--output-format") == "json"
    session_id = argument_after(command.arguments, "--session-id")
    assert command.extra_environment == {"GOODALL_STARTED_SESSION": session_id}
    assert command.standard_input is not None
    for argument in command.arguments:
        assert PROMPT_TEXT not in argument
    record = json.loads((account.log_directory / "goodall-started-sessions" / f"{session_id}.json").read_text())
    assert record["purpose"] == "work_block_summary"
    assert record["work_block_id"] == work_block_id
    # The run is over, so the mark is gone and a person resuming it meets the gate.
    runs_folder = account.log_directory / "transcript-sync" / "goodall-started-session-runs"
    assert list(runs_folder.iterdir()) == []


def test_what_is_sent_holds_the_prompts_replies_and_notes_and_not_marked_mistakes_or_tool_inputs(
    account: Account, work_block_id: str
) -> None:
    turn_on_remote_model(account)
    claude = PretendClaude()

    ask(account, work_block_id, claude)

    prompt = claude.commands[0].standard_input or ""
    assert PROMPT_TEXT in prompt
    assert REPLY_TEXT in prompt
    assert NOTE_TEXT in prompt
    assert MISTAKE_TEXT not in prompt
    # The tool calls' inputs and outputs stay home; only the tools' names go.
    assert "/tmp/beds.txt" not in prompt
    assert "bed list" not in prompt
    assert "Private reasoning about beds." not in prompt


def test_the_session_goodall_started_is_copied_apart_from_the_persons_sessions(
    account: Account, work_block_id: str
) -> None:
    turn_on_remote_model(account)
    claude = PretendClaude()

    ask(account, work_block_id, claude)

    session_id = argument_after(claude.commands[0].arguments, "--session-id")
    copies = account.log_directory / "goodall-started-session-copies"
    copied = list(copies.rglob(f"{session_id}.jsonl"))
    assert len(copied) == 1
    assert list((account.log_directory / "transcripts").rglob(f"{session_id}.jsonl")) == []


def test_each_ask_adds_a_run_and_earlier_runs_are_kept(account: Account, work_block_id: str) -> None:
    turn_on_remote_model(account)

    first = ask(account, work_block_id, PretendClaude(summary="The first summary."))
    second = ask(account, work_block_id, PretendClaude(summary="The second summary."), NOW + timedelta(minutes=5))

    assert first.exit_code == second.exit_code == exit_codes.SUCCESS
    runs = summary_runs(account)
    assert len(runs) == 2
    texts = [(run_folder / "summary.md").read_text(encoding="utf-8") for run_folder in runs]
    assert texts == ["The first summary.", "The second summary."]


@pytest.mark.parametrize(
    "make_claude",
    [lambda: PretendClaude(exit_code=1), lambda: PretendClaude(is_error=True), lambda: PretendClaude(summary="")],
    ids=["exits-with-an-error", "reports-an-error", "writes-nothing"],
)
def test_a_session_that_fails_keeps_no_run_and_says_what_to_do(
    account: Account, work_block_id: str, make_claude: Callable[[], PretendClaude]
) -> None:
    turn_on_remote_model(account)
    claude = make_claude()

    run = ask(account, work_block_id, claude)

    assert run.exit_code == exit_codes.ERROR
    assert summary_runs(account) == []
    failure = json.loads(run.standard_output)["failures"][0]
    assert failure["kind"] == "model_wrote_no_summary"
    assert failure["what_to_do_next"]
    runs_folder = account.log_directory / "transcript-sync" / "goodall-started-session-runs"
    assert list(runs_folder.iterdir()) == []


def test_a_work_block_that_is_not_in_the_timeline_starts_nothing(account: Account, work_block_id: str) -> None:
    turn_on_remote_model(account)
    claude = PretendClaude()

    run = ask(account, "20261201T090000Z-ada-lovelace-0a1b2c3d", claude)

    assert run.exit_code == exit_codes.ERROR
    assert claude.commands == []
    assert json.loads(run.standard_output)["failures"][0]["kind"] == "work_block_not_found"


def test_nothing_the_model_wrote_or_was_sent_is_printed(account: Account, work_block_id: str) -> None:
    turn_on_remote_model(account)

    text_run = run_goodall(["analyze", "work_block_summary", "--work-block", work_block_id], PretendClaude())

    assert text_run.exit_code == exit_codes.SUCCESS, text_run.everything_printed
    for words in (SUMMARY_TEXT, PROMPT_TEXT, REPLY_TEXT, NOTE_TEXT):
        assert words not in text_run.everything_printed
    assert MODEL_USED in text_run.everything_printed
    assert "summary.md" in text_run.everything_printed


def test_the_work_block_option_belongs_to_work_block_summary_alone(account: Account, work_block_id: str) -> None:
    turn_on_remote_model(account)
    claude = PretendClaude()

    missing = run_goodall(["analyze", "work_block_summary", "--json"], claude)
    misplaced = run_goodall(["analyze", "document_fidelity", "--work-block", work_block_id, "--json"], claude)

    assert missing.exit_code == exit_codes.USAGE_ERROR
    assert misplaced.exit_code == exit_codes.USAGE_ERROR
    assert claude.commands == []


def test_from_inside_claude_code_nothing_is_started(
    account: Account, work_block_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An agent does not send the person's record to a model on their behalf.
    turn_on_remote_model(account)
    monkeypatch.setenv("CLAUDECODE", "1")
    claude = PretendClaude()

    run = ask(account, work_block_id, claude)

    assert run.exit_code == exit_codes.ERROR
    assert claude.commands == []
    assert json.loads(run.standard_output)["failures"][0]["kind"] == "must_be_asked_by_a_person"


def test_a_work_block_bigger_than_the_limit_is_cut_and_the_record_and_the_run_say_so(
    account: Account, work_block_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn_on_remote_model(account)
    monkeypatch.setattr(model_written_summary, "MAXIMUM_SENT_CHARACTERS", 600)
    claude = PretendClaude()

    ask(account, work_block_id, claude)

    prompt = claude.commands[0].standard_input or ""
    assert PROMPT_TEXT in prompt
    assert NOTE_TEXT not in prompt
    assert "later entries of this work block were not sent" in prompt
    [run_folder] = summary_runs(account)
    metadata = read_metadata(run_folder / "work_block_summary.sqlite3")
    assert int(metadata["rows_not_sent"]) > 0
    assert metadata["notes_sent"] == "0"


def test_window_activity_is_sent_as_application_names_and_counts_only() -> None:
    started_at = datetime(2026, 12, 7, 9, 30, tzinfo=UTC)
    record = RawRecordPointer("log_directory", PurePosixPath("activitywatch/copy.json"))

    def focus(kind: str, application: str | None, seconds: float, position: int) -> TimelineEntry:
        return TimelineEntry(
            started_at=started_at + timedelta(minutes=position),
            duration_seconds=seconds,
            source="activitywatch",
            kind=kind,
            actor="human",
            raw_record=record,
            position=position,
            application=application,
        )

    entries = [
        focus("application_focus", "Safari", 60, 0),
        focus("browser_page_focus", "Safari", 30, 1),
        focus("editor_file_focus", "Visual Studio Code", 125, 2),
        focus("application_focus", "other_application", 5, 3),
    ]

    activity = model_written_summary.window_activity(entries, started_at, started_at + timedelta(hours=1))

    assert activity.lines == [
        "Window activity, by application:",
        "- Safari: in front 2 times, 1 min 30 s in all",
        "- Visual Studio Code: in front 1 time, 2 min 5 s in all",
        "- an application goodall has no name for: in front 1 time, 5 s in all",
    ]
    assert activity.application_count == 3
    assert len(activity.addresses) == 4


def test_no_layer_on_goodalls_list_takes_the_name_of_the_work_block_summary() -> None:
    # goodall analyze hands work_block_summary over before it reads the list.
    assert analysis_layers.find_layer(analysis_layers.LAYERS, model_written_summary.LAYER_NAME) is None


def focus_entry(started_at: datetime, seconds: float, position: int) -> TimelineEntry:
    return TimelineEntry(
        started_at=started_at,
        duration_seconds=seconds,
        source="activitywatch",
        kind="application_focus",
        actor="human",
        raw_record=RawRecordPointer("log_directory", PurePosixPath("activitywatch/copy.json")),
        position=position,
        application="Safari",
    )


def test_time_in_front_is_counted_only_inside_the_work_block() -> None:
    started_at = datetime(2026, 12, 7, 9, 30, tzinfo=UTC)
    ended_at = started_at + timedelta(minutes=30)
    entries = [
        focus_entry(started_at - timedelta(minutes=10), 15 * 60, 0),
        focus_entry(ended_at - timedelta(minutes=1), 10 * 60, 1),
    ]

    activity = model_written_summary.window_activity(entries, started_at, ended_at)

    assert activity.lines[1] == "- Safari: in front 2 times, 6 min in all"


def test_window_activity_never_takes_up_the_rows_a_prompt_needs() -> None:
    # The factual summary keeps 1,000 rows; a busy ActivityWatch would fill them first.
    started_at = datetime(2026, 12, 7, 9, 30, tzinfo=UTC)
    entries = []
    for position in range(1200):
        entries.append(focus_entry(started_at + timedelta(seconds=position), 1, position))
    prompt = TimelineEntry(
        started_at=started_at + timedelta(minutes=25),
        duration_seconds=None,
        source="claude_code",
        kind="typed_prompt",
        actor="human",
        raw_record=RawRecordPointer("log_directory", PurePosixPath("transcripts/project/session.jsonl")),
        position=1,
    )
    entries.append(prompt)

    assert model_written_summary.entries_for_rows(entries) == [prompt]


def summary_with_rows(rows: list[work_block_summary.SummaryRow]) -> work_block_summary.WorkBlockSummary:
    started_at = datetime(2026, 12, 7, 9, 30, tzinfo=UTC)
    return work_block_summary.WorkBlockSummary(
        id="20261207T093000Z-ada-lovelace-0a1b2c3d",
        workstream=None,
        started_at=started_at,
        ended_at=started_at + timedelta(minutes=30),
        end_state="clean",
        rows=rows,
    )


def test_rows_stop_at_the_first_that_does_not_fit_and_the_limit_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model_written_summary, "MAXIMUM_SENT_CHARACTERS", 2000)
    at = datetime(2026, 12, 7, 9, 35, tzinfo=UTC)
    rows = [
        work_block_summary.SummaryRow(at=at, actor="human", kind="prompt", what="Asked the agent", text="a" * 500),
        work_block_summary.SummaryRow(at=at, actor="ai", kind="reply", what="Replied", text="b" * 5000),
        work_block_summary.SummaryRow(at=at, actor="human", kind="note", what="Wrote a note", text="a-small-note"),
    ]

    sent = model_written_summary.what_to_send(summary_with_rows(rows), [])

    assert "a" * 500 in sent.text
    assert "b" * 50 not in sent.text
    # A smaller row after one that did not fit is not sent either: the record is cut, never holed.
    assert "a-small-note" not in sent.text
    assert sent.counts["rows_not_sent"] == 2
    assert sent.counts["characters_sent"] <= 2000


def completed(standard_output: str, exit_code: int = 0) -> CommandResult:
    return CommandResult(Command(["claude"]), CommandOutcome.COMPLETED, exit_code, standard_output)


def test_an_answer_names_the_models_claude_code_reports_and_keeps_the_words_exactly() -> None:
    report = {"is_error": False, "result": " Words.\n", "modelUsage": {"b-model": {}, "a-model": {}, "--bad": {}}}

    answer = model_written_summary.read_answer(completed(json.dumps(report)))

    assert answer == model_written_summary.ModelAnswer(summary=" Words.\n", models_used=["a-model", "b-model"])


@pytest.mark.parametrize(
    "result",
    [
        completed("not json"),
        completed(json.dumps({"is_error": False})),
        completed(json.dumps({"result": "Words."})),
        completed(json.dumps({"is_error": False, "result": "Words."}), exit_code=1),
        CommandResult(Command(["claude"]), CommandOutcome.TIMED_OUT),
        CommandResult(Command(["claude"]), CommandOutcome.NOT_FOUND),
    ],
    ids=["not-json", "no-words", "no-error-flag", "exit-code", "timed-out", "not-found"],
)
def test_a_session_that_did_not_answer_cleanly_has_no_answer(result: CommandResult) -> None:
    assert model_written_summary.read_answer(result) is None


def test_an_answer_with_no_model_usage_names_no_models() -> None:
    report = {"is_error": False, "result": "Words."}

    answer = model_written_summary.read_answer(completed(json.dumps(report)))

    assert answer is not None
    assert answer.models_used == []


# ---------------------------------------------------------------------------
# Deleting the work block a summary is about (ADRs 0021 and 0026)


def test_deleting_a_work_block_deletes_its_kept_summaries_and_lists_them_while_another_blocks_summary_stays(
    account: Account, work_block_id: str
) -> None:
    other_work_block_id = write_work_block(account, STARTED_AT + timedelta(hours=3))
    turn_on_remote_model(account)
    assert ask(account, work_block_id, PretendClaude(summary="The first summary.")).exit_code == exit_codes.SUCCESS
    later = NOW + timedelta(minutes=5)
    assert (
        ask(account, work_block_id, PretendClaude(summary="The second summary."), later).exit_code == exit_codes.SUCCESS
    )
    even_later = NOW + timedelta(minutes=10)
    assert ask(account, other_work_block_id, PretendClaude(), even_later).exit_code == exit_codes.SUCCESS
    [first_run, second_run, other_run] = summary_runs(account)

    delete = run_goodall(
        ["delete", work_block_id, "--delete-captured-data", "--json"], PretendClaude(), NOW + timedelta(hours=1)
    )

    assert delete.exit_code == exit_codes.SUCCESS, delete.everything_printed
    assert summary_runs(account) == [other_run]
    assert (other_run / "summary.md").read_text(encoding="utf-8") == SUMMARY_TEXT
    document = json.loads(delete.standard_output)
    assert {"kind": "judgmental_analysis_runs", "files": 4, "rebuild_command": None} in document["kinds"]
    [left_run] = [
        failure for failure in document["left_in_place"] if failure["kind"] == "judgmental_analysis_runs_left"
    ]
    assert "1 run(s)" in left_run["what_happened"]
    assert first_run.name not in delete.everything_printed
    assert second_run.name not in delete.everything_printed


def test_the_preview_of_a_deletion_names_the_summaries_it_would_delete_and_deletes_nothing(
    account: Account, work_block_id: str
) -> None:
    turn_on_remote_model(account)
    assert ask(account, work_block_id, PretendClaude()).exit_code == exit_codes.SUCCESS

    preview = run_goodall(["delete", work_block_id], PretendClaude(), NOW + timedelta(hours=1))

    assert preview.exit_code == exit_codes.SUCCESS, preview.everything_printed
    assert len(summary_runs(account)) == 1
    assert "Judgmental analysis runs" in preview.everything_printed
    assert "judgmental analysis layers" not in preview.everything_printed

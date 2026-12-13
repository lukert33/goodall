"""Tests for agent sessions goodall starts itself (ADR 0038): they pass the prompt gate, and are copied and marked.

The hook tests run the installed `goodall` command in a fresh process, as
Claude Code does, with the environment a session goodall started through
the runner would pass on to its hooks. The copying tests run in this
process, with a synthetic Claude config folder inside tmp_path. Every
transcript here is synthetic, in the layout of
tests/capture/test_agent_session_copies.py.
"""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import agent_session_copies, goodall_started_sessions, records, work_blocks
from goodall.core.runner import Command, environment_for

PERSON_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
PROJECT_FOLDER_NAME = "-Users-ada-work"

GOODALL_COMMAND = str(Path(sys.executable).parent / "goodall")

STARTED_AT = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)

WORK_BLOCK_ID = "20261207T175000Z-ada-lovelace-0a1b2c3d"


@dataclass(frozen=True)
class EvalAccount:
    """The parts of an eval account these tests touch, all inside tmp_path."""

    config_directory: Path
    log_directory: Path
    claude_config_directory: Path


def make_eval_account(tmp_path: Path, account_mode: str | None = None) -> EvalAccount:
    """Write local settings naming a record repo and a log directory that both exist."""
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    claude_config_directory = tmp_path / "claude-config"
    (claude_config_directory / "projects" / PROJECT_FOLDER_NAME).mkdir(parents=True)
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
    return EvalAccount(config_directory, log_directory, claude_config_directory)


def start_work_block(log_directory: Path) -> records.WorkBlockRecord:
    """Put a running work block's marker in the log directory, started a minute ago by the real clock."""
    started_at = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    running = records.build_work_block_record("ada-lovelace", "research", started_at, machine)
    assert work_blocks.create_marker(log_directory, running)
    return running


def just_now() -> datetime:
    """A minute ago by the real clock, which the hook reads: goodall's session is let through only for a while."""
    return datetime.now(UTC) - timedelta(minutes=1)


def hook_input(event_name: str, claude_session: str) -> str:
    """The JSON Claude Code sends on standard input."""
    fields = {
        "session_id": claude_session,
        "transcript_path": f"/Users/ada/.claude/projects/{PROJECT_FOLDER_NAME}/{claude_session}.jsonl",
        "cwd": "/Users/ada/work",
        "hook_event_name": event_name,
        "permission_mode": "default",
    }
    if event_name == "UserPromptSubmit":
        fields["prompt"] = "Summarize this work block."
    return json.dumps(fields)


def run_hook(
    eval_account: EvalAccount, event_name: str, claude_session: str, extra_environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Run `goodall hook <event>` as Claude Code would, with `extra_environment` on top of the test's own."""
    environment = dict(os.environ)
    environment.pop(goodall_started_sessions.ENVIRONMENT_VARIABLE, None)
    environment["GOODALL_CONFIG_DIR"] = str(eval_account.config_directory)
    environment.update(extra_environment)
    return subprocess.run(
        [GOODALL_COMMAND, "hook", event_name],
        input=hook_input(event_name, claude_session),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )


def heartbeat_lines(log_directory: Path, work_block: records.WorkBlockRecord) -> list[str]:
    heartbeat_file = work_blocks.WorkBlockFiles(log_directory).heartbeat_file(work_block.id)
    if not heartbeat_file.exists():
        return []
    return heartbeat_file.read_text().splitlines()


# ---------------------------------------------------------------------------
# The prompt gate


def test_a_session_goodall_started_passes_the_prompt_gate_with_no_work_block_active(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == ""
    assert completed.stderr == ""


def test_a_session_goodall_started_during_a_work_block_leaves_no_heartbeat(tmp_path: Path) -> None:
    # Its prompts are goodall's, not the person's: a heartbeat would list it
    # among the work block's agent sessions and keep an idle block alive.
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")

    for event_name in ["SessionStart", "UserPromptSubmit", "PostToolUse", "Stop", "SessionEnd"]:
        completed = run_hook(eval_account, event_name, started.agent_session_id, started.environment())
        assert completed.returncode == 0, (event_name, completed.stderr)

    assert heartbeat_lines(eval_account.log_directory, work_block) == []


def test_the_variable_alone_does_not_open_the_gate_for_a_session_goodall_has_no_record_of(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)

    completed = run_hook(
        eval_account,
        "UserPromptSubmit",
        PERSON_SESSION,
        {goodall_started_sessions.ENVIRONMENT_VARIABLE: PERSON_SESSION},
    )

    assert completed.returncode == 2
    assert "goodall start" in completed.stderr


def test_another_session_started_from_inside_a_goodall_session_is_gated_as_usual(tmp_path: Path) -> None:
    # A `claude` started by a tool inside goodall's session inherits the
    # variable but has an id of its own.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")

    completed = run_hook(eval_account, "UserPromptSubmit", PERSON_SESSION, started.environment())

    assert completed.returncode == 2


def test_another_session_started_from_inside_a_goodall_session_during_a_work_block_leaves_its_heartbeat(
    tmp_path: Path,
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")

    completed = run_hook(eval_account, "UserPromptSubmit", PERSON_SESSION, started.environment())

    assert completed.returncode == 0, completed.stderr
    assert len(heartbeat_lines(eval_account.log_directory, work_block)) == 1


def test_a_session_let_through_without_a_note_to_copy_it_gets_one(tmp_path: Path) -> None:
    # A record written by hand, or a note already cleared by an early copy:
    # whatever passes the gate as goodall's is still copied later.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    note = goodall_started_sessions.to_copy_note(eval_account.log_directory, started.agent_session_id)
    note.unlink()

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert completed.returncode == 0, completed.stderr
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == [
        started.agent_session_id
    ]


def run_mark(eval_account: EvalAccount, claude_session: str) -> Path:
    """Where goodall notes that the run it started is under way."""
    return eval_account.log_directory / "transcript-sync" / "goodall-started-session-runs" / f"{claude_session}.json"


def test_a_resume_of_goodalls_session_after_its_run_ended_meets_the_gate(tmp_path: Path) -> None:
    # The mark is good for the one run goodall made. A person who resumes
    # that session afterwards, even with the variable set, is gated as usual.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    first = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)

    resumed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert first.returncode == 0, first.stderr
    assert resumed.returncode == 2
    assert "goodall start" in resumed.stderr


def test_a_run_that_ended_before_its_prompt_was_sent_no_longer_opens_the_gate(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert completed.returncode == 2


def test_a_second_prompt_under_the_same_session_id_meets_the_gate(tmp_path: Path) -> None:
    # Single use: the run goodall starts sends one prompt. Another prompt
    # under the same id, while the run is still under way, is not goodall's.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")

    first = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())
    second = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert first.returncode == 0, first.stderr
    assert second.returncode == 2


def test_a_second_prompt_under_the_same_session_id_during_a_work_block_is_recorded_as_the_persons(
    tmp_path: Path,
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")

    first = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())
    second = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    heartbeats = heartbeat_lines(eval_account.log_directory, work_block)
    assert len(heartbeats) == 1
    assert json.loads(heartbeats[0])["claude_session_id"] == started.agent_session_id


def test_a_run_whose_starting_process_has_exited_no_longer_opens_the_gate(tmp_path: Path) -> None:
    # Goodall was stopped before it could end the run. The mark names the
    # goodall process that started the program, and dies with it.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    exited = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    mark = run_mark(eval_account, started.agent_session_id)
    values = json.loads(mark.read_text())
    values["process_id"] = int(exited.stdout)
    mark.write_text(json.dumps(values) + "\n")

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert completed.returncode == 2


def test_a_record_and_the_variable_without_a_run_under_way_do_not_open_the_gate(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    run_mark(eval_account, started.agent_session_id).unlink()

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert completed.returncode == 2


def test_a_run_note_that_cannot_be_removed_keeps_the_note_that_its_prompt_passed(tmp_path: Path) -> None:
    # Otherwise the run's note alone would let one more prompt through.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    first = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())
    mark = run_mark(eval_account, started.agent_session_id)
    text = mark.read_text()
    mark.unlink()
    mark.mkdir()

    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)

    mark.rmdir()
    mark.write_text(text)
    second = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())
    assert first.returncode == 0, first.stderr
    assert second.returncode == 2


@pytest.mark.parametrize("process_id", [0, -1, True, "1", None, 1.5])
def test_a_run_mark_that_names_no_process_does_not_open_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, process_id: object
) -> None:
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    mark = run_mark(eval_account, started.agent_session_id)
    values = json.loads(mark.read_text())
    values["process_id"] = process_id
    mark.write_text(json.dumps(values) + "\n")

    monkeypatch.setenv(goodall_started_sessions.ENVIRONMENT_VARIABLE, started.agent_session_id)

    assert not goodall_started_sessions.is_goodall_started_session(
        eval_account.log_directory, started.agent_session_id, datetime.now(UTC)
    )


def test_a_resumed_goodall_session_during_a_work_block_leaves_heartbeats_as_any_session_does(tmp_path: Path) -> None:
    # After the run, work in that session is the person's, and is recorded as theirs.
    eval_account = make_eval_account(tmp_path)
    work_block = start_work_block(eval_account.log_directory)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    for event_name in ["SessionStart", "UserPromptSubmit", "Stop", "SessionEnd"]:
        run_hook(eval_account, event_name, started.agent_session_id, started.environment())
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)
    assert heartbeat_lines(eval_account.log_directory, work_block) == []

    for event_name in ["SessionStart", "UserPromptSubmit", "Stop"]:
        completed = run_hook(eval_account, event_name, started.agent_session_id, started.environment())
        assert completed.returncode == 0, (event_name, completed.stderr)

    assert len(heartbeat_lines(eval_account.log_directory, work_block)) == 3


def test_a_session_goodall_started_is_told_like_any_prompt_when_goodall_is_not_set_up(tmp_path: Path) -> None:
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    (eval_account.config_directory / "local-settings.toml").unlink()

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    # Recognized only once local settings are read, so it gets the notice
    # every prompt gets when goodall is not set up (goodall-kbl1).
    assert completed.returncode == 0
    assert "Goodall is not set up" in completed.stdout


# ---------------------------------------------------------------------------
# Starting one


def test_starting_a_session_records_that_goodall_started_it(tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    log_directory.mkdir()

    started = goodall_started_sessions.start_goodall_session(
        log_directory, STARTED_AT, "work_block_summary", work_block_id=WORK_BLOCK_ID
    )

    assert records.CLAUDE_SESSION_ID_PATTERN.fullmatch(started.agent_session_id)
    assert started.claude_arguments() == ["--session-id", started.agent_session_id]
    assert started.environment() == {goodall_started_sessions.ENVIRONMENT_VARIABLE: started.agent_session_id}
    record_file = log_directory / "goodall-started-sessions" / f"{started.agent_session_id}.json"
    assert json.loads(record_file.read_text()) == {
        "schema_version": 1,
        "app_family": "Claude",
        "agent_session_id": started.agent_session_id,
        "started_at": "2026-12-07T18:00:00Z",
        "purpose": "work_block_summary",
        "work_block_id": WORK_BLOCK_ID,
    }
    assert goodall_started_sessions.read_goodall_started_sessions(log_directory) == [
        goodall_started_sessions.GoodallStartedSession(
            app_family="Claude",
            agent_session_id=started.agent_session_id,
            started_at=STARTED_AT,
            purpose="work_block_summary",
            work_block_id=WORK_BLOCK_ID,
        )
    ]


def test_starting_a_session_notes_the_run_and_ending_it_removes_the_note(tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    runs_folder = log_directory / "transcript-sync" / "goodall-started-session-runs"

    started = goodall_started_sessions.start_goodall_session(log_directory, STARTED_AT, "summary")

    assert json.loads((runs_folder / f"{started.agent_session_id}.json").read_text()) == {
        "schema_version": 1,
        "agent_session_id": started.agent_session_id,
        "started_at": "2026-12-07T18:00:00Z",
        "process_id": os.getpid(),
    }

    goodall_started_sessions.end_goodall_session(log_directory, started)
    goodall_started_sessions.end_goodall_session(log_directory, started)

    assert list(runs_folder.iterdir()) == []
    # The record is lasting: it says the session was goodall's.
    assert (log_directory / "goodall-started-sessions" / f"{started.agent_session_id}.json").exists()


def test_two_sessions_started_at_once_get_different_ids(tmp_path: Path) -> None:
    first = goodall_started_sessions.start_goodall_session(tmp_path, STARTED_AT, "summary")
    second = goodall_started_sessions.start_goodall_session(tmp_path, STARTED_AT, "summary")

    assert first.agent_session_id != second.agent_session_id


def test_a_purpose_that_is_not_one_plain_word_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        goodall_started_sessions.start_goodall_session(tmp_path, STARTED_AT, "Summarize ada's block")


def test_a_session_about_no_work_block_records_none(tmp_path: Path) -> None:
    started = goodall_started_sessions.start_goodall_session(tmp_path, STARTED_AT, "classify")

    record_file = tmp_path / "goodall-started-sessions" / f"{started.agent_session_id}.json"
    assert json.loads(record_file.read_text())["work_block_id"] is None
    assert started.work_block_id is None


def test_a_work_block_id_that_is_not_one_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        goodall_started_sessions.start_goodall_session(tmp_path, STARTED_AT, "summary", work_block_id="../ada")


def test_a_session_started_through_the_runner_passes_its_environment_to_the_prompt_gate(tmp_path: Path) -> None:
    # The runner builds the started program's environment; Claude Code
    # passes its own environment on to the hooks it runs.
    eval_account = make_eval_account(tmp_path)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    command = Command(
        ["claude", "-p", "Summarize.", *started.claude_arguments()], extra_environment=started.environment()
    )
    environment = environment_for(command)
    environment["GOODALL_CONFIG_DIR"] = str(eval_account.config_directory)

    completed = subprocess.run(
        [GOODALL_COMMAND, "hook", "UserPromptSubmit"],
        input=hook_input("UserPromptSubmit", started.agent_session_id),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env=environment,
    )

    assert completed.returncode == 0, completed.stderr


def test_a_record_of_a_newer_version_or_another_shape_is_left_out_of_the_list(tmp_path: Path) -> None:
    started = goodall_started_sessions.start_goodall_session(tmp_path, STARTED_AT, "summary")
    folder = tmp_path / "goodall-started-sessions"
    (folder / "not-a-session.json").write_text("{}")
    (folder / f"{PERSON_SESSION}.json").write_text("not json")

    listed = goodall_started_sessions.read_goodall_started_sessions(tmp_path)

    assert [session.agent_session_id for session in listed] == [started.agent_session_id]


# ---------------------------------------------------------------------------
# Copying it


# What Claude Code writes in a record's `entrypoint`: "sdk-cli" for a
# headless `claude -p` run, as goodall starts one, and "cli" for a session
# in a terminal.
HEADLESS = "sdk-cli"
TERMINAL = "cli"


def write_transcript(
    eval_account: EvalAccount, claude_session: str, moment: datetime, entrypoint: str = HEADLESS
) -> Path:
    """Write a synthetic transcript of one prompt and its answer, as Claude Code would.

    By default it opens as goodall's own run does: one headless prompt,
    answered without tools. Pass TERMINAL for a person's session.
    """
    transcript = eval_account.claude_config_directory / "projects" / PROJECT_FOLDER_NAME / f"{claude_session}.jsonl"
    timestamp = moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    lines = [
        {"type": "queue-operation", "sessionId": claude_session, "timestamp": timestamp},
        {
            "type": "user",
            "entrypoint": entrypoint,
            "sessionId": claude_session,
            "timestamp": timestamp,
            "message": {"role": "user", "content": "A synthetic prompt."},
        },
        {
            "type": "assistant",
            "entrypoint": entrypoint,
            "sessionId": claude_session,
            "timestamp": timestamp,
            "message": {"role": "assistant", "content": [{"type": "text", "text": "A synthetic answer."}]},
        },
    ]
    text = ""
    for line in lines:
        text += json.dumps(line) + "\n"
    transcript.write_text(text)
    # Copying skips a file last changed before the work block began.
    os.utime(transcript, (moment.timestamp(), moment.timestamp()))
    return transcript


def copied_transcript(eval_account: EvalAccount, claude_session: str) -> Path:
    """Where a session goodall started is copied: a folder of its own, laid out as the log directory is."""
    return (
        eval_account.log_directory
        / "goodall-started-session-copies"
        / "transcripts"
        / PROJECT_FOLDER_NAME
        / f"{claude_session}.jsonl"
    )


def work_block_copy(eval_account: EvalAccount, claude_session: str) -> Path:
    """Where a work block's copying puts an agent session, and where the Scout export reads from."""
    return eval_account.log_directory / "transcripts" / PROJECT_FOLDER_NAME / f"{claude_session}.jsonl"


def test_a_session_goodall_started_outside_a_work_block_is_copied_verbatim_and_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")
    transcript = write_transcript(eval_account, started.agent_session_id, STARTED_AT + timedelta(seconds=5))
    # The person's own session at the same moment, outside every work block,
    # is not goodall's to copy.
    write_transcript(eval_account, PERSON_SESSION, STARTED_AT + timedelta(seconds=5), TERMINAL)

    result = agent_session_copies.copy_goodall_started_session(
        eval_account.log_directory, started.agent_session_id, STARTED_AT + timedelta(minutes=1)
    )

    assert result.problems == []
    assert result.agent_sessions_copied == 1
    assert copied_transcript(eval_account, started.agent_session_id).read_bytes() == transcript.read_bytes()
    assert not copied_transcript(eval_account, PERSON_SESSION).exists()
    # Not where the work blocks' copies are, which the Scout export reads
    # whole: what goodall fed the model may hold a note's prose (ADR 0031).
    assert not work_block_copy(eval_account, started.agent_session_id).exists()
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == []


def test_a_session_whose_transcript_is_missing_stays_to_copy_with_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")

    result = agent_session_copies.copy_goodall_started_session(
        eval_account.log_directory, started.agent_session_id, STARTED_AT + timedelta(minutes=1)
    )

    assert len(result.problems) == 1
    assert started.agent_session_id in result.problems[0]
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == [
        started.agent_session_id
    ]


def test_one_left_uncopied_is_copied_by_a_later_goodall_command_once_it_has_surely_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Goodall was stopped before it copied what it started. `goodall start`,
    # `stop` and `status` copy what ended work blocks left, and this too,
    # but not while the session may still be running.
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")
    write_transcript(eval_account, started.agent_session_id, STARTED_AT + timedelta(seconds=5))

    too_soon = agent_session_copies.copy_ended_work_blocks(
        eval_account.log_directory, STARTED_AT + timedelta(minutes=5)
    )
    assert too_soon.agent_sessions_copied == 0
    assert not copied_transcript(eval_account, started.agent_session_id).exists()

    later = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, STARTED_AT + timedelta(hours=2))
    assert later.problems == []
    # Counted nowhere: `goodall status` reports copies of ended work blocks,
    # and this was none. It is copied all the same.
    assert later.agent_sessions_copied == 0
    assert copied_transcript(eval_account, started.agent_session_id).exists()
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == []


def test_a_session_goodall_started_whose_copies_a_person_deleted_is_not_copied_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")
    write_transcript(eval_account, started.agent_session_id, STARTED_AT + timedelta(seconds=5))
    agent_session_copies.note_agent_sessions_deleted(eval_account.log_directory, [("Claude", started.agent_session_id)])

    result = agent_session_copies.copy_goodall_started_session(
        eval_account.log_directory, started.agent_session_id, STARTED_AT + timedelta(minutes=1)
    )

    assert result.problems == []
    assert result.agent_sessions_copied == 0
    assert result.deleted_agent_sessions_left_out == 1
    assert not copied_transcript(eval_account, started.agent_session_id).exists()
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == []


def test_a_record_opens_the_gate_only_while_the_session_may_still_be_running(tmp_path: Path) -> None:
    # Resuming goodall's session long after, with the variable set by hand,
    # meets the gate as any session does.
    eval_account = make_eval_account(tmp_path)
    long_ago = datetime.now(UTC) - timedelta(hours=2)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, long_ago, "summary")

    completed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())

    assert completed.returncode == 2


def test_a_work_blocks_copying_leaves_goodalls_session_out_and_its_note_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Goodall's session may still be running when the work block ends, so
    # its note stays for what started it, and it is copied only with the
    # sessions goodall started, never into the work block's copies.
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")
    write_transcript(eval_account, started.agent_session_id, STARTED_AT + timedelta(seconds=5))
    write_transcript(eval_account, PERSON_SESSION, STARTED_AT + timedelta(seconds=5), TERMINAL)
    agent_session_copies.note_work_block_to_copy(
        eval_account.log_directory,
        "20261207T175000Z-ada-lovelace-0a1b2c3d",
        STARTED_AT,
        STARTED_AT + timedelta(hours=1),
    )

    result = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, STARTED_AT + timedelta(minutes=20))

    assert result.problems == []
    assert result.agent_sessions_copied == 1
    assert work_block_copy(eval_account, PERSON_SESSION).exists()
    assert not work_block_copy(eval_account, started.agent_session_id).exists()
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == [
        started.agent_session_id
    ]


def test_a_session_that_never_wrote_a_transcript_stops_being_looked_for_after_a_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The program was missing or was stopped before its first record:
    # there is nothing to copy, and nothing to warn about for ever.
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")

    within_a_day = agent_session_copies.copy_ended_work_blocks(
        eval_account.log_directory, STARTED_AT + timedelta(hours=2)
    )
    assert len(within_a_day.problems) == 1

    after_a_day = agent_session_copies.copy_ended_work_blocks(
        eval_account.log_directory, STARTED_AT + timedelta(days=2)
    )
    assert after_a_day.problems == []
    assert agent_session_copies.goodall_started_sessions_to_copy(eval_account.log_directory) == []
    # The record stays: goodall did start it.
    assert len(goodall_started_sessions.read_goodall_started_sessions(eval_account.log_directory)) == 1


def test_a_leftover_note_that_cannot_be_read_is_a_problem_and_nothing_is_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")
    write_transcript(eval_account, started.agent_session_id, STARTED_AT + timedelta(seconds=5))
    goodall_started_sessions.to_copy_note(eval_account.log_directory, started.agent_session_id).write_text("broken")

    result = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, STARTED_AT + timedelta(hours=2))

    assert len(result.problems) == 1
    assert not copied_transcript(eval_account, started.agent_session_id).exists()


def note_work_block(eval_account: EvalAccount, work_block: records.WorkBlockRecord, ended_at: datetime) -> None:
    agent_session_copies.note_work_block_to_copy(
        eval_account.log_directory, work_block.id, work_block.started_at, ended_at
    )


def test_a_goodall_session_a_person_resumed_in_a_work_block_is_copied_with_it_and_kept_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The person's work in the resumed session is recorded, but the
    # transcript still opens with what goodall gave the model, which may
    # hold a note's prose, so it never goes in transcripts/ (ADR 0031).
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    work_block = start_work_block(eval_account.log_directory)
    started = goodall_started_sessions.start_goodall_session(
        eval_account.log_directory, work_block.started_at - timedelta(hours=3), "summary"
    )
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)
    goodall_started_sessions.to_copy_note(eval_account.log_directory, started.agent_session_id).unlink()
    resumed = run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, {})
    assert resumed.returncode == 0, resumed.stderr
    now = datetime.now(UTC)
    write_transcript(eval_account, started.agent_session_id, now - timedelta(seconds=30))
    note_work_block(eval_account, work_block, now)

    result = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, now)

    assert result.problems == []
    assert result.agent_sessions_copied == 1
    assert copied_transcript(eval_account, started.agent_session_id).exists()
    assert not work_block_copy(eval_account, started.agent_session_id).exists()


def test_a_goodall_session_whose_run_was_inside_a_work_block_is_not_counted_among_its_agent_sessions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No heartbeat names it, so nothing says a person worked in it.
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    work_block = start_work_block(eval_account.log_directory)
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, just_now(), "summary")
    run_hook(eval_account, "UserPromptSubmit", started.agent_session_id, started.environment())
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)
    now = datetime.now(UTC)
    write_transcript(eval_account, started.agent_session_id, now - timedelta(seconds=30))
    note_work_block(eval_account, work_block, now)

    result = agent_session_copies.copy_work_block(eval_account.log_directory, work_block.id, now)

    assert result.problems == []
    assert result.agent_sessions_copied == 0
    assert not copied_transcript(eval_account, started.agent_session_id).exists()
    assert not work_block_copy(eval_account, started.agent_session_id).exists()


def test_a_session_left_uncopied_has_its_run_note_removed_when_it_is_copied_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Goodall was stopped mid-run, so nothing ended the run.
    eval_account = make_eval_account(tmp_path)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    started = goodall_started_sessions.start_goodall_session(eval_account.log_directory, STARTED_AT, "summary")
    write_transcript(eval_account, started.agent_session_id, STARTED_AT + timedelta(seconds=5))

    result = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, STARTED_AT + timedelta(hours=2))

    assert result.problems == []
    assert copied_transcript(eval_account, started.agent_session_id).exists()
    assert not run_mark(eval_account, started.agent_session_id).exists()


def test_a_process_of_another_account_does_not_count_as_goodalls_own(monkeypatch: pytest.MonkeyPatch) -> None:
    # Goodall's own process always runs as this account, so a run's note
    # naming pid 1, or another account's process, says no run is under way.
    def refuse(process_id: int, signal_number: int) -> None:
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(os, "kill", refuse)

    assert not goodall_started_sessions.process_is_alive(1)


# ---------------------------------------------------------------------------
# Records the transcript did not bear out


def test_a_record_that_did_not_match_its_session_is_noted_once_and_read_back(tmp_path: Path) -> None:
    noticed_at = STARTED_AT + timedelta(hours=1)

    first = goodall_started_sessions.note_not_matching(tmp_path, PERSON_SESSION, noticed_at)
    again = goodall_started_sessions.note_not_matching(tmp_path, PERSON_SESSION, noticed_at + timedelta(hours=1))

    assert (first, again) == (True, False)
    assert goodall_started_sessions.read_not_matching(tmp_path) == [
        goodall_started_sessions.NotMatching(
            agent_session_id=PERSON_SESSION,
            record_file=tmp_path / "goodall-started-sessions" / f"{PERSON_SESSION}.json",
            noticed_at=noticed_at,
            note_file=tmp_path / "transcript-sync" / "goodall-started-sessions-not-matching" / f"{PERSON_SESSION}.json",
        )
    ]


def test_with_no_note_nothing_is_read_back_and_a_note_that_is_not_one_is_passed_over(tmp_path: Path) -> None:
    assert goodall_started_sessions.read_not_matching(tmp_path) == []

    folder = tmp_path / "transcript-sync" / "goodall-started-sessions-not-matching"
    folder.mkdir(parents=True)
    (folder / f"{PERSON_SESSION}.json").write_text("not json")
    (folder / "elsewhere.json").write_text("{}")

    [read] = goodall_started_sessions.read_not_matching(tmp_path)
    # Still listed, so the warning still names it, without a moment.
    assert read.agent_session_id == PERSON_SESSION
    assert read.noticed_at is None

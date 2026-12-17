"""Outside-in tests for `goodall delete`: a person deletes what one work block captured.

Each test runs goodall commands the way a person would, in this process,
with a captured terminal, the fake runner and a clock the test sets, on a
log directory in tmp_path and a real git record repo. Between the commands
the test writes what Claude Code would have written: synthetic session
files in a synthetic Claude config folder inside tmp_path. Every record is
synthetic.
"""

import gzip
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from goodall.capture import (
    agent_session_copies,
    codex_family,
    goodall_started_sessions,
    hook,
    records,
    work_block_deletion,
    work_block_records,
    work_blocks,
)
from goodall.command_line import cli
from goodall.core import derived_folders
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.terminal import Terminal

PROJECT_FOLDER_NAME = "-Users-ada-work"
DELETED_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
KEPT_SESSION = "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3"
# A session made by forking another with `claude --resume <id> --fork-session`.
FORKED_SESSION = "6e7f8091-a2b3-4c4d-9e5f-60718293a4b5"

MORNING_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
MORNING_END = MORNING_START + timedelta(hours=1)
AFTERNOON_START = datetime(2026, 11, 16, 14, 0, tzinfo=UTC)
AFTERNOON_END = AFTERNOON_START + timedelta(hours=1)

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["research"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""


@dataclass(frozen=True)
class EvalAccount:
    """The folders these tests touch, all inside tmp_path."""

    config_directory: Path
    record_repo: Path
    log_directory: Path
    claude_config_directory: Path

    @property
    def projects_folder(self) -> Path:
        return self.claude_config_directory / "projects"

    @property
    def copied_transcripts(self) -> Path:
        return self.log_directory / "transcripts"


def git(working_directory: Path, *arguments: str) -> str:
    """Run git for the test's own setup and checks, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True, text=True
    )
    return completed.stdout


def make_eval_account(tmp_path: Path, account_mode: str | None = None) -> EvalAccount:
    """Local settings, a record repo holding the eval config, a log directory, and an empty Claude projects folder.

    `account_mode` adds that setting to local settings; None leaves it out,
    which means dedicated account mode.
    """
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    (record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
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
    if account_mode is not None:
        with (config_directory / "local-settings.toml").open("a") as settings_file:
            settings_file.write(f'account_mode = "{account_mode}"\n')
    claude_config_directory = tmp_path / "claude-config"
    eval_account = EvalAccount(config_directory, record_repo, log_directory, claude_config_directory)
    eval_account.projects_folder.mkdir(parents=True)
    return eval_account


def record_line(claude_session: str, moment: datetime, entrypoint: str | None = None) -> bytes:
    """One transcript record as the Claude family writes it: one JSON object on a line, with a `timestamp`.

    `entrypoint` says which program wrote it: "sdk-cli" is Claude Code run
    headless, as goodall runs the sessions it starts, and copying checks
    for it before keeping a session apart as goodall's.
    """
    record: dict[str, object] = {
        "type": "user",
        "sessionId": claude_session,
        "timestamp": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "message": {"content": "synthetic"},
    }
    if entrypoint is not None:
        record["entrypoint"] = entrypoint
    return json.dumps(record).encode("utf-8") + b"\n"


def write_session_file(path: Path, contents: bytes, last_written_at: datetime) -> None:
    """Write a file Claude Code would have written, last changed at `last_written_at` (goodall reads that time)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    os.utime(path, (last_written_at.timestamp(), last_written_at.timestamp()))


def write_claude_session(
    eval_account: EvalAccount, claude_session: str, moments: list[datetime], entrypoint: str | None = None
) -> Path:
    """Write one Claude session's transcript, a tool result and file-edit backups; return the transcript.

    `entrypoint` goes on the opening record only: a session goodall started
    opens headless ("sdk-cli"), and a person who resumes it later writes
    records of their own.
    """
    contents = b""
    for index, moment in enumerate(moments):
        if index == 0:
            contents += record_line(claude_session, moment, entrypoint)
        else:
            contents += record_line(claude_session, moment)
    transcript = eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{claude_session}.jsonl"
    write_session_file(transcript, contents, moments[-1])
    tool_result = eval_account.projects_folder / PROJECT_FOLDER_NAME / claude_session / "tool-results" / "a.txt"
    write_session_file(tool_result, b"synthetic tool output\n", moments[-1])
    backup = eval_account.claude_config_directory / "file-history" / claude_session / "notes.md@v1"
    write_session_file(backup, b"synthetic backup\n", moments[-1])
    history = eval_account.claude_config_directory / "history.jsonl"
    previous_history = b""
    if history.exists():
        previous_history = history.read_bytes()
    write_session_file(history, previous_history + b'{"display":"synthetic prompt"}\n', moments[-1])
    return transcript


@dataclass(frozen=True)
class GoodallRun:
    """What one run of a goodall command did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        """Both streams, with each run of spaces and line breaks made one space, for phrase checks."""
        return " ".join((self.standard_output + "\n" + self.standard_error).split())


def use_eval_account(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point goodall, and the Claude family, at the test's folders, as the eval account's environment would."""
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(eval_account.config_directory))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(eval_account.claude_config_directory))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)


def run_goodall(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, arguments: list[str], now: datetime
) -> GoodallRun:
    """Run a goodall command in this process at the moment `now`, with a captured terminal and the fake runner."""
    use_eval_account(eval_account, monkeypatch)
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def run_hook(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, claude_session: str, now: datetime) -> None:
    """Run `goodall hook Stop` at the moment `now`, as Claude Code would for `claude_session`: a heartbeat."""
    use_eval_account(eval_account, monkeypatch)
    standard_input = io.StringIO(json.dumps({"session_id": claude_session}))
    terminal = Terminal(standard_output=io.StringIO(), standard_error=io.StringIO(), standard_input=standard_input)
    assert hook.run_hook("Stop", terminal, lambda: now) == 0


def work_block_ids(eval_account: EvalAccount) -> list[str]:
    """The ids of the work blocks in the record repo, oldest first."""
    ids = []
    for record_file in sorted((eval_account.record_repo / "work-blocks").glob("*.json")):
        ids.append(record_file.stem)
    return ids


def record_a_morning_work_block(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch) -> str:
    """Start, work in one Claude session, leave telemetry, and stop; return the work block's id."""
    run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    write_claude_session(eval_account, DELETED_SESSION, [MORNING_START + timedelta(minutes=5)])
    run_hook(eval_account, monkeypatch, DELETED_SESSION, MORNING_START + timedelta(minutes=6))
    [telemetry_directory] = list((eval_account.log_directory / "telemetry").iterdir())
    (telemetry_directory / "logs.jsonl").write_bytes(b'{"synthetic": "telemetry"}\n')
    stop = run_goodall(eval_account, monkeypatch, ["stop"], MORNING_END)
    assert stop.exit_code == 0, stop.standard_error
    [work_block_id] = work_block_ids(eval_account)
    return work_block_id


def files_under(folder: Path) -> list[str]:
    """Every file under `folder`, by its path relative to `folder`."""
    found: list[str] = []
    if not folder.exists():
        return found
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found.append(str(path.relative_to(folder)))
    return found


# ---------------------------------------------------------------------------


def test_deleting_a_work_block_removes_what_it_captured_and_leaves_a_record_saying_only_that_it_was_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    assert files_under(eval_account.copied_transcripts) != []
    commits_before = git(eval_account.record_repo, "rev-list", "--count", "HEAD")

    deleted_at = AFTERNOON_START
    delete = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], deleted_at)

    assert delete.exit_code == 0, delete.everything_printed
    assert files_under(eval_account.copied_transcripts) == []
    # The Claude session's file-edit backups were all goodall copied from the rest of the config folder.
    assert files_under(eval_account.log_directory / "claude-config") == []
    assert files_under(eval_account.log_directory / "telemetry") == []
    # Only the person's choice to stop recording is left, which names no work block (goodall-t2b1).
    assert files_under(eval_account.log_directory / "work-blocks") == ["stopped.json"]
    record_file = eval_account.record_repo / "work-blocks" / f"{work_block_id}.json"
    assert json.loads(record_file.read_text()) == {
        "schema_version": 3,
        "record_type": "deleted_work_block",
        "id": work_block_id,
        "contributor_id": "ada-lovelace",
        "deleted_at": "2026-11-16T14:00:00Z",
        "other_work_block_ids_that_lost_transcripts": [],
    }
    # Committed, and git history left alone: the old record is still in it.
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert int(git(eval_account.record_repo, "rev-list", "--count", "HEAD")) == int(commits_before) + 1
    assert "research" in git(eval_account.record_repo, "show", f"HEAD~1:work-blocks/{work_block_id}.json")
    assert "Deleted what work block" in delete.everything_printed
    assert "history.jsonl" not in delete.everything_printed
    assert "still keep their own files" in delete.everything_printed


def test_copies_an_earlier_goodall_made_of_the_prompt_history_and_project_memory_are_left_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Until 2026-12-04 goodall copied both when a work block ended (ADR 0015).
    # Every work block recorded before then shares them, so they are left.
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    earlier_copies = [
        "claude-config/-Users-ada--claude/history.jsonl",
        "superseded-claude-config/20261116T120000.000000Z/-Users-ada--claude/history.jsonl",
        "transcripts/-Users-ada-work/MEMORY.md",
        "transcripts/-Users-ada-work/memory/notes.md",
    ]
    for relative_path in earlier_copies:
        path = eval_account.log_directory / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic\n")

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    for relative_path in earlier_copies:
        assert (eval_account.log_directory / relative_path).is_file()
    assert "history.jsonl" in delete.everything_printed
    assert "MEMORY.md" in delete.everything_printed
    assert "goodall no longer copies" in delete.everything_printed


def test_without_the_confirming_flag_nothing_is_deleted_and_the_command_to_run_is_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    log_files_before = files_under(eval_account.log_directory)
    record_before = (eval_account.record_repo / "work-blocks" / f"{work_block_id}.json").read_text()

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)

    assert preview.exit_code == 0
    assert files_under(eval_account.log_directory) == log_files_before
    assert (eval_account.record_repo / "work-blocks" / f"{work_block_id}.json").read_text() == record_before
    assert "Nothing has been deleted" in preview.everything_printed
    assert "Agent sessions 1 (3 files)" in preview.everything_printed
    assert f"goodall delete {work_block_id} --delete-captured-data" in preview.standard_output
    # Counts and kinds only: nothing read from a transcript is ever printed.
    assert "synthetic" not in preview.everything_printed


def test_without_the_flag_json_describes_what_would_be_deleted_in_a_stable_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)

    assert preview.exit_code == 0
    document = json.loads(preview.standard_output)
    assert sorted(document) == [
        "agent_sessions",
        "already_deleted",
        "confirm_command",
        "deleted",
        "failures",
        "goodall_started_sessions",
        "kinds",
        "left_in_place",
        "other_work_block_ids_that_lost_transcripts",
        "record",
        "warnings",
        "work_block_id",
    ]
    assert document["deleted"] is False
    assert document["agent_sessions"] == [{"app_family": "Claude", "id": DELETED_SESSION}]
    assert {"kind": "agent_session_copies", "files": 3, "rebuild_command": None} in document["kinds"]
    assert document["confirm_command"] == f"goodall delete {work_block_id} --delete-captured-data"


def test_a_transcript_shared_with_another_work_block_is_deleted_whole_and_that_work_block_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    # In the afternoon the person resumes the same Claude session, and works in another.
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_claude_session(
        eval_account, DELETED_SESSION, [MORNING_START + timedelta(minutes=5), AFTERNOON_START + timedelta(minutes=5)]
    )
    write_claude_session(eval_account, KEPT_SESSION, [AFTERNOON_START + timedelta(minutes=10)])
    run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    afternoon_id = work_block_ids(eval_account)[1]

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", morning_id, "--delete-captured-data", "--json"], AFTERNOON_END
    )

    assert delete.exit_code == 0, delete.everything_printed
    document = json.loads(delete.standard_output)
    assert document["other_work_block_ids_that_lost_transcripts"] == [afternoon_id]
    assert sorted(files_under(eval_account.copied_transcripts)) == [
        f"{PROJECT_FOLDER_NAME}/{KEPT_SESSION}.jsonl",
        f"{PROJECT_FOLDER_NAME}/{KEPT_SESSION}/tool-results/a.txt",
    ]
    tombstone = json.loads((eval_account.record_repo / "work-blocks" / f"{morning_id}.json").read_text())
    assert tombstone["other_work_block_ids_that_lost_transcripts"] == [afternoon_id]


def test_planning_a_deletion_reads_each_copied_transcript_once_however_many_work_blocks_it_is_checked_against(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    evening_start = AFTERNOON_END + timedelta(hours=2)
    run_goodall(eval_account, monkeypatch, ["start"], evening_start)
    write_claude_session(eval_account, KEPT_SESSION, [evening_start + timedelta(minutes=5)])
    run_goodall(eval_account, monkeypatch, ["stop"], evening_start + timedelta(hours=1))
    evening_id = work_block_ids(eval_account)[2]
    # The evening's transcript was last changed after every work block began, so each one has to ask about it.
    transcript_opens = []
    real_open = os.open

    def counting_open(path: str | os.PathLike[str], flags: int, *arguments: int) -> int:
        if str(path).endswith(f"{KEPT_SESSION}.jsonl"):
            transcript_opens.append(str(path))
        return real_open(path, flags, *arguments)

    monkeypatch.setattr(os, "open", counting_open)

    preview = run_goodall(
        eval_account, monkeypatch, ["delete", evening_id, "--json"], evening_start + timedelta(hours=2)
    )

    assert preview.exit_code == 0, preview.everything_printed
    assert len(transcript_opens) == 1, transcript_opens


def test_a_deleted_transcript_is_not_copied_again_when_a_later_work_block_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["delete", morning_id, "--delete-captured-data"], AFTERNOON_START)

    # The person resumes the deleted Claude session in a later work block.
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_claude_session(
        eval_account, DELETED_SESSION, [MORNING_START + timedelta(minutes=5), AFTERNOON_START + timedelta(minutes=5)]
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert files_under(eval_account.copied_transcripts) == []
    # The later work block's capture is incomplete on purpose, and stop says so.
    assert "Agent sessions left out" in stop.standard_output
    assert "1, because you deleted its copies with goodall delete" in stop.standard_output


def test_a_later_work_block_the_deleted_agent_session_was_not_used_in_says_nothing_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["delete", morning_id, "--delete-captured-data"], AFTERNOON_START)

    # The deleted Claude session is still in Claude Code's own folder, untouched since the morning.
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert "left out" not in stop.everything_printed


def test_the_active_work_block_cannot_be_deleted_and_the_next_step_is_to_stop_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    [marker_id] = [path.name for path in (eval_account.log_directory / "telemetry").iterdir()]

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", marker_id, "--delete-captured-data"], MORNING_START + timedelta(minutes=5)
    )

    assert delete.exit_code == 1
    assert "goodall stop" in delete.everything_printed
    assert (eval_account.log_directory / "work-blocks" / "active-work-block.json").exists()


def test_deleting_a_work_block_again_says_it_is_already_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START)

    again = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_END)

    assert again.exit_code == 0
    assert "already deleted" in again.everything_printed


def test_an_id_that_is_not_a_work_block_id_is_a_usage_error_and_is_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)

    delete = run_goodall(eval_account, monkeypatch, ["delete", "ada@example.org"], MORNING_START)

    assert delete.exit_code == 2
    assert "ada@example.org" not in delete.everything_printed


def test_a_work_block_id_with_no_work_block_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eval_account = make_eval_account(tmp_path)

    delete = run_goodall(eval_account, monkeypatch, ["delete", "20261116T093000Z-ada-lovelace-7f3a9c2e"], MORNING_START)

    assert delete.exit_code == 1
    assert "No work block" in delete.everything_printed


def test_a_work_block_whose_copy_is_still_waiting_has_its_agent_sessions_kept_from_ever_being_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    # As if the copy at goodall stop had failed: the note is back and nothing is copied.
    shutil.rmtree(eval_account.copied_transcripts)
    agent_session_copies.note_work_block_to_copy(eval_account.log_directory, work_block_id, MORNING_START, MORNING_END)

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )
    status = run_goodall(eval_account, monkeypatch, ["status"], AFTERNOON_START + timedelta(minutes=1))

    assert delete.exit_code == 0, delete.everything_printed
    assert agent_session_copies.work_blocks_to_copy(eval_account.log_directory) == []
    assert agent_session_copies.read_deleted_agent_sessions(eval_account.log_directory) == {("Claude", DELETED_SESSION)}
    assert "Copied" not in status.everything_printed
    assert files_under(eval_account.copied_transcripts) == []


def test_a_work_block_whose_record_is_still_waiting_gets_its_deleted_record_in_the_record_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    # As if the record repo had not taken the record yet: it waits in the log directory.
    record_file = eval_account.record_repo / "work-blocks" / f"{work_block_id}.json"
    waiting_file = eval_account.log_directory / "work-blocks" / "unrecorded" / f"{work_block_id}.json"
    waiting_file.write_text(record_file.read_text())
    git(eval_account.record_repo, "rm", "--quiet", f"work-blocks/{work_block_id}.json")
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Take the record out again")

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert not waiting_file.exists()
    assert json.loads(record_file.read_text())["record_type"] == "deleted_work_block"
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def test_fixes_go_with_the_record_and_notes_and_activitywatch_copies_stay_and_are_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    fix = run_goodall(eval_account, monkeypatch, ["fixblock", work_block_id, "--workstream", "research"], MORNING_END)
    assert fix.exit_code == 0, fix.everything_printed
    note = records.build_note("ada-lovelace", MORNING_END, MORNING_END, "Chose Postgres.", work_block_id=work_block_id)
    note_file = eval_account.record_repo / records.relative_path_for(note)
    note_file.parent.mkdir()
    note_file.write_text(records.render_record(note))
    # Written by `goodall journal` before notes replaced journal entries (ADR 0029): a note all the same.
    journal_entry_file = eval_account.record_repo / "journal" / "20261116T103000Z-ada-lovelace-7f3a9c2e.md"
    journal_entry_file.parent.mkdir()
    journal_entry_file.write_text(
        "+++\n"
        "schema_version = 2\n"
        'record_type = "journal_entry"\n'
        'id = "20261116T103000Z-ada-lovelace-7f3a9c2e"\n'
        'contributor_id = "ada-lovelace"\n'
        "written_at = 2026-11-16T10:30:00Z\n"
        f'work_block_id = "{work_block_id}"\n'
        "+++\n\n"
        "Chose SQLite after all.\n"
    )
    git(eval_account.record_repo, "add", ".")
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Add two notes")
    activitywatch_copy = eval_account.log_directory / "activitywatch" / "20261116T103000.000000Z" / "buckets.json"
    activitywatch_copy.parent.mkdir(parents=True)
    activitywatch_copy.write_text("{}\n")

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    document = json.loads(delete.standard_output)
    assert {"kind": "work_block_fixes", "files": 1, "rebuild_command": None} in document["kinds"]
    assert list((eval_account.record_repo / "work-block-fixes").glob("*.json")) == []
    assert note_file.exists()
    assert journal_entry_file.exists()
    assert activitywatch_copy.exists()
    left_kinds = [left["kind"] for left in document["left_in_place"]]
    assert "notes_left" in left_kinds
    [notes_left] = [left for left in document["left_in_place"] if left["kind"] == "notes_left"]
    assert notes_left["what_happened"].startswith("2 note file(s)")
    assert "goodall annotate" in notes_left["what_to_do_next"]
    assert "activitywatch_copies_left" in left_kinds
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def write_activitywatch_work_block_copy(eval_account: EvalAccount, work_block_id: str, copy_name: str) -> Path:
    """A copy of ActivityWatch's data for one work block's time, and its note, as a mixed account's stop leaves them."""
    copy_folder = eval_account.log_directory / "activitywatch" / copy_name
    (copy_folder / "events").mkdir(parents=True)
    (copy_folder / "buckets.json").write_text("{}\n")
    (copy_folder / "events" / "aw-watcher-window_synthetic.json").write_text("[]\n")
    note_file = eval_account.log_directory / "activitywatch-sync" / "work-block-copies" / f"{work_block_id}.json"
    note_file.parent.mkdir(parents=True, exist_ok=True)
    note_file.write_text(
        json.dumps({"schema_version": 1, "work_block_id": work_block_id, "folder": f"activitywatch/{copy_name}"})
    )
    return copy_folder


def test_a_work_blocks_own_activitywatch_copy_is_deleted_with_it_and_another_work_blocks_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Mixed account mode (ADR 0021, amended 2026-12-12): a copy holds one work block's time and nothing else,
    # so deleting what that work block captured deletes it, whole.
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    own_copy = write_activitywatch_work_block_copy(eval_account, work_block_id, "20261116T103000.000000Z")
    other_work_block_id = "20261115T090000Z-ada-lovelace-1b2c3d4e"
    other_copy = write_activitywatch_work_block_copy(eval_account, other_work_block_id, "20261115T100000.000000Z")
    notes_folder = eval_account.log_directory / "activitywatch-sync" / "work-block-copies"

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)
    assert own_copy.exists()
    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    for run in [preview, delete]:
        document = json.loads(run.standard_output)
        assert {"kind": "activitywatch_work_block_copy", "files": 3, "rebuild_command": None} in document["kinds"]
        # Every copy left is another work block's own, so nothing of this work block's time is left behind.
        assert "activitywatch_copies_left" not in [left["kind"] for left in document["left_in_place"]]
    assert not own_copy.exists()
    assert not (notes_folder / f"{work_block_id}.json").exists()
    assert other_copy.exists()
    assert (notes_folder / f"{other_work_block_id}.json").exists()


def test_an_older_whole_account_activitywatch_copy_from_before_the_work_block_is_not_named_as_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # goodall-g2g: a dedicated account copies by work block now. A whole-account copy an older goodall took
    # before this work block began holds none of its time, so it is not said to be left in place.
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    own_copy = write_activitywatch_work_block_copy(eval_account, work_block_id, "20261116T103000.000000Z")
    older_copy = eval_account.log_directory / "activitywatch" / "20261115T180000.000000Z"
    older_copy.mkdir(parents=True)
    (older_copy / "buckets.json").write_text("{}\n")
    older_note = eval_account.log_directory / "activitywatch-sync" / "copies" / "20261115T180000.000000Z.json"
    older_note.parent.mkdir(parents=True)
    older_note.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "copied_at": "2026-11-15T18:00:00Z",
                "device_id": "11111111-2222-4333-8444-555555555555",
                "folder": "activitywatch/20261115T180000.000000Z",
                "overlap_seconds": 600,
                "buckets": [],
            }
        )
    )

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    document = json.loads(delete.standard_output)
    assert "activitywatch_copies_left" not in [left["kind"] for left in document["left_in_place"]]
    assert not own_copy.exists()
    assert older_copy.exists()


def test_a_copy_note_that_names_a_folder_outside_the_activitywatch_copies_deletes_only_the_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    note_file = eval_account.log_directory / "activitywatch-sync" / "work-block-copies" / f"{work_block_id}.json"
    note_file.parent.mkdir(parents=True)
    note_file.write_text(json.dumps({"schema_version": 1, "work_block_id": work_block_id, "folder": "../records"}))

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert not note_file.exists()
    assert (eval_account.record_repo / "eval.toml").exists()


def test_marked_mistakes_naming_the_work_block_stay_and_are_counted_apart_from_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    mistake = records.build_mistake("ada-lovelace", MORNING_END, "Pushed to main.", work_block_id=work_block_id)
    mistake_file = eval_account.record_repo / records.relative_path_for(mistake)
    mistake_file.parent.mkdir()
    mistake_file.write_text(records.render_record(mistake))
    git(eval_account.record_repo, "add", ".")
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Mark a mistake")

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert mistake_file.exists()
    left_kinds = [left["kind"] for left in json.loads(delete.standard_output)["left_in_place"]]
    assert "notes_left" not in left_kinds
    [mistakes_left] = [
        left for left in json.loads(delete.standard_output)["left_in_place"] if left["kind"] == "mistakes_left"
    ]
    assert mistakes_left["what_happened"].startswith("1 marked mistake(s)")
    assert "goodall mistake" in mistakes_left["what_to_do_next"]


OTHER_WORK_BLOCK_ID = "20261115T090000Z-ada-lovelace-9e8d7c6b"


def write_agent_briefing(eval_account: EvalAccount, suffix: str, work_block_ids: list[str]) -> Path:
    """Commit an agent briefing record quoting mistakes from `work_block_ids`, as `goodall briefing write` would."""
    written_at = MORNING_END + timedelta(minutes=10)
    briefing = records.build_agent_briefing(
        briefing_id=records.make_record_id(written_at, "ada-lovelace", suffix=suffix),
        contributor_id="ada-lovelace",
        written_at=written_at,
        written_to=f"/Users/ada/Documents/briefing-{suffix}.md",
        work_block_ids=work_block_ids,
        quoted_mistakes=[records.QuotedMistake("20261116T093000Z-ada-lovelace-2d3e4f5a", "0" * 40)],
        text="# Mistakes to avoid\n\nPushed to main.\n",
    )
    briefing_file = eval_account.record_repo / records.relative_path_for(briefing)
    briefing_file.parent.mkdir(exist_ok=True)
    briefing_file.write_text(records.render_record(briefing))
    git(eval_account.record_repo, "add", ".")
    git(eval_account.record_repo, "commit", "--quiet", "-m", f"Add agent briefing {briefing.id}")
    return briefing_file


def left_in_place_of_kind(document: dict[str, object], kind: str) -> list[dict[str, object]]:
    """The left-in-place warnings of one kind in a `goodall delete --json` document."""
    found = []
    left_in_place = document["left_in_place"]
    assert isinstance(left_in_place, list)
    for left in left_in_place:
        if left["kind"] == kind:
            found.append(left)
    return found


def test_agent_briefings_quoting_the_work_block_stay_and_are_named_in_the_preview_and_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    quoting_this_one = write_agent_briefing(eval_account, "6b7c8d9e", [OTHER_WORK_BLOCK_ID, work_block_id])
    quoting_another_only = write_agent_briefing(eval_account, "1a2b3c4d", [OTHER_WORK_BLOCK_ID])

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)
    preview_json = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)
    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert preview.exit_code == 0, preview.everything_printed
    assert "1 agent briefing record(s)" in preview.everything_printed
    for document_text in (preview_json.standard_output, delete.standard_output):
        [briefings_left] = left_in_place_of_kind(json.loads(document_text), "agent_briefings_left")
        assert isinstance(briefings_left["what_happened"], str)
        assert briefings_left["what_happened"].startswith("1 agent briefing record(s)")
        assert "written_to" in str(briefings_left["why"])
        assert "git history" in str(briefings_left["what_to_do_next"])
    assert delete.exit_code == 0, delete.everything_printed
    assert quoting_this_one.exists()
    assert quoting_another_only.exists()
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def test_the_run_names_the_agent_briefings_it_left_in_its_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    write_agent_briefing(eval_account, "6b7c8d9e", [work_block_id])
    write_agent_briefing(eval_account, "5e6f7a8b", [work_block_id])

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert "2 agent briefing record(s)" in delete.everything_printed


def test_no_agent_briefing_quoting_the_work_block_means_no_briefing_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    write_agent_briefing(eval_account, "1a2b3c4d", [OTHER_WORK_BLOCK_ID])

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)

    assert preview.exit_code == 0, preview.everything_printed
    assert left_in_place_of_kind(json.loads(preview.standard_output), "agent_briefings_left") == []


def test_an_agent_briefing_record_goodall_cannot_read_is_passed_over_and_the_deletion_goes_ahead(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    write_agent_briefing(eval_account, "6b7c8d9e", [work_block_id])
    briefings_folder = eval_account.record_repo / records.AGENT_BRIEFINGS_FOLDER
    (briefings_folder / "20261116T104000Z-ada-lovelace-badbadba.md").write_text("not a record\n")
    (briefings_folder / "20261116T104100Z-ada-lovelace-0dd0dd0d.md").write_bytes(b"\xff\xfe not text\n")
    git(eval_account.record_repo, "add", ".")
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Add two broken briefing records")

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    [briefings_left] = left_in_place_of_kind(json.loads(delete.standard_output), "agent_briefings_left")
    assert str(briefings_left["what_happened"]).startswith("1 agent briefing record(s)")


def test_a_copy_goodall_cannot_read_stops_the_deletion_before_anything_is_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    copied_transcript = eval_account.copied_transcripts / PROJECT_FOLDER_NAME / f"{DELETED_SESSION}.jsonl"
    log_files_before = files_under(eval_account.log_directory)
    copied_transcript.chmod(0)
    try:
        delete = run_goodall(
            eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
        )
    finally:
        copied_transcript.chmod(0o600)

    assert delete.exit_code == 1
    assert "Nothing was deleted" in delete.everything_printed
    assert files_under(eval_account.log_directory) == log_files_before


def test_a_copies_folder_that_is_a_symbolic_link_stops_the_deletion_and_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    # Something able to write in the log directory moved the copies away and left a link in their place.
    elsewhere = tmp_path / "elsewhere"
    eval_account.copied_transcripts.rename(elsewhere)
    eval_account.copied_transcripts.symlink_to(elsewhere)
    files_elsewhere_before = files_under(elsewhere)
    assert files_elsewhere_before != []

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 1
    assert "Nothing was deleted" in delete.everything_printed
    assert f"{eval_account.copied_transcripts} is a symbolic link" in delete.everything_printed
    assert files_under(elsewhere) == files_elsewhere_before
    assert eval_account.copied_transcripts.is_symlink()


# ---------------------------------------------------------------------------
# Deleting, pausing and the account mode together (ADR 0021)


def pause_file(eval_account: EvalAccount) -> Path:
    return eval_account.log_directory / "work-blocks" / "pause.json"


def record_a_morning_work_block_and_pause(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch) -> str:
    """Start, work in one Claude session, and pause; return the paused work block's id."""
    run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    write_claude_session(eval_account, DELETED_SESSION, [MORNING_START + timedelta(minutes=5)])
    run_hook(eval_account, monkeypatch, DELETED_SESSION, MORNING_START + timedelta(minutes=6))
    pause = run_goodall(eval_account, monkeypatch, ["pause"], MORNING_END)
    assert pause.exit_code == 0, pause.standard_error
    [work_block_id] = work_block_ids(eval_account)
    return work_block_id


def test_deleting_the_paused_work_block_removes_the_pause_so_the_next_work_block_continues_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block_and_pause(eval_account, monkeypatch)
    assert json.loads(pause_file(eval_account).read_text())["work_block_id"] == work_block_id

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)

    # The preview changes nothing, the pause included.
    assert preview.exit_code == 0
    assert pause_file(eval_account).exists()

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    # The pause named the deleted work block, and when it was paused: it is
    # part of what goodall kept about that work block, so it goes too.
    assert not pause_file(eval_account).exists()
    # The person's choice to stop recording stays, so the prompt gate still
    # lets prompts through (goodall-t2b1); it names no work block.
    assert files_under(eval_account.log_directory / "work-blocks") == ["stopped.json"]
    stopped_text = (eval_account.log_directory / "work-blocks" / "stopped.json").read_text()
    assert work_block_id not in stopped_text
    status = run_goodall(eval_account, monkeypatch, ["status", "--json"], AFTERNOON_START + timedelta(minutes=1))
    document = json.loads(status.standard_output)
    assert document["paused"] is False
    assert document["paused_work_block"] is None

    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START + timedelta(minutes=5))
    run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    [_, afternoon_id] = work_block_ids(eval_account)
    afternoon_record = json.loads((eval_account.record_repo / "work-blocks" / f"{afternoon_id}.json").read_text())
    assert "continues_work_block_id" not in afternoon_record


def test_deleting_a_work_block_leaves_a_pause_that_names_another_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    run_goodall(eval_account, monkeypatch, ["pause"], AFTERNOON_END)
    [_, afternoon_id] = work_block_ids(eval_account)
    pause_before = pause_file(eval_account).read_text()

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", morning_id, "--delete-captured-data"], AFTERNOON_END + timedelta(hours=1)
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert pause_file(eval_account).read_text() == pause_before
    assert json.loads(pause_before)["work_block_id"] == afternoon_id


@pytest.mark.parametrize("account_mode", ["dedicated", "mixed"])
def test_deleting_a_work_block_another_continues_leaves_that_record_untouched_and_its_pointer_still_resolves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, account_mode: str
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode=account_mode)
    paused_id = record_a_morning_work_block_and_pause(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    [_, continuing_id] = work_block_ids(eval_account)
    paused_file = eval_account.record_repo / "work-blocks" / f"{paused_id}.json"
    continuing_file = eval_account.record_repo / "work-blocks" / f"{continuing_id}.json"
    continuing_before = continuing_file.read_bytes()
    # Both fields are on the records before the deletion.
    assert json.loads(paused_file.read_text())["account_mode"] == account_mode
    assert json.loads(continuing_before)["continues_work_block_id"] == paused_id
    assert json.loads(continuing_before)["account_mode"] == account_mode

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", paused_id, "--delete-captured-data"], AFTERNOON_END + timedelta(hours=1)
    )

    assert delete.exit_code == 0, delete.everything_printed
    # The continuing work block's record is not rewritten: its pointer still
    # names a file, which now says only that the work block was deleted.
    assert continuing_file.read_bytes() == continuing_before
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    deleted = json.loads(paused_file.read_text())
    assert deleted["id"] == json.loads(continuing_before)["continues_work_block_id"]
    # Neither the account mode nor a pointer to another work block survives.
    assert deleted == {
        "schema_version": 3,
        "record_type": "deleted_work_block",
        "id": paused_id,
        "contributor_id": "ada-lovelace",
        "deleted_at": "2026-11-16T16:00:00Z",
        "other_work_block_ids_that_lost_transcripts": [],
    }
    # The record repo still reads: status and a later start are not upset by
    # a pointer to a deleted work block.
    status = run_goodall(eval_account, monkeypatch, ["status", "--json"], AFTERNOON_END + timedelta(hours=2))
    assert json.loads(status.standard_output)["failures"] == []


def test_deleting_a_work_block_that_continues_another_leaves_a_record_without_the_pointer_or_the_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path, account_mode="mixed")
    paused_id = record_a_morning_work_block_and_pause(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    [_, continuing_id] = work_block_ids(eval_account)
    paused_file = eval_account.record_repo / "work-blocks" / f"{paused_id}.json"
    paused_before = paused_file.read_bytes()

    delete = run_goodall(
        eval_account,
        monkeypatch,
        ["delete", continuing_id, "--delete-captured-data"],
        AFTERNOON_END + timedelta(hours=1),
    )

    assert delete.exit_code == 0, delete.everything_printed
    deleted_text = (eval_account.record_repo / "work-blocks" / f"{continuing_id}.json").read_text()
    assert sorted(json.loads(deleted_text)) == [
        "contributor_id",
        "deleted_at",
        "id",
        "other_work_block_ids_that_lost_transcripts",
        "record_type",
        "schema_version",
    ]
    assert "account_mode" not in deleted_text
    assert "continues_work_block" not in deleted_text
    assert paused_id not in deleted_text
    assert paused_file.read_bytes() == paused_before


def test_a_deleted_work_block_record_refuses_an_account_mode_or_a_work_block_it_continues() -> None:
    deleted = records.build_deleted_work_block(
        "20261116T093000Z-ada-lovelace-0a1b2c3d", "ada-lovelace", AFTERNOON_START, []
    )
    values = json.loads(records.render_record(deleted))
    values["account_mode"] = "mixed"
    values["continues_work_block_id"] = "20261116T080000Z-ada-lovelace-1a2b3c4d"

    parsed = records.parse_deleted_work_block(json.dumps(values))

    assert sorted(problem.field for problem in parsed.problems) == ["account_mode", "continues_work_block_id"]


def test_what_a_work_block_captured_is_found_the_same_way_in_both_account_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    previews = {}
    files_left = {}
    for account_mode in ["dedicated", "mixed"]:
        account_folder = tmp_path / account_mode
        account_folder.mkdir()
        eval_account = make_eval_account(account_folder, account_mode=account_mode)
        work_block_id = record_a_morning_work_block(eval_account, monkeypatch)

        preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)
        delete = run_goodall(
            eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
        )

        assert delete.exit_code == 0, delete.everything_printed
        document = json.loads(preview.standard_output)
        previews[account_mode] = (document["kinds"], document["agent_sessions"])
        files_left[account_mode] = (
            files_under(eval_account.copied_transcripts),
            files_under(eval_account.log_directory / "telemetry"),
            files_under(eval_account.log_directory / "work-blocks"),
        )

    assert previews["mixed"] == previews["dedicated"]
    assert {"kind": "agent_session_copies", "files": 3, "rebuild_command": None} in previews["mixed"][0]
    assert previews["mixed"][1] == [{"app_family": "Claude", "id": DELETED_SESSION}]
    # The stop the morning's goodall stop left names no work block, so it stays (goodall-t2b1).
    assert files_left["mixed"] == files_left["dedicated"] == ([], [], ["stopped.json"])


# ---------------------------------------------------------------------------
# The timeline, which is derived from every raw record


def timeline_folder(eval_account: EvalAccount) -> Path:
    return eval_account.log_directory / "timeline"


def record_an_afternoon_work_block(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch) -> GoodallRun:
    """Start, work in another Claude session, and stop; return what `goodall stop` printed."""
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_claude_session(eval_account, KEPT_SESSION, [AFTERNOON_START + timedelta(minutes=5)])
    run_hook(eval_account, monkeypatch, KEPT_SESSION, AFTERNOON_START + timedelta(minutes=6))
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    assert stop.exit_code == 0, stop.standard_error
    return stop


def test_the_timeline_is_deleted_with_the_work_block_named_as_a_kind_and_said_how_to_build_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    assert files_under(timeline_folder(eval_account)) == ["timeline.sqlite3"]

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)
    preview_as_json = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)

    assert files_under(timeline_folder(eval_account)) == ["timeline.sqlite3"]
    assert "Timeline 1 file; build it again with goodall timeline" in preview.everything_printed
    assert {"kind": "timeline", "files": 1, "rebuild_command": "goodall timeline"} in json.loads(
        preview_as_json.standard_output
    )["kinds"]

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    # The timeline held the work block's row, its entries and a pointer naming its transcript.
    assert not timeline_folder(eval_account).exists()
    assert "Timeline 1 file; build it again with goodall timeline" in delete.everything_printed


def test_each_kind_in_json_says_which_command_builds_it_again_or_null(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)

    kinds = json.loads(preview.standard_output)["kinds"]
    for kind in kinds:
        assert sorted(kind) == ["files", "kind", "rebuild_command"]
    assert {"kind": "agent_session_copies", "files": 3, "rebuild_command": None} in kinds


def test_a_scout_export_goodall_made_is_named_with_the_command_that_builds_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    scout_export_folder = eval_account.log_directory / derived_folders.DEFAULT_EXPORT_FOLDER
    scout_export_folder.mkdir(parents=True)
    (scout_export_folder / derived_folders.EXPORT_MARKER_FILE_NAME).write_text("{}\n")

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)
    preview_as_json = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)

    assert "Scout export 1 file; build it again with goodall export scout" in preview.everything_printed
    assert {"kind": "scout_export", "files": 1, "rebuild_command": "goodall export scout"} in json.loads(
        preview_as_json.standard_output
    )["kinds"]


def test_a_redacted_scout_export_is_deleted_with_the_work_block_it_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The redacted export holds the work block's conversations with some
    # text replaced. Left behind, it would keep what the person asked to
    # have deleted.
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    redacted_export_folder = eval_account.log_directory / derived_folders.DEFAULT_REDACTED_EXPORT_FOLDER
    redacted_export_folder.mkdir(parents=True)
    (redacted_export_folder / derived_folders.EXPORT_MARKER_FILE_NAME).write_text("{}\n")

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)
    run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START)

    assert {
        "kind": "redacted_scout_export",
        "files": 1,
        "rebuild_command": "goodall export scout --redact",
    } in json.loads(preview.standard_output)["kinds"]
    assert not redacted_export_folder.exists()


def test_goodall_timeline_says_a_deleted_work_block_was_deleted_and_shows_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    deleted_id = record_a_morning_work_block(eval_account, monkeypatch)
    record_an_afternoon_work_block(eval_account, monkeypatch)
    [_, kept_id] = work_block_ids(eval_account)
    later = AFTERNOON_END + timedelta(hours=1)
    run_goodall(eval_account, monkeypatch, ["delete", deleted_id, "--delete-captured-data"], later)

    asked_for_deleted = run_goodall(eval_account, monkeypatch, ["timeline", deleted_id], later)
    as_json = run_goodall(eval_account, monkeypatch, ["timeline", deleted_id, "--json"], later)
    last = run_goodall(eval_account, monkeypatch, ["timeline", "--json"], later)

    assert asked_for_deleted.exit_code == 1
    assert f"What work block {deleted_id} recorded was deleted" in asked_for_deleted.everything_printed
    assert "is not the id of an ended work block" not in asked_for_deleted.everything_printed
    assert f"goodall timeline {kept_id}" in asked_for_deleted.everything_printed
    assert as_json.exit_code == 1
    document = json.loads(as_json.standard_output)
    assert document["work_block"] is None
    assert [failure["kind"] for failure in document["failures"]] == ["timeline_work_block_deleted"]
    # The timeline is built again without the deleted work block, and with no problem to report.
    assert last.exit_code == 0, last.everything_printed
    last_document = json.loads(last.standard_output)
    assert last_document["work_block"]["id"] == kept_id
    assert last_document["warnings"] == []
    assert DELETED_SESSION not in timeline_text(eval_account)
    assert deleted_id not in timeline_text(eval_account)


def timeline_text(eval_account: EvalAccount) -> str:
    """Every byte of the timeline file, read as text, to look for something that must not be in it."""
    return (timeline_folder(eval_account) / "timeline.sqlite3").read_bytes().decode("utf-8", errors="replace")


def test_a_timeline_that_still_holds_a_deleted_work_block_does_not_show_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    # A timeline from before the deletion, put back as a build that was running during it would leave one.
    kept_aside = tmp_path / "timeline-kept-aside"
    shutil.copytree(timeline_folder(eval_account), kept_aside)
    run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START)
    shutil.copytree(kept_aside, timeline_folder(eval_account))

    timeline = run_goodall(eval_account, monkeypatch, ["timeline", work_block_id], AFTERNOON_START)

    assert timeline.exit_code == 1
    assert f"What work block {work_block_id} recorded was deleted" in timeline.everything_printed


def test_after_a_deletion_a_later_goodall_stop_and_a_rebuild_report_no_timeline_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], MORNING_END)

    stop = record_an_afternoon_work_block(eval_account, monkeypatch)
    rebuild = run_goodall(eval_account, monkeypatch, ["timeline", "--rebuild", "--json"], AFTERNOON_END)

    assert "could not be read" not in stop.everything_printed
    assert "timeline" not in stop.standard_error
    assert rebuild.exit_code == 0, rebuild.everything_printed
    assert json.loads(rebuild.standard_output)["warnings"] == []


def test_goodall_fixblock_says_a_deleted_work_block_was_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START)
    commits_before = git(eval_account.record_repo, "rev-list", "--count", "HEAD")

    fixblock = run_goodall(
        eval_account, monkeypatch, ["fixblock", work_block_id, "--workstream", "research"], AFTERNOON_END
    )

    assert fixblock.exit_code == 1
    assert f"What work block {work_block_id} recorded was deleted" in fixblock.everything_printed
    assert "No work block record with the id" not in fixblock.everything_printed
    assert git(eval_account.record_repo, "rev-list", "--count", "HEAD") == commits_before


# ---------------------------------------------------------------------------
# Analysis layers (ADR 0026), which are derived from every raw record too


def analyses_folder(eval_account: EvalAccount) -> Path:
    return eval_account.log_directory / "analyses"


def write_judgmental_run(database_file: Path) -> Path:
    """Write a judgmental run's database, about no one work block, with the `metadata` table every layer has."""
    database_file.parent.mkdir(parents=True)
    connection = sqlite3.connect(database_file)
    try:
        with connection:
            connection.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            connection.execute(
                "INSERT INTO metadata (key, value) VALUES ('layer', ?)", (database_file.parent.parent.name,)
            )
            connection.execute("INSERT INTO metadata (key, value) VALUES ('kind', 'judgmental')")
    finally:
        connection.close()
    return database_file


def test_a_factual_analysis_layer_database_is_deleted_whole_and_named_with_the_command_that_builds_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    analyze = run_goodall(eval_account, monkeypatch, ["analyze", "document_fidelity"], MORNING_END)
    assert analyze.exit_code == 0, analyze.everything_printed
    layer_folder = analyses_folder(eval_account) / "document_fidelity"
    # What a build that was interrupted leaves beside the database.
    (layer_folder / ".document_fidelity.sqlite3.1a2b3c4d.goodall-tmp").write_bytes(b"synthetic\n")
    assert files_under(layer_folder) == [".document_fidelity.sqlite3.1a2b3c4d.goodall-tmp", "document_fidelity.sqlite3"]

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)
    preview_as_json = run_goodall(eval_account, monkeypatch, ["delete", work_block_id, "--json"], AFTERNOON_START)

    assert len(files_under(layer_folder)) == 2
    assert (
        "Analysis layers 2 files; build it again with goodall analyze document_fidelity" in preview.everything_printed
    )
    assert {"kind": "analysis_layers", "files": 2, "rebuild_command": "goodall analyze <name>"} in json.loads(
        preview_as_json.standard_output
    )["kinds"]

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert files_under(layer_folder) == []
    assert "Analysis layers 2 files; build it again with goodall analyze document_fidelity" in delete.everything_printed


def test_a_judgmental_analysis_layer_run_is_left_in_place_and_said_so_with_a_next_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_file = write_judgmental_run(
        analyses_folder(eval_account) / "prompt_judgments" / "20261116T103500.000000Z" / "prompt_judgments.sqlite3"
    )

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert run_file.is_file()
    document = json.loads(delete.standard_output)
    assert document["deleted"] is True
    [left_run] = [
        failure for failure in document["left_in_place"] if failure["kind"] == "judgmental_analysis_runs_left"
    ]
    assert "prompt_judgments" in left_run["what_happened"]
    assert "about no one work block" in left_run["why"]
    assert "analysis_layers" not in [kind["kind"] for kind in document["kinds"]]

    preview_after = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)
    assert "already deleted" in preview_after.everything_printed


def test_a_judgmental_run_left_in_place_is_named_in_the_preview_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    write_judgmental_run(
        analyses_folder(eval_account) / "prompt_judgments" / "20261116T103500.000000Z" / "prompt_judgments.sqlite3"
    )

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)

    assert preview.exit_code == 0
    assert "1 run(s) of judgmental analysis layers" in preview.everything_printed
    assert "prompt_judgments" in preview.everything_printed


# ---------------------------------------------------------------------------
# The Antigravity family (goodall.capture.antigravity_family)

ANTIGRAVITY_CONVERSATION = "4a3e57b5-f0cd-4f57-a7d7-6aec01ccd812"


def write_antigravity_conversation(gemini_folder: Path, moments: list[datetime]) -> None:
    """Write one conversation of the Antigravity app, with a step at each of `moments`."""
    transcript = b""
    for moment in moments:
        transcript += (
            json.dumps({"step_index": 0, "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ")}).encode() + b"\n"
        )
    application_folder = gemini_folder / "antigravity"
    logs = application_folder / "brain" / ANTIGRAVITY_CONVERSATION / ".system_generated" / "logs"
    write_session_file(logs / "transcript_full.jsonl", transcript, moments[-1])
    write_session_file(application_folder / "conversations" / f"{ANTIGRAVITY_CONVERSATION}.db", b"SQLite", moments[-1])


def test_deleting_a_work_block_removes_its_antigravity_conversations_and_they_are_never_copied_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    gemini_folder = home_folder / ".gemini"
    run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    write_antigravity_conversation(gemini_folder, [MORNING_START + timedelta(minutes=5)])
    run_goodall(eval_account, monkeypatch, ["stop"], MORNING_END)
    [work_block_id] = work_block_ids(eval_account)
    assert files_under(eval_account.log_directory / "gemini") != []

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert files_under(eval_account.log_directory / "gemini") == []
    # The person goes on with the same conversation in a later work block.
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_antigravity_conversation(
        gemini_folder, [MORNING_START + timedelta(minutes=5), AFTERNOON_START + timedelta(minutes=5)]
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert files_under(eval_account.log_directory / "gemini") == []
    assert "1, because you deleted its copies with goodall delete" in stop.standard_output


# ---------------------------------------------------------------------------
# The Codex family (goodall.capture.codex_family)

CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"


def write_codex_thread(codex_home: Path, moments: list[datetime]) -> None:
    """Write one Codex thread's rollout file, with a record at each of `moments`."""
    rollout = b""
    for moment in moments:
        timestamp = moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        rollout += json.dumps({"timestamp": timestamp, "type": "event_msg", "payload": {}}).encode() + b"\n"
    day_folder = codex_home / "sessions" / "2026" / "11" / "16"
    write_session_file(day_folder / f"rollout-2026-11-16T09-35-00-{CODEX_THREAD}.jsonl", rollout, moments[-1])


def test_deleting_a_work_block_removes_its_codex_threads_and_they_are_never_copied_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    codex_home = home_folder / ".codex"
    run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    write_codex_thread(codex_home, [MORNING_START + timedelta(minutes=5)])
    run_goodall(eval_account, monkeypatch, ["stop"], MORNING_END)
    [work_block_id] = work_block_ids(eval_account)
    assert files_under(eval_account.log_directory / "codex") != []

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert files_under(eval_account.log_directory / "codex") == []
    # The person goes on with the same thread in a later work block.
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_codex_thread(codex_home, [MORNING_START + timedelta(minutes=5), AFTERNOON_START + timedelta(minutes=5)])
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert files_under(eval_account.log_directory / "codex") == []
    assert "1, because you deleted its copies with goodall delete" in stop.standard_output


def test_a_compressed_copy_does_not_stop_either_of_two_work_blocks_from_being_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    codex_home = home_folder / ".codex"
    morning_work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_codex_thread(codex_home, [AFTERNOON_START + timedelta(minutes=5)])
    # An earlier file of the same thread, which Codex compressed. Goodall
    # cannot read it, and its copy never becomes readable.
    compressed = f"rollout-2026-11-01T08-00-00-{CODEX_THREAD}_019ae5b4-11b3-7f22-9d4e-7b8c9d0e1f2a.jsonl.zst"
    write_session_file(
        codex_home / "archived_sessions" / compressed, b"compressed", AFTERNOON_START + timedelta(minutes=1)
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    assert stop.exit_code == 0, stop.everything_printed
    assert len(files_under(eval_account.log_directory / "codex")) == 2
    afternoon_work_block_id = sorted(set(work_block_ids(eval_account)) - {morning_work_block_id})[0]
    later = AFTERNOON_END + timedelta(hours=1)

    delete_morning = run_goodall(
        eval_account, monkeypatch, ["delete", morning_work_block_id, "--delete-captured-data"], later
    )

    assert delete_morning.exit_code == 0, delete_morning.everything_printed
    assert len(files_under(eval_account.log_directory / "codex")) == 2

    delete_afternoon = run_goodall(
        eval_account, monkeypatch, ["delete", afternoon_work_block_id, "--delete-captured-data"], later
    )

    assert delete_afternoon.exit_code == 0, delete_afternoon.everything_printed
    assert files_under(eval_account.log_directory / "codex") == []


def test_a_compressed_copy_with_a_record_inside_a_work_block_is_deleted_with_it_when_goodall_can_read_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The thread's morning file was compressed before the morning's copy
    # was made, then copied whole with the afternoon's file. Read, the
    # compressed copy shows the thread belongs to the morning too.
    stand_in = SimpleNamespace(ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"), ZstdError=gzip.BadGzipFile)
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    codex_home = home_folder / ".codex"
    morning_work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_codex_thread(codex_home, [AFTERNOON_START + timedelta(minutes=5)])
    morning_record = json.dumps({"timestamp": "2026-11-16T09:40:00.000Z", "type": "event_msg", "payload": {}})
    compressed = f"rollout-2026-11-16T09-35-00-{CODEX_THREAD}_019ae5b4-11b3-7f22-9d4e-7b8c9d0e1f2a.jsonl.zst"
    write_session_file(
        codex_home / "archived_sessions" / compressed, gzip.compress(morning_record.encode() + b"\n"), MORNING_END
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    assert stop.exit_code == 0, stop.everything_printed
    assert len(files_under(eval_account.log_directory / "codex")) == 2

    delete_morning = run_goodall(
        eval_account,
        monkeypatch,
        ["delete", morning_work_block_id, "--delete-captured-data"],
        AFTERNOON_END + timedelta(hours=1),
    )

    assert delete_morning.exit_code == 0, delete_morning.everything_printed
    assert files_under(eval_account.log_directory / "codex") == []


# ---------------------------------------------------------------------------
# Sessions goodall started about a work block (goodall.capture.goodall_started_sessions)

ANOTHER_WORK_BLOCK_ID = "20261116T140000Z-ada-lovelace-7f3a9c2e"


def goodall_started_copies(eval_account: EvalAccount) -> Path:
    """Where goodall copies the sessions it started, apart from the work blocks' copies."""
    return eval_account.log_directory / "goodall-started-session-copies"


def start_summary_session(
    eval_account: EvalAccount,
    monkeypatch: pytest.MonkeyPatch,
    about: str | None,
    moment: datetime,
    copy: bool = True,
) -> str:
    """As a model-written summary would: goodall starts a Claude session about a work block, which writes a transcript.

    With `copy`, goodall then copies it, as what started it does once it
    ends; without, its note says it is still to be copied. Returns its id.
    """
    use_eval_account(eval_account, monkeypatch)
    started = goodall_started_sessions.start_goodall_session(
        eval_account.log_directory, moment, "work_block_summary", about
    )
    write_claude_session(eval_account, started.agent_session_id, [moment + timedelta(seconds=5)], "sdk-cli")
    if copy:
        copied = agent_session_copies.copy_goodall_started_session(
            eval_account.log_directory, started.agent_session_id, moment + timedelta(minutes=1)
        )
        assert copied.problems == []
    return started.agent_session_id


def test_deleting_a_work_block_deletes_the_copies_of_the_sessions_goodall_started_about_it_and_keeps_their_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    about_it = start_summary_session(eval_account, monkeypatch, work_block_id, MORNING_END + timedelta(minutes=10))
    about_another = start_summary_session(
        eval_account, monkeypatch, ANOTHER_WORK_BLOCK_ID, MORNING_END + timedelta(minutes=20)
    )
    about_none = start_summary_session(eval_account, monkeypatch, None, MORNING_END + timedelta(minutes=30))
    # An earlier copy of it, kept aside when goodall copied it again.
    superseded = (
        goodall_started_copies(eval_account)
        / "superseded-transcripts"
        / "20261116T110000.000000Z"
        / PROJECT_FOLDER_NAME
        / f"{about_it}.jsonl"
    )
    superseded.parent.mkdir(parents=True)
    superseded.write_bytes(record_line(about_it, MORNING_END + timedelta(minutes=10)))

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    left = files_under(goodall_started_copies(eval_account))
    assert left != []
    for relative_path in left:
        assert about_it not in relative_path
    assert any(about_another in relative_path for relative_path in left)
    assert any(about_none in relative_path for relative_path in left)
    document = json.loads(delete.standard_output)
    assert document["goodall_started_sessions"] == [{"app_family": "Claude", "id": about_it}]
    assert {"kind": "goodall_started_session_copies", "files": 4, "rebuild_command": None} in document["kinds"]
    # Claude Code still holds it, so it is never copied again.
    assert agent_session_copies.read_deleted_agent_sessions(eval_account.log_directory) == {
        ("Claude", DELETED_SESSION),
        ("Claude", about_it),
    }
    # Its record stays, so a session still running is still known as goodall's.
    assert (eval_account.log_directory / "goodall-started-sessions" / f"{about_it}.json").is_file()


def test_an_unreadable_folder_of_the_sessions_goodall_started_is_named_once_and_nothing_is_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    start_summary_session(eval_account, monkeypatch, work_block_id, MORNING_END + timedelta(minutes=10))
    folder = eval_account.log_directory / "goodall-started-sessions"
    log_files_before = files_under(eval_account.log_directory)
    folder.chmod(0)
    try:
        delete = run_goodall(
            eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
        )
    finally:
        folder.chmod(0o700)

    assert delete.exit_code == 1
    assert "Nothing was deleted" in delete.everything_printed
    assert delete.everything_printed.count("The records of the sessions goodall started") == 1
    assert files_under(eval_account.log_directory) == log_files_before


def test_the_preview_names_the_sessions_goodall_started_about_the_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    start_summary_session(eval_account, monkeypatch, work_block_id, MORNING_END + timedelta(minutes=10))

    preview = run_goodall(eval_account, monkeypatch, ["delete", work_block_id], AFTERNOON_START)

    assert preview.exit_code == 0
    assert "Sessions goodall started 1 (3 files)" in preview.everything_printed
    assert "for these 2 agent session(s)" in preview.everything_printed


def test_a_session_goodall_started_about_the_work_block_and_still_to_copy_is_never_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    about_it = start_summary_session(
        eval_account, monkeypatch, work_block_id, MORNING_END + timedelta(minutes=10), copy=False
    )
    to_copy_note = goodall_started_sessions.to_copy_note(eval_account.log_directory, about_it)
    assert to_copy_note.is_file()

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert not to_copy_note.exists()
    # Should the session put its note back, the note is used up and nothing is copied.
    to_copy_note.write_text((eval_account.log_directory / "goodall-started-sessions" / f"{about_it}.json").read_text())
    later = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, AFTERNOON_END + timedelta(hours=1))
    assert later.problems == []
    assert files_under(goodall_started_copies(eval_account)) == []
    assert not to_copy_note.exists()


def test_a_session_goodall_started_about_another_block_inside_this_ones_time_is_left_while_its_copy_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A summary of another work block, run during this one: while this work
    # block's copy is still waiting, goodall looks through Claude Code's own
    # folder for sessions inside its time, and must pass over goodall's.
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    about_another = start_summary_session(
        eval_account, monkeypatch, ANOTHER_WORK_BLOCK_ID, MORNING_START + timedelta(minutes=20)
    )
    about_none = start_summary_session(eval_account, monkeypatch, None, MORNING_START + timedelta(minutes=30))
    copies_before = files_under(goodall_started_copies(eval_account))
    shutil.rmtree(eval_account.copied_transcripts)
    agent_session_copies.note_work_block_to_copy(eval_account.log_directory, work_block_id, MORNING_START, MORNING_END)

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data", "--json"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert agent_session_copies.read_deleted_agent_sessions(eval_account.log_directory) == {("Claude", DELETED_SESSION)}
    assert files_under(goodall_started_copies(eval_account)) == copies_before
    document = json.loads(delete.standard_output)
    assert document["agent_sessions"] == [{"app_family": "Claude", "id": DELETED_SESSION}]
    assert document["goodall_started_sessions"] == []
    assert about_another not in delete.standard_output
    assert about_none not in delete.standard_output


def test_a_record_of_a_session_goodall_started_that_cannot_be_read_stops_the_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    start_summary_session(eval_account, monkeypatch, work_block_id, MORNING_END + timedelta(minutes=10))
    unreadable = eval_account.log_directory / "goodall-started-sessions" / f"{KEPT_SESSION}.json"
    unreadable.write_text("not a record\n")
    log_files_before = files_under(eval_account.log_directory)

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 1
    assert "Nothing was deleted" in delete.everything_printed
    assert KEPT_SESSION in delete.everything_printed
    assert files_under(eval_account.log_directory) == log_files_before


# ---------------------------------------------------------------------------
# A session goodall started that the person went on to work in


def record_an_afternoon_work_block_resuming(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, claude_session: str, earlier_moment: datetime
) -> str:
    """An afternoon work block in which the person resumes `claude_session`, which wrote at `earlier_moment` before.

    The resume leaves a heartbeat, as a prompt in any session does, and one
    more record in Claude Code's own transcript. Returns the work block's id.
    """
    ids_before = work_block_ids(eval_account)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    write_claude_session(
        eval_account, claude_session, [earlier_moment, AFTERNOON_START + timedelta(minutes=5)], "sdk-cli"
    )
    run_hook(eval_account, monkeypatch, claude_session, AFTERNOON_START + timedelta(minutes=6))
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    assert stop.exit_code == 0, stop.everything_printed
    [afternoon_id] = [
        work_block_id for work_block_id in work_block_ids(eval_account) if work_block_id not in ids_before
    ]
    return afternoon_id


def start_ended_summary_session(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, about: str | None, moment: datetime
) -> str:
    """A summary session goodall started, whose run has ended and which goodall has copied. Returns its id."""
    agent_session_id = start_summary_session(eval_account, monkeypatch, about, moment)
    goodall_started_sessions.remove_run_notes(eval_account.log_directory, agent_session_id)
    return agent_session_id


def test_deleting_a_work_block_deletes_the_copy_of_a_session_goodall_started_that_the_person_resumed_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    summary_moment = MORNING_END + timedelta(minutes=10)
    about_the_morning = start_ended_summary_session(eval_account, monkeypatch, morning_id, summary_moment)
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, MORNING_END + timedelta(minutes=20))
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_the_morning, summary_moment + timedelta(seconds=5)
    )
    # The afternoon's copying put the person's work in goodall's own folder of copies.
    copied_transcript = (
        goodall_started_copies(eval_account) / "transcripts" / PROJECT_FOLDER_NAME / f"{about_the_morning}.jsonl"
    )
    assert copied_transcript.read_bytes().count(b"\n") == 2

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", afternoon_id, "--delete-captured-data", "--json"], AFTERNOON_END
    )

    assert delete.exit_code == 0, delete.everything_printed
    left = files_under(goodall_started_copies(eval_account))
    for relative_path in left:
        assert about_the_morning not in relative_path
    # One that has no record inside the afternoon, and is not about it, keeps its copy.
    assert any(about_none in relative_path for relative_path in left)
    document = json.loads(delete.standard_output)
    assert document["goodall_started_sessions"] == [{"app_family": "Claude", "id": about_the_morning}]
    # It is goodall's session, so it is listed once, and not among the person's own.
    assert document["agent_sessions"] == []
    # Claude Code still holds it, so it is never copied again.
    assert agent_session_copies.read_deleted_agent_sessions(eval_account.log_directory) == {
        ("Claude", about_the_morning)
    }
    # Its record stays, and so does everything the morning captured.
    assert (eval_account.log_directory / "goodall-started-sessions" / f"{about_the_morning}.json").is_file()
    assert f"{PROJECT_FOLDER_NAME}/{DELETED_SESSION}.jsonl" in files_under(eval_account.copied_transcripts)
    assert document["other_work_block_ids_that_lost_transcripts"] == []


def test_deleting_a_work_block_deletes_the_copy_of_a_fork_the_person_made_of_a_session_goodall_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `claude --resume <id> --fork-session` copies goodall's opening into a
    # session of a new id, which no record names. Copying keeps it apart,
    # as goodall's own session is kept (goodall-qroj), so deleting the work
    # block it was used in must find it there.
    eval_account = make_eval_account(tmp_path)
    summary_moment = MORNING_START
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    fork_contents = record_line(FORKED_SESSION, summary_moment + timedelta(seconds=5), "sdk-cli")
    copied_reply = {
        "type": "assistant",
        "sessionId": FORKED_SESSION,
        "requestSessionId": about_none,
        "timestamp": (summary_moment + timedelta(seconds=6)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "message": {"content": [{"type": "text", "text": "synthetic"}]},
    }
    fork_contents += json.dumps(copied_reply).encode("utf-8") + b"\n"
    fork_contents += record_line(FORKED_SESSION, AFTERNOON_START + timedelta(minutes=5))
    write_session_file(
        eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{FORKED_SESSION}.jsonl",
        fork_contents,
        AFTERNOON_START + timedelta(minutes=5),
    )
    run_hook(eval_account, monkeypatch, FORKED_SESSION, AFTERNOON_START + timedelta(minutes=6))
    stop = run_goodall(eval_account, monkeypatch, ["stop"], AFTERNOON_END)
    assert stop.exit_code == 0, stop.everything_printed
    [afternoon_id] = work_block_ids(eval_account)
    assert f"transcripts/{PROJECT_FOLDER_NAME}/{FORKED_SESSION}.jsonl" in files_under(
        goodall_started_copies(eval_account)
    )

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", afternoon_id, "--delete-captured-data", "--json"], AFTERNOON_END
    )

    assert delete.exit_code == 0, delete.everything_printed
    left = files_under(goodall_started_copies(eval_account))
    for relative_path in left:
        assert FORKED_SESSION not in relative_path
    # Goodall's own session was not used in the afternoon, and keeps its copy.
    assert any(about_none in relative_path for relative_path in left)
    document = json.loads(delete.standard_output)
    assert document["agent_sessions"] == [{"app_family": "Claude", "id": FORKED_SESSION}]
    assert document["goodall_started_sessions"] == []


def test_the_preview_counts_a_session_goodall_started_that_the_person_resumed_in_the_work_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    summary_moment = MORNING_START
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_none, summary_moment + timedelta(seconds=5)
    )
    copies_before = files_under(goodall_started_copies(eval_account))

    preview = run_goodall(eval_account, monkeypatch, ["delete", afternoon_id], AFTERNOON_END)

    assert preview.exit_code == 0
    assert "Sessions goodall started 1 (3 files)" in preview.everything_printed
    assert "Agent sessions" not in preview.standard_output
    assert files_under(goodall_started_copies(eval_account)) == copies_before


def test_a_session_goodall_started_and_resumed_in_two_work_blocks_is_deleted_whole_and_the_other_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    evening_start = AFTERNOON_END + timedelta(hours=2)
    summary_moment = MORNING_START
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_none, summary_moment + timedelta(seconds=5)
    )
    # In the evening the person works in goodall's session again.
    run_goodall(eval_account, monkeypatch, ["start"], evening_start)
    write_claude_session(
        eval_account,
        about_none,
        [
            summary_moment + timedelta(seconds=5),
            AFTERNOON_START + timedelta(minutes=5),
            evening_start + timedelta(minutes=5),
        ],
        "sdk-cli",
    )
    run_hook(eval_account, monkeypatch, about_none, evening_start + timedelta(minutes=6))
    run_goodall(eval_account, monkeypatch, ["stop"], evening_start + timedelta(hours=1))
    [evening_id] = [work_block_id for work_block_id in work_block_ids(eval_account) if work_block_id != afternoon_id]

    delete = run_goodall(
        eval_account,
        monkeypatch,
        ["delete", afternoon_id, "--delete-captured-data", "--json"],
        evening_start + timedelta(hours=2),
    )

    assert delete.exit_code == 0, delete.everything_printed
    # A transcript is never cut: the evening's records in it go too, and the evening is named.
    assert files_under(goodall_started_copies(eval_account)) == []
    document = json.loads(delete.standard_output)
    assert document["other_work_block_ids_that_lost_transcripts"] == [evening_id]
    tombstone = json.loads((eval_account.record_repo / "work-blocks" / f"{afternoon_id}.json").read_text())
    assert tombstone["other_work_block_ids_that_lost_transcripts"] == [evening_id]


def test_deleting_the_work_block_a_session_goodall_started_is_about_names_the_work_block_the_person_resumed_it_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    summary_moment = MORNING_END + timedelta(minutes=10)
    about_the_morning = start_ended_summary_session(eval_account, monkeypatch, morning_id, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_the_morning, summary_moment + timedelta(seconds=5)
    )

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", morning_id, "--delete-captured-data", "--json"], AFTERNOON_END
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert files_under(goodall_started_copies(eval_account)) == []
    document = json.loads(delete.standard_output)
    assert document["goodall_started_sessions"] == [{"app_family": "Claude", "id": about_the_morning}]
    # The afternoon's work in that session went with it.
    assert document["other_work_block_ids_that_lost_transcripts"] == [afternoon_id]


def test_a_session_goodall_started_that_the_person_resumed_in_a_work_block_still_to_copy_is_never_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    summary_moment = MORNING_START
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_none, summary_moment + timedelta(seconds=5)
    )
    # As if the afternoon's copying had not happened yet: only goodall's own copy of its run is there.
    shutil.rmtree(goodall_started_copies(eval_account))
    agent_session_copies.copy_goodall_started_session(eval_account.log_directory, about_none, AFTERNOON_END)
    agent_session_copies.note_work_block_to_copy(
        eval_account.log_directory, afternoon_id, AFTERNOON_START, AFTERNOON_END
    )

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", afternoon_id, "--delete-captured-data", "--json"], AFTERNOON_END
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert files_under(goodall_started_copies(eval_account)) == []
    document = json.loads(delete.standard_output)
    assert document["goodall_started_sessions"] == [{"app_family": "Claude", "id": about_none}]
    assert document["agent_sessions"] == []
    later = agent_session_copies.copy_ended_work_blocks(eval_account.log_directory, AFTERNOON_END + timedelta(hours=2))
    assert later.problems == []
    assert files_under(goodall_started_copies(eval_account)) == []


# ---------------------------------------------------------------------------
# The plan itself, asked directly (goodall.capture.work_block_deletion)


def plan_for(eval_account: EvalAccount, work_block_id: str, now: datetime) -> work_block_deletion.DeletionPlan:
    """The plan `goodall delete` would make for one work block, without printing or deleting anything."""
    state = work_block_records.work_block_state(eval_account.record_repo, eval_account.log_directory, work_block_id)
    assert isinstance(state, work_block_records.Recorded | work_block_records.Waiting)
    work_block = work_block_deletion.work_block_to_delete(state)
    return work_block_deletion.plan_deletion(eval_account.record_repo, eval_account.log_directory, work_block, now)


def test_the_plan_takes_a_resumed_session_goodall_started_once_with_its_copies_and_its_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    summary_moment = MORNING_START
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_none, summary_moment + timedelta(seconds=5)
    )
    # The hook put back the note that it is still to be copied.
    to_copy_note = goodall_started_sessions.to_copy_note(eval_account.log_directory, about_none)
    to_copy_note.parent.mkdir(parents=True, exist_ok=True)
    to_copy_note.write_text("{}\n")

    plan = plan_for(eval_account, afternoon_id, AFTERNOON_END)

    assert plan.problems == []
    assert plan.agent_sessions == []
    [goodall_started] = plan.goodall_started_sessions
    assert goodall_started.id == about_none
    copies_root = goodall_started_copies(eval_account)
    assert goodall_started.places != []
    for place in goodall_started.places:
        assert place.is_relative_to(copies_root)
    places_by_kind = {}
    for kind in plan.kinds:
        places_by_kind[kind.kind] = kind.places
    assert places_by_kind[work_block_deletion.GOODALL_STARTED_SESSION_COPIES] == goodall_started.places
    assert to_copy_note in places_by_kind[work_block_deletion.BOOKKEEPING]
    assert work_block_deletion.AGENT_SESSION_COPIES not in places_by_kind


def test_the_plan_takes_a_resumed_session_goodall_started_whose_copies_are_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The work block's record lists it, so it is still kept from ever being copied again.
    eval_account = make_eval_account(tmp_path)
    summary_moment = MORNING_START
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_none, summary_moment + timedelta(seconds=5)
    )
    shutil.rmtree(goodall_started_copies(eval_account))

    plan = plan_for(eval_account, afternoon_id, AFTERNOON_END)

    assert plan.problems == []
    assert plan.agent_sessions == []
    [goodall_started] = plan.goodall_started_sessions
    assert goodall_started.id == about_none
    assert goodall_started.places == []


def test_the_plan_does_not_name_a_work_block_that_goodalls_own_run_fell_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Goodall ran the session during the morning's work block, and the
    # person worked in it only in the afternoon: the morning lost nothing.
    eval_account = make_eval_account(tmp_path)
    morning_id = record_a_morning_work_block(eval_account, monkeypatch)
    summary_moment = MORNING_START + timedelta(minutes=20)
    about_none = start_ended_summary_session(eval_account, monkeypatch, None, summary_moment)
    afternoon_id = record_an_afternoon_work_block_resuming(
        eval_account, monkeypatch, about_none, summary_moment + timedelta(seconds=5)
    )

    afternoon_plan = plan_for(eval_account, afternoon_id, AFTERNOON_END)
    morning_plan = plan_for(eval_account, morning_id, AFTERNOON_END)

    assert [session.id for session in afternoon_plan.goodall_started_sessions] == [about_none]
    assert afternoon_plan.other_work_block_ids_that_lost_transcripts == []
    # And deleting the morning leaves it, though it has a record inside the morning.
    assert morning_plan.goodall_started_sessions == []
    assert [session.id for session in morning_plan.agent_sessions] == [DELETED_SESSION]


def test_deleting_a_work_block_removes_its_time_limit_extensions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # goodall keep-recording (goodall-fs9.30.1) leaves one line per extension of the time limit.
    eval_account = make_eval_account(tmp_path)
    work_block_id = record_a_morning_work_block(eval_account, monkeypatch)
    extensions_file = work_blocks.WorkBlockFiles(eval_account.log_directory).time_limit_extensions_file(work_block_id)
    extensions_file.parent.mkdir(parents=True, exist_ok=True)
    extensions_file.write_text('{"at": "2026-11-16T10:25:00Z"}\n')

    delete = run_goodall(
        eval_account, monkeypatch, ["delete", work_block_id, "--delete-captured-data"], AFTERNOON_START
    )

    assert delete.exit_code == 0, delete.everything_printed
    assert not extensions_file.exists()

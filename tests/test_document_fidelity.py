"""Outside-in tests for the `document_fidelity` analysis layer: `goodall analyze document_fidelity`.

Each test runs goodall the way a person would, in this process, with a
captured terminal, the fake runner and a clock the test sets. A work block is
started and stopped around a synthetic Claude session in which the agent
edits one file twice, so `goodall stop` copies the transcript and Claude
Code's file-history backups into the log directory and builds the timeline.
The test then runs the layer and reads its table.

The Claude session is shaped as Claude Code 2.1 writes one (seen in the
development account on 2026-11-30): a `file-history-snapshot` line follows
each prompt, its `messageId` is the prompt's `uuid`, and it lists the latest
backup of each file the agent has edited, taken when the prompt was sent.
The first backup of a file (`@v1`), taken just before the agent's first edit
of it, is on the disk but in no snapshot line. Backups are named
`<first 16 hex digits of the SHA-256 of the file's path>@v<version>`.

Every record here is synthetic. The texts in PRIVATE_TEXTS stand for what a
person or a website could have written; none may reach the layer's database.
"""

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall import cli, exit_codes
from goodall.fake_runner import FakeRunner, PretendProgram
from goodall.terminal import Terminal

PROJECT_FOLDER_NAME = "-Users-ada-work"
CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
WORKSTREAM = "synthetic-workstream"

BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)
SESSION_START = BLOCK_START + timedelta(minutes=5)
ANALYZED_AT = BLOCK_END + timedelta(minutes=5)

FILE_PATH = "/Users/ada/work/SYNTHETIC-PATH/shortlist.md"
FILE_KEY = hashlib.sha256(FILE_PATH.encode("utf-8")).hexdigest()[:16]
FIRST_PROMPT = "SYNTHETIC-PROMPT list three short domain names in the shortlist"
SECOND_PROMPT = "SYNTHETIC-PROMPT rewrite the shortlist with prices"
PRIVATE_TEXTS = ["SYNTHETIC", "shortlist", "/Users/ada", "domain"]

EVAL_CONFIG_TEXT = f"""\
schema_version = 1
name = "goodall-pilot"
description = "A test eval."
workstreams = ["{WORKSTREAM}"]
intervention_categories = ["infrastructure", "agent-limitation"]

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

    record_repo: Path
    log_directory: Path
    claude_config_directory: Path

    @property
    def analyses_folder(self) -> Path:
        return self.log_directory / "analyses"


def git(working_directory: Path, *arguments: str) -> None:
    """Run git for the test's own setup, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    subprocess.run(["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True)


@pytest.fixture
def eval_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """Local settings, a record repo holding the eval config, a log directory, and an empty Claude projects folder."""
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
        f'main_workstream = "{WORKSTREAM}"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    claude_config_directory = tmp_path / "claude-config"
    (claude_config_directory / "projects").mkdir(parents=True)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_config_directory))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    return EvalAccount(record_repo, log_directory, claude_config_directory)


@dataclass(frozen=True)
class GoodallRun:
    """What one run of a goodall command did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        return self.standard_output + "\n" + self.standard_error

    def json_document(self) -> dict[str, object]:
        document: dict[str, object] = json.loads(self.standard_output)
        return document


def run_goodall(arguments: list[str], now: datetime) -> GoodallRun:
    """Run a goodall command in this process at the moment `now`, with a captured terminal and the fake runner."""
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    # goodall start's telemetry receiver, which these tests do not look at.
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.telemetry_receiver"], lambda: PretendProgram(ready_line='{"port": 4318}')
    )
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def claude_timestamp(moment: datetime) -> str:
    """A moment as the Claude family writes it: UTC to the millisecond, ending in Z."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def session_lines() -> list[dict[str, object]]:
    """Two turns: the agent edits the file after the first prompt, and rewrites it, failing, after the second."""
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "cli", "version": "2.1.274", "cwd": "/Users/ada/work"}

    def prompt(uuid: str, text: str, at: datetime) -> dict[str, object]:
        return {
            **shared,
            "type": "user",
            "uuid": uuid,
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": text},
            "timestamp": claude_timestamp(at),
        }

    def snapshot(prompt_uuid: str, at: datetime, backups: dict[str, object]) -> dict[str, object]:
        return {
            "type": "file-history-snapshot",
            "messageId": prompt_uuid,
            "isSnapshotUpdate": False,
            "snapshot": {"messageId": prompt_uuid, "trackedFileBackups": backups, "timestamp": claude_timestamp(at)},
        }

    def tool_call(
        uuid: str, tool_use_id: str, name: str, tool_input: dict[str, object], at: datetime
    ) -> dict[str, object]:
        return {
            **shared,
            "type": "assistant",
            "uuid": uuid,
            "message": {
                "role": "assistant",
                "model": "example-model",
                "content": [
                    {"type": "text", "text": "SYNTHETIC-REPLY editing the shortlist"},
                    {"type": "tool_use", "id": tool_use_id, "name": name, "input": tool_input},
                ],
            },
            "timestamp": claude_timestamp(at),
        }

    def tool_result(uuid: str, tool_use_id: str, is_error: bool, at: datetime) -> dict[str, object]:
        return {
            **shared,
            "type": "user",
            "uuid": uuid,
            "message": {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_use_id,
                        "content": "SYNTHETIC-RESULT",
                        "is_error": is_error,
                    }
                ],
            },
            "timestamp": claude_timestamp(at),
        }

    second_prompt_at = SESSION_START + timedelta(minutes=2)
    return [
        prompt("u-1", FIRST_PROMPT, SESSION_START),  # line 1
        snapshot("u-1", SESSION_START, {}),  # line 2
        tool_call(  # line 3
            "a-3",
            "toolu_edit",
            "Edit",
            {"file_path": FILE_PATH, "old_string": "SYNTHETIC-OLD", "new_string": "SYNTHETIC-NEW"},
            SESSION_START + timedelta(seconds=10),
        ),
        tool_result("u-4", "toolu_edit", False, SESSION_START + timedelta(seconds=11)),  # line 4
        prompt("u-5", SECOND_PROMPT, second_prompt_at),  # line 5
        snapshot(  # line 6
            "u-5",
            second_prompt_at,
            {
                "SYNTHETIC-PATH/shortlist.md": {
                    "backupFileName": f"{FILE_KEY}@v2",
                    "version": 2,
                    "backupTime": claude_timestamp(second_prompt_at),
                }
            },
        ),
        tool_call(  # line 7
            "a-7",
            "toolu_write",
            "Write",
            {"file_path": FILE_PATH, "content": "SYNTHETIC-CONTENT"},
            second_prompt_at + timedelta(seconds=10),
        ),
        tool_result("u-8", "toolu_write", True, second_prompt_at + timedelta(seconds=11)),  # line 8
    ]


def write_claude_session(eval_account: EvalAccount) -> None:
    """Write the Claude session, and its file-history backups, where Claude Code would."""
    transcript = eval_account.claude_config_directory / "projects" / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in session_lines()))
    backups = eval_account.claude_config_directory / "file-history" / CLAUDE_SESSION
    backups.mkdir(parents=True)
    (backups / f"{FILE_KEY}@v1").write_text("SYNTHETIC-SHORTLIST before the agent's first edit\n")
    (backups / f"{FILE_KEY}@v2").write_text("SYNTHETIC-SHORTLIST as the first turn left it\n")
    last_written_at = (SESSION_START + timedelta(minutes=3)).timestamp()
    os.utime(transcript, (last_written_at, last_written_at))


def run_a_work_block(eval_account: EvalAccount) -> None:
    """Start a work block, hold the Claude session in it, and stop it, which copies it and builds the timeline."""
    start = run_goodall(["start"], BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account)
    stop = run_goodall(["stop"], BLOCK_END)
    assert stop.exit_code == 0, stop.standard_error


def fingerprint(folder: Path, leave_out: Path | None = None) -> dict[str, str]:
    """Every file under `folder`, by its path inside it, with a hash of its bytes; `leave_out` is skipped."""
    fingerprints = {}
    for path in sorted(folder.rglob("*")):
        if leave_out is not None and path.is_relative_to(leave_out):
            continue
        if path.is_file():
            fingerprints[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprints


def read_rows(database_file: Path, table_name: str) -> list[dict[str, object]]:
    connection = sqlite3.connect(database_file)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(f"SELECT * FROM {table_name} ORDER BY id")]
    finally:
        connection.close()


def test_goodall_analyze_document_fidelity_finds_each_delegated_edit_with_its_prompt_result_and_before_state(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    log_directory_before = fingerprint(eval_account.log_directory)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    document = analyze.json_document()
    assert document["layer"] == "document_fidelity"
    assert document["kind"] == "factual"
    assert document["rules_version"] == "1"
    assert document["counts"] == {"delegated_edits": 2, "with_instruction": 2, "with_before_state": 2}
    output = document["output"]
    assert output == str(eval_account.analyses_folder / "document_fidelity" / "document_fidelity.sqlite3")
    transcript_path = f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl"
    common = {"kept_in": "log_directory", "path": transcript_path, "content_block": 1, "kind": "tool_call"}
    prompt_common = {"prompt_kept_in": "log_directory", "prompt_path": transcript_path, "prompt_content_block": None}
    result_common = {"result_kept_in": "log_directory", "result_path": transcript_path, "result_content_block": 0}
    assert read_rows(Path(str(output)), "delegated_edits") == [
        {
            "id": 1,
            **common,
            "position": 3,
            **prompt_common,
            "prompt_position": 1,
            "prompt_kind": "typed_prompt",
            **result_common,
            "result_position": 4,
            "result_kind": "tool_result",
            "tool_name": "Edit",
            "file_key": FILE_KEY,
            "before_backup_version": 1,
            "instruction_found": 1,
            "before_state_found": 1,
            "result_outcome": "ok",
            "edited_at": "2026-11-16T09:35:10.000000Z",
        },
        {
            "id": 2,
            **common,
            "position": 7,
            **prompt_common,
            "prompt_position": 5,
            "prompt_kind": "typed_prompt",
            **result_common,
            "result_position": 8,
            "result_kind": "tool_result",
            "tool_name": "Write",
            "file_key": FILE_KEY,
            "before_backup_version": 2,
            "instruction_found": 1,
            "before_state_found": 1,
            "result_outcome": "error",
            "edited_at": "2026-11-16T09:37:10.000000Z",
        },
    ]
    # The raw records, the timeline and the record repo are as they were.
    assert fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder) == log_directory_before


def test_the_document_fidelity_database_holds_no_text_a_person_or_a_website_wrote(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    database_bytes = Path(str(analyze.json_document()["output"])).read_bytes()
    for private_text in PRIVATE_TEXTS:
        assert private_text.encode("utf-8") not in database_bytes
    for private_text in PRIVATE_TEXTS:
        assert private_text not in analyze.everything_printed

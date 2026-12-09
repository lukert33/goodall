"""A made-up account with ended work blocks in it, for the tests of the work block page and its summary.

Everything here is invented: the people, the prompts, the replies and the
paths. A test calls `make_account` for the folders and local settings, then
`write_work_block` for each work block it needs. What is written is what
goodall itself leaves behind (a work block's record in the record repo, a
copy of a Claude session in the log directory, a note, a marked mistake), so
the timeline is built from it by goodall's own code, never by the test.
"""

import json
import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import records

CONTRIBUTOR = "ada-lovelace"
WORKSTREAM = "research"
SESSION_ID = "0f3a9c2e-1b4d-4e6f-8a7b-9c0d1e2f3a4b"
PROJECT_FOLDER = "-Users-ada-garden-planner"

PROMPT_TEXT = "Please add a watering schedule to the garden planner."
REPLY_TEXT = "I added a watering schedule for each bed and a test for it."
NOTE_TEXT = "Chose weekly watering because the beds are small."
MISTAKE_TEXT = "The agent changed the planting dates without asking."

EVAL_CONFIG_TEXT = f"""\
schema_version = 2
name = "garden-pilot"
description = "A made-up eval."
workstreams = ["{WORKSTREAM}"]

[[contributors]]
id = "{CONTRIBUTOR}"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/example-org/garden-planner"
paths = ["**"]
"""


@dataclass(frozen=True)
class Account:
    record_repo: Path
    log_directory: Path


def git(working_directory: Path, *arguments: str) -> str:
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=working_directory, env=environment, capture_output=True, text=True, check=True
    )
    return completed.stdout


def make_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    """Local settings, a record repo holding the eval config, and an empty log directory, all inside tmp_path."""
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    (record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        f'contributor = "{CONTRIBUTOR}"\n'
        f'main_workstream = "{WORKSTREAM}"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    # The record repo is committed to the way goodall leaves it: clean.
    return Account(record_repo, log_directory)


def claude_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def transcript_lines(
    first_at: datetime, session_id: str, prompt: str, reply: str, extra: str | None = None
) -> list[dict[str, object]]:
    """A short Claude session: a prompt, thinking, one tool call that works, one that fails, and a reply."""
    shared = {"sessionId": session_id, "entrypoint": "claude-desktop", "cwd": "/Users/ada/garden-planner"}
    shared["version"] = "2.1.274"
    timed: list[dict[str, object]] = [
        {"type": "user", "uuid": "u-1", "origin": {"kind": "human"}, "message": {"role": "user", "content": prompt}},
        assistant("a-2", {"type": "thinking", "thinking": "Private reasoning about beds.", "signature": "x"}),
        assistant(
            "a-3", {"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {"file_path": "/tmp/beds.txt"}}
        ),
        user_result("u-4", {"type": "tool_result", "tool_use_id": "toolu_1", "content": "bed list"}),
        assistant("a-5", {"type": "tool_use", "id": "toolu_2", "name": "Bash", "input": {"command": "pytest"}}),
        user_result("u-6", {"type": "tool_result", "tool_use_id": "toolu_2", "content": "1 failed", "is_error": True}),
        assistant("a-7", {"type": "text", "text": reply}),
    ]
    if extra is not None:
        timed.append(
            {"type": "user", "uuid": "u-8", "origin": {"kind": "human"}, "message": {"role": "user", "content": extra}}
        )
    lines: list[dict[str, object]] = []
    for number, line in enumerate(timed):
        lines.append({**shared, **line, "timestamp": claude_timestamp(first_at + timedelta(seconds=10 * number))})
    return lines


def assistant(entry_id: str, content_block: dict[str, object]) -> dict[str, object]:
    message = {"role": "assistant", "model": "example-model", "content": [content_block]}
    return {"type": "assistant", "uuid": entry_id, "message": message}


def user_result(entry_id: str, content_block: dict[str, object]) -> dict[str, object]:
    return {"type": "user", "uuid": entry_id, "message": {"role": "user", "content": [content_block]}}


def write_work_block(
    account: Account,
    started_at: datetime,
    minutes: int = 30,
    prompt: str = PROMPT_TEXT,
    reply: str = REPLY_TEXT,
    session_id: str = SESSION_ID,
    with_note: bool = False,
    with_mistake: bool = False,
    extra_prompt: str | None = None,
) -> str:
    """Write an ended work block and what it left behind; return its id.

    The Claude session starts five minutes in and has one line every ten seconds.
    """
    ended_at = started_at + timedelta(minutes=minutes)
    machine = records.MachineFacts("example-mac", "26.1", "0.0.1", None)
    work_block = records.build_work_block_record(
        CONTRIBUTOR, WORKSTREAM, started_at, machine, ended_at=ended_at, end_state="clean"
    )
    work_block_file = account.record_repo / records.relative_path_for(work_block)
    work_block_file.parent.mkdir(exist_ok=True)
    work_block_file.write_text(records.render_record(work_block))

    transcript = account.log_directory / "transcripts" / PROJECT_FOLDER / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    lines = transcript_lines(started_at + timedelta(minutes=5), session_id, prompt, reply, extra_prompt)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))

    if with_note:
        note = records.build_note(
            CONTRIBUTOR, started_at + timedelta(minutes=10), started_at + timedelta(minutes=10), NOTE_TEXT
        )
        note_file = account.record_repo / records.relative_path_for(note)
        note_file.parent.mkdir(exist_ok=True)
        note_file.write_text(records.render_record(note))
    if with_mistake:
        mistake = records.build_mistake(
            CONTRIBUTOR, started_at + timedelta(minutes=12), MISTAKE_TEXT, work_block_id=work_block.id
        )
        mistake_file = account.record_repo / records.relative_path_for(mistake)
        mistake_file.parent.mkdir(exist_ok=True)
        mistake_file.write_text(records.render_record(mistake))
    git(account.record_repo, "add", "--all")
    git(account.record_repo, "commit", "--quiet", "-m", "Record a work block")
    return work_block.id

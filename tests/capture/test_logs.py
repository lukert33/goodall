"""Outside-in tests for `goodall logs`: browse an eval's work blocks and raw records, changing nothing.

Each test records work blocks the way a person would, with `goodall start`,
the Claude Code hook, `goodall annotate`, `goodall mistake mark`, `goodall
fixblock` and `goodall stop`, all in this process with the fake runner, a
clock the test sets, a log directory in tmp_path and a real git record
repo. Between the commands the test writes what Claude Code and the
telemetry receiver would have written. Then it runs `goodall logs` and
checks only what the person would observe. Every record is synthetic.

`goodall logs` is strictly read-only, so the first test snapshots every
file and folder in the log directory and the record repo before and after
each form of the command, with starting a program and opening a socket
made to fail.
"""

import contextlib
import dataclasses
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import agent_session_copies, hook, logs_command, records, telemetry_receipts
from goodall.capture.source_applications import AgentSession
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.terminal import Terminal

PROJECT_FOLDER_NAME = "-Users-ada-work"
MORNING_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
AFTERNOON_SESSION = "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3"

MORNING_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
MORNING_END = MORNING_START + timedelta(hours=1)
AFTERNOON_START = datetime(2026, 11, 16, 14, 0, tzinfo=UTC)
# Long after the afternoon work block's last heartbeat: nobody stopped it,
# so it is overdue, and only `goodall status` or the next start or stop closes it.
EVENING = AFTERNOON_START + timedelta(hours=5)

WELL_FORMED_UNKNOWN_ID = "20261101T080000Z-ada-lovelace-00000000"

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["research", "writing"]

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


@dataclass(frozen=True)
class RecordedEval:
    """An eval with one ended work block in the morning and an overdue one in the afternoon."""

    eval_account: EvalAccount
    morning_id: str
    afternoon_id: str

    @property
    def morning_transcript(self) -> str:
        """The copied morning transcript's path, relative to the log directory, as `goodall logs` names it."""
        return f"transcripts/{PROJECT_FOLDER_NAME}/{MORNING_SESSION}.jsonl"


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


def git(working_directory: Path, *arguments: str) -> str:
    """Run git for the test's own setup, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True, text=True
    )
    return completed.stdout


def make_eval_account(tmp_path: Path) -> EvalAccount:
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
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    claude_config_directory = tmp_path / "claude-config"
    eval_account = EvalAccount(config_directory, record_repo, log_directory, claude_config_directory)
    eval_account.projects_folder.mkdir(parents=True)
    return eval_account


def use_eval_account(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point goodall, and the Claude family, at the test's folders."""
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


def run_logs(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, arguments: list[str], now: datetime = EVENING
) -> GoodallRun:
    """Run `goodall logs` with these arguments, with a runner that fails the test if goodall runs any program."""
    use_eval_account(eval_account, monkeypatch)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(
        ["logs", *arguments], terminal=terminal, runner=FakeRunner(real_programs=[]), clock=lambda: now
    )
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def run_logs_raw(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, typed_path: str) -> tuple[int, bytes, str]:
    """Run `goodall logs --raw`, capturing standard output as bytes; return the exit code, the bytes and the errors."""
    use_eval_account(eval_account, monkeypatch)
    output_bytes = io.BytesIO()
    standard_output = io.TextIOWrapper(output_bytes, encoding="utf-8")
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(
        ["logs", "--raw", typed_path], terminal=terminal, runner=FakeRunner(real_programs=[]), clock=lambda: EVENING
    )
    standard_output.flush()
    return exit_code, output_bytes.getvalue(), standard_error.getvalue()


def record_line(claude_session: str, moment: datetime) -> bytes:
    """One transcript record as the Claude family writes it: one JSON object on a line, with a `timestamp`."""
    record = {
        "type": "user",
        "sessionId": claude_session,
        "timestamp": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "message": {"content": "synthetic prompt text"},
    }
    return json.dumps(record).encode("utf-8") + b"\n"


def write_claude_session(eval_account: EvalAccount, claude_session: str, moment: datetime) -> None:
    """Write one Claude session's transcript with one record, last changed at `moment` (goodall reads that time)."""
    transcript = eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{claude_session}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_bytes(record_line(claude_session, moment))
    os.utime(transcript, (moment.timestamp(), moment.timestamp()))


def run_hook(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, claude_session: str, now: datetime) -> None:
    """Run `goodall hook Stop` at the moment `now`, as Claude Code would for `claude_session`: a heartbeat."""
    use_eval_account(eval_account, monkeypatch)
    standard_input = io.StringIO(json.dumps({"session_id": claude_session}))
    terminal = Terminal(standard_output=io.StringIO(), standard_error=io.StringIO(), standard_input=standard_input)
    assert hook.run_hook("Stop", terminal, lambda: now) == 0


def write_telemetry_with_receipt(telemetry_directory: Path) -> None:
    """Write one telemetry line and the receipt the receiver would have written for it."""
    body = b'{"synthetic": "telemetry"}'
    (telemetry_directory / "logs.jsonl").write_bytes(body + b"\n")
    receipt = telemetry_receipts.Receipt(
        sequence=1,
        received_at="2026-11-16T09:40:00.000000+00:00",
        file="logs.jsonl",
        offset=0,
        body_length=len(body),
        body_sha256=hashlib.sha256(body).hexdigest(),
        line_break_replaced=False,
    )
    (telemetry_directory / telemetry_receipts.RECEIPT_FILE_NAME).write_bytes(telemetry_receipts.receipt_line(receipt))


def work_block_ids(eval_account: EvalAccount) -> list[str]:
    """The ids of the work blocks in the record repo, oldest first."""
    ids = []
    for record_file in sorted((eval_account.record_repo / "work-blocks").glob("*.json")):
        ids.append(record_file.stem)
    return ids


def record_an_eval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RecordedEval:
    """A morning work block with a Claude session, telemetry, a note, a mistake and a fix; an afternoon left running."""
    eval_account = make_eval_account(tmp_path)
    start = run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    assert start.exit_code == 0, start.everything_printed
    write_claude_session(eval_account, MORNING_SESSION, MORNING_START + timedelta(minutes=5))
    run_hook(eval_account, monkeypatch, MORNING_SESSION, MORNING_START + timedelta(minutes=6))
    [telemetry_directory] = list((eval_account.log_directory / "telemetry").iterdir())
    write_telemetry_with_receipt(telemetry_directory)
    note = run_goodall(eval_account, monkeypatch, ["annotate", "Asked the agent to plan first."], MORNING_START)
    assert note.exit_code == 0, note.everything_printed
    mistake = run_goodall(eval_account, monkeypatch, ["mistake", "mark", "It edited the wrong file."], MORNING_START)
    assert mistake.exit_code == 0, mistake.everything_printed
    stop = run_goodall(eval_account, monkeypatch, ["stop"], MORNING_END)
    assert stop.exit_code == 0, stop.everything_printed
    [morning_id] = work_block_ids(eval_account)
    fix = run_goodall(eval_account, monkeypatch, ["fixblock", morning_id, "--workstream", "writing"], MORNING_END)
    assert fix.exit_code == 0, fix.everything_printed

    start = run_goodall(eval_account, monkeypatch, ["start"], AFTERNOON_START)
    assert start.exit_code == 0, start.everything_printed
    write_claude_session(eval_account, AFTERNOON_SESSION, AFTERNOON_START + timedelta(minutes=5))
    run_hook(eval_account, monkeypatch, AFTERNOON_SESSION, AFTERNOON_START + timedelta(minutes=6))
    marker = json.loads((eval_account.log_directory / "work-blocks" / "active-work-block.json").read_text())
    return RecordedEval(eval_account, morning_id, marker["id"])


@dataclass(frozen=True)
class EveryState:
    """An eval with a deleted work block, one whose record waits in the log directory, and an overdue one."""

    eval_account: EvalAccount
    deleted_id: str
    waiting_id: str
    overdue_id: str

    @property
    def waiting_transcript(self) -> str:
        return f"transcripts/{PROJECT_FOLDER_NAME}/{AFTERNOON_SESSION}.jsonl"


# The night work block starts after `goodall status` closed the afternoon one,
# and is overdue by LATE_NIGHT.
NIGHT_START = EVENING + timedelta(hours=1)
LATE_NIGHT = NIGHT_START + timedelta(hours=5)


def record_every_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EveryState:
    """Record the eval above, then: close the afternoon (inferred) and leave its record waiting, delete the morning,
    and start a night work block nobody stops."""
    recorded = record_an_eval(tmp_path, monkeypatch)
    eval_account = recorded.eval_account
    status = run_goodall(eval_account, monkeypatch, ["status"], EVENING)
    assert recorded.afternoon_id in work_block_ids(eval_account), status.everything_printed
    delete = run_goodall(eval_account, monkeypatch, ["delete", recorded.morning_id, "--delete-captured-data"], EVENING)
    assert delete.exit_code == 0, delete.everything_printed
    start = run_goodall(eval_account, monkeypatch, ["start"], NIGHT_START)
    assert start.exit_code == 0, start.everything_printed
    run_hook(eval_account, monkeypatch, AFTERNOON_SESSION, NIGHT_START + timedelta(minutes=1))
    # Moved last: every goodall start, stop and status writes a waiting record into the record repo.
    afternoon_record = eval_account.record_repo / "work-blocks" / f"{recorded.afternoon_id}.json"
    shutil.move(afternoon_record, eval_account.log_directory / "work-blocks" / "unrecorded" / afternoon_record.name)
    marker = json.loads((eval_account.log_directory / "work-blocks" / "active-work-block.json").read_text())
    return EveryState(eval_account, recorded.morning_id, recorded.afternoon_id, marker["id"])


def work_block_text(standard_output: str, work_block_id: str) -> str:
    """The block of facts `goodall logs` shows for one work block, its runs of white space made one space."""
    for block in standard_output.split("\n\n"):
        if block.startswith(f"Work block      {work_block_id}") or f"\nWork block       {work_block_id}" in block:
            return " ".join(block.split())
    raise AssertionError(f"no block of facts for {work_block_id}")


@dataclass(frozen=True)
class PathState:
    """What a test can see of one file or folder: its kind, size, modification time and, for a file, its hash."""

    is_folder: bool
    size: int
    modified_at_nanoseconds: int
    sha256: str | None


def snapshot(folder: Path) -> dict[str, PathState]:
    """Every file and folder under `folder`, the folder itself included, by its path relative to `folder`."""
    states: dict[str, PathState] = {}
    for path in [folder, *sorted(folder.rglob("*"))]:
        path_status = path.lstat()
        is_folder = path.is_dir() and not path.is_symlink()
        sha256 = None
        if path.is_file() and not path.is_symlink():
            sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        states[str(path.relative_to(folder))] = PathState(
            is_folder, path_status.st_size, path_status.st_mtime_ns, sha256
        )
    return states


# ---------------------------------------------------------------------------
# Read-only


def test_every_form_of_goodall_logs_leaves_the_log_directory_and_record_repo_exactly_as_they_were(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    every_state = record_every_state(tmp_path, monkeypatch)
    eval_account = every_state.eval_account
    outside_file = tmp_path / "outside.txt"
    outside_file.write_bytes(b"synthetic outside\n")
    log_directory_before = snapshot(eval_account.log_directory)
    record_repo_before = snapshot(eval_account.record_repo)
    forms = [
        [],
        ["--json"],
        [every_state.deleted_id],
        [every_state.deleted_id, "--json"],
        [every_state.waiting_id],
        [every_state.waiting_id, "--json"],
        [every_state.overdue_id],
        [every_state.overdue_id, "--json"],
        [WELL_FORMED_UNKNOWN_ID],
        [WELL_FORMED_UNKNOWN_ID, "--json"],
        ["not-a-work-block-id"],
        ["--raw", every_state.waiting_transcript],
        ["--raw", str(eval_account.log_directory / every_state.waiting_transcript)],
        ["--raw", "../outside.txt"],
    ]
    # The log directory need not be writable for any of it.
    eval_account.log_directory.chmod(0o555)
    try:
        with monkeypatch.context() as patched:
            patched.setattr(subprocess.Popen, "__init__", refuse_to_start)
            patched.setattr(socket.socket, "__init__", refuse_to_start)
            patched.setattr(os, "posix_spawn", refuse_to_start)
            patched.setattr(os, "fork", refuse_to_start)
            exit_codes_seen = []
            for arguments in forms:
                exit_codes_seen.append(run_logs(eval_account, monkeypatch, arguments, now=LATE_NIGHT).exit_code)
    finally:
        eval_account.log_directory.chmod(0o755)

    assert exit_codes_seen == [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 2, 0, 0, 2]
    assert snapshot(eval_account.log_directory) == log_directory_before
    assert snapshot(eval_account.record_repo) == record_repo_before


def test_the_eval_built_for_the_read_only_test_has_every_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    every_state = record_every_state(tmp_path, monkeypatch)

    logs = run_logs(every_state.eval_account, monkeypatch, ["--json"], now=LATE_NIGHT)

    states = {}
    for work_block in json.loads(logs.standard_output)["work_blocks"]:
        states[work_block["id"]] = work_block["state"]
    assert states == {
        every_state.deleted_id: "deleted",
        every_state.waiting_id: "waiting",
        every_state.overdue_id: "overdue",
    }


def refuse_to_start(*arguments: object, **keyword_arguments: object) -> None:
    """Stand in for starting a program or opening a socket, which goodall logs must never do."""
    raise AssertionError("goodall logs started a program or opened a socket")


# ---------------------------------------------------------------------------
# The list


def test_the_list_shows_each_work_block_newest_first_with_its_workstream_times_and_what_was_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, [])

    assert logs.exit_code == exit_codes.SUCCESS, logs.everything_printed
    output = logs.standard_output
    assert output.index(recorded.afternoon_id) < output.index(recorded.morning_id)
    morning = work_block_text(output, recorded.morning_id)
    afternoon = work_block_text(output, recorded.afternoon_id)
    assert "Contributor ada-lovelace" in morning
    # The morning's effective workstream is the fixed one, and the recorded one is named too.
    assert "Workstream writing (fixed; recorded as research)" in morning
    assert "State ended" in morning
    assert "Agent sessions Claude 1" in morning
    assert "Telemetry 1 line, receipts agree" in morning
    assert "Notes 1 Mistakes 1" in morning
    # The afternoon was never stopped: shown as overdue, not settled, with nothing copied yet.
    assert "State overdue" in afternoon
    assert "Agent sessions none copied" in afternoon
    assert "Telemetry none" in afternoon
    assert "Notes 0 Mistakes 0" in afternoon
    printed = logs.everything_printed
    assert "goodall status" in printed
    # Counts only: nothing read from a raw record is ever shown.
    assert "synthetic" not in printed


ANTIGRAVITY_CONVERSATION = "4a3e57b5-f0cd-4f57-a7d7-6aec01ccd812"
CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
LATE_CLAUDE_SESSION = "7d2c9e14-6b3a-4f81-a5c0-2e9b8d7f6a51"


def write_copy(path: Path, lines: list[bytes], last_changed_at: datetime) -> None:
    """Write one copied record file into the log directory, as goodall would have copied it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(lines))
    os.utime(path, (last_changed_at.timestamp(), last_changed_at.timestamp()))


def timed_line(key: str, moment: datetime) -> bytes:
    """One record carrying `moment` under `key`, with milliseconds, as Antigravity and Codex write theirs."""
    return json.dumps({key: moment.astimezone(UTC).isoformat(timespec="milliseconds")}).encode("utf-8") + b"\n"


def count_record_file_opens(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Count how often each copied record file (a .jsonl file) is opened while goodall runs."""
    opens: dict[str, int] = {}
    real_open = os.open

    def counting_open(path: str | os.PathLike[str], flags: int, *arguments: int) -> int:
        if str(path).endswith(".jsonl"):
            opens[str(path)] = opens.get(str(path), 0) + 1
        return real_open(path, flags, *arguments)

    monkeypatch.setattr(os, "open", counting_open)
    return opens


def test_the_list_matches_each_app_familys_sessions_as_the_one_work_block_form_does_reading_each_file_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    every_state = record_every_state(tmp_path, monkeypatch)
    log_directory = every_state.eval_account.log_directory
    first_listing = json.loads(
        run_logs(every_state.eval_account, monkeypatch, ["--json"], now=LATE_NIGHT).standard_output
    )
    blocks = {}
    for work_block in first_listing["work_blocks"]:
        blocks[work_block["id"]] = work_block
    waiting_end = datetime.fromisoformat(blocks[every_state.waiting_id]["ended_at"])
    overdue_start = datetime.fromisoformat(blocks[every_state.overdue_id]["started_at"])
    # An Antigravity conversation with a step exactly at one work block's end and the next one's start.
    antigravity_logs = log_directory / "gemini" / "antigravity" / "brain" / ANTIGRAVITY_CONVERSATION
    write_copy(
        antigravity_logs / ".system_generated" / "logs" / "transcript_full.jsonl",
        [timed_line("created_at", waiting_end), timed_line("created_at", overdue_start)],
        LATE_NIGHT,
    )
    # A Codex thread with a record in the last part second of the waiting work block, and one just before the
    # overdue one began: inside the first, and not the second.
    write_copy(
        log_directory
        / "codex"
        / "sessions"
        / "2026"
        / "11"
        / "16"
        / f"rollout-2026-11-16T14-00-00-{CODEX_THREAD}.jsonl",
        [
            timed_line("timestamp", overdue_start - timedelta(milliseconds=1)),
            timed_line("timestamp", waiting_end + timedelta(milliseconds=999)),
        ],
        LATE_NIGHT,
    )
    # A Claude transcript holding a record from inside the overdue work block, last changed before it began:
    # the modification time passes it over, as it always has.
    write_copy(
        log_directory / "transcripts" / PROJECT_FOLDER_NAME / f"{LATE_CLAUDE_SESSION}.jsonl",
        [record_line(LATE_CLAUDE_SESSION, overdue_start + timedelta(seconds=30))],
        overdue_start - timedelta(minutes=1),
    )
    opens = count_record_file_opens(monkeypatch)

    listing = run_logs(every_state.eval_account, monkeypatch, ["--json"], now=LATE_NIGHT)

    assert listing.exit_code == exit_codes.SUCCESS, listing.everything_printed
    counts = {}
    for work_block in json.loads(listing.standard_output)["work_blocks"]:
        counts[work_block["id"]] = work_block["agent_session_copies"]
    assert counts == {
        every_state.deleted_id: {"claude": 0, "antigravity": 0, "codex": 0},
        every_state.waiting_id: {"claude": 1, "antigravity": 1, "codex": 1},
        # The overdue work block's record names the afternoon's Claude session.
        every_state.overdue_id: {"claude": 1, "antigravity": 1, "codex": 0},
    }
    assert opens != {}
    assert max(opens.values()) == 1, opens
    for work_block_id, work_block_counts in counts.items():
        detail = run_logs(every_state.eval_account, monkeypatch, [work_block_id, "--json"], now=LATE_NIGHT)
        assert json.loads(detail.standard_output)["work_block"]["agent_session_copies"] == work_block_counts


def test_the_list_warns_of_a_copied_record_file_it_cannot_read_and_still_lists_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    every_state = record_every_state(tmp_path, monkeypatch)
    transcript = (
        every_state.eval_account.log_directory / "transcripts" / PROJECT_FOLDER_NAME / f"{LATE_CLAUDE_SESSION}.jsonl"
    )
    write_copy(transcript, [record_line(LATE_CLAUDE_SESSION, NIGHT_START + timedelta(seconds=30))], LATE_NIGHT)

    with unreadable(transcript):
        listing = run_logs(every_state.eval_account, monkeypatch, ["--json"], now=LATE_NIGHT)

    assert listing.exit_code == exit_codes.SUCCESS, listing.everything_printed
    document = json.loads(listing.standard_output)
    [warning] = document["warnings"]
    assert warning["kind"] == "logs_raw_records_unreadable"
    assert LATE_CLAUDE_SESSION in warning["what_happened"]
    assert len(document["work_blocks"]) == 3


def test_a_work_block_nobody_stopped_is_shown_as_overdue_and_not_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    marker = recorded.eval_account.log_directory / "work-blocks" / "active-work-block.json"

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    assert marker.exists()
    assert recorded.afternoon_id not in work_block_ids(recorded.eval_account)
    [afternoon, _] = json.loads(logs.standard_output)["work_blocks"]
    assert afternoon["id"] == recorded.afternoon_id
    assert afternoon["state"] == "overdue"
    assert afternoon["ended_at"] is None
    assert afternoon["last_heartbeat_at"] == "2026-11-16T14:06:00Z"


def test_a_work_block_still_recording_is_shown_as_active(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"], now=AFTERNOON_START + timedelta(minutes=30))

    [afternoon, _] = json.loads(logs.standard_output)["work_blocks"]
    assert afternoon["state"] == "active"
    assert afternoon["agent_session_copies"] == {"claude": 0, "antigravity": 0, "codex": 0}


def test_a_record_waiting_in_the_log_directory_is_shown_as_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    eval_account = recorded.eval_account
    record_file = eval_account.record_repo / "work-blocks" / f"{recorded.morning_id}.json"
    waiting_folder = eval_account.log_directory / "work-blocks" / "unrecorded"
    shutil.move(record_file, waiting_folder / record_file.name)

    logs = run_logs(eval_account, monkeypatch, ["--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    [_, morning] = json.loads(logs.standard_output)["work_blocks"]
    assert morning["id"] == recorded.morning_id
    assert morning["state"] == "waiting"
    assert morning["end_state"] == "clean"


def test_a_deleted_work_block_is_listed_as_deleted_with_when(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    eval_account = recorded.eval_account
    deleted_at = AFTERNOON_START + timedelta(minutes=10)
    delete = run_goodall(
        eval_account, monkeypatch, ["delete", recorded.morning_id, "--delete-captured-data"], deleted_at
    )
    assert delete.exit_code == 0, delete.everything_printed

    logs = run_logs(eval_account, monkeypatch, ["--json"])
    text = run_logs(eval_account, monkeypatch, [])

    [_, morning] = json.loads(logs.standard_output)["work_blocks"]
    assert morning["id"] == recorded.morning_id
    assert morning["state"] == "deleted"
    assert morning["deleted_at"] == "2026-11-16T14:10:00Z"
    assert morning["started_at"] is None
    assert morning["agent_session_copies"] == {"claude": 0, "antigravity": 0, "codex": 0}
    assert "State deleted" in text.everything_printed


def test_the_list_json_has_a_stable_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    document = json.loads(logs.standard_output)
    assert sorted(document) == ["eval", "failures", "log_directory", "record_repo", "warnings", "work_blocks"]
    assert document["eval"] == {"name": "goodall-pilot"}
    assert document["log_directory"] == str(recorded.eval_account.log_directory)
    [afternoon, morning] = document["work_blocks"]
    assert sorted(morning) == sorted(afternoon)
    assert morning == {
        "id": recorded.morning_id,
        "state": "ended",
        "contributor_id": "ada-lovelace",
        "workstream": "writing",
        "recorded_workstream": "research",
        "started_at": "2026-11-16T09:30:00Z",
        "ended_at": "2026-11-16T10:30:00Z",
        "end_state": "clean",
        "last_heartbeat_at": None,
        "deleted_at": None,
        "agent_session_copies": {"claude": 1, "antigravity": 0, "codex": 0},
        "telemetry": {"line_count": 1, "receipt_count": 1, "receipts_agree": True},
        "note_count": 1,
        "mistake_count": 1,
    }
    assert document["warnings"] == []
    assert document["failures"] == []


# ---------------------------------------------------------------------------
# One work block


def test_one_work_block_shows_its_record_fixes_notes_mistakes_and_raw_record_paths_with_line_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id])

    assert logs.exit_code == exit_codes.SUCCESS, logs.everything_printed
    printed = logs.everything_printed
    assert recorded.morning_id in printed
    assert "writing (fixed; recorded as research)" in printed
    assert "Work block fixes" in printed
    assert "Notes" in printed
    assert "Mistakes" in printed
    assert "Mistake impact" in printed
    assert recorded.morning_transcript in logs.standard_output
    assert f"telemetry/{recorded.morning_id}/logs.jsonl" in logs.standard_output
    assert "readable" in printed
    assert f"goodall logs --raw {recorded.morning_transcript}" in logs.standard_output
    # Paths and line counts only: no content, neither from a raw record nor from a note.
    assert "synthetic" not in printed
    assert "Asked the agent" not in printed


def test_a_raw_record_with_a_line_that_is_not_json_is_flagged_unparseable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    copied = recorded.eval_account.log_directory / recorded.morning_transcript
    modified_at = copied.stat().st_mtime
    with copied.open("ab") as transcript:
        transcript.write(b"synthetic torn line")
    os.utime(copied, (modified_at, modified_at))

    logs = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    raw_records = json.loads(logs.standard_output)["raw_records"]
    [transcript_entry] = [entry for entry in raw_records if entry["path"] == recorded.morning_transcript]
    assert transcript_entry == {
        "path": recorded.morning_transcript,
        "kind": "agent_session_copy",
        "line_count": 2,
        "state": "unparseable",
    }


def test_one_work_block_json_has_a_stable_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])

    document = json.loads(logs.standard_output)
    assert sorted(document) == [
        "eval",
        "failures",
        "log_directory",
        "mistakes",
        "notes",
        "raw_records",
        "record_repo",
        "warnings",
        "work_block",
        "work_block_fixes",
    ]
    work_block = document["work_block"]
    assert work_block["id"] == recorded.morning_id
    assert work_block["workstream"] == "writing"
    assert work_block["claude_session_ids"] == [MORNING_SESSION]
    assert work_block["record_path"] == f"work-blocks/{recorded.morning_id}.json"
    for key in [
        "account_mode",
        "continues_work_block_id",
        "telemetry_state",
        "antigravity_conversation_ids",
        "codex_thread_ids",
        "machine",
    ]:
        assert key in work_block
    [fix] = document["work_block_fixes"]
    assert sorted(fix) == ["id", "path", "workstream", "written_at"]
    assert fix["workstream"] == "writing"
    [note] = document["notes"]
    assert sorted(note) == ["id", "occurred_at", "path", "written_at"]
    [mistake] = document["mistakes"]
    assert sorted(mistake) == ["caught", "id", "impact", "made_by", "marked_at", "path"]
    paths = []
    for raw_record in document["raw_records"]:
        assert sorted(raw_record) == ["kind", "line_count", "path", "state"]
        paths.append(raw_record["path"])
    assert recorded.morning_transcript in paths
    assert f"telemetry/{recorded.morning_id}/receipts.jsonl" in paths


def test_one_work_block_json_lists_the_codex_threads_its_record_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], MORNING_START)
    rollout_name = f"rollout-2026-11-16T09-35-00-{CODEX_THREAD}.jsonl"
    write_copy(
        Path.home() / ".codex" / "sessions" / "2026" / "11" / "16" / rollout_name,
        [timed_line("timestamp", MORNING_START + timedelta(minutes=5))],
        MORNING_START + timedelta(minutes=5),
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], MORNING_END)
    assert stop.exit_code == 0, stop.everything_printed
    [morning_id] = work_block_ids(eval_account)

    logs = run_logs(eval_account, monkeypatch, [morning_id, "--json"])

    assert logs.exit_code == exit_codes.SUCCESS, logs.everything_printed
    assert json.loads(logs.standard_output)["work_block"]["codex_thread_ids"] == [CODEX_THREAD]


def test_a_deleted_work_block_is_shown_as_deleted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    eval_account = recorded.eval_account
    run_goodall(eval_account, monkeypatch, ["delete", recorded.morning_id, "--delete-captured-data"], AFTERNOON_START)

    logs = run_logs(eval_account, monkeypatch, [recorded.morning_id, "--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    document = json.loads(logs.standard_output)
    assert document["work_block"]["state"] == "deleted"
    assert document["raw_records"] == []


# ---------------------------------------------------------------------------
# --raw


def test_raw_prints_one_file_byte_for_byte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    copied = recorded.eval_account.log_directory / recorded.morning_transcript
    # Bytes that are not valid text must come out exactly as they are.
    copied.write_bytes(copied.read_bytes() + b"\xff\xfe not text\r\n")

    exit_code, printed, standard_error = run_logs_raw(recorded.eval_account, monkeypatch, recorded.morning_transcript)

    assert exit_code == exit_codes.SUCCESS, standard_error
    assert printed == copied.read_bytes()
    assert standard_error == ""


def test_raw_takes_a_full_path_inside_the_log_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    copied = recorded.eval_account.log_directory / recorded.morning_transcript

    exit_code, printed, _ = run_logs_raw(recorded.eval_account, monkeypatch, str(copied))

    assert exit_code == exit_codes.SUCCESS
    assert printed == copied.read_bytes()


@pytest.mark.parametrize(
    "typed_path",
    ["../outside-SYNTHETICSECRET.txt", "transcripts/../../outside-SYNTHETICSECRET.txt", "link-SYNTHETICSECRET"],
)
def test_raw_outside_the_log_directory_is_a_usage_error_that_never_repeats_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, typed_path: str
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    outside_file = tmp_path / "outside-SYNTHETICSECRET.txt"
    outside_file.write_bytes(b"synthetic outside\n")
    (recorded.eval_account.log_directory / "link-SYNTHETICSECRET").symlink_to(outside_file)

    exit_code, printed, standard_error = run_logs_raw(recorded.eval_account, monkeypatch, typed_path)

    assert exit_code == exit_codes.USAGE_ERROR
    assert printed == b""
    assert "SYNTHETICSECRET" not in standard_error
    assert "outside the log directory" in standard_error
    assert "Next" in standard_error


@pytest.mark.parametrize("typed_path", ["transcripts/no-such-SYNTHETICSECRET.jsonl", "transcripts", ""])
def test_raw_of_something_that_is_not_a_file_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, typed_path: str
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    exit_code, printed, standard_error = run_logs_raw(recorded.eval_account, monkeypatch, typed_path)

    assert exit_code == exit_codes.USAGE_ERROR
    assert printed == b""
    assert "SYNTHETICSECRET" not in standard_error
    assert "goodall logs" in standard_error


@pytest.mark.parametrize("extra_arguments", [["--json"], [WELL_FORMED_UNKNOWN_ID]])
def test_raw_with_json_or_a_work_block_id_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_arguments: list[str]
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, ["--raw", recorded.morning_transcript, *extra_arguments])

    assert logs.exit_code == exit_codes.USAGE_ERROR
    assert logs.standard_output == ""
    assert "--raw prints one file, so it takes no work block id and no --json" in logs.everything_printed


# ---------------------------------------------------------------------------
# Failures


def test_a_malformed_work_block_id_is_a_usage_error_and_is_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, ["sk-ant-SYNTHETICSECRET"])
    as_json = run_logs(recorded.eval_account, monkeypatch, ["sk-ant-SYNTHETICSECRET", "--json"])

    assert logs.exit_code == exit_codes.USAGE_ERROR
    assert "SYNTHETICSECRET" not in logs.everything_printed
    assert "not a work block id" in logs.everything_printed
    assert as_json.exit_code == exit_codes.USAGE_ERROR
    assert "SYNTHETICSECRET" not in as_json.everything_printed
    document = json.loads(as_json.standard_output)
    assert document["work_block"] is None
    assert document["failures"][0]["kind"] == "logs_work_block_id_invalid"


def test_an_unknown_work_block_id_is_an_error_with_the_command_that_lists_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, [WELL_FORMED_UNKNOWN_ID])

    assert logs.exit_code == exit_codes.ERROR
    assert "Next" in logs.standard_error
    assert "goodall logs" in logs.standard_error


def test_a_record_goodall_cannot_read_is_a_warning_and_the_rest_is_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    damaged = recorded.eval_account.record_repo / "work-blocks" / "20261115T080000Z-ada-lovelace-0badf00d.json"
    damaged.write_text("{ not json")

    logs = run_logs(recorded.eval_account, monkeypatch, [])
    as_json = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    assert recorded.morning_id in logs.standard_output
    assert "WARN" in logs.standard_error
    assert str(damaged) in logs.everything_printed
    assert "Next" in logs.standard_error
    assert as_json.exit_code == exit_codes.SUCCESS
    [warning] = json.loads(as_json.standard_output)["warnings"]
    assert warning["kind"] == "logs_record_unreadable"


def test_a_missing_log_directory_is_a_warning_and_the_record_repo_is_still_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    shutil.rmtree(recorded.eval_account.log_directory)

    logs = run_logs(recorded.eval_account, monkeypatch, [])

    assert logs.exit_code == exit_codes.SUCCESS
    assert recorded.morning_id in logs.standard_output
    assert "WARN" in logs.standard_error
    assert "log directory" in logs.standard_error


def test_without_local_settings_it_fails_and_says_what_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eval_account = EvalAccount(tmp_path / "empty-config", tmp_path / "records", tmp_path / "logs", tmp_path / "claude")
    eval_account.config_directory.mkdir()

    logs = run_logs(eval_account, monkeypatch, ["--json"])

    assert logs.exit_code == exit_codes.ERROR
    document = json.loads(logs.standard_output)
    assert document["work_blocks"] == []
    assert document["failures"] != []


def test_an_unknown_work_block_id_with_json_gives_the_detail_document_with_the_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, [WELL_FORMED_UNKNOWN_ID, "--json"])

    assert logs.exit_code == exit_codes.ERROR
    document = json.loads(logs.standard_output)
    assert document["work_block"] is None
    assert document["raw_records"] == []
    [failure] = document["failures"]
    assert failure["kind"] == "logs_work_block_not_found"
    assert failure["commands_to_try"] == ["goodall logs"]


# ---------------------------------------------------------------------------
# What the text shows of how a work block ended, and of its telemetry


def test_an_inferred_end_is_flagged_in_the_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    # goodall status closes the forgotten afternoon at its last heartbeat.
    run_goodall(recorded.eval_account, monkeypatch, ["status"], EVENING)

    logs = run_logs(recorded.eval_account, monkeypatch, [])

    afternoon = work_block_text(logs.standard_output, recorded.afternoon_id)
    assert "State ended" in afternoon
    assert "inferred: nobody stopped it" in afternoon


def test_telemetry_lines_without_receipts_are_shown_as_disagreeing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    telemetry_file = recorded.eval_account.log_directory / "telemetry" / recorded.morning_id / "logs.jsonl"
    with telemetry_file.open("ab") as opened_file:
        opened_file.write(b'{"synthetic": "no receipt"}\n')

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])
    text = run_logs(recorded.eval_account, monkeypatch, [])

    [_, morning] = json.loads(logs.standard_output)["work_blocks"]
    assert morning["telemetry"] == {"line_count": 2, "receipt_count": 1, "receipts_agree": False}
    assert "Telemetry 2 lines, receipts disagree" in work_block_text(text.standard_output, recorded.morning_id)


def test_telemetry_with_no_receipt_log_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    (recorded.eval_account.log_directory / "telemetry" / recorded.morning_id / "receipts.jsonl").unlink()

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    [_, morning] = json.loads(logs.standard_output)["work_blocks"]
    assert morning["telemetry"] == {"line_count": 1, "receipt_count": 0, "receipts_agree": None}


@pytest.mark.parametrize("kind_of_thing", ["link out of the log directory", "named pipe"])
def test_telemetry_that_is_not_a_regular_file_is_not_counted_and_is_warned_about(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind_of_thing: str
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    telemetry_file = recorded.eval_account.log_directory / "telemetry" / recorded.morning_id / "metrics.jsonl"
    if kind_of_thing == "named pipe":
        os.mkfifo(telemetry_file)
    else:
        outside_file = tmp_path / "outside-metrics.jsonl"
        outside_file.write_bytes(b'{"synthetic": 1}\n{"synthetic": 2}\n')
        telemetry_file.symlink_to(outside_file)

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])
    detail = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    document = json.loads(logs.standard_output)
    [_, morning] = document["work_blocks"]
    assert morning["telemetry"]["line_count"] == 0
    kinds = []
    for warning in document["warnings"]:
        kinds.append(warning["kind"])
    assert "logs_telemetry_unreadable" in kinds
    detail_document = json.loads(detail.standard_output)
    assert detail_document["work_block"]["telemetry"] == morning["telemetry"]
    [listed_pipe_or_link] = [
        raw_record
        for raw_record in detail_document["raw_records"]
        if raw_record["path"] == f"telemetry/{recorded.morning_id}/metrics.jsonl"
    ]
    assert listed_pipe_or_link["state"] == "unreadable"


def test_a_raw_record_goodall_cannot_read_is_flagged_unreadable_with_no_line_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    copied = recorded.eval_account.log_directory / recorded.morning_transcript
    copied.chmod(0o000)
    try:
        logs = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])
    finally:
        copied.chmod(0o600)

    assert logs.exit_code == exit_codes.SUCCESS
    document = json.loads(logs.standard_output)
    [transcript_entry] = [entry for entry in document["raw_records"] if entry["path"] == recorded.morning_transcript]
    assert transcript_entry["state"] == "unreadable"
    assert transcript_entry["line_count"] is None
    assert document["warnings"] != []


# ---------------------------------------------------------------------------
# What goodall cannot read is a warning, never a crash


@contextlib.contextmanager
def unreadable(path: Path, mode: int = 0o000) -> Iterator[None]:
    """Take this account's permission to read `path` away for the length of the block, then give it back."""
    original_mode = path.stat().st_mode & 0o777
    path.chmod(mode)
    try:
        yield
    finally:
        path.chmod(original_mode)


@pytest.mark.parametrize("mode", [0o000, 0o600])
def test_a_log_directory_that_cannot_be_read_is_a_warning_and_the_record_repo_is_still_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: int
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    with unreadable(recorded.eval_account.log_directory, mode):
        logs = run_logs(recorded.eval_account, monkeypatch, [])
        detail = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    assert recorded.morning_id in logs.standard_output
    assert "cannot be read" in logs.everything_printed
    assert detail.exit_code == exit_codes.SUCCESS
    [warning] = json.loads(detail.standard_output)["warnings"]
    assert warning["kind"] == "logs_log_directory_unreadable"


@pytest.mark.parametrize(
    "folder_in_log_directory", ["telemetry", "work-blocks/heartbeats", "transcripts", "work-blocks/unrecorded"]
)
def test_a_folder_in_the_log_directory_that_cannot_be_read_is_a_warning_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder_in_log_directory: str
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    folder = recorded.eval_account.log_directory / folder_in_log_directory

    with unreadable(folder):
        logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])
        detail = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id])

    assert logs.exit_code == exit_codes.SUCCESS, logs.everything_printed
    assert detail.exit_code == exit_codes.SUCCESS, detail.everything_printed
    warnings = json.loads(logs.standard_output)["warnings"]
    named = []
    for warning in warnings:
        named.append(warning["what_happened"])
    assert any(str(folder) in what_happened for what_happened in named), named
    assert "WARN" in detail.standard_error
    assert "Next" in detail.standard_error
    # The marker is not damaged, so goodall does not say to record the work block as abnormal.
    assert "abnormal" not in " ".join(named)


@pytest.mark.parametrize("folder_name", ["work-blocks", "notes", "mistakes", "work-block-fixes"])
def test_a_folder_in_the_record_repo_that_cannot_be_read_is_a_warning_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder_name: str
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    folder = recorded.eval_account.record_repo / folder_name

    with unreadable(folder):
        logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    what_happened = []
    for warning in json.loads(logs.standard_output)["warnings"]:
        what_happened.append(warning["what_happened"])
    assert any(str(folder) in sentence for sentence in what_happened), what_happened


def test_a_work_block_fix_that_cannot_be_parsed_is_a_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    broken_fix = recorded.eval_account.record_repo / "work-block-fixes" / "20261116T110000Z-ada-lovelace-0badf00d.json"
    broken_fix.write_text("{ not json")

    logs = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    [warning] = json.loads(logs.standard_output)["warnings"]
    assert warning["kind"] == "logs_record_unreadable"
    assert str(broken_fix) in warning["what_happened"]


def test_a_record_with_no_end_in_the_record_repo_is_unreadable_not_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    record_file = recorded.eval_account.record_repo / "work-blocks" / f"{recorded.morning_id}.json"
    values = json.loads(record_file.read_text())
    values["ended_at"] = None
    values["end_state"] = None
    record_file.write_text(json.dumps(values))

    text = run_logs(recorded.eval_account, monkeypatch, [])
    as_json = run_logs(recorded.eval_account, monkeypatch, ["--json"])

    assert text.exit_code == exit_codes.SUCCESS, text.everything_printed
    assert as_json.exit_code == exit_codes.SUCCESS
    document = json.loads(as_json.standard_output)
    ids = []
    for work_block in document["work_blocks"]:
        ids.append(work_block["id"])
    assert recorded.morning_id not in ids
    [warning] = document["warnings"]
    assert warning["kind"] == "logs_record_unreadable"


# ---------------------------------------------------------------------------
# One work block is matched alone, and its paths are relative


def test_one_work_block_matches_agent_sessions_against_that_work_block_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    windows_asked_about: list[datetime] = []
    counting_families = []
    for app_family in agent_session_copies.APP_FAMILIES:

        def counting_has_record_inside(
            agent_session: AgentSession,
            started_at: datetime,
            ended_at: datetime,
            original: Callable[[AgentSession, datetime, datetime], bool] = app_family.has_record_inside,
        ) -> bool:
            windows_asked_about.append(started_at)
            return original(agent_session, started_at, ended_at)

        counting_families.append(dataclasses.replace(app_family, has_record_inside=counting_has_record_inside))
    monkeypatch.setattr(agent_session_copies, "APP_FAMILIES", counting_families)

    logs = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])

    assert logs.exit_code == exit_codes.SUCCESS
    assert AFTERNOON_START not in windows_asked_about


def test_one_work_block_json_gives_record_repo_paths_relative_to_the_record_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)

    logs = run_logs(recorded.eval_account, monkeypatch, [recorded.morning_id, "--json"])

    document = json.loads(logs.standard_output)
    assert document["work_block"]["record_path"] == f"work-blocks/{recorded.morning_id}.json"
    assert document["work_block"]["record_kept_in"] == "record_repo"
    assert document["work_block_fixes"][0]["path"].startswith("work-block-fixes/")
    assert document["notes"][0]["path"].startswith("notes/")
    assert document["mistakes"][0]["path"].startswith("mistakes/")


def test_a_waiting_record_path_is_relative_to_the_log_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    eval_account = recorded.eval_account
    record_file = eval_account.record_repo / "work-blocks" / f"{recorded.morning_id}.json"
    shutil.move(record_file, eval_account.log_directory / "work-blocks" / "unrecorded" / record_file.name)

    logs = run_logs(eval_account, monkeypatch, [recorded.morning_id, "--json"])

    work_block = json.loads(logs.standard_output)["work_block"]
    assert work_block["record_path"] == f"work-blocks/unrecorded/{recorded.morning_id}.json"
    assert work_block["record_kept_in"] == "log_directory"


# ---------------------------------------------------------------------------
# --raw: paths that name no file, and a reader that stops reading


@pytest.mark.parametrize("make_path", ["below a file", "too long"])
def test_raw_of_a_path_that_names_no_file_for_any_reason_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_path: str
) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    typed_path = f"{recorded.morning_transcript}/SYNTHETICSECRET"
    if make_path == "too long":
        typed_path = "SYNTHETICSECRET" + "a" * 400

    exit_code, printed, standard_error = run_logs_raw(recorded.eval_account, monkeypatch, typed_path)

    assert exit_code == exit_codes.USAGE_ERROR
    assert printed == b""
    assert "SYNTHETICSECRET" not in standard_error


class ClosedPipe(io.RawIOBase):
    """Standard output whose reader has gone away, as when `goodall logs --raw FILE | head` has read enough."""

    def writable(self) -> bool:
        return True

    def write(self, content: object) -> int:
        raise BrokenPipeError(32, "Broken pipe")


def test_raw_into_a_reader_that_stops_reading_exits_quietly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = record_an_eval(tmp_path, monkeypatch)
    use_eval_account(recorded.eval_account, monkeypatch)
    standard_output = io.TextIOWrapper(io.BufferedWriter(ClosedPipe()), encoding="utf-8")
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)

    exit_code = cli.main(
        ["logs", "--raw", recorded.morning_transcript],
        terminal=terminal,
        runner=FakeRunner(real_programs=[]),
        clock=lambda: EVENING,
    )

    assert exit_code == exit_codes.SUCCESS
    assert standard_error.getvalue() == ""


def test_a_timed_out_end_is_flagged_in_the_text() -> None:
    record = records.build_work_block_record(
        contributor_id="ada-lovelace",
        workstream="research",
        started_at=datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine=records.MachineFacts("ada-mac", "26.1", "0.1.0", None),
        ended_at=datetime(2026, 11, 16, 11, 30, tzinfo=UTC),
        end_state="timed_out",
        time_limit_minutes=120,
    )

    assert "timed out: goodall stopped it at its time limit of 2 h" in logs_command.describe_end(record, None)


def test_a_running_work_block_past_its_time_limit_is_listed_as_such() -> None:
    work_block = logs_command.ListedWorkBlock("an-id", logs_command.PAST_TIME_LIMIT, None)

    assert logs_command.describe_state(work_block) == "past its time limit: goodall status will end it at its deadline"

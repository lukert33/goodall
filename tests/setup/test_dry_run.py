"""Outside-in tests for `goodall dry-run`, driven through `cli.main`.

The command checks the last finished work block, so each test first records
a real one the way a person would: `goodall start`, a Claude session written
by the application, `goodall stop`. Goodall's own code then leaves the record,
the copy and the commit behind. A test breaks exactly one piece of that and
checks that exactly one line of the report fails, which is the command's
acceptance criterion (goodall-ayy.3).

Every record here is synthetic.
"""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import agent_session_copies, telemetry_receipts, verbatim_copies
from goodall.capture.source_applications import AgentSession, AppFamily, FoundAgentSessions, is_inside_work_block
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.terminal import Terminal

CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
PROJECT_FOLDER_NAME = "-Users-ada-work"
BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)
AFTER_THE_BLOCK = BLOCK_END + timedelta(hours=2)

CLAUDE_COPIED = "dry_run.transcripts_copied.claude"
ANTIGRAVITY_COPIED = "dry_run.transcripts_copied.antigravity"
CODEX_COPIED = "dry_run.transcripts_copied.codex"
FOUND = "dry_run.work_block_found"
RECORD_COMMITTED = "dry_run.record_committed"
NOTHING_WAITING = "dry_run.nothing_waiting_to_copy"
RECEIPTS_SOUND = "dry_run.telemetry_receipts_sound"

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
    config_directory: Path
    record_repo: Path
    log_directory: Path
    claude_config_directory: Path


@dataclass(frozen=True)
class Run:
    exit_code: int
    standard_output: str
    standard_error: str


def git(working_directory: Path, *arguments: str) -> None:
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    subprocess.run(["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True)


@pytest.fixture
def eval_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """Local settings, a committed record repo, an empty log directory and an empty Claude projects folder."""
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
    (claude_config_directory / "projects").mkdir(parents=True)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_config_directory))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    return EvalAccount(config_directory, record_repo, log_directory, claude_config_directory)


def run_goodall(arguments: list[str], now: datetime) -> Run:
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
    return Run(exit_code, standard_output.getvalue(), standard_error.getvalue())


def write_claude_session(eval_account: EvalAccount, moment: datetime) -> None:
    transcript = eval_account.claude_config_directory / "projects" / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "type": "user",
        "sessionId": CLAUDE_SESSION,
        "entrypoint": "cli",
        "timestamp": moment.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "message": {"content": "synthetic"},
    }
    transcript.write_text(json.dumps(line) + "\n")
    os.utime(transcript, (moment.timestamp(), moment.timestamp()))


def record_a_work_block(eval_account: EvalAccount) -> str:
    """Start a work block, let Claude Code write a session, stop; return the work block's id."""
    started = run_goodall(["start"], BLOCK_START)
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    stopped = run_goodall(["stop"], BLOCK_END)
    assert (started.exit_code, stopped.exit_code) == (0, 0), started.standard_error + stopped.standard_error
    work_block_files = sorted((eval_account.record_repo / "work-blocks").glob("*.json"))
    assert len(work_block_files) == 1
    return work_block_files[0].stem


def check_statuses(run: Run) -> dict[str, str]:
    document = json.loads(run.standard_output)
    statuses = {}
    for check in document["checks"]:
        if check["id"].startswith("dry_run."):
            statuses[check["id"]] = check["status"]
    return statuses


def dry_run_json(now: datetime = AFTER_THE_BLOCK) -> Run:
    return run_goodall(["dry-run", "--json"], now)


def screen_text(run: Run) -> str:
    """The report with every run of spaces and line breaks made one space, so a phrase wrapped across lines is found."""
    return " ".join(run.standard_output.split())


def only_failing(run: Run) -> list[str]:
    failing = []
    for check_id, status in check_statuses(run).items():
        if status == "fail":
            failing.append(check_id)
    return failing


def write_sound_telemetry(eval_account: EvalAccount, work_block_id: str) -> Path:
    """One telemetry line and the receipt that names it, as goodall's receiver leaves them."""
    telemetry_directory = eval_account.log_directory / "telemetry" / work_block_id
    telemetry_directory.mkdir(parents=True, exist_ok=True)
    body = b'{"resourceLogs":[]}'
    (telemetry_directory / "logs.jsonl").write_bytes(body + b"\n")
    receipt = telemetry_receipts.Receipt(
        sequence=1,
        received_at="2026-11-16T09:40:00Z",
        file="logs.jsonl",
        offset=0,
        body_length=len(body),
        body_sha256=hashlib.sha256(body).hexdigest(),
        line_break_replaced=False,
    )
    (telemetry_directory / telemetry_receipts.RECEIPT_FILE_NAME).write_bytes(
        telemetry_receipts.receipt_line(receipt) + b"\n"
    )
    return telemetry_directory


def snapshot(folder: Path) -> dict[str, tuple[bytes, int]]:
    """Every file under `folder` with its bytes and modification time, for proving nothing was written."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found[str(path)] = (path.read_bytes(), path.stat().st_mtime_ns)
    return found


# ---------------------------------------------------------------------------
# A correctly set up account passes every line


def test_a_correctly_recorded_work_block_passes_every_line(eval_account: EvalAccount) -> None:
    work_block_id = record_a_work_block(eval_account)

    run = run_goodall(["dry-run"], AFTER_THE_BLOCK)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_output + run.standard_error
    assert "0 failed, 0 skipped" in run.standard_output
    assert work_block_id in run.standard_output
    assert "Its record is committed in the record repo" in run.standard_output
    assert "Claude agent sessions are copied" in run.standard_output
    assert run.standard_error == ""


def test_json_has_a_stable_shape(eval_account: EvalAccount) -> None:
    work_block_id = record_a_work_block(eval_account)

    run = dry_run_json()

    document = json.loads(run.standard_output)
    assert run.exit_code == exit_codes.SUCCESS
    assert document["schema_version"] == 1
    assert document["work_block_id"] == work_block_id
    assert document["summary"] == {"passed": 10, "warned": 0, "failed": 0, "skipped": 0, "unverified": 0}
    assert check_statuses(run) == {
        FOUND: "pass",
        RECORD_COMMITTED: "pass",
        NOTHING_WAITING: "pass",
        CLAUDE_COPIED: "pass",
        ANTIGRAVITY_COPIED: "pass",
        CODEX_COPIED: "pass",
        RECEIPTS_SOUND: "pass",
    }
    for check in document["checks"]:
        assert set(check) >= {"id", "group", "status", "summary"}


def test_a_family_with_no_agent_session_in_the_work_block_passes_and_says_why(eval_account: EvalAccount) -> None:
    record_a_work_block(eval_account)

    document = json.loads(dry_run_json().standard_output)

    notes = {}
    for check in document["checks"]:
        notes[check["id"]] = check.get("note")
    assert "nothing to copy" in notes[CODEX_COPIED]
    assert notes[CLAUDE_COPIED] is None
    assert "No telemetry arrived" in notes[RECEIPTS_SOUND]


def test_the_dry_run_writes_nothing(eval_account: EvalAccount, tmp_path: Path) -> None:
    record_a_work_block(eval_account)
    before = snapshot(tmp_path)

    run_goodall(["dry-run"], AFTER_THE_BLOCK)
    dry_run_json()

    assert snapshot(tmp_path) == before


# ---------------------------------------------------------------------------
# Breaking one piece fails exactly its line


def test_with_no_finished_work_block_the_first_line_fails_and_the_rest_wait_for_it(eval_account: EvalAccount) -> None:
    run = dry_run_json()

    assert run.exit_code == exit_codes.ERROR
    statuses = check_statuses(run)
    assert statuses[FOUND] == "fail"
    for check_id, status in statuses.items():
        if check_id != FOUND:
            assert status == "skip", check_id
    assert json.loads(run.standard_output)["work_block_id"] is None
    text_run = run_goodall(["dry-run"], AFTER_THE_BLOCK)
    assert "goodall start" in text_run.standard_output


def test_a_work_block_record_that_was_never_committed_fails_only_the_record_line(eval_account: EvalAccount) -> None:
    record_a_work_block(eval_account)
    git(eval_account.record_repo, "reset", "--soft", "HEAD~1")

    run = dry_run_json()

    assert run.exit_code == exit_codes.ERROR
    assert only_failing(run) == [RECORD_COMMITTED]
    assert "goodall status" in screen_text(run_goodall(["dry-run"], AFTER_THE_BLOCK))


def test_a_record_still_waiting_in_the_log_directory_fails_only_the_record_line(eval_account: EvalAccount) -> None:
    work_block_id = record_a_work_block(eval_account)
    record_file = eval_account.record_repo / "work-blocks" / f"{work_block_id}.json"
    waiting_file = eval_account.log_directory / "work-blocks" / "unrecorded" / f"{work_block_id}.json"
    waiting_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(record_file, waiting_file)
    git(eval_account.record_repo, "rm", "--quiet", f"work-blocks/{work_block_id}.json")
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Take the record back")

    run = dry_run_json()

    assert only_failing(run) == [RECORD_COMMITTED]


def test_a_copy_still_waiting_fails_only_that_line_and_the_copy_lines_wait_for_it(eval_account: EvalAccount) -> None:
    work_block_id = record_a_work_block(eval_account)
    agent_session_copies.note_work_block_to_copy(eval_account.log_directory, work_block_id, BLOCK_START, BLOCK_END)

    run = dry_run_json()

    assert run.exit_code == exit_codes.ERROR
    assert only_failing(run) == [NOTHING_WAITING]
    statuses = check_statuses(run)
    assert statuses[CLAUDE_COPIED] == "skip"
    assert statuses[RECORD_COMMITTED] == "pass"
    assert work_block_id in screen_text(run_goodall(["dry-run"], AFTER_THE_BLOCK))


def test_a_missing_transcript_copy_fails_only_the_claude_line(eval_account: EvalAccount) -> None:
    record_a_work_block(eval_account)
    shutil.rmtree(eval_account.log_directory / "transcripts")

    run = dry_run_json()

    assert run.exit_code == exit_codes.ERROR
    assert only_failing(run) == [CLAUDE_COPIED]
    assert CLAUDE_SESSION in screen_text(run_goodall(["dry-run"], AFTER_THE_BLOCK))


def test_a_copy_a_person_deleted_on_purpose_is_not_a_missing_copy(eval_account: EvalAccount) -> None:
    record_a_work_block(eval_account)
    shutil.rmtree(eval_account.log_directory / "transcripts")
    agent_session_copies.note_agent_sessions_deleted(eval_account.log_directory, [("Claude", CLAUDE_SESSION)])

    run = dry_run_json()

    assert run.exit_code == exit_codes.SUCCESS
    assert only_failing(run) == []


def test_a_receipt_log_that_does_not_match_its_telemetry_fails_only_the_telemetry_line(
    eval_account: EvalAccount,
) -> None:
    work_block_id = record_a_work_block(eval_account)
    telemetry_directory = write_sound_telemetry(eval_account, work_block_id)
    assert only_failing(dry_run_json()) == []
    (telemetry_directory / "logs.jsonl").write_bytes(b'{"resourceLogs":[]}\n{"a line no receipt names":1}\n')

    run = dry_run_json()

    assert run.exit_code == exit_codes.ERROR
    assert only_failing(run) == [RECEIPTS_SOUND]
    assert "has no receipt" in screen_text(run_goodall(["dry-run"], AFTER_THE_BLOCK))


def test_sound_telemetry_passes_and_says_so(eval_account: EvalAccount) -> None:
    work_block_id = record_a_work_block(eval_account)
    write_sound_telemetry(eval_account, work_block_id)

    document = json.loads(dry_run_json().standard_output)

    notes = {}
    for check in document["checks"]:
        notes[check["id"]] = check.get("note")
    assert notes[RECEIPTS_SOUND] is None


def test_the_newest_finished_work_block_is_the_one_checked(eval_account: EvalAccount) -> None:
    record_a_work_block(eval_account)
    second_start = BLOCK_START + timedelta(days=1)
    run_goodall(["start"], second_start)
    stopped = run_goodall(["stop"], second_start + timedelta(minutes=10))
    assert stopped.exit_code == 0

    document = json.loads(run_goodall(["dry-run", "--json"], second_start + timedelta(hours=1)).standard_output)

    assert document["work_block_id"].startswith("20261117T093000Z")


def test_without_local_settings_one_line_fails_and_the_others_wait(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty = tmp_path / "no-settings"
    empty.mkdir()
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(empty))

    run = dry_run_json()

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    assert document["summary"]["failed"] == 1
    assert document["summary"]["skipped"] > 0


# ---------------------------------------------------------------------------
# Each family is its own line


def make_notebook_family(application_folder: Path) -> AppFamily:
    """A made-up family that keeps each conversation as a file, copied into `notebook/` in the log directory."""

    def find_agent_sessions(log_directory: Path) -> FoundAgentSessions:
        sessions = []
        for conversation in sorted(application_folder.glob("*.txt")):
            sessions.append(AgentSession(id=conversation.stem, folder=application_folder))
        return FoundAgentSessions(sessions, [])

    def has_record_inside(agent_session: AgentSession, started_at: datetime, ended_at: datetime) -> bool:
        text = (agent_session.folder / f"{agent_session.id}.txt").read_text()
        return is_inside_work_block(datetime.fromisoformat(text.strip()), started_at, ended_at)

    def copy_agent_session(agent_session: AgentSession, log_directory: Path, now: datetime) -> verbatim_copies.Copying:
        mirror = verbatim_copies.Mirror(application_folder, ("notebook",), "superseded-notebook")
        return verbatim_copies.copy_places(mirror, log_directory, [Path(f"{agent_session.id}.txt")], now)

    def find_copied_agent_sessions(log_directory: Path) -> FoundAgentSessions:
        sessions = []
        for copy in sorted((log_directory / "notebook").glob("*.txt")):
            sessions.append(AgentSession(id=copy.stem, folder=copy.parent, is_copy=True))
        return FoundAgentSessions(sessions, [])

    def copied_places(log_directory: Path, agent_session_id: str) -> list[Path]:
        return [log_directory / "notebook" / f"{agent_session_id}.txt"]

    return AppFamily(
        name="Notebook",
        copies_folder_names=("notebook",),
        find_agent_sessions=find_agent_sessions,
        has_record_inside=has_record_inside,
        copy_agent_session=copy_agent_session,
        find_copied_agent_sessions=find_copied_agent_sessions,
        copied_places=copied_places,
        ids_named_in_record=lambda record: (),
        opens_as_goodall_run=lambda agent_session: False,
    )


def test_a_second_family_breaks_only_its_own_line(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    application_folder = tmp_path / "notebook-application"
    application_folder.mkdir()
    (application_folder / "idea.txt").write_text((BLOCK_START + timedelta(minutes=7)).isoformat())
    monkeypatch.setattr(
        agent_session_copies,
        "APP_FAMILIES",
        [*agent_session_copies.APP_FAMILIES, make_notebook_family(application_folder)],
    )
    record_a_work_block(eval_account)
    assert only_failing(dry_run_json()) == []
    assert check_statuses(dry_run_json())["dry_run.transcripts_copied.notebook"] == "pass"

    shutil.rmtree(eval_account.log_directory / "notebook")

    run = dry_run_json()

    assert only_failing(run) == ["dry_run.transcripts_copied.notebook"]

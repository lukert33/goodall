"""Outside-in tests for the baseline: agent sessions copied into the log directory when a work block ends.

Each test runs goodall commands the way a person would, in this process,
with a captured terminal, the fake runner and a clock the test sets. Between
the commands the test writes what an agent app would have written:
synthetic session files in a synthetic Claude config folder inside tmp_path.
The tests then check what a researcher would find in the log directory.

Every record here is synthetic. The layout and the key names (`timestamp`,
`entrypoint`, `sessionId`) are the ones seen in the development account on
2026-11-26, keys and counts only (docs/capture/source-applications.md).
"""

import gzip
import io
import json
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from goodall.capture import codex_family, goodall_started_sessions, hook
from goodall.command_line import cli
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.terminal import Terminal

PROJECT_FOLDER_NAME = "-Users-ada-work"
OTHER_PROJECT_FOLDER_NAME = "-Users-ada-elsewhere"

CODE_TAB_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
TERMINAL_SESSION = "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3"
EARLIER_SESSION = "c3d4e5f6-0718-4a2b-9c3d-4e5f60718293"
# A session made by forking another with `claude --resume <id> --fork-session`.
FORKED_SESSION = "6e7f8091-a2b3-4c4d-9e5f-60718293a4b5"

# What each agent app writes in a record's `entrypoint` field.
CODE_TAB_ENTRYPOINT = "claude-desktop"
TERMINAL_ENTRYPOINT = "cli"

BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)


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


def git(working_directory: Path, *arguments: str) -> None:
    """Run git for the test's own setup, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    subprocess.run(["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True)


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


def record_line(claude_session: str, moment: datetime, entrypoint: str, text: str = "synthetic") -> bytes:
    """One transcript record as the Claude family writes it: one JSON object on a line, with a `timestamp`."""
    record = {
        "type": "user",
        "sessionId": claude_session,
        "entrypoint": entrypoint,
        "timestamp": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z",
        "message": {"content": text},
    }
    return json.dumps(record).encode("utf-8") + b"\n"


def write_session_file(path: Path, contents: bytes, last_written_at: datetime) -> None:
    """Write a file an agent app would have written, last changed at `last_written_at`.

    The modification time is set by hand because goodall reads it: a file
    last changed before a work block began cannot hold a record from inside
    it. A test that left the real clock's time there would depend on when
    the tests are run.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    os.utime(path, (last_written_at.timestamp(), last_written_at.timestamp()))


def write_claude_session(
    eval_account: EvalAccount,
    claude_session: str,
    moments: list[datetime],
    entrypoint: str,
    project_folder_name: str = PROJECT_FOLDER_NAME,
) -> bytes:
    """Write one Claude session's transcript with a record at each of `moments`; return its exact bytes."""
    contents = b""
    for moment in moments:
        contents += record_line(claude_session, moment, entrypoint)
    # A line that is not ASCII and holds a byte that is not valid UTF-8, so
    # a copy that decoded and re-encoded anything would not match.
    contents += b'{"type":"assistant","message":{"content":"Caf\xc3\xa9 \xe2\x9c\x93 \xff"}}\n'
    transcript = eval_account.projects_folder / project_folder_name / f"{claude_session}.jsonl"
    write_session_file(transcript, contents, moments[-1])
    return contents


def files_and_bytes(folder: Path) -> dict[str, bytes]:
    """Every file under `folder`, by its path relative to `folder`, with its exact contents."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found[str(path.relative_to(folder))] = path.read_bytes()
    return found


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
    # goodall start's telemetry receiver, which these tests do not look at.
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def run_hook(
    eval_account: EvalAccount,
    monkeypatch: pytest.MonkeyPatch,
    event_name: str,
    now: datetime,
    claude_session: str = CODE_TAB_SESSION,
) -> int:
    """Run `goodall hook <event>` in this process at the moment `now`, as Claude Code would for one Claude session.

    The Code tab session unless `claude_session` names another.
    """
    use_eval_account(eval_account, monkeypatch)
    transcript = eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{claude_session}.jsonl"
    standard_input = io.StringIO(json.dumps({"session_id": claude_session, "transcript_path": str(transcript)}))
    terminal = Terminal(standard_output=io.StringIO(), standard_error=io.StringIO(), standard_input=standard_input)
    return hook.run_hook(event_name, terminal, lambda: now)


def test_a_work_block_with_the_code_tab_and_a_terminal_ends_with_both_agent_sessions_copied_and_no_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    # An agent session that ended the evening before: no record of it is inside the work block.
    write_claude_session(
        eval_account, EARLIER_SESSION, [BLOCK_START - timedelta(hours=14)], TERMINAL_ENTRYPOINT, PROJECT_FOLDER_NAME
    )

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    # The person works in the desktop app's Code tab, and in Claude Code in
    # a terminal opened in another folder: every agent session in the eval
    # account counts, whatever folder it ran in.
    code_tab_bytes = write_claude_session(
        eval_account,
        CODE_TAB_SESSION,
        [BLOCK_START + timedelta(minutes=5), BLOCK_START + timedelta(minutes=20)],
        CODE_TAB_ENTRYPOINT,
    )
    terminal_bytes = write_claude_session(
        eval_account,
        TERMINAL_SESSION,
        [BLOCK_START + timedelta(minutes=30)],
        TERMINAL_ENTRYPOINT,
        OTHER_PROJECT_FOLDER_NAME,
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert (start.exit_code, stop.exit_code) == (0, 0), start.standard_error + stop.standard_error
    assert files_and_bytes(eval_account.copied_transcripts) == {
        f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl": code_tab_bytes,
        f"{OTHER_PROJECT_FOLDER_NAME}/{TERMINAL_SESSION}.jsonl": terminal_bytes,
    }
    assert "Agent sessions copied 2" in stop.everything_printed


def test_what_claude_code_keeps_for_more_than_one_claude_session_is_never_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The prompt history lists every prompt typed in the account, and a
    # project's memory is written by every Claude session in the project:
    # both hold what happened outside the work block (ADR 0015, 2026-12-04).
    eval_account = make_eval_account(tmp_path)
    history = eval_account.claude_config_directory / "history.jsonl"
    history.write_bytes(b'{"display":"typed before the work block"}\n')
    project_folder = eval_account.projects_folder / PROJECT_FOLDER_NAME
    (project_folder / "memory").mkdir(parents=True)
    (project_folder / "memory" / "MEMORY.md").write_bytes(b"- written by another Claude session\n")
    (project_folder / "MEMORY.md").write_bytes(b"# Memory\n")
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    code_tab_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT
    )

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert files_and_bytes(eval_account.copied_transcripts) == {
        f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl": code_tab_bytes,
    }
    copied_names = [path.name for path in eval_account.log_directory.rglob("*")]
    assert "history.jsonl" not in copied_names
    assert "MEMORY.md" not in copied_names


def test_hooks_copy_nothing_while_the_work_block_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    write_claude_session(eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT)

    for event_name in ["PostToolUse", "Stop", "SessionEnd"]:
        assert run_hook(eval_account, monkeypatch, event_name, BLOCK_START + timedelta(minutes=6)) == 0

    assert not eval_account.copied_transcripts.exists()


def test_a_work_block_nobody_stopped_has_its_agent_sessions_copied_by_the_next_goodall_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    last_activity = BLOCK_START + timedelta(minutes=40)
    code_tab_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5), last_activity], CODE_TAB_ENTRYPOINT
    )
    assert run_hook(eval_account, monkeypatch, "Stop", last_activity) == 0
    # The person went home without running goodall stop. That evening an
    # agent session ran with no work block active: it has no record inside
    # the one goodall closes at its last heartbeat.
    write_claude_session(eval_account, TERMINAL_SESSION, [BLOCK_START + timedelta(hours=10)], TERMINAL_ENTRYPOINT)

    next_morning = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START + timedelta(hours=24))

    assert next_morning.exit_code == 0, next_morning.standard_error
    assert "was left running" in next_morning.everything_printed
    assert files_and_bytes(eval_account.copied_transcripts) == {
        f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl": code_tab_bytes,
    }
    assert "Copied 1 agent session of a work block that had ended into the log directory." in (
        next_morning.everything_printed
    )


def test_an_agent_session_used_in_two_work_blocks_is_copied_again_whole_when_the_second_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    first_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT
    )
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)
    copied_transcript = eval_account.copied_transcripts / PROJECT_FOLDER_NAME / f"{CODE_TAB_SESSION}.jsonl"
    assert copied_transcript.read_bytes() == first_bytes

    afternoon = BLOCK_START + timedelta(hours=5)
    run_goodall(eval_account, monkeypatch, ["start"], afternoon)
    more_bytes = record_line(CODE_TAB_SESSION, afternoon + timedelta(minutes=10), CODE_TAB_ENTRYPOINT)
    write_session_file(
        eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{CODE_TAB_SESSION}.jsonl",
        first_bytes + more_bytes,
        afternoon + timedelta(minutes=10),
    )
    run_goodall(eval_account, monkeypatch, ["stop"], afternoon + timedelta(hours=1))

    assert copied_transcript.read_bytes() == first_bytes + more_bytes
    # The earlier copy was the start of the new one, so nothing was kept aside.
    assert not (eval_account.log_directory / "superseded-transcripts").exists()


def test_a_session_file_rewritten_since_it_was_copied_is_copied_again_and_the_earlier_copy_kept_aside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    first_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT
    )
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    afternoon = BLOCK_START + timedelta(hours=5)
    run_goodall(eval_account, monkeypatch, ["start"], afternoon)
    # Something rewrote the transcript: it no longer starts with what was copied.
    rewritten_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [afternoon + timedelta(minutes=10)], CODE_TAB_ENTRYPOINT
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], afternoon + timedelta(hours=1))

    relative_path = f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl"
    assert files_and_bytes(eval_account.copied_transcripts) == {relative_path: rewritten_bytes}
    kept = files_and_bytes(eval_account.log_directory / "superseded-transcripts")
    assert list(kept.values()) == [first_bytes]
    [kept_path] = kept
    assert kept_path.endswith(relative_path)
    assert stop.exit_code == 0


def test_a_copy_that_fails_is_a_warning_at_stop_and_goodall_status_copies_once_the_log_directory_is_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    code_tab_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT
    )
    # The folder the copies go in cannot be written to.
    eval_account.copied_transcripts.mkdir()
    eval_account.copied_transcripts.chmod(0o500)
    try:
        stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)
        status_while_broken = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=1))
    finally:
        eval_account.copied_transcripts.chmod(0o700)

    # The work block is stopped and nothing is lost, so stop succeeded (AGENTS.md, "Command-line conventions").
    assert stop.exit_code == 0
    assert "Stopped your work block on research" in stop.everything_printed
    for run in [stop, status_while_broken]:
        assert "WARN" in run.standard_error
        assert "Goodall could not copy everything of the agent sessions of a work block" in run.everything_printed
        assert f"Claude agent session {CODE_TAB_SESSION}: Permission denied." in run.everything_printed
        assert "goodall tries again each time you run goodall start, stop or status" in run.everything_printed
    assert files_and_bytes(eval_account.copied_transcripts) == {}

    first_status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=2))
    second_status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_END + timedelta(minutes=3))

    assert files_and_bytes(eval_account.copied_transcripts) == {
        f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl": code_tab_bytes,
    }
    assert "Copied 1 agent session of a work block that had ended into the log directory." in (
        first_status.everything_printed
    )
    assert "agent session" not in second_status.everything_printed


def test_a_copies_folder_that_is_a_symbolic_link_is_never_written_through_and_stop_names_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    write_claude_session(eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    eval_account.copied_transcripts.symlink_to(elsewhere)

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0
    assert "WARN" in stop.standard_error
    assert f"{eval_account.copied_transcripts} is a symbolic link" in stop.everything_printed
    assert files_and_bytes(elsewhere) == {}


def test_a_copy_that_fails_appears_in_the_warnings_of_goodall_status_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    write_claude_session(eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT)
    eval_account.copied_transcripts.mkdir()
    eval_account.copied_transcripts.chmod(0o500)
    try:
        run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)
        status = run_goodall(eval_account, monkeypatch, ["status", "--json"], BLOCK_END + timedelta(minutes=1))
    finally:
        eval_account.copied_transcripts.chmod(0o700)

    warning_kinds = [warning["kind"] for warning in json.loads(status.standard_output)["warnings"]]
    assert warning_kinds == ["agent_sessions_not_copied"]


def test_goodall_stop_in_a_terminal_without_claude_config_dir_finds_the_folder_the_hooks_ran_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    code_tab_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT
    )
    # The hook inherits Claude Code's environment, and remembers its config folder.
    assert run_hook(eval_account, monkeypatch, "PostToolUse", BLOCK_START + timedelta(minutes=6)) == 0

    use_eval_account(eval_account, monkeypatch)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    runner = FakeRunner()
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    exit_code = cli.main(["stop"], terminal=terminal, runner=runner, clock=lambda: BLOCK_END)

    assert exit_code == 0
    assert files_and_bytes(eval_account.copied_transcripts) == {
        f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl": code_tab_bytes,
    }


def files_an_importer_would_take_for_claude_sessions(log_directory: Path) -> list[str]:
    """The files Inspect Scout's claude_code importer would read as Claude sessions if pointed at `log_directory`.

    Its rule (`discover_session_files` in inspect_scout, read 2026-11-18):
    a folder holding `*.jsonl` files is a project folder, and every such file
    in it is a Claude session; otherwise each folder inside it is tried as a
    project folder, one level down and no deeper.
    """
    found = []
    candidate_folders = [log_directory]
    if not any(log_directory.glob("*.jsonl")):
        candidate_folders = sorted(path for path in log_directory.iterdir() if path.is_dir())
    for folder in candidate_folders:
        for session_file in sorted(folder.glob("*.jsonl")):
            found.append(str(session_file.relative_to(log_directory)))
    return found


def test_nothing_in_the_log_directory_beside_transcripts_looks_like_a_project_folder_to_an_importer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    first_bytes = write_claude_session(
        eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT
    )
    backup = eval_account.claude_config_directory / "file-history" / CODE_TAB_SESSION / "a1b2c3@v1"
    backup.parent.mkdir(parents=True)
    backup.write_bytes(b"before the edit\n")
    assert run_hook(eval_account, monkeypatch, "Stop", BLOCK_START + timedelta(minutes=6)) == 0
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)
    # A second work block in which both files were rewritten, so earlier copies are kept aside too.
    afternoon = BLOCK_START + timedelta(hours=5)
    run_goodall(eval_account, monkeypatch, ["start"], afternoon)
    write_claude_session(eval_account, CODE_TAB_SESSION, [afternoon + timedelta(minutes=10)], CODE_TAB_ENTRYPOINT)
    backup.write_bytes(b"rewritten\n")
    run_goodall(eval_account, monkeypatch, ["stop"], afternoon + timedelta(hours=1))

    assert first_bytes in files_and_bytes(eval_account.log_directory / "superseded-transcripts").values()
    assert files_and_bytes(eval_account.log_directory / "superseded-claude-config") != {}
    assert files_an_importer_would_take_for_claude_sessions(eval_account.log_directory) == []
    assert files_an_importer_would_take_for_claude_sessions(eval_account.copied_transcripts) == [
        f"{PROJECT_FOLDER_NAME}/{CODE_TAB_SESSION}.jsonl"
    ]


def test_everything_goodall_keeps_about_copying_is_readable_by_this_macos_user_account_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    write_claude_session(eval_account, CODE_TAB_SESSION, [BLOCK_START + timedelta(minutes=5)], CODE_TAB_ENTRYPOINT)
    run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    for top_folder_name in ["transcripts", "transcript-sync"]:
        top_folder = eval_account.log_directory / top_folder_name
        for path in [top_folder, *top_folder.rglob("*")]:
            expected_permissions = 0o700 if path.is_dir() else 0o600
            assert stat.S_IMODE(path.stat().st_mode) == expected_permissions, path


# ---------------------------------------------------------------------------
# The Antigravity family: Gemini in the Antigravity desktop app, in its
# command-line tool `agy` and in its IDE. Each keeps a conversation as a
# folder in `brain/`, a database in `conversations/` and a title in
# `annotations/`, inside its own folder in `~/.gemini`. The layout and the
# key names (`step_index`, `source`, `type`, `created_at`) are those seen in
# the development account on 2026-12-01, keys and counts only
# (docs/capture/source-applications.md).

APP_CONVERSATION = "4a3e57b5-f0cd-4f57-a7d7-6aec01ccd812"
COMMAND_LINE_CONVERSATION = "b4eaea45-9fd4-4fb5-b30f-de0389b95392"
EARLIER_CONVERSATION = "9d1c2b3a-4e5f-4a6b-8c7d-0e1f2a3b4c5d"


def antigravity_step(step_index: int, moment: datetime) -> bytes:
    """One step as Antigravity writes it in `transcript_full.jsonl`: a JSON object on a line, in whole UTC seconds."""
    step = {
        "step_index": step_index,
        "source": "USER_EXPLICIT" if step_index == 0 else "MODEL",
        "type": "USER_INPUT" if step_index == 0 else "PLANNER_RESPONSE",
        "status": "DONE",
        "created_at": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "content": "synthetic",
    }
    return json.dumps(step).encode("utf-8") + b"\n"


def write_antigravity_conversation(
    gemini_folder: Path, root_folder_name: str, conversation: str, moments: list[datetime]
) -> dict[str, bytes]:
    """Write one conversation as Antigravity keeps it; return each file, by its path in `~/.gemini`, with its bytes."""
    transcript = b""
    for step_index, moment in enumerate(moments):
        transcript += antigravity_step(step_index, moment)
    # Bytes that are not valid UTF-8, so a copy that decoded anything would not match.
    transcript += b'{"step_index":99,"content":"Caf\xc3\xa9 \xff"}\n'
    system_generated = f"{root_folder_name}/brain/{conversation}/.system_generated"
    files = {
        f"{system_generated}/logs/transcript_full.jsonl": transcript,
        f"{system_generated}/logs/transcript.jsonl": transcript[:40],
        f"{system_generated}/logs/chunks/transcript_full/00000000.jsonl": transcript,
        f"{system_generated}/steps/1/output.txt": b"synthetic tool output\n",
        f"{root_folder_name}/brain/{conversation}/.user_uploaded/media_1_ab12.png": b"\x89PNG synthetic",
        f"{root_folder_name}/conversations/{conversation}.db": b"SQLite format 3\x00 synthetic \xff",
        f"{root_folder_name}/annotations/{conversation}.pbtxt": b'title: "synthetic"\n',
    }
    for relative_path, contents in files.items():
        write_session_file(gemini_folder / relative_path, contents, moments[-1])
    return files


def test_a_work_block_with_the_antigravity_app_and_agy_ends_with_both_conversations_copied_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    gemini_folder = home_folder / ".gemini"
    # A conversation from the evening before, and what Antigravity keeps
    # for every conversation or for none: neither is copied.
    write_antigravity_conversation(
        gemini_folder, "antigravity", EARLIER_CONVERSATION, [BLOCK_START - timedelta(hours=14)]
    )
    for shared_file in ["antigravity/conversation_summaries.db", "antigravity/installation_id", "config/config.json"]:
        write_session_file(gemini_folder / shared_file, b"synthetic", BLOCK_START + timedelta(minutes=1))

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    app_files = write_antigravity_conversation(
        gemini_folder,
        "antigravity",
        APP_CONVERSATION,
        [BLOCK_START + timedelta(minutes=5), BLOCK_START + timedelta(minutes=6)],
    )
    command_line_files = write_antigravity_conversation(
        gemini_folder, "antigravity-cli", COMMAND_LINE_CONVERSATION, [BLOCK_START + timedelta(minutes=30)]
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert (start.exit_code, stop.exit_code) == (0, 0), start.standard_error + stop.standard_error
    assert files_and_bytes(eval_account.log_directory / "gemini") == {**app_files, **command_line_files}
    assert "Agent sessions copied 2" in stop.everything_printed


def test_an_antigravity_conversation_whose_transcript_is_only_in_chunks_is_still_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    gemini_folder = home_folder / ".gemini"
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    files = write_antigravity_conversation(
        gemini_folder, "antigravity-cli", COMMAND_LINE_CONVERSATION, [BLOCK_START + timedelta(minutes=5)]
    )
    # agy writes its transcript late; here only the chunk of it is there yet.
    whole_transcript = f"antigravity-cli/brain/{COMMAND_LINE_CONVERSATION}/.system_generated/logs/transcript_full.jsonl"
    (gemini_folder / whole_transcript).unlink()
    del files[whole_transcript]

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.standard_error
    assert files_and_bytes(eval_account.log_directory / "gemini") == files


# ---------------------------------------------------------------------------
# The Codex family: Codex in the ChatGPT desktop app and in its command-line
# tool `codex`. Both keep an agent session (Codex calls it a thread) as
# rollout files in `~/.codex/sessions/<yyyy>/<mm>/<dd>/`, or flat in
# `~/.codex/archived_sessions/` once archived. The layout and the key names
# (`timestamp`, `type`, `ordinal`, `payload`) are those seen in the
# development account on 2026-12-03, keys and counts only
# (docs/capture/source-applications.md).

APP_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
COMMAND_LINE_THREAD = "019ae5b3-08a2-7e11-8c3d-6a7b8c9d0e1f"
EARLIER_THREAD = "019ae2f0-55aa-7b20-a1b2-c3d4e5f6a7b8"


def codex_record(ordinal: int, moment: datetime) -> bytes:
    """One record as Codex writes it in a rollout file: a JSON object on a line, in UTC to the millisecond."""
    record = {
        "timestamp": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "type": "session_meta" if ordinal == 0 else "response_item",
        "ordinal": ordinal,
        "payload": {"type": "message", "content": "synthetic"},
    }
    return json.dumps(record).encode("utf-8") + b"\n"


def write_codex_thread(codex_home: Path, relative_path: str, moments: list[datetime]) -> dict[str, bytes]:
    """Write one rollout file as Codex keeps it; return it, by its path in `~/.codex`, with its bytes."""
    rollout = b""
    for ordinal, moment in enumerate(moments):
        rollout += codex_record(ordinal, moment)
    # Bytes that are not valid UTF-8, so a copy that decoded anything would not match.
    rollout += b'{"ordinal":99,"payload":"Caf\xc3\xa9 \xff"}\n'
    write_session_file(codex_home / relative_path, rollout, moments[-1])
    return {relative_path: rollout}


def test_a_work_block_with_codex_in_the_app_and_in_a_terminal_ends_with_both_threads_copied_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    codex_home = home_folder / ".codex"
    # A thread from the evening before, and what Codex keeps for every
    # thread or for none: neither is copied.
    write_codex_thread(
        codex_home,
        f"sessions/2026/11/15/rollout-2026-11-15T19-30-00-{EARLIER_THREAD}.jsonl",
        [BLOCK_START - timedelta(hours=14)],
    )
    for shared_file in ["auth.json", "config.toml", "state_5.sqlite", "thread_history_1.sqlite", "installation_id"]:
        write_session_file(codex_home / shared_file, b"synthetic", BLOCK_START + timedelta(minutes=1))

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    app_files = write_codex_thread(
        codex_home,
        f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{APP_THREAD}.jsonl",
        [BLOCK_START + timedelta(minutes=5), BLOCK_START + timedelta(minutes=6)],
    )
    # A thread the person archived before the work block ended: Codex moved its file.
    command_line_files = write_codex_thread(
        codex_home,
        f"archived_sessions/rollout-2026-11-16T10-00-00-{COMMAND_LINE_THREAD}.jsonl",
        [BLOCK_START + timedelta(minutes=30)],
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert (start.exit_code, stop.exit_code) == (0, 0), start.standard_error + stop.standard_error
    assert files_and_bytes(eval_account.log_directory / "codex") == {**app_files, **command_line_files}
    assert "Agent sessions copied 2" in stop.everything_printed


def committed_work_block_records(eval_account: EvalAccount) -> list[dict[str, object]]:
    """Every work block record in the record repo, oldest first, as the JSON it was written as."""
    found = []
    for record_file in sorted((eval_account.record_repo / "work-blocks").glob("*.json")):
        found.append(json.loads(record_file.read_text(encoding="utf-8")))
    return found


def test_goodall_stop_lists_the_codex_threads_of_the_work_block_in_its_record_and_no_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Codex tells goodall nothing while a work block runs, so the record
    # names its threads only because goodall stop looks for them.
    eval_account = make_eval_account(tmp_path)
    codex_home = Path.home() / ".codex"
    write_codex_thread(
        codex_home,
        f"sessions/2026/11/15/rollout-2026-11-15T19-30-00-{EARLIER_THREAD}.jsonl",
        [BLOCK_START - timedelta(hours=14)],
    )

    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    write_codex_thread(
        codex_home,
        f"archived_sessions/rollout-2026-11-16T10-00-00-{COMMAND_LINE_THREAD}.jsonl",
        [BLOCK_START + timedelta(minutes=30)],
    )
    write_codex_thread(
        codex_home,
        f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{APP_THREAD}.jsonl",
        [BLOCK_START + timedelta(minutes=5)],
    )
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert (start.exit_code, stop.exit_code) == (0, 0), start.standard_error + stop.standard_error
    [record] = committed_work_block_records(eval_account)
    assert record["codex_thread_ids"] == [APP_THREAD, COMMAND_LINE_THREAD]


def test_a_work_block_with_no_codex_thread_has_a_record_without_the_codex_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.standard_error
    [record] = committed_work_block_records(eval_account)
    assert "codex_thread_ids" not in record


def test_a_work_block_nobody_stopped_lists_its_codex_threads_in_its_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = make_eval_account(tmp_path)
    codex_home = Path.home() / ".codex"
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    last_activity = BLOCK_START + timedelta(minutes=40)
    write_claude_session(eval_account, CODE_TAB_SESSION, [last_activity], CODE_TAB_ENTRYPOINT)
    assert run_hook(eval_account, monkeypatch, "Stop", last_activity) == 0
    write_codex_thread(
        codex_home,
        f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{APP_THREAD}.jsonl",
        [BLOCK_START + timedelta(minutes=5)],
    )
    # That evening a thread ran with no work block active: it has no record
    # inside the one goodall closes at its last heartbeat.
    write_codex_thread(
        codex_home,
        f"sessions/2026/11/16/rollout-2026-11-16T19-30-00-{COMMAND_LINE_THREAD}.jsonl",
        [BLOCK_START + timedelta(hours=10)],
    )

    next_morning = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START + timedelta(hours=24))

    assert next_morning.exit_code == 0, next_morning.standard_error
    [record] = committed_work_block_records(eval_account)
    assert record["end_state"] == "inferred"
    assert record["codex_thread_ids"] == [APP_THREAD]


def zstd_played_by_gzip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give goodall a compression.zstd, played by gzip, so a test runs the same on Python 3.12 as on 3.14."""
    stand_in = SimpleNamespace(
        ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"),
        ZstdError=gzip.BadGzipFile,
    )
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)


def test_a_codex_thread_compressed_before_its_copy_was_made_is_copied_as_it_is_when_its_records_are_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Seen as a copy that waited more than a week would find them: Codex
    # has compressed both threads. One was used in the work block; the
    # other is an older thread whose file was restored from a backup during it.
    zstd_played_by_gzip(monkeypatch)
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    codex_home = home_folder / ".codex"
    start = run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    used_name = f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{APP_THREAD}.jsonl.zst"
    used_rollout = gzip.compress(codex_record(0, BLOCK_START + timedelta(minutes=5)))
    write_session_file(codex_home / used_name, used_rollout, BLOCK_START + timedelta(minutes=5))
    restored_name = f"archived_sessions/rollout-2026-11-01T08-00-00-{EARLIER_THREAD}.jsonl.zst"
    restored_rollout = gzip.compress(codex_record(0, BLOCK_START - timedelta(days=15)))
    write_session_file(codex_home / restored_name, restored_rollout, BLOCK_START + timedelta(minutes=10))

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert (start.exit_code, stop.exit_code) == (0, 0), start.standard_error + stop.standard_error
    assert "cannot tell" not in stop.everything_printed
    assert "Agent sessions copied 1" in stop.everything_printed
    assert files_and_bytes(eval_account.log_directory / "codex") == {used_name: used_rollout}


# ---------------------------------------------------------------------------
# Sessions goodall started itself, and a record that claims one falsely


def headless_run_lines(claude_session: str, moment: datetime, forked_from: str | None = None) -> bytes:
    """A transcript as goodall's own headless, one-prompt, tools-off `claude -p` run writes it.

    With `forked_from`, the opening of a fork of that run instead: what
    `claude --resume <forked_from> --fork-session` copies, under the new
    session's id, its assistant line naming `forked_from` as its
    `requestSessionId` (Beads memory claude-fork-session-transcript-2026-12-16).

    The record types, in order, and their `entrypoint`, are those of a real
    run seen in the development account on 2026-12-09, keys only; every
    value here is synthetic.
    """
    timestamp = moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    lines: list[dict[str, object]] = [
        {"type": "queue-operation", "operation": "enqueue", "sessionId": claude_session, "timestamp": timestamp},
        {"type": "queue-operation", "operation": "dequeue", "sessionId": claude_session, "timestamp": timestamp},
        {"type": "attachment", "entrypoint": "sdk-cli", "sessionId": claude_session, "timestamp": timestamp},
        {
            "type": "user",
            "entrypoint": "sdk-cli",
            "sessionId": claude_session,
            "timestamp": timestamp,
            "message": {"role": "user", "content": "Summarize this synthetic work block."},
        },
        {"type": "last-prompt", "sessionId": claude_session},
        {
            "type": "assistant",
            "entrypoint": "sdk-cli",
            "sessionId": claude_session,
            "timestamp": timestamp,
            "message": {"role": "assistant", "content": [{"type": "text", "text": "A synthetic summary."}]},
        },
        {"type": "system", "entrypoint": "sdk-cli", "sessionId": claude_session, "timestamp": timestamp},
    ]
    if forked_from is not None:
        lines[5]["requestSessionId"] = forked_from
    contents = b""
    for line in lines:
        contents += json.dumps(line).encode("utf-8") + b"\n"
    return contents


def write_goodall_started_record(
    eval_account: EvalAccount, claude_session: str, started_at: datetime, app_family: str = "Claude"
) -> Path:
    """Write, by hand, a record that goodall started `claude_session`, as anything writing the log directory could."""
    record_file = eval_account.log_directory / "goodall-started-sessions" / f"{claude_session}.json"
    record_file.parent.mkdir(parents=True, exist_ok=True)
    values = {
        "schema_version": 1,
        "app_family": app_family,
        "agent_session_id": claude_session,
        "started_at": started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "purpose": "work_block_summary",
        "work_block_id": None,
    }
    record_file.write_text(json.dumps(values) + "\n")
    return record_file


def goodall_started_copies(eval_account: EvalAccount) -> Path:
    """Where the copies of sessions goodall started go, apart from `transcripts/`."""
    return eval_account.log_directory / "goodall-started-session-copies" / "transcripts"


def test_a_forged_record_of_a_session_goodall_started_does_not_take_a_persons_session_out_of_transcripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A record in goodall-started-sessions/ written by hand names the
    # person's own terminal session. Without a check, the session would be
    # copied apart from transcripts/, and the person's work would drop out
    # of the timeline and the Scout export with the record vouching for it.
    eval_account = make_eval_account(tmp_path)
    record_file = write_goodall_started_record(eval_account, TERMINAL_SESSION, BLOCK_START - timedelta(hours=1))
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    assert (
        run_hook(eval_account, monkeypatch, "UserPromptSubmit", BLOCK_START + timedelta(minutes=5), TERMINAL_SESSION)
        == 0
    )
    terminal_bytes = write_claude_session(
        eval_account, TERMINAL_SESSION, [BLOCK_START + timedelta(minutes=5)], TERMINAL_ENTRYPOINT
    )

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.standard_error
    assert files_and_bytes(eval_account.copied_transcripts) == {
        f"{PROJECT_FOLDER_NAME}/{TERMINAL_SESSION}.jsonl": terminal_bytes,
    }
    assert files_and_bytes(goodall_started_copies(eval_account)) == {}
    assert "Agent sessions copied 1" in stop.everything_printed
    assert stop.everything_printed.count("A record in the log directory says goodall started") == 1
    assert str(record_file) in stop.everything_printed
    assert "goodall copied it as your own work" in stop.everything_printed
    assert "Tell the researcher who runs the eval" in stop.everything_printed
    # A warning, not a copy that failed: the work block's note is gone.
    assert "Goodall could not copy everything" not in stop.everything_printed
    assert list((eval_account.log_directory / "transcript-sync" / "work-blocks-to-copy").iterdir()) == []

    status = run_goodall(eval_account, monkeypatch, ["status", "--json"], BLOCK_END + timedelta(minutes=1))
    warning_kinds = [warning["kind"] for warning in json.loads(status.standard_output)["warnings"]]
    assert warning_kinds == ["goodall_started_session_not_matching"]

    # Once someone has looked, deleting the note named in the warning stops it.
    notes_folder = eval_account.log_directory / "transcript-sync" / "goodall-started-sessions-not-matching"
    (notes_folder / f"{TERMINAL_SESSION}.json").unlink()
    later = run_goodall(eval_account, monkeypatch, ["status", "--json"], BLOCK_END + timedelta(minutes=2))
    assert json.loads(later.standard_output)["warnings"] == []


def test_a_record_that_goodall_started_an_antigravity_conversation_is_not_borne_out_and_it_is_copied_as_the_persons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Goodall starts only Claude Code, so a record naming a conversation of
    # another family cannot be borne out by its transcript: the person's
    # conversation is copied where Antigravity's copies go, and the record
    # is noted and warned of, as a forged Claude record is.
    eval_account = make_eval_account(tmp_path)
    home_folder = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home_folder))
    record_file = write_goodall_started_record(
        eval_account, APP_CONVERSATION, BLOCK_START - timedelta(hours=1), app_family="Antigravity"
    )
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    app_files = write_antigravity_conversation(
        home_folder / ".gemini", "antigravity", APP_CONVERSATION, [BLOCK_START + timedelta(minutes=5)]
    )

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.standard_error
    assert files_and_bytes(eval_account.log_directory / "gemini") == app_files
    assert not (eval_account.log_directory / "goodall-started-session-copies").exists()
    assert stop.everything_printed.count("A record in the log directory says goodall started") == 1
    assert str(record_file) in stop.everything_printed
    notes_folder = eval_account.log_directory / "transcript-sync" / "goodall-started-sessions-not-matching"
    assert (notes_folder / f"{APP_CONVERSATION}.json").is_file()


def test_a_session_goodall_started_and_a_person_resumed_in_the_work_block_is_still_kept_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Its transcript opens as goodall's own run does, so the record is
    # borne out, and it goes in goodall-started-session-copies/ with no
    # warning (ADR 0031: what goodall gave the model may hold a note's prose).
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    started = goodall_started_sessions.start_goodall_session(
        eval_account.log_directory, BLOCK_START + timedelta(minutes=2), "work_block_summary"
    )
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)
    # The person resumes it: their prompt meets the gate as any does, and leaves a heartbeat.
    assert (
        run_hook(
            eval_account, monkeypatch, "UserPromptSubmit", BLOCK_START + timedelta(minutes=10), started.agent_session_id
        )
        == 0
    )
    contents = headless_run_lines(started.agent_session_id, BLOCK_START + timedelta(minutes=2))
    contents += record_line(started.agent_session_id, BLOCK_START + timedelta(minutes=10), TERMINAL_ENTRYPOINT)
    write_session_file(
        eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{started.agent_session_id}.jsonl",
        contents,
        BLOCK_START + timedelta(minutes=10),
    )

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.standard_error
    assert files_and_bytes(eval_account.copied_transcripts) == {}
    assert files_and_bytes(goodall_started_copies(eval_account)) == {
        f"{PROJECT_FOLDER_NAME}/{started.agent_session_id}.jsonl": contents,
    }
    assert "WARN" not in stop.standard_error


def test_a_fork_a_person_made_of_a_session_goodall_started_is_kept_apart_from_transcripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `claude --resume <goodall's session> --fork-session` writes a new
    # transcript, under an id no record names, that opens with what goodall
    # gave the model (hand test 2026-12-16, goodall-qroj). That may hold a
    # note's prose, so it must stay out of transcripts/ and the Scout
    # export (ADR 0031), as goodall's own session does when resumed.
    eval_account = make_eval_account(tmp_path)
    run_goodall(eval_account, monkeypatch, ["start"], BLOCK_START)
    started = goodall_started_sessions.start_goodall_session(
        eval_account.log_directory, BLOCK_START + timedelta(minutes=2), "work_block_summary"
    )
    goodall_started_sessions.end_goodall_session(eval_account.log_directory, started)
    write_session_file(
        eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{started.agent_session_id}.jsonl",
        headless_run_lines(started.agent_session_id, BLOCK_START + timedelta(minutes=2)),
        BLOCK_START + timedelta(minutes=2),
    )
    assert (
        run_hook(eval_account, monkeypatch, "UserPromptSubmit", BLOCK_START + timedelta(minutes=10), FORKED_SESSION)
        == 0
    )
    fork_contents = headless_run_lines(
        FORKED_SESSION, BLOCK_START + timedelta(minutes=2), forked_from=started.agent_session_id
    )
    fork_contents += record_line(FORKED_SESSION, BLOCK_START + timedelta(minutes=10), TERMINAL_ENTRYPOINT)
    write_session_file(
        eval_account.projects_folder / PROJECT_FOLDER_NAME / f"{FORKED_SESSION}.jsonl",
        fork_contents,
        BLOCK_START + timedelta(minutes=10),
    )

    stop = run_goodall(eval_account, monkeypatch, ["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.standard_error
    assert files_and_bytes(eval_account.copied_transcripts) == {}
    copied_apart = files_and_bytes(goodall_started_copies(eval_account))
    assert copied_apart[f"{PROJECT_FOLDER_NAME}/{FORKED_SESSION}.jsonl"] == fork_contents
    assert "WARN" not in stop.standard_error


def test_a_forged_record_outside_any_work_block_has_nothing_copied_and_is_warned_about(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The record and its note to copy are written by hand, naming a session
    # the person used outside every work block. Goodall copies that session
    # nowhere: outside a work block it is not goodall's to copy.
    eval_account = make_eval_account(tmp_path)
    record_file = write_goodall_started_record(eval_account, TERMINAL_SESSION, BLOCK_START)
    to_copy = eval_account.log_directory / "transcript-sync" / "goodall-started-sessions-to-copy"
    to_copy.mkdir(parents=True)
    (to_copy / f"{TERMINAL_SESSION}.json").write_text(record_file.read_text())
    write_claude_session(eval_account, TERMINAL_SESSION, [BLOCK_START + timedelta(minutes=5)], TERMINAL_ENTRYPOINT)

    status = run_goodall(eval_account, monkeypatch, ["status"], BLOCK_START + timedelta(hours=2))

    assert not eval_account.copied_transcripts.exists()
    assert not goodall_started_copies(eval_account).exists()
    assert list(to_copy.iterdir()) == []
    assert "WARN" in status.standard_error
    assert TERMINAL_SESSION in status.everything_printed
    assert str(record_file) in status.everything_printed
    assert "Goodall could not copy everything" not in status.everything_printed

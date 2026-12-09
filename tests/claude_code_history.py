"""A synthetic Claude Code history, for the backfill's tests (Beads issue goodall-1wj.1).

Not a test file itself: tests of the backfill import `write_synthetic_history`
and hand it a home folder inside `tmp_path`. It writes there what a Mac
looks like after someone has worked with Claude Code for a few days, so no
test ever reads the real home folder (AGENTS.md, "Testing"). The tests of
this file are in tests/repository/test_claude_code_history.py.

What it writes, inside the home folder it is given:

    work/example-app/                              a git repository, the main checkout
    work/example-app/.claude/worktrees/first/      a worktree of it
    work/example-app/.claude/worktrees/second/     another worktree of it
    work/example-app/.claude/worktrees/gone/       a worktree since removed: its folder no longer exists
    work/notes/                                    a folder that is not a git repository
    work/example-library/                          a second git repository
    .claude/projects/<encoded folder>/<session id>.jsonl           one transcript for each session above
    .claude/projects/<encoded folder>/<session id>/subagents/...   a subagent's transcript, for the main checkout
    Library/Application Support/Claude/claude-code-sessions/<id>/<id>/local_<id>.json
                                                   the desktop app's file for a session whose transcript is missing
    .codex/sessions/2026/12/01/rollout-...jsonl    a Codex rollout file
    .codex/sessions/2026/12/02/rollout-...jsonl.zst  a compressed one, a placeholder that is not real zstd

The test points Claude Code at it by setting HOME to the home folder and
CLAUDE_CONFIG_DIR to `<home>/.claude` (and CODEX_HOME, if it wants, to
`<home>/.codex`); `SyntheticHistory` names each place.

Decisions a reader would otherwise reverse-engineer:

- Every word in every record is made up, so a test may print one. The
  backfill itself must never print or store prompt, reply or tool text.
- The repositories are real, made with real git, so
  `git rev-parse --git-common-dir` answers from them as it would on a Mac.
- The main checkout's session holds one of each kind of action the
  human-action rules recognize that the backfill cares about: typed
  prompts, an interruption, a rejected tool call, a slash command, tool
  calls and their results, and a message another agent sent. Their shapes
  are copied from tests/fixtures/claude_code_transcripts/, which the rules'
  own tests use.
- Each file's modification time is set to its last record's time, as it
  would be had Claude Code written it then.
- Folder paths are resolved first (`/private/var/...` rather than
  `/var/...` on macOS), because git and Claude Code both record the
  resolved path.
"""

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# The moment the history begins. Each session's records count forward from its own start.
HISTORY_STARTS_AT = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


@dataclass
class SyntheticSession:
    """One Claude session in the history: where it worked, and where its records are.

    `transcript` is None for the session whose transcript is missing, and
    `desktop_session_file` is None for every session but that one.
    """

    id: str
    cwd: Path
    entrypoint: str
    first_at: datetime
    last_at: datetime
    transcript: Path | None
    subagent_transcripts: list[Path] = field(default_factory=list)
    desktop_session_file: Path | None = None


@dataclass
class SyntheticHistory:
    """Every place `write_synthetic_history` wrote, for a test to point goodall at and check against.

    `sessions` is keyed by what each session stands for: "main_checkout",
    "first_worktree", "second_worktree", "deleted_worktree", "plain_folder",
    "second_repository" and "transcript_missing".
    """

    home: Path
    claude_config_folder: Path
    projects_folder: Path
    codex_home: Path
    sessions: dict[str, SyntheticSession]
    codex_rollout: Path
    compressed_codex_rollout: Path


def encoded_project_folder_name(cwd: Path) -> str:
    """The name Claude Code gives a folder's project folder: every character but a letter or digit becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def timestamp_text(moment: datetime) -> str:
    """A record's time as Claude Code writes it: UTC, to the millisecond, ending in Z."""
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def git(working_directory: Path, *arguments: str) -> None:
    """Run real git for the history's setup, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    command = ["git", "-c", "user.name=Example Person", "-c", "user.email=person@example.com", *arguments]
    subprocess.run(command, cwd=working_directory, env=environment, capture_output=True, check=True)


def make_repository(folder: Path) -> None:
    folder.mkdir(parents=True)
    git(folder, "init", "--quiet", "--initial-branch=main")
    git(folder, "commit", "--quiet", "--allow-empty", "--message", "Start the example")


def add_worktree(repository: Path, name: str) -> Path:
    worktree = repository / ".claude" / "worktrees" / name
    git(repository, "worktree", "add", "--quiet", "-b", f"example/{name}", str(worktree))
    return worktree


class RecordWriter:
    """Builds one transcript's records, each stamped with the session's id, folder and entrypoint.

    Each record comes `step` after the one before, unless `after` moves the
    clock further, so a session can span several days.
    """

    def __init__(
        self, session_id: str, cwd: Path, entrypoint: str, starts_at: datetime, sidechain: bool = False
    ) -> None:
        self.session_id = session_id
        self.cwd = cwd
        self.entrypoint = entrypoint
        self.clock = starts_at
        self.sidechain = sidechain
        self.records: list[dict[str, Any]] = []
        self.agent_id: str | None = None

    def add(
        self, record_type: str, message: dict[str, Any], after: timedelta = timedelta(seconds=5), **extra: Any
    ) -> None:
        self.clock = self.clock + after
        parent_uuid = self.records[-1]["uuid"] if self.records else None
        # Every entry's uuid is its own, as Claude Code's are: a subagent's
        # entries name their main session, so its uuids carry the agent too.
        uuid_prefix = self.session_id[:8]
        if self.agent_id is not None:
            uuid_prefix += f"-{self.agent_id}"
        record: dict[str, Any] = {
            "type": record_type,
            "uuid": f"{uuid_prefix}-{len(self.records) + 1:04d}",
            "parentUuid": parent_uuid,
            "sessionId": self.session_id,
            "timestamp": timestamp_text(self.clock),
            "isSidechain": self.sidechain,
            "userType": "external",
            "cwd": str(self.cwd),
            "entrypoint": self.entrypoint,
            "version": "2.1.0",
        }
        if self.agent_id is not None:
            record["agentId"] = self.agent_id
        record.update(extra)
        record["message"] = message
        self.records.append(record)

    def typed_prompt(self, text: str, after: timedelta = timedelta(minutes=1)) -> None:
        self.add("user", {"role": "user", "content": text}, after=after, origin={"kind": "human"})

    def reply(self, text: str) -> None:
        message = {"role": "assistant", "model": "example-model", "content": [{"type": "text", "text": text}]}
        self.add("assistant", message)

    def tool_call(self, tool_use_id: str, name: str, tool_input: dict[str, Any]) -> None:
        content = [{"type": "tool_use", "id": tool_use_id, "name": name, "input": tool_input}]
        self.add("assistant", {"role": "assistant", "model": "example-model", "content": content})

    def tool_result(self, tool_use_id: str, text: str) -> None:
        content = [{"type": "tool_result", "tool_use_id": tool_use_id, "content": text}]
        self.add("user", {"role": "user", "content": content}, toolUseResult=text)

    def write(self, transcript: Path) -> Path:
        transcript.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        for record in self.records:
            lines.append(json.dumps(record))
        transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")
        set_modification_time(transcript, self.clock)
        return transcript


def set_modification_time(path: Path, moment: datetime) -> None:
    os.utime(path, (moment.timestamp(), moment.timestamp()))


def short_session(writer: RecordWriter) -> None:
    """A prompt, a tool call and its result, and a reply: the least a working session holds."""
    writer.typed_prompt("Please list the example files.")
    writer.tool_call("toolu_example_01", "Bash", {"command": "ls"})
    writer.tool_result("toolu_example_01", "example.txt")
    writer.reply("There is one example file.")


def main_checkout_session(writer: RecordWriter) -> None:
    """Three days of work holding each kind of action the backfill's tests look for."""
    writer.typed_prompt("Please add a greeting function to the example module.")
    writer.tool_call("toolu_example_11", "Edit", {"file_path": "example.py", "old_string": "a", "new_string": "b"})
    writer.tool_result("toolu_example_11", "The example file was updated.")
    writer.reply("I added the greeting function.")

    # The next day: an interruption, then a rejected tool call.
    writer.typed_prompt("Write a long example essay.", after=timedelta(days=1))
    writer.add(
        "assistant",
        {"role": "assistant", "model": "example-model", "content": [{"type": "text", "text": "Here is the start"}]},
        isAbortedMidStream=True,
    )
    writer.add("user", {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]})
    writer.typed_prompt("Tidy up the example configuration file.")
    writer.tool_call("toolu_example_12", "Write", {"file_path": "config.yml", "content": "example: true\n"})
    rejection = (
        "The user doesn't want to proceed with this tool use. The tool use was rejected "
        "(eg. if it was a file edit, the new_string was NOT written to the file). "
        "STOP what you are doing and wait for the user to tell you how to proceed."
    )
    writer.add(
        "user",
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "toolu_example_12", "content": rejection, "is_error": True}
            ],
        },
        toolDenialKind="user-rejected",
        toolUseResult="User rejected tool use",
    )
    writer.add(
        "user",
        {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user for tool use]"}]},
        after=timedelta(milliseconds=1),
    )

    # The day after: a slash command, and a message from another agent.
    slash_command = (
        "<command-message>example-skill</command-message>\n"
        "<command-name>/example-skill</command-name>\n"
        "<command-args>write the example twice</command-args>"
    )
    writer.add("user", {"role": "user", "content": slash_command}, after=timedelta(days=1), origin={"kind": "human"})
    writer.add(
        "user",
        {"role": "user", "content": "An example message from another session."},
        after=timedelta(minutes=2),
        origin={"kind": "peer", "name": "example-peer"},
    )
    writer.reply("I read the example message.")


def subagent_session(writer: RecordWriter) -> None:
    """The instructions the main agent wrote for a subagent, one tool call, and the subagent's report."""
    writer.add("user", {"role": "user", "content": "Survey the example folder."})
    writer.tool_call("toolu_example_21", "Bash", {"command": "find ."})
    writer.tool_result("toolu_example_21", "./example.txt")
    writer.reply("The example folder holds one file.")


def write_session(
    projects_folder: Path,
    session_id: str,
    cwd: Path,
    entrypoint: str,
    starts_at: datetime,
    fill: Callable[[RecordWriter], None] = short_session,
) -> SyntheticSession:
    writer = RecordWriter(session_id, cwd, entrypoint, starts_at)
    fill(writer)
    transcript = projects_folder / encoded_project_folder_name(cwd) / f"{session_id}.jsonl"
    writer.write(transcript)
    first_at = datetime.fromisoformat(writer.records[0]["timestamp"].replace("Z", "+00:00"))
    return SyntheticSession(session_id, cwd, entrypoint, first_at, writer.clock, transcript)


def write_desktop_session_file(home: Path, session_id: str, cwd: Path, created_at: datetime) -> Path:
    """The desktop app's own file for one session, with the fields the backfill reads and made-up others."""
    folder = (
        home
        / "Library"
        / "Application Support"
        / "Claude"
        / "claude-code-sessions"
        / "0a0a0a0a-0000-4000-8000-000000000001"
        / "0b0b0b0b-0000-4000-8000-000000000002"
    )
    folder.mkdir(parents=True)
    last_activity_at = created_at + timedelta(hours=2)
    metadata = {
        "sessionId": "local_0c0c0c0c-0000-4000-8000-000000000003",
        "cliSessionId": session_id,
        "cwd": str(cwd),
        "createdAt": int(created_at.timestamp() * 1000),
        "lastActivityAt": int(last_activity_at.timestamp() * 1000),
        "title": "An example session",
    }
    desktop_session_file = folder / "local_0c0c0c0c-0000-4000-8000-000000000003.json"
    desktop_session_file.write_text(json.dumps(metadata), encoding="utf-8")
    set_modification_time(desktop_session_file, last_activity_at)
    return desktop_session_file


def write_codex_rollouts(codex_home: Path) -> tuple[Path, Path]:
    """One plain rollout file of two records, and one compressed placeholder."""
    thread_id = "019ae5b2-7c41-7d83-9f0a-000000000001"
    started_at = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
    rollout = codex_home / "sessions" / "2026" / "12" / "01" / f"rollout-2026-12-01T09-30-00-{thread_id}.jsonl"
    rollout.parent.mkdir(parents=True)
    session_meta = {
        "timestamp": timestamp_text(started_at),
        "type": "session_meta",
        "payload": {"id": thread_id, "cwd": "/work/example", "originator": "codex_exec", "source": "exec"},
    }
    turn_context = {
        "timestamp": timestamp_text(started_at + timedelta(seconds=1)),
        "type": "turn_context",
        "payload": {"turn_id": "turn-1", "cwd": "/work/example"},
    }
    rollout.write_text(json.dumps(session_meta) + "\n" + json.dumps(turn_context) + "\n", encoding="utf-8")
    set_modification_time(rollout, started_at + timedelta(seconds=1))

    compressed_thread_id = "019ae5b2-7c41-7d83-9f0a-000000000002"
    compressed_name = f"rollout-2026-12-02T10-00-00-{compressed_thread_id}.jsonl.zst"
    compressed = codex_home / "sessions" / "2026" / "12" / "02" / compressed_name
    compressed.parent.mkdir(parents=True)
    compressed.write_bytes(b"not real zstd: a placeholder for a file Codex compressed")
    set_modification_time(compressed, datetime(2026, 12, 2, 10, 0, tzinfo=UTC))
    return rollout, compressed


def write_synthetic_history(home: Path) -> SyntheticHistory:
    """Write the whole history into `home`, which must not exist yet or be empty, and say where each part is."""
    home.mkdir(parents=True, exist_ok=True)
    home = home.resolve()
    claude_config_folder = home / ".claude"
    projects_folder = claude_config_folder / "projects"
    work = home / "work"

    repository = work / "example-app"
    make_repository(repository)
    first_worktree = add_worktree(repository, "first")
    second_worktree = add_worktree(repository, "second")
    gone_worktree = add_worktree(repository, "gone")
    plain_folder = work / "notes"
    plain_folder.mkdir(parents=True)
    second_repository = work / "example-library"
    make_repository(second_repository)

    sessions: dict[str, SyntheticSession] = {}
    day = timedelta(days=1)
    main_checkout = write_session(
        projects_folder,
        "11111111-1111-4111-8111-111111111111",
        repository,
        "cli",
        HISTORY_STARTS_AT,
        fill=main_checkout_session,
    )
    subagent_writer = RecordWriter(main_checkout.id, repository, "cli", main_checkout.first_at, sidechain=True)
    subagent_writer.agent_id = "example"
    subagent_session(subagent_writer)
    assert main_checkout.transcript is not None
    subagent_transcript = main_checkout.transcript.with_suffix("") / "subagents" / "agent-example.jsonl"
    main_checkout.subagent_transcripts.append(subagent_writer.write(subagent_transcript))
    sessions["main_checkout"] = main_checkout

    sessions["first_worktree"] = write_session(
        projects_folder, "22222222-2222-4222-8222-222222222222", first_worktree, "claude-desktop", HISTORY_STARTS_AT
    )
    sessions["second_worktree"] = write_session(
        projects_folder, "33333333-3333-4333-8333-333333333333", second_worktree, "sdk-cli", HISTORY_STARTS_AT + day
    )
    sessions["deleted_worktree"] = write_session(
        projects_folder, "44444444-4444-4444-8444-444444444444", gone_worktree, "claude-desktop", HISTORY_STARTS_AT
    )
    git(repository, "worktree", "remove", "--force", str(gone_worktree))
    if gone_worktree.exists():
        shutil.rmtree(gone_worktree)
    sessions["plain_folder"] = write_session(
        projects_folder, "55555555-5555-4555-8555-555555555555", plain_folder, "cli", HISTORY_STARTS_AT + day
    )
    sessions["second_repository"] = write_session(
        projects_folder, "66666666-6666-4666-8666-666666666666", second_repository, "cli", HISTORY_STARTS_AT + 2 * day
    )

    missing_id = "77777777-7777-4777-8777-777777777777"
    missing_created_at = HISTORY_STARTS_AT + day
    desktop_session_file = write_desktop_session_file(home, missing_id, repository, missing_created_at)
    sessions["transcript_missing"] = SyntheticSession(
        id=missing_id,
        cwd=repository,
        entrypoint="claude-desktop",
        first_at=missing_created_at,
        last_at=missing_created_at + timedelta(hours=2),
        transcript=None,
        desktop_session_file=desktop_session_file,
    )

    codex_home = home / ".codex"
    codex_rollout, compressed_codex_rollout = write_codex_rollouts(codex_home)
    return SyntheticHistory(
        home=home,
        claude_config_folder=claude_config_folder,
        projects_folder=projects_folder,
        codex_home=codex_home,
        sessions=sessions,
        codex_rollout=codex_rollout,
        compressed_codex_rollout=compressed_codex_rollout,
    )


def set_up_goodall(home: Path) -> Path:
    """Goodall's local settings for this account, with a log directory; returns the log directory.

    Points nowhere outside `home`. The test sets GOODALL_CONFIG_DIR to
    `<home>/goodall-config` itself, so goodall reads these settings.
    """
    config_directory = home / "goodall-config"
    config_directory.mkdir(parents=True, exist_ok=True)
    log_directory = home / "goodall-logs"
    log_directory.mkdir(exist_ok=True)
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "synthetic-workstream"\n'
        f'record_repo = "{home / "records"}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n',
        encoding="utf-8",
    )
    return log_directory


def write_goodall_started_record(
    log_directory: Path, agent_session_id: str, started_at: datetime, app_family: str = "Claude"
) -> Path:
    """Goodall's record in the log directory that it started the agent session `agent_session_id` (ADR 0038)."""
    records_folder = log_directory / "goodall-started-sessions"
    records_folder.mkdir(parents=True, exist_ok=True)
    record = records_folder / f"{agent_session_id}.json"
    record.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "app_family": app_family,
                "agent_session_id": agent_session_id,
                "started_at": started_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "purpose": "work_block_summary",
                "work_block_id": None,
            }
        ),
        encoding="utf-8",
    )
    return record


def resume_as_a_person(session: SyntheticSession, resumed_at: datetime) -> None:
    """Add to `session`'s transcript a prompt a person typed after resuming it in a terminal (entrypoint `cli`)."""
    assert session.transcript is not None
    writer = RecordWriter(session.id, session.cwd, "cli", resumed_at)
    writer.typed_prompt("Carry on with the example.", after=timedelta(0))
    # Its own uuid, apart from the ones the session's first records were given.
    writer.records[0]["uuid"] = f"{session.id[:8]}-resumed-0001"
    with session.transcript.open("a", encoding="utf-8") as transcript:
        for record in writer.records:
            transcript.write(json.dumps(record) + "\n")
    set_modification_time(session.transcript, resumed_at)

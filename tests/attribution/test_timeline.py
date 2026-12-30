"""Outside-in tests for the timeline: `goodall timeline`, and the database `goodall stop` builds.

Each test runs goodall commands the way a person would, in this process,
with a captured terminal, the fake runner and a clock the test sets. Between
the commands the test writes what would have been written during a real
work block: a synthetic Claude session, a synthetic copy of ActivityWatch's
data in the log directory, a note in the record repo, and an intervention
written before notes existed, which goodall reads as a note. The tests then
check what the person sees, and what is in the database file.

Every record here is synthetic. The texts in PRIVATE_TEXTS stand for what a
person or a website could have written: a prompt, a window title, a page
address, a domain name, a file path, a workstream's name, a note. None of
them may reach the timeline, in any column, or the terminal.
"""

import dataclasses
import hashlib
import io
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest
from nested_too_deep import line_nested_too_deep

from activitywatch_simulation import PORT, SimulatedActivityWatch
from goodall.attribution import (
    human_actions,
    timeline,
    timeline_active,
    timeline_activitywatch,
    timeline_claude,
    timeline_command,
    timeline_entries,
)
from goodall.attribution.human_actions import Interruption, ParseResult
from goodall.attribution.transcript_lines import NumberedRecord
from goodall.capture import records, work_blocks
from goodall.command_line import cli
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.local_settings import ACCOUNT_MODES
from goodall.core.terminal import Terminal

PROJECT_FOLDER_NAME = "-Users-ada-work"
CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
DEVICE_ID = "8d3f2c1e-4b5a-4c6d-9e7f-0a1b2c3d4e5f"
HOSTNAME = "synthetic-mac"
WINDOW_BUCKET_ID = f"aw-watcher-window_{HOSTNAME}"
AFK_BUCKET_ID = f"aw-watcher-afk_{HOSTNAME}"

BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)

PROMPT_TEXT = "SYNTHETIC-PROMPT find me a short domain name"
REPLY_TEXT = "SYNTHETIC-REPLY here are three names"
THINKING_TEXT = "SYNTHETIC-THINKING the person wants a short name"
WINDOW_TITLE = "SYNTHETIC-TITLE Buy a domain - Checkout"
PAGE_ADDRESS = "https://registrar.synthetic-domain.example/checkout?cart=SYNTHETIC-ADDRESS"
DOMAIN_NAME = "synthetic-domain.example"
FILE_PATH = "/Users/ada/Documents/SYNTHETIC-PATH/shortlist.txt"
WORKSTREAM = "synthetic-workstream"
NOTE_TEXT = "SYNTHETIC-NOTE decided on the second name."
INTERVENTION_TEXT = "SYNTHETIC-INTERVENTION the agent picked a name that was taken."
MCP_TOOL_NAME = "mcp__SYNTHETIC-SERVER__search"
UNLISTED_APPLICATION = "SYNTHETIC-APPLICATION"
PRIVATE_TEXTS = [
    "SYNTHETIC",
    PROMPT_TEXT,
    REPLY_TEXT,
    THINKING_TEXT,
    WINDOW_TITLE,
    PAGE_ADDRESS,
    DOMAIN_NAME,
    FILE_PATH,
    WORKSTREAM,
    NOTE_TEXT,
    INTERVENTION_TEXT,
    MCP_TOOL_NAME,
    UNLISTED_APPLICATION,
]


@dataclass(frozen=True)
class EvalAccount:
    """The folders these tests touch, all inside tmp_path."""

    config_directory: Path
    record_repo: Path
    log_directory: Path
    claude_config_directory: Path

    @property
    def transcript(self) -> Path:
        return self.claude_config_directory / "projects" / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"

    @property
    def timeline_file(self) -> Path:
        return self.log_directory / "timeline" / "timeline.sqlite3"


EVAL_CONFIG_TEXT = f"""\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["{WORKSTREAM}"]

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
    return EvalAccount(config_directory, record_repo, log_directory, claude_config_directory)


@dataclass(frozen=True)
class GoodallRun:
    """What one run of a goodall command did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        return self.standard_output + "\n" + self.standard_error


def run_goodall(arguments: list[str], now: datetime, server: SimulatedActivityWatch | None = None) -> GoodallRun:
    """Run a goodall command in this process at the moment `now`, with a captured terminal and the fake runner.

    With `server`, every `curl` and `open` reaches that simulated ActivityWatch.
    """
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    # goodall start's telemetry receiver, which these tests do not look at.
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    if server is not None:
        server.script(runner)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


# ---------------------------------------------------------------------------
# What a work block leaves behind, written by hand


def claude_timestamp(moment: datetime) -> str:
    """A moment as the Claude family writes it: UTC to the millisecond, ending in Z."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def transcript_lines(first_at: datetime) -> list[dict[str, object]]:
    """A short synthetic Claude session: a prompt, thinking, two tool calls with their results, and a reply.

    Line 1 carries no time, so it is not in the timeline. Lines 2 to 9 are
    ten seconds apart, starting at `first_at`.
    """
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "claude-desktop", "cwd": FILE_PATH, "version": "2.1.274"}
    timed: list[dict[str, object]] = [
        {
            "type": "user",
            "uuid": "u-2",
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": PROMPT_TEXT},
        },
        assistant_line("a-3", {"type": "thinking", "thinking": THINKING_TEXT, "signature": "synthetic"}),
        assistant_line(
            "a-4", {"type": "tool_use", "id": "toolu_1", "name": "WebSearch", "input": {"query": DOMAIN_NAME}}
        ),
        tool_result_line("u-5", {"type": "tool_result", "tool_use_id": "toolu_1", "content": PAGE_ADDRESS}),
        assistant_line(
            "a-6", {"type": "tool_use", "id": "toolu_2", "name": MCP_TOOL_NAME, "input": {"path": FILE_PATH}}
        ),
        tool_result_line(
            "u-7", {"type": "tool_result", "tool_use_id": "toolu_2", "content": FILE_PATH, "is_error": True}
        ),
        assistant_line("a-8", {"type": "text", "text": REPLY_TEXT}),
        {"type": "system", "uuid": "s-9", "subtype": "turn_duration", "durationMs": 61000},
    ]
    lines: list[dict[str, object]] = [
        {"type": "custom-title", "customTitle": WINDOW_TITLE, "sessionId": CLAUDE_SESSION}
    ]
    for number, line in enumerate(timed):
        lines.append({**shared, **line, "timestamp": claude_timestamp(first_at + timedelta(seconds=10 * number))})
    return lines


def assistant_line(entry_id: str, content_block: dict[str, object]) -> dict[str, object]:
    message = {"role": "assistant", "model": "example-model", "content": [content_block]}
    return {"type": "assistant", "uuid": entry_id, "message": message}


def tool_result_line(entry_id: str, content_block: dict[str, object]) -> dict[str, object]:
    return {"type": "user", "uuid": entry_id, "message": {"role": "user", "content": [content_block]}}


def write_claude_session(eval_account: EvalAccount, first_at: datetime) -> None:
    """Write the synthetic Claude session where the Claude family would, last changed at its last record's time."""
    lines = transcript_lines(first_at)
    write_transcript(eval_account, lines, first_at + timedelta(seconds=10 * (len(lines) - 2)))


def write_transcript(eval_account: EvalAccount, lines: list[dict[str, object]], last_written_at: datetime) -> None:
    """Write a Claude session's transcript where the Claude family would, last changed at `last_written_at`."""
    eval_account.transcript.parent.mkdir(parents=True, exist_ok=True)
    eval_account.transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    os.utime(eval_account.transcript, (last_written_at.timestamp(), last_written_at.timestamp()))


def activitywatch_event(event_id: int, started: datetime, seconds: float, data: dict[str, object]) -> dict[str, object]:
    """One event as ActivityWatch's server answers it: a time ending in +00:00, a duration in seconds, an id."""
    timestamp = started.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
    return {"id": event_id, "timestamp": timestamp, "duration": seconds, "data": data}


def write_activitywatch_copy(
    eval_account: EvalAccount,
    copy_name: str,
    window_events: list[dict[str, object]],
    afk_events: list[dict[str, object]],
) -> None:
    """Write one copy of ActivityWatch's data in the layout activitywatch_copies leaves, newest event first."""
    copy_folder = eval_account.log_directory / "activitywatch" / copy_name
    (copy_folder / "events").mkdir(parents=True)
    (copy_folder / "info.json").write_text(json.dumps({"hostname": HOSTNAME, "device_id": DEVICE_ID, "testing": False}))
    buckets = {
        WINDOW_BUCKET_ID: {"id": WINDOW_BUCKET_ID, "type": "currentwindow", "hostname": HOSTNAME},
        AFK_BUCKET_ID: {"id": AFK_BUCKET_ID, "type": "afkstatus", "hostname": HOSTNAME},
    }
    (copy_folder / "buckets.json").write_text(json.dumps(buckets))
    for bucket_id, events in [(WINDOW_BUCKET_ID, window_events), (AFK_BUCKET_ID, afk_events)]:
        newest_first = sorted(events, key=lambda event: str(event["timestamp"]), reverse=True)
        (copy_folder / "events" / f"{quote(bucket_id, safe='')}.json").write_text(json.dumps(newest_first))


def write_record(eval_account: EvalAccount, record: records.Note) -> None:
    """Write a note into the record repo, as `goodall annotate` does."""
    record_file = eval_account.record_repo / records.relative_path_for(record)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(record))


def write_older_intervention(
    eval_account: EvalAccount, occurred_at: datetime, written_at: datetime, category: str, decision: str
) -> None:
    """Write an intervention as `goodall intervene` wrote one before notes replaced it (ADR 0029)."""
    record_id = records.make_record_id(occurred_at, "ada-lovelace")
    folder = eval_account.record_repo / "interventions"
    folder.mkdir(exist_ok=True)
    (folder / f"{record_id}.md").write_text(
        "+++\n"
        "schema_version = 2\n"
        'record_type = "intervention"\n'
        f'id = "{record_id}"\n'
        'contributor_id = "ada-lovelace"\n'
        f"occurred_at = {occurred_at.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f"written_at = {written_at.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f'category = "{category}"\n'
        f'decision = "{decision}"\n'
        "+++\n\n"
        f"{INTERVENTION_TEXT}\n"
    )


def run_a_work_block(eval_account: EvalAccount, also_kept_in: str | None = None) -> GoodallRun:
    """Start a work block, leave behind what an hour of choosing a domain name would, and stop it.

    `also_kept_in`, when given, is a second project folder that Claude Code
    keeps the same session's transcript in, as it sometimes does.
    """
    start = run_goodall(["start"], BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    # 09:35:00 to 09:36:10: the Claude session.
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    if also_kept_in is not None:
        second_transcript = (
            eval_account.claude_config_directory / "projects" / also_kept_in / eval_account.transcript.name
        )
        second_transcript.parent.mkdir(parents=True)
        shutil.copy2(eval_account.transcript, second_transcript)
    # The person was at the keyboard throughout, in the agent's application
    # until 09:40, then in a browser and in an application goodall has no name for.
    write_activitywatch_copy(
        eval_account,
        "20261116T103000.000000Z",
        window_events=[
            activitywatch_event(1, BLOCK_START, 600.0, {"app": "Claude", "title": WINDOW_TITLE}),
            activitywatch_event(
                2,
                BLOCK_START + timedelta(minutes=10),
                125.0,
                {"app": "Safari", "title": WINDOW_TITLE, "url": PAGE_ADDRESS},
            ),
            activitywatch_event(
                3, BLOCK_START + timedelta(minutes=13), 30.0, {"app": UNLISTED_APPLICATION, "title": WINDOW_TITLE}
            ),
        ],
        afk_events=[activitywatch_event(1, BLOCK_START + timedelta(seconds=1), 3500.0, {"status": "not-afk"})],
    )
    write_record(
        eval_account,
        records.build_note(
            "ada-lovelace", BLOCK_START + timedelta(minutes=20), BLOCK_START + timedelta(minutes=20), NOTE_TEXT
        ),
    )
    write_older_intervention(
        eval_account,
        occurred_at=BLOCK_START + timedelta(minutes=15),
        written_at=BLOCK_START + timedelta(minutes=21),
        category="agent-limitation",
        decision="modify",
    )
    stop = run_goodall(["stop"], BLOCK_END)
    assert stop.exit_code == 0, stop.standard_error
    return stop


def rows_shown(run: GoodallRun) -> list[str]:
    """The timeline's rows as printed, each without its time of day and with runs of spaces made one space."""
    rows = []
    for line in run.standard_output.splitlines():
        words = line.split()
        if len(words) >= 2 and len(words[0]) == 8 and words[0][2] == ":" and words[0][5] == ":":
            rows.append(" ".join(words[1:]))
    return rows


def assert_nothing_private_in(text: str) -> None:
    for private_text in PRIVATE_TEXTS:
        assert private_text not in text


# ---------------------------------------------------------------------------


def test_goodall_timeline_shows_the_work_block_just_stopped_in_time_order_with_no_private_text(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)

    timeline = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    assert timeline.exit_code == 0, timeline.standard_error
    assert rows_shown(timeline) == [
        "human application_focus Claude (10 min) activitywatch",
        "human active_at_keyboard (58 min 20 s) activitywatch",
        "human typed_prompt claude_desktop_code_tab",
        "ai thinking claude_desktop_code_tab",
        "ai tool_call WebSearch claude_desktop_code_tab",
        "harness tool_result WebSearch ok claude_desktop_code_tab",
        "ai tool_call mcp_tool claude_desktop_code_tab",
        "harness tool_result mcp_tool error claude_desktop_code_tab",
        "ai message_text claude_desktop_code_tab",
        "human application_focus Safari (2 min 5 s) activitywatch",
        "human application_focus other_application (30 s) activitywatch",
        "human note record_repo",
        "human note record_repo",
    ]
    assert "1 bookkeeping entry is not shown" in timeline.standard_output
    assert "A note is never edited: to correct the record, add a new note with goodall annotate." in " ".join(
        timeline.standard_output.split()
    )
    assert_nothing_private_in(timeline.everything_printed)


def test_a_claude_session_kept_in_two_project_folders_is_in_the_timeline_once_from_the_first_by_path(
    eval_account: EvalAccount,
) -> None:
    # Claude Code sometimes keeps one session's transcript under two project
    # folders. Both are copied, verbatim, and each entry is counted once.
    run_a_work_block(eval_account, also_kept_in=f"{PROJECT_FOLDER_NAME}-moved")

    timeline_run = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    assert timeline_run.exit_code == 0, timeline_run.standard_error
    claude_rows = [row for row in rows_shown(timeline_run) if row.endswith("claude_desktop_code_tab")]
    assert claude_rows == [
        "human typed_prompt claude_desktop_code_tab",
        "ai thinking claude_desktop_code_tab",
        "ai tool_call WebSearch claude_desktop_code_tab",
        "harness tool_result WebSearch ok claude_desktop_code_tab",
        "ai tool_call mcp_tool claude_desktop_code_tab",
        "harness tool_result mcp_tool error claude_desktop_code_tab",
        "ai message_text claude_desktop_code_tab",
    ]
    # The copy kept is the one first by path, compared folder by folder.
    connection = sqlite3.connect(eval_account.timeline_file)
    try:
        transcript_paths = sorted(
            path for (path,) in connection.execute("SELECT path FROM raw_records WHERE path LIKE 'transcripts/%'")
        )
    finally:
        connection.close()
    assert transcript_paths == [f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl"]


def test_goodall_stop_builds_the_timeline_as_one_file_only_this_macos_user_account_can_read(
    eval_account: EvalAccount,
) -> None:
    stop = run_a_work_block(eval_account)

    assert "Timeline" in stop.standard_output
    timeline_folder = eval_account.timeline_file.parent
    assert [path.name for path in timeline_folder.iterdir()] == ["timeline.sqlite3"]
    assert stat.S_IMODE(timeline_folder.stat().st_mode) == 0o700
    assert stat.S_IMODE(eval_account.timeline_file.stat().st_mode) == 0o600


def test_goodall_pause_builds_the_timeline_as_goodall_stop_does(eval_account: EvalAccount) -> None:
    start = run_goodall(["start"], BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))

    pause = run_goodall(["pause"], BLOCK_END)

    assert pause.exit_code == 0, pause.standard_error
    assert "Timeline" in pause.standard_output
    assert eval_account.timeline_file.is_file()
    timeline = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))
    assert timeline.exit_code == 0, timeline.standard_error
    assert "human typed_prompt claude_desktop_code_tab" in rows_shown(timeline)


def test_no_text_a_person_or_a_website_could_have_written_is_anywhere_in_the_timeline_file(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)

    for path in eval_account.timeline_file.parent.iterdir():
        contents = path.read_bytes()
        for private_text in PRIVATE_TEXTS:
            assert private_text.encode("utf-8") not in contents, f"{path.name} holds private text"


# What each column of the timeline may hold. A column that is not here, or
# that holds text off its list, fails the test below: that is how a new
# free-text column is caught.
TIMES = "times"
NUMBERS = "numbers"
COMMIT_IDS = "commit_ids"
ALLOWED_VALUES: dict[tuple[str, str], str | tuple[str, ...]] = {
    ("raw_records", "id"): NUMBERS,
    ("raw_records", "kept_in"): timeline_entries.KEPT_IN,
    ("work_blocks", "id"): NUMBERS,
    ("work_blocks", "started_at"): TIMES,
    ("work_blocks", "ended_at"): TIMES,
    ("work_blocks", "end_state"): records.END_STATES,
    ("work_blocks", "account_mode"): tuple(ACCOUNT_MODES),
    ("work_blocks", "raw_record_id"): NUMBERS,
    ("entries", "id"): NUMBERS,
    ("entries", "started_at"): TIMES,
    ("entries", "ended_at"): TIMES,
    ("entries", "duration_seconds"): NUMBERS,
    ("entries", "source"): timeline_entries.SOURCES,
    ("entries", "source_application"): timeline_entries.SOURCE_APPLICATIONS,
    ("entries", "actor"): timeline_entries.ACTORS,
    ("entries", "kind"): timeline_entries.KINDS,
    ("entries", "line_type"): timeline_entries.LINE_TYPES,
    ("entries", "label_rule"): timeline_entries.LABEL_RULES,
    ("entries", "tool"): timeline_entries.TOOLS,
    ("entries", "application"): timeline_entries.APPLICATIONS,
    ("entries", "category"): timeline_entries.CATEGORIES,
    ("entries", "outcome"): timeline_entries.OUTCOMES,
    ("entries", "memory_access"): timeline_entries.MEMORY_ACCESSES,
    ("entries", "purpose"): timeline_entries.PURPOSES,
    ("entries", "model"): timeline_entries.MODELS,
    ("entries", "work_block_id"): NUMBERS,
    ("entries", "in_subagent"): NUMBERS,
    ("entries", "raw_record_id"): NUMBERS,
    ("entries", "position"): NUMBERS,
    ("entries", "content_block"): NUMBERS,
    ("briefed_work_blocks", "id"): NUMBERS,
    ("briefed_work_blocks", "entry_id"): NUMBERS,
    ("briefed_work_blocks", "raw_record_id"): NUMBERS,
    ("quoted_mistakes", "id"): NUMBERS,
    ("quoted_mistakes", "entry_id"): NUMBERS,
    ("quoted_mistakes", "raw_record_id"): NUMBERS,
    ("quoted_mistakes", "version"): COMMIT_IDS,
    ("memory_backups", "id"): NUMBERS,
    ("memory_backups", "entry_id"): NUMBERS,
    ("memory_backups", "raw_record_id"): NUMBERS,
}

# The two columns that are not held to a list, each checked in its own way
# by assert_every_column_holds_only_what_it_may.
POINTER_PATH_COLUMN = ("raw_records", "path")
METADATA_COLUMNS = [("metadata", "id"), ("metadata", "key"), ("metadata", "value")]

TIME_AS_WRITTEN = "%Y-%m-%dT%H:%M:%S.%fZ"


def assert_every_column_holds_only_what_it_may(timeline_file: Path) -> None:
    """Check every value of every column of every table: a number, a time, or a word from that column's list.

    The pointer's path is the one text that is not from a list: it must be
    a path that stays inside its folder. `metadata` holds versions,
    counts and one time, by name.
    """
    connection = sqlite3.connect(timeline_file)
    try:
        table_names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        assert sorted(table_names) == [
            "briefed_work_blocks",
            "entries",
            "memory_backups",
            "metadata",
            "quoted_mistakes",
            "raw_records",
            "work_blocks",
        ]
        for table_name in table_names:
            for column in connection.execute(f"PRAGMA table_info({table_name})").fetchall():
                column_name = column[1]
                values = [row[0] for row in connection.execute(f"SELECT DISTINCT {column_name} FROM {table_name}")]
                where = (table_name, column_name)
                if where == POINTER_PATH_COLUMN:
                    for value in values:
                        assert not value.startswith("/") and ".." not in value.split("/")
                    continue
                if where in METADATA_COLUMNS:
                    continue
                assert where in ALLOWED_VALUES, f"{table_name}.{column_name} is a column this test has no list for"
                allowed = ALLOWED_VALUES[where]
                for value in values:
                    if value is None:
                        continue
                    if allowed == NUMBERS:
                        assert isinstance(value, int | float), f"{table_name}.{column_name} holds text"
                    elif allowed == TIMES:
                        datetime.strptime(value, TIME_AS_WRITTEN)
                    elif allowed == COMMIT_IDS:
                        assert records.COMMIT_ID_PATTERN.fullmatch(value), f"{table_name}.{column_name} holds text"
                    else:
                        assert value in allowed, f"{table_name}.{column_name} holds a value off its list"
        metadata = dict(connection.execute("SELECT key, value FROM metadata"))
    finally:
        connection.close()
    assert sorted(metadata) == [
        "activitywatch_rules_version",
        "actor_label_rules_version",
        "built_at",
        "codex_actor_label_rules_version",
        "goodall_version",
        "human_action_rules_version",
        "records_without_a_time",
        "schema_version",
        "timeline_rules_version",
    ]
    datetime.strptime(metadata.pop("built_at"), TIME_AS_WRITTEN)
    for key, value in metadata.items():
        assert len(value) <= 40 and all(character.isalnum() or character in ".+-" for character in value), key


def test_every_column_of_the_timeline_holds_only_times_numbers_and_values_from_fixed_lists(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)

    assert_every_column_holds_only_what_it_may(eval_account.timeline_file)


def test_the_transcript_fixtures_of_every_other_rule_also_leave_only_listed_values_in_the_timeline(
    eval_account: EvalAccount,
) -> None:
    # Every synthetic transcript goodall's other rules are tested with:
    # prompts, shell commands, slash commands, rejections with feedback,
    # questions, plans, titles, malformed lines. None of their text may
    # reach a column either.
    fixtures = Path(__file__).parent.parent / "fixtures" / "claude_code_transcripts"
    project_folder = eval_account.log_directory / "transcripts" / PROJECT_FOLDER_NAME
    project_folder.mkdir(parents=True)
    session_number = 0
    for fixture in sorted(fixtures.glob("*.jsonl")):
        session_number += 1
        claude_session = f"00000000-0000-4000-8000-{session_number:012d}"
        (project_folder / f"{claude_session}.jsonl").write_bytes(fixture.read_bytes())
    subagent_fixture = fixtures / "session-u" / "subagents" / "agent-example.jsonl"
    subagents_folder = project_folder / "00000000-0000-4000-8000-000000000001" / "subagents"
    subagents_folder.mkdir(parents=True)
    (subagents_folder / "agent-example.jsonl").write_bytes(subagent_fixture.read_bytes())

    # And every synthetic Codex rollout file, where the Codex family copies one.
    codex_folder = eval_account.log_directory / "codex" / "sessions" / "2026" / "11" / "16"
    codex_folder.mkdir(parents=True)
    thread_number = 0
    for codex_fixture in sorted((Path(__file__).parent.parent / "fixtures" / "codex_rollouts").glob("*.jsonl")):
        thread_number += 1
        thread_name = f"rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-{thread_number:012d}.jsonl"
        (codex_folder / thread_name).write_bytes(codex_fixture.read_bytes())

    build = timeline.build_timeline(eval_account.log_directory, eval_account.record_repo, BLOCK_END)

    assert build.built and build.problems == []
    assert build.entry_count > 100
    assert_every_column_holds_only_what_it_may(eval_account.timeline_file)


def timeline_as_json(arguments: list[str], now: datetime) -> dict[str, object]:
    run = run_goodall(["timeline", "--json", *arguments], now)
    assert run.exit_code == 0, run.everything_printed
    document: dict[str, object] = json.loads(run.standard_output)
    return document


def raw_record_file(eval_account: EvalAccount, raw_record: dict[str, object]) -> Path:
    """The file a pointer leads to."""
    folders = {"log_directory": eval_account.log_directory, "record_repo": eval_account.record_repo}
    return folders[str(raw_record["kept_in"])] / str(raw_record["path"])


def test_each_entrys_pointer_leads_to_its_place_in_a_raw_record_where_the_private_text_still_is(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)

    document = timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1))

    entries = document["entries"]
    assert isinstance(entries, list)
    text_at_pointer: dict[tuple[str, str | None], str] = {}
    for entry in entries:
        raw_record = entry["raw_record"]
        raw_file = raw_record_file(eval_account, raw_record)
        if raw_file.suffix == ".jsonl":
            # A transcript: the position is the line's number, counting from 1.
            pointed_at = raw_file.read_text().splitlines()[raw_record["position"] - 1]
            assert json.loads(pointed_at)["timestamp"] == claude_timestamp(datetime.fromisoformat(entry["started_at"]))
        elif raw_file.suffix == ".json":
            # A copy of ActivityWatch's events: the position is the event's place in the list, counting from 0.
            pointed_at = json.dumps(json.loads(raw_file.read_text())[raw_record["position"]])
        else:
            # One of goodall's own records: the whole file.
            assert raw_record["position"] is None
            pointed_at = raw_file.read_text()
        pointer_key = (entry["kind"], entry["tool"] or entry["application"])
        text_at_pointer[pointer_key] = text_at_pointer.get(pointer_key, "") + pointed_at
    assert PROMPT_TEXT in text_at_pointer[("typed_prompt", None)]
    assert DOMAIN_NAME in text_at_pointer[("tool_call", "WebSearch")]
    assert MCP_TOOL_NAME in text_at_pointer[("tool_call", "mcp_tool")]
    assert REPLY_TEXT in text_at_pointer[("message_text", None)]
    assert PAGE_ADDRESS in text_at_pointer[("application_focus", "Safari")]
    assert UNLISTED_APPLICATION in text_at_pointer[("application_focus", "other_application")]
    assert NOTE_TEXT in text_at_pointer[("note", None)]
    assert INTERVENTION_TEXT in text_at_pointer[("note", None)]


def test_each_entrys_address_pastes_into_mistake_change_origin_as_it_is(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)
    document = timeline_as_json([], BLOCK_END + timedelta(minutes=1))
    entries = document["entries"]
    assert isinstance(entries, list)
    [prompt] = [entry for entry in entries if entry["kind"] == "typed_prompt"]
    marked = run_goodall(
        ["mistake", "mark", "The agent ran the wrong command.", "--json"], BLOCK_END + timedelta(minutes=2)
    )
    assert marked.exit_code == 0, marked.everything_printed
    mistake_id = json.loads(marked.standard_output)["mistake"]["id"]

    traced = run_goodall(
        ["mistake", "change", mistake_id, "--origin", json.dumps(prompt["address"])], BLOCK_END + timedelta(minutes=3)
    )

    assert traced.exit_code == 0, traced.everything_printed
    assert prompt["address"] == {**prompt["raw_record"], "kind": "typed_prompt"}
    shown = run_goodall(["mistake", "show", mistake_id, "--json"], BLOCK_END + timedelta(minutes=4))
    assert json.loads(shown.standard_output)["mistake"]["mistake_origin"] == [prompt["address"]]


def test_goodall_timeline_json_has_a_stable_shape_with_the_rule_versions_used(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)

    document = timeline_as_json([], BLOCK_END + timedelta(minutes=1))

    assert sorted(document) == ["entries", "entries_not_shown", "failures", "rule_versions", "warnings", "work_block"]
    assert document["entries_not_shown"] == 1
    assert document["rule_versions"] == {
        "schema_version": "11",
        "timeline_rules_version": timeline_entries.TIMELINE_RULES_VERSION,
        "actor_label_rules_version": "4",
        "codex_actor_label_rules_version": "6",
        "human_action_rules_version": "6",
        "activitywatch_rules_version": "1",
    }
    work_block = document["work_block"]
    assert isinstance(work_block, dict)
    assert work_block["started_at"] == "2026-11-16T09:30:00.000000Z"
    assert work_block["ended_at"] == "2026-11-16T10:30:00.000000Z"
    assert work_block["end_state"] == "clean"
    entries = document["entries"]
    assert isinstance(entries, list)
    assert entries[2] == {
        "started_at": "2026-11-16T09:35:00.000000Z",
        "duration_seconds": None,
        "source": "claude",
        "source_application": "claude_desktop_code_tab",
        "actor": "human",
        "kind": "typed_prompt",
        "line_type": "user",
        "label_rule": "person_typed_prompt",
        "tool": None,
        "application": None,
        "category": "directed_the_agent",
        "outcome": None,
        "memory_access": None,
        "in_subagent": False,
        "purpose": None,
        "model": None,
        "work_block_id": None,
        "briefed_work_block_ids": [],
        "quoted_mistakes": [],
        "memory_before": None,
        "raw_record": {
            "kept_in": "log_directory",
            "path": f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
            "position": 2,
            "content_block": None,
        },
        "address": {
            "kept_in": "log_directory",
            "path": f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
            "position": 2,
            "content_block": None,
            "kind": "typed_prompt",
        },
    }
    assert_nothing_private_in(json.dumps(document))


# A session goodall started itself (ADR 0038): its record, written as
# goodall.capture.goodall_started_sessions writes one.
GOODALL_SESSION = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def write_goodall_started_record(eval_account: EvalAccount, started_at: datetime, work_block_id: str | None) -> None:
    folder = eval_account.log_directory / "goodall-started-sessions"
    folder.mkdir(exist_ok=True)
    values = {
        "schema_version": 1,
        "app_family": "Claude",
        "agent_session_id": GOODALL_SESSION,
        "started_at": started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "purpose": "work_block_summary",
        "work_block_id": work_block_id,
    }
    (folder / f"{GOODALL_SESSION}.json").write_text(json.dumps(values) + "\n")


def test_goodall_timeline_says_goodall_started_a_session_with_its_purpose_and_the_work_block_it_is_about(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    work_block = timeline_as_json([], BLOCK_END + timedelta(minutes=1))["work_block"]
    assert isinstance(work_block, dict)
    write_goodall_started_record(eval_account, BLOCK_START + timedelta(minutes=25), str(work_block["id"]))

    shown = run_goodall(["timeline", "--rebuild"], BLOCK_END + timedelta(minutes=2))
    document = timeline_as_json([], BLOCK_END + timedelta(minutes=2))

    assert shown.exit_code == 0, shown.standard_error
    assert "harness goodall_started_session work_block_summary goodall" in rows_shown(shown)
    entries = document["entries"]
    assert isinstance(entries, list)
    [entry] = [entry for entry in entries if entry["kind"] == "goodall_started_session"]
    assert entry == {
        "started_at": "2026-11-16T09:55:00.000000Z",
        "duration_seconds": None,
        "source": "goodall",
        "source_application": None,
        "actor": "harness",
        "kind": "goodall_started_session",
        "line_type": None,
        "label_rule": None,
        "tool": None,
        "application": None,
        "category": None,
        "outcome": None,
        "memory_access": None,
        "in_subagent": False,
        "purpose": "work_block_summary",
        "model": None,
        "work_block_id": work_block["id"],
        "briefed_work_block_ids": [],
        "quoted_mistakes": [],
        "memory_before": None,
        "raw_record": {
            "kept_in": "log_directory",
            "path": f"goodall-started-sessions/{GOODALL_SESSION}.json",
            "position": None,
            "content_block": None,
        },
        "address": {
            "kept_in": "log_directory",
            "path": f"goodall-started-sessions/{GOODALL_SESSION}.json",
            "position": None,
            "content_block": None,
            "kind": "goodall_started_session",
        },
    }
    assert_every_column_holds_only_what_it_may(eval_account.timeline_file)


# An agent briefing goodall wrote at the person's command, recorded as
# `goodall briefing write` records it (docs/capture/agent-briefings.md).
BRIEFED_MISTAKE_ID = "20261116T094000Z-ada-lovelace-2d3e4f5a"
BRIEFED_VERSION = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
BRIEFING_DESTINATION = "/Users/synthetic-account-name/Documents/agent-briefing.md"
BRIEFING_TEXT = "# SYNTHETIC-BRIEFING\n\nSYNTHETIC-MISTAKE-PROSE the agent deleted the wrong folder.\n"


def write_agent_briefing(eval_account: EvalAccount, written_at: datetime, work_block_ids: list[str]) -> str:
    """Write an agent briefing's record into the record repo; return its path there."""
    briefing = records.build_agent_briefing(
        records.make_record_id(written_at, "ada-lovelace"),
        "ada-lovelace",
        written_at,
        BRIEFING_DESTINATION,
        work_block_ids,
        [records.QuotedMistake(BRIEFED_MISTAKE_ID, BRIEFED_VERSION)],
        BRIEFING_TEXT,
    )
    relative_path = records.relative_path_for(briefing)
    record_file = eval_account.record_repo / relative_path
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(briefing))
    return str(relative_path)


def test_goodall_timeline_shows_an_agent_briefing_with_its_work_blocks_and_quoted_mistakes_and_none_of_its_words(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    work_block = timeline_as_json([], BLOCK_END + timedelta(minutes=1))["work_block"]
    assert isinstance(work_block, dict)
    path = write_agent_briefing(eval_account, BLOCK_START + timedelta(minutes=40), [str(work_block["id"])])

    shown = run_goodall(["timeline", "--rebuild"], BLOCK_END + timedelta(minutes=2))
    document = timeline_as_json([], BLOCK_END + timedelta(minutes=2))

    assert shown.exit_code == 0, shown.standard_error
    assert "human agent_briefing record_repo" in rows_shown(shown)
    entries = document["entries"]
    assert isinstance(entries, list)
    [entry] = [entry for entry in entries if entry["kind"] == "agent_briefing"]
    assert entry == {
        "started_at": "2026-11-16T10:10:00.000000Z",
        "duration_seconds": None,
        "source": "record_repo",
        "source_application": None,
        "actor": "human",
        "kind": "agent_briefing",
        "line_type": None,
        "label_rule": None,
        "tool": None,
        "application": None,
        "category": None,
        "outcome": None,
        "memory_access": None,
        "in_subagent": False,
        "purpose": None,
        "model": None,
        "work_block_id": None,
        "briefed_work_block_ids": [work_block["id"]],
        "quoted_mistakes": [{"mistake_id": BRIEFED_MISTAKE_ID, "version": BRIEFED_VERSION}],
        "memory_before": None,
        "raw_record": {"kept_in": "record_repo", "path": path, "position": None, "content_block": None},
        "address": {
            "kept_in": "record_repo",
            "path": path,
            "position": None,
            "content_block": None,
            "kind": "agent_briefing",
        },
    }
    for printed in [shown.everything_printed, json.dumps(document)]:
        assert "SYNTHETIC-BRIEFING" not in printed
        assert "SYNTHETIC-MISTAKE-PROSE" not in printed
        assert "synthetic-account-name" not in printed
    assert_every_column_holds_only_what_it_may(eval_account.timeline_file)


TRANSCRIPT_PATH = f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl"


def entries_by_event_address(document: dict[str, object]) -> dict[tuple[object, ...], dict[str, object]]:
    """Each entry of a `goodall timeline --json` document by its event address.

    The address is (kept_in, path, position, content_block, kind). Fails
    when two entries share one, which is what the address must never allow.
    """
    entries = document["entries"]
    assert isinstance(entries, list)
    by_address: dict[tuple[object, ...], dict[str, object]] = {}
    for entry in entries:
        raw_record = entry["raw_record"]
        address = (
            raw_record["kept_in"],
            raw_record["path"],
            raw_record["position"],
            raw_record["content_block"],
            entry["kind"],
        )
        assert address not in by_address, f"two entries have the address {address}"
        by_address[address] = entry
    return by_address


def test_every_entry_has_an_event_address_of_its_own_and_a_rebuild_gives_each_the_same_one(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)

    first = entries_by_event_address(timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1)))
    rebuilt = entries_by_event_address(timeline_as_json(["--all", "--rebuild"], BLOCK_END + timedelta(minutes=2)))

    assert len(first) == 14
    assert rebuilt == first
    # A human action and a whole line are not content blocks; the model's thinking is block 0 of its line.
    assert ("log_directory", TRANSCRIPT_PATH, 2, None, "typed_prompt") in first
    assert ("log_directory", TRANSCRIPT_PATH, 3, 0, "thinking") in first
    assert ("log_directory", TRANSCRIPT_PATH, 9, None, "entry") in first


def found_by_the_human_action_rules_and(
    monkeypatch: pytest.MonkeyPatch, more_actions: Callable[[ParseResult], list[object]]
) -> None:
    """Make the timeline find, beside every human action goodall's rules find, the actions `more_actions` gives.

    It stands for a later rules version: the raw records are unchanged, and
    only what the rules find on them differs.
    """
    found_by_the_rules = human_actions.parse_human_actions

    def parse_with_more_rules(transcript: Path, records: Sequence[NumberedRecord] | None = None) -> ParseResult:
        result = found_by_the_rules(transcript, records)
        result.actions.extend(more_actions(result))  # type: ignore[arg-type]
        return result

    monkeypatch.setattr(timeline_claude, "parse_human_actions", parse_with_more_rules)


def test_a_rule_that_finds_one_more_human_action_on_a_line_leaves_every_earlier_entrys_address_as_it_was(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    before = entries_by_event_address(timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1)))

    def an_interruption_on_the_reply(result: ParseResult) -> list[object]:
        # A rule goodall does not have: it finds that the person stopped the reply on line 8.
        interruption = Interruption(
            line_number=8,
            entry_id="a-8",
            session_id=CLAUDE_SESSION,
            timestamp=None,
            rule="interruption_from_marker",
            interrupted="generate",
            interrupted_tool_call_id=None,
        )
        return [interruption]

    found_by_the_human_action_rules_and(monkeypatch, an_interruption_on_the_reply)
    after = entries_by_event_address(timeline_as_json(["--all", "--rebuild"], BLOCK_END + timedelta(minutes=2)))

    # The rule reaches the actor labels too, as a real one would: line 8 is
    # now the person's, so it gives the interruption in place of its own
    # words (rule 4). Every other entry keeps its address and its columns.
    the_reply = ("log_directory", TRANSCRIPT_PATH, 8, 0, "message_text")
    assert set(after) - set(before) == {("log_directory", TRANSCRIPT_PATH, 8, None, "interruption")}
    assert set(before) - set(after) == {the_reply}
    for address, entry in before.items():
        if address != the_reply:
            assert after[address] == entry


def test_a_build_that_would_give_two_entries_one_event_address_fails_and_keeps_the_last_good_timeline(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    last_good = everything_in(eval_account.timeline_file)

    def the_typed_prompt_again(result: ParseResult) -> list[object]:
        # A faulty rule: it finds the prompt on line 2 a second time.
        again: list[object] = []
        for action in result.actions:
            if action.kind == "typed_prompt":
                again.append(action)
        return again

    found_by_the_human_action_rules_and(monkeypatch, the_typed_prompt_again)
    as_text = run_goodall(["timeline", "--rebuild"], BLOCK_END + timedelta(minutes=1))
    as_json = run_goodall(["timeline", "--rebuild", "--json"], BLOCK_END + timedelta(minutes=1))

    assert (as_text.exit_code, as_json.exit_code) == (1, 1)
    assert [failure["kind"] for failure in json.loads(as_json.standard_output)["failures"]] == ["timeline_not_built"]
    everything = " ".join(as_text.standard_error.split())
    assert "2 entries would have one event address" in everything
    assert f"log_directory: {TRANSCRIPT_PATH}, line 2, typed_prompt" in everything
    assert "the last good timeline, if there is one, is still in place" in everything
    assert "tell the researcher who runs the eval" in everything
    assert "goodall timeline --rebuild" in everything
    for run in [as_text, as_json]:
        assert_nothing_private_in(run.everything_printed)
    assert everything_in(eval_account.timeline_file) == last_good


def test_two_rejected_tool_calls_on_one_transcript_line_are_two_entries_each_with_its_own_event_address(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    asked_at = BLOCK_START + timedelta(minutes=5)
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "cli", "version": "2.1.274"}
    rejected = "The user doesn't want to proceed with this tool use. The tool use was rejected."
    calls = [
        {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": FILE_PATH}},
        {"type": "tool_use", "id": "toolu_2", "name": "Bash", "input": {"command": FILE_PATH}},
    ]
    refusals = [
        {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True, "content": rejected},
        {"type": "tool_result", "tool_use_id": "toolu_2", "is_error": True, "content": rejected},
    ]
    lines: list[dict[str, object]] = [
        {
            **shared,
            "type": "assistant",
            "uuid": "a-1",
            "timestamp": claude_timestamp(asked_at),
            "message": {"role": "assistant", "model": "example-model", "content": calls},
        },
        {
            **shared,
            "type": "user",
            "uuid": "u-2",
            "timestamp": claude_timestamp(asked_at + timedelta(seconds=10)),
            "message": {"role": "user", "content": refusals},
        },
    ]
    write_transcript(eval_account, lines, asked_at + timedelta(seconds=10))

    stop = run_goodall(["stop"], BLOCK_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert "WARN" not in stop.standard_error, stop.standard_error
    entries = entries_by_event_address(timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1)))
    rejections = []
    for address in entries:
        if address[4] == "tool_call_rejection":
            rejections.append(address)
    assert sorted(rejections, key=str) == [
        ("log_directory", TRANSCRIPT_PATH, 2, 0, "tool_call_rejection"),
        ("log_directory", TRANSCRIPT_PATH, 2, 1, "tool_call_rejection"),
    ]


def everything_in(timeline_file: Path) -> dict[str, list[tuple[object, ...]]]:
    """Every row of the tables that hold what happened, for comparing two builds."""
    connection = sqlite3.connect(timeline_file)
    try:
        return {
            "raw_records": connection.execute("SELECT * FROM raw_records ORDER BY id").fetchall(),
            "work_blocks": connection.execute("SELECT * FROM work_blocks ORDER BY id").fetchall(),
            "entries": connection.execute("SELECT * FROM entries ORDER BY id").fetchall(),
        }
    finally:
        connection.close()


def test_a_deleted_timeline_is_built_again_with_the_same_entries(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)
    before = everything_in(eval_account.timeline_file)
    assert len(before["entries"]) == 14
    eval_account.timeline_file.unlink()

    timeline_run = run_goodall(["timeline"], BLOCK_END + timedelta(hours=3))

    assert timeline_run.exit_code == 0, timeline_run.standard_error
    assert everything_in(eval_account.timeline_file) == before


def test_a_timeline_built_by_other_rules_is_built_again_before_it_is_read(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)
    connection = sqlite3.connect(eval_account.timeline_file)
    with connection:
        connection.execute("UPDATE metadata SET value = '0' WHERE key = 'timeline_rules_version'")
        connection.execute("DELETE FROM entries")
    connection.close()

    timeline_run = run_goodall(["timeline"], BLOCK_END + timedelta(hours=3))

    assert len(rows_shown(timeline_run)) == 13
    assert (
        timeline.read_metadata(eval_account.timeline_file)["timeline_rules_version"]
        == timeline_entries.TIMELINE_RULES_VERSION
    )


def test_rebuild_takes_in_what_was_written_after_the_work_block_ended(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)
    # A note written the next day, about a moment inside the work block.
    write_record(
        eval_account,
        records.build_note(
            "ada-lovelace", BLOCK_START + timedelta(minutes=30), BLOCK_START + timedelta(days=1), NOTE_TEXT
        ),
    )

    as_it_was = run_goodall(["timeline"], BLOCK_END + timedelta(days=1))
    rebuilt = run_goodall(["timeline", "--rebuild"], BLOCK_END + timedelta(days=1))

    assert len(rows_shown(as_it_was)) == 13
    assert rows_shown(rebuilt)[-1] == "human note record_repo"
    assert len(rows_shown(rebuilt)) == 14


def test_an_id_picks_an_earlier_work_block_an_unknown_one_lists_the_latest_and_a_malformed_one_is_a_usage_error(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    afternoon = BLOCK_START + timedelta(hours=5)
    assert run_goodall(["start"], afternoon).exit_code == 0
    assert run_goodall(["stop"], afternoon + timedelta(hours=1)).exit_code == 0
    work_block_ids = sorted(path.stem for path in (eval_account.record_repo / "work-blocks").glob("*.json"))
    assert len(work_block_ids) == 2

    latest = run_goodall(["timeline"], afternoon + timedelta(hours=2))
    morning = run_goodall(["timeline", work_block_ids[0]], afternoon + timedelta(hours=2))
    # Shaped like an id, as goodall fixblock checks it, but no work block has it.
    unknown = run_goodall(["timeline", "20261116T093000Z-ada-lovelace-00000000"], afternoon + timedelta(hours=2))
    not_an_id = run_goodall(["timeline", "SYNTHETIC-not-an-id"], afternoon + timedelta(hours=2))

    assert work_block_ids[1] in latest.standard_output
    assert rows_shown(latest) == []
    assert work_block_ids[0] in morning.standard_output
    assert len(rows_shown(morning)) == 13
    assert unknown.exit_code == 1
    assert f"goodall timeline {work_block_ids[1]}" in " ".join(unknown.standard_error.split())
    assert "00000000" not in unknown.everything_printed
    assert not_an_id.exit_code == 2
    assert "is not a work block id" in " ".join(not_an_id.standard_error.split())
    assert "SYNTHETIC" not in not_an_id.everything_printed


def test_an_id_whose_record_in_the_record_repo_cannot_be_read_names_the_file_rather_than_an_unknown_id(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    afternoon = BLOCK_START + timedelta(hours=5)
    assert run_goodall(["start"], afternoon).exit_code == 0
    assert run_goodall(["stop"], afternoon + timedelta(hours=1)).exit_code == 0
    record_files = sorted((eval_account.record_repo / "work-blocks").glob("*.json"))
    morning_record = record_files[0]
    # Cut short, as a file edited by hand or half written may be.
    morning_record.write_text('{"record_type": "work_block", "id": ')

    as_text = run_goodall(["timeline", "--rebuild", morning_record.stem], afternoon + timedelta(hours=2))
    as_json = run_goodall(["timeline", "--rebuild", "--json", morning_record.stem], afternoon + timedelta(hours=2))

    assert as_text.exit_code == 1, as_text.everything_printed
    printed = " ".join(as_text.standard_error.split())
    assert f"Goodall could not read the work block record {morning_record}" in printed
    assert "git log -p shows how it changed, and git restore can put back the last committed version" in printed
    assert "is not the id of the running work block" not in printed
    assert as_json.exit_code == 1, as_json.everything_printed
    failures = json.loads(as_json.standard_output)["failures"]
    assert [failure["kind"] for failure in failures] == ["timeline_work_block_unreadable"]
    assert str(morning_record) in failures[0]["what_happened"]


def test_an_id_whose_waiting_record_cannot_be_read_names_the_file_in_the_log_directory(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    waiting_id = "20261116T113000Z-ada-lovelace-7f3a9c2e"
    waiting_file = work_blocks.WorkBlockFiles(eval_account.log_directory).unrecorded_file(waiting_id)
    waiting_file.parent.mkdir(parents=True, exist_ok=True)
    waiting_file.write_text("not a record at all\n")

    as_text = run_goodall(["timeline", waiting_id], BLOCK_END + timedelta(hours=3))
    as_json = run_goodall(["timeline", "--json", waiting_id], BLOCK_END + timedelta(hours=3))

    assert as_text.exit_code == 1, as_text.everything_printed
    printed = " ".join(as_text.standard_error.split())
    assert f"Goodall could not read the work block record {waiting_file}" in printed
    assert "If it is in the record repo, git log -p shows how it changed" in printed
    assert as_json.exit_code == 1, as_json.everything_printed
    failures = json.loads(as_json.standard_output)["failures"]
    assert [failure["kind"] for failure in failures] == ["timeline_work_block_unreadable"]
    assert str(waiting_file) in failures[0]["what_happened"]


def test_an_id_whose_only_record_cannot_be_read_names_the_file_rather_than_saying_no_work_block_ended(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    [record_file] = (eval_account.record_repo / "work-blocks").glob("*.json")
    record_file.write_text('{"record_type": "work_block", "id": ')

    as_text = run_goodall(["timeline", "--rebuild", record_file.stem], BLOCK_END + timedelta(hours=1))
    as_json = run_goodall(["timeline", "--rebuild", "--json", record_file.stem], BLOCK_END + timedelta(hours=1))
    without_an_id = run_goodall(["timeline", "--json"], BLOCK_END + timedelta(hours=1))

    assert as_text.exit_code == 1, as_text.everything_printed
    printed = " ".join(as_text.standard_error.split())
    assert f"Goodall could not read the work block record {record_file}" in printed
    assert as_json.exit_code == 1, as_json.everything_printed
    failures = json.loads(as_json.standard_output)["failures"]
    assert [failure["kind"] for failure in failures] == ["timeline_work_block_unreadable"]
    # Without an id there is no record to name, so it still says no work block has ended.
    assert without_an_id.exit_code == 1, without_an_id.everything_printed
    other_failures = json.loads(without_an_id.standard_output)["failures"]
    assert [failure["kind"] for failure in other_failures] != ["timeline_work_block_unreadable"]


def test_a_record_with_no_end_state_is_still_shown_in_the_timeline_by_its_id(eval_account: EvalAccount) -> None:
    # goodall.capture.work_block_records calls such a record unreadable; the
    # timeline's own reader has always shown it, with its end state "not recorded".
    run_a_work_block(eval_account)
    [record_file] = (eval_account.record_repo / "work-blocks").glob("*.json")
    record = json.loads(record_file.read_text())
    del record["end_state"]
    record_file.write_text(json.dumps(record))

    run = run_goodall(["timeline", "--rebuild", record_file.stem], BLOCK_END + timedelta(hours=1))

    assert run.exit_code == 0, run.everything_printed
    assert record_file.stem in run.standard_output
    assert "not recorded" in run.standard_output


def test_with_no_work_block_running_or_ended_goodall_timeline_says_so_and_exits_1(eval_account: EvalAccount) -> None:
    timeline_run = run_goodall(["timeline"], BLOCK_START)

    assert timeline_run.exit_code == 1
    assert "No work block is running or has ended yet" in " ".join(timeline_run.standard_error.split())

    as_json = run_goodall(["timeline", "--json"], BLOCK_START)

    assert as_json.exit_code == 1
    document = json.loads(as_json.standard_output)
    assert document["work_block"] is None
    assert [failure["kind"] for failure in document["failures"]] == ["timeline_has_no_work_block"]


def test_a_work_block_nobody_stopped_is_in_the_timeline_once_the_next_goodall_start_has_closed_it(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))

    next_morning = run_goodall(["start"], BLOCK_START + timedelta(hours=24))

    assert "was left running" in " ".join(next_morning.standard_output.split())
    assert len(everything_in(eval_account.timeline_file)["work_blocks"]) == 1
    # The work block that start began is running, so the closed one is asked for by its id.
    connection = sqlite3.connect(eval_account.timeline_file)
    try:
        (closed_path,) = connection.execute(
            "SELECT path FROM raw_records JOIN work_blocks ON work_blocks.raw_record_id = raw_records.id"
        ).fetchone()
    finally:
        connection.close()
    document = timeline_as_json([Path(closed_path).stem], BLOCK_START + timedelta(hours=25))
    work_block = document["work_block"]
    assert isinstance(work_block, dict)
    assert work_block["end_state"] == "inferred"


def test_a_transcript_goodall_cannot_read_is_a_warning_at_stop_and_the_rest_is_still_in_the_timeline(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    note_moment = BLOCK_START + timedelta(minutes=20)
    write_record(eval_account, records.build_note("ada-lovelace", note_moment, note_moment, "x"))
    # A copied transcript from an earlier work block that this account can no longer read.
    earlier_copy = eval_account.log_directory / "transcripts" / "-Users-ada-earlier"
    earlier_copy.mkdir(parents=True)
    unreadable = earlier_copy / "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3.jsonl"
    unreadable.write_text("{}\n")
    unreadable.chmod(0o000)
    try:
        stop = run_goodall(["stop"], BLOCK_END)
    finally:
        unreadable.chmod(0o600)

    assert stop.exit_code == 0
    everything = " ".join(stop.everything_printed.split())
    assert "The timeline was built, but not from everything." in everything
    assert "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3.jsonl: Permission denied." in everything
    assert "goodall timeline --rebuild" in everything
    assert len(rows_shown(run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1)))) == 8


def test_a_transcript_line_nested_too_deep_to_read_is_counted_as_unreadable_and_the_rest_is_still_in_the_timeline(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    last_written_at = eval_account.transcript.stat().st_mtime
    # Python's JSON reader raises RecursionError, not a JSONDecodeError, on a line nested this deep.
    with eval_account.transcript.open("a") as transcript:
        transcript.write(line_nested_too_deep())
    os.utime(eval_account.transcript, (last_written_at, last_written_at))

    stop = run_goodall(["stop"], BLOCK_END)
    timeline = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    assert stop.exit_code == 0
    assert "The timeline could not be built." not in " ".join(stop.everything_printed.split())
    assert timeline.exit_code == 0, timeline.standard_error
    assert rows_shown(timeline) == [
        "human typed_prompt claude_desktop_code_tab",
        "ai thinking claude_desktop_code_tab",
        "ai tool_call WebSearch claude_desktop_code_tab",
        "harness tool_result WebSearch ok claude_desktop_code_tab",
        "ai tool_call mcp_tool claude_desktop_code_tab",
        "harness tool_result mcp_tool error claude_desktop_code_tab",
        "ai message_text claude_desktop_code_tab",
    ]


def make_the_build_meet_an_error_nobody_expected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make reading ActivityWatch's copies raise an error no rule handles, whose message holds private text.

    A raw record in a shape nobody foresaw is how this would happen for
    real, and the message of such an error can quote the record.
    """

    def raise_unexpected(log_directory: Path) -> None:
        raise RuntimeError(f"could not make sense of {PROMPT_TEXT}")

    monkeypatch.setattr(timeline_activitywatch, "entries_from_activitywatch_copies", raise_unexpected)


def test_an_unexpected_error_while_building_the_timeline_is_a_warning_at_stop_never_a_traceback(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    make_the_build_meet_an_error_nobody_expected(monkeypatch)

    stop = run_goodall(["stop"], BLOCK_END)

    # The work block is stopped and its record written, so stop succeeded (AGENTS.md, "Command-line conventions").
    assert stop.exit_code == 0
    assert "Stopped your work block" in stop.standard_output
    assert len(list((eval_account.record_repo / "work-blocks").glob("*.json"))) == 1
    everything = " ".join(stop.everything_printed.split())
    assert "WARN" in stop.standard_error
    assert "The timeline could not be built." in everything
    # The kind of error is named, never its message, which could quote a raw record.
    assert "RuntimeError" in everything
    assert "goodall timeline --rebuild" in everything
    assert "Traceback" not in everything
    assert_nothing_private_in(stop.standard_error)
    assert not eval_account.timeline_file.exists()


def test_an_unexpected_error_while_building_does_not_stop_the_next_goodall_start_from_starting(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    make_the_build_meet_an_error_nobody_expected(monkeypatch)

    # Nobody stopped the work block; the next start closes it, which builds the timeline.
    next_morning = run_goodall(["start"], BLOCK_START + timedelta(hours=24))

    assert next_morning.exit_code == 0
    everything = " ".join(next_morning.everything_printed.split())
    assert "was left running" in everything
    assert "Started a work block" in everything
    assert "The timeline could not be built." in everything and "RuntimeError" in everything
    assert "Traceback" not in everything
    assert_nothing_private_in(next_morning.standard_error)


def test_goodall_timeline_reports_an_unexpected_error_while_building_as_a_failure_and_exits_1(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    make_the_build_meet_an_error_nobody_expected(monkeypatch)

    as_text = run_goodall(["timeline", "--rebuild"], BLOCK_END + timedelta(minutes=1))
    as_json = run_goodall(["timeline", "--rebuild", "--json"], BLOCK_END + timedelta(minutes=1))

    assert (as_text.exit_code, as_json.exit_code) == (1, 1)
    assert "FAIL" in as_text.standard_error and "RuntimeError" in as_text.standard_error
    assert [failure["kind"] for failure in json.loads(as_json.standard_output)["failures"]] == ["timeline_not_built"]
    for run in [as_text, as_json]:
        assert "Traceback" not in run.everything_printed
        assert_nothing_private_in(run.everything_printed)
    # The timeline goodall stop built is still there, untouched.


def test_goodall_timeline_shows_a_codex_thread_copied_in_the_work_block_with_who_did_each_thing(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rollout_name = "rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl"
    fixture = Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "tui_thread.jsonl"
    home = tmp_path / "home"
    rollout = home / ".codex" / "sessions" / "2026" / "11" / "16" / rollout_name
    rollout.parent.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    rollout.write_bytes(fixture.read_bytes())
    last_written = (BLOCK_START + timedelta(minutes=6)).timestamp()
    os.utime(rollout, (last_written, last_written))
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    timeline = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    assert timeline.exit_code == 0, timeline.standard_error
    assert rows_shown(timeline) == [
        "human typed_prompt codex_tui",
        "ai thinking codex_tui",
        "ai message_text codex_tui",
        "ai tool_call exec codex_tui",
        "harness tool_result exec codex_tui",
        "ai message_text codex_tui",
        "ai message_text codex_tui",
    ]
    assert "Fixture" not in timeline.everything_printed


def test_goodall_timeline_shows_a_codex_compaction_once_and_not_the_history_it_replaced(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rollout_name = "rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl"
    fixture = Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "compacted_thread.jsonl"
    home = tmp_path / "home"
    rollout = home / ".codex" / "sessions" / "2026" / "11" / "16" / rollout_name
    rollout.parent.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    rollout.write_bytes(fixture.read_bytes())
    last_written = (BLOCK_START + timedelta(minutes=6)).timestamp()
    os.utime(rollout, (last_written, last_written))
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    # A compaction is an `entry`, which `goodall timeline` shows only with --all.
    timeline = run_goodall(["timeline", "--all", "--json"], BLOCK_END + timedelta(minutes=1))

    assert timeline.exit_code == 0, timeline.standard_error
    entries = json.loads(timeline.standard_output)["entries"]
    compactions = [entry for entry in entries if entry["label_rule"] == "codex_compaction"]
    compaction_rows = []
    for compaction in compactions:
        compaction_rows.append((compaction["actor"], compaction["kind"], compaction["raw_record"]["position"]))
    assert compaction_rows == [("ai", "entry", 10)]
    # The prompt is in the timeline once, though the compaction carries a copy of it.
    prompts = [entry for entry in entries if entry["kind"] == "sdk_prompt"]
    assert len(prompts) == 1
    assert "Fixture" not in timeline.everything_printed


def test_goodall_timeline_counts_history_replayed_into_a_codex_subagent_once_as_the_harness(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rollout_name = "rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl"
    fixture = (
        Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "subagent_thread_with_replayed_history.jsonl"
    )
    home = tmp_path / "home"
    rollout = home / ".codex" / "sessions" / "2026" / "11" / "16" / rollout_name
    rollout.parent.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    rollout.write_bytes(fixture.read_bytes())
    last_written = (BLOCK_START + timedelta(minutes=6)).timestamp()
    os.utime(rollout, (last_written, last_written))
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    timeline = run_goodall(["timeline", "--all", "--json"], BLOCK_END + timedelta(minutes=1))

    assert timeline.exit_code == 0, timeline.standard_error
    document = json.loads(timeline.standard_output)
    assert document["rule_versions"]["codex_actor_label_rules_version"] == "6"
    replayed = []
    for entry in document["entries"]:
        if entry["label_rule"] == "codex_replayed_from_parent":
            replayed.append((entry["raw_record"]["position"], entry["actor"], entry["kind"], entry["in_subagent"]))
    assert replayed == [
        (4, "harness", "entry", True),
        (5, "harness", "entry", True),
        (6, "harness", "message_text", True),
        (7, "harness", "tool_call", True),
        (9, "harness", "entry", True),
    ]
    # The prompt the person typed in the parent is not a prompt again here.
    prompt_kinds = {"typed_prompt", "sdk_prompt"}
    assert [entry for entry in document["entries"] if entry["kind"] in prompt_kinds] == []
    assert "Fixture" not in timeline.everything_printed


# A thread made with `codex fork`, and the thread it was forked from, as
# made-up rollout files (tests/fixtures/codex_rollouts): the fork's file
# holds only what happened after the fork (goodall-x459).
FORKED_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f71"
THREAD_FORKED_FROM = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"


def write_codex_rollout_during_the_work_block(home: Path, thread: str, fixture_name: str) -> None:
    """Write a made-up rollout file into `~/.codex` as Codex would, last changed inside the work block."""
    rollout = home / ".codex" / "sessions" / "2026" / "11" / "16" / f"rollout-2026-11-16T09-35-00-{thread}.jsonl"
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_bytes((Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / fixture_name).read_bytes())
    last_written = (BLOCK_START + timedelta(minutes=11)).timestamp()
    os.utime(rollout, (last_written, last_written))


def test_goodall_timeline_says_a_codex_thread_begins_at_a_fork_of_a_thread_whose_earlier_part_is_not_in_it(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # Only the fork has a record inside the work block, so only the fork is copied.
    write_codex_rollout_during_the_work_block(home, FORKED_THREAD, "forked_thread.jsonl")
    stop = run_goodall(["stop"], BLOCK_END)
    assert stop.exit_code == 0

    document = timeline_as_json([], BLOCK_END + timedelta(minutes=1))
    as_text = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    rule_versions = document["rule_versions"]
    entries = document["entries"]
    assert isinstance(rule_versions, dict) and isinstance(entries, list)
    assert rule_versions["timeline_rules_version"] == "21"
    forks = []
    for entry in entries:
        if entry["kind"] == "forked_from_thread_not_in_timeline":
            forks.append((entry["actor"], entry["source"], entry["raw_record"]["position"], entry["label_rule"]))
    # The fork's own session_meta, line 1 of its file, is where it says so.
    assert forks == [("harness", "codex", 1, None)]
    assert warning_kinds(document) == ["forked_thread_start_not_in_timeline"]
    warnings = document["warnings"]
    assert isinstance(warnings, list)
    assert warnings[0]["what_happened"] == (
        "A Codex thread in this work block was forked from another thread, "
        "and the part before the fork is not in the timeline."
    )
    assert warnings[0]["why"] == (
        "Codex writes only what happens after a fork to the forked thread's file. "
        "Goodall copies a Codex thread only when it has a record inside a work block."
    )
    assert "goodall annotate" in warnings[0]["what_to_do_next"]
    assert rows_shown(as_text) == [
        "harness forked_from_thread_not_in_timeline codex_tui",
        "human typed_prompt codex_tui",
        "ai thinking codex_tui",
        "ai message_text codex_tui",
    ]
    # The terminal wraps a warning's lines, so runs of spaces and line breaks are made one space.
    assert "the part before the fork is not in the timeline" in " ".join(as_text.standard_error.split())
    # goodall stop says so too, as it says every other gap.
    assert "the part before the fork is not in the timeline" in " ".join(stop.standard_error.split())
    assert "Fixture" not in as_text.everything_printed
    assert THREAD_FORKED_FROM not in as_text.everything_printed


def test_goodall_timeline_says_nothing_of_a_fork_whose_parent_thread_was_copied_too(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_codex_rollout_during_the_work_block(home, THREAD_FORKED_FROM, "tui_thread.jsonl")
    write_codex_rollout_during_the_work_block(home, FORKED_THREAD, "forked_thread.jsonl")
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    document = timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1))

    entries = document["entries"]
    assert isinstance(entries, list)
    kinds = []
    for entry in entries:
        kinds.append(entry["kind"])
    assert "forked_from_thread_not_in_timeline" not in kinds
    assert kinds.count("typed_prompt") == 2
    assert warning_kinds(document) == []


# ---------------------------------------------------------------------------
# Applications in front that left nothing in the timeline (goodall-7yv)


def warning_kinds(document: dict[str, object]) -> list[str]:
    """The kind of each warning in a `goodall timeline --json` document, in order."""
    warnings = document["warnings"]
    assert isinstance(warnings, list)
    kinds = []
    for warning in warnings:
        kinds.append(warning["kind"])
    return kinds


def test_goodall_timeline_says_the_claude_app_was_in_front_with_no_agent_session_from_it(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # The Claude app was in front for 24 minutes, and no Claude session was
    # recorded: a Cowork conversation, say, which goodall does not copy.
    write_activitywatch_copy(
        eval_account,
        "20261116T103000.000000Z",
        window_events=[
            activitywatch_event(1, BLOCK_START, 24 * 60.0, {"app": "Claude", "title": WINDOW_TITLE}),
        ],
        afk_events=[],
    )
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    document = timeline_as_json([], BLOCK_END + timedelta(minutes=1))
    as_text = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    assert warning_kinds(document) == ["application_in_front_without_agent_session"]
    warnings = document["warnings"]
    assert isinstance(warnings, list)
    assert warnings[0]["what_happened"] == CLAUDE_APP_IN_FRONT_24_MINUTES
    assert warnings[0]["why"] == CLAUDE_APP_LIKELY_IN_THE_CLOUD
    # The owner's words are these two sentences and nothing after them (goodall-ui7k).
    assert warnings[0]["what_to_do_next"] == ""
    assert as_text.exit_code == 0
    assert_claude_app_warning_shown(as_text)
    assert_nothing_private_in(as_text.everything_printed)


# The owner's words for the Claude app in front with no agent session from it (goodall-ui7k, 2026-12-16).
CLAUDE_APP_IN_FRONT_24_MINUTES = (
    "The Claude app was in front for 24 minutes of this work block, and no agent session from it is in the timeline."
)
CLAUDE_APP_LIKELY_IN_THE_CLOUD = (
    "This is likely because the active sessions were in the Anthropic cloud, and not logging transcripts locally."
)


def assert_claude_app_warning_shown(run: GoodallRun) -> None:
    """The Claude app warning is on standard error, in the owner's words, with no next step after them."""
    printed = " ".join(run.standard_error.split())
    assert CLAUDE_APP_IN_FRONT_24_MINUTES in printed
    assert CLAUDE_APP_LIKELY_IN_THE_CLOUD in printed
    # What follows the warning, up to the next one, if any.
    after_the_warning = printed.split(CLAUDE_APP_LIKELY_IN_THE_CLOUD, 1)[1].split("WARN", 1)[0]
    assert "Next" not in after_the_warning
    assert "goodall annotate" not in after_the_warning


def claude_app_in_front_for_24_minutes(eval_account: EvalAccount, starting_at: datetime) -> None:
    """ActivityWatch saw the Claude app in front for 24 minutes, and no Claude session was recorded."""
    write_activitywatch_copy(
        eval_account,
        "20261116T103000.000000Z",
        window_events=[
            activitywatch_event(1, starting_at, 24 * 60.0, {"app": "Claude", "title": WINDOW_TITLE}),
        ],
        afk_events=[],
    )


def test_goodall_stop_says_the_claude_app_was_in_front_with_no_agent_session_from_it(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)

    stop = run_goodall(["stop"], BLOCK_END)

    assert stop.exit_code == 0
    assert "Timeline" in stop.standard_output
    assert_claude_app_warning_shown(stop)


def test_goodall_pause_says_the_claude_app_was_in_front_with_no_agent_session_from_it(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)

    pause = run_goodall(["pause"], BLOCK_END)

    assert pause.exit_code == 0
    assert_claude_app_warning_shown(pause)


def test_goodall_stop_says_nothing_of_the_claude_app_when_a_session_from_it_is_in_the_work_block(
    eval_account: EvalAccount,
) -> None:
    stop = run_a_work_block(eval_account)

    assert stop.exit_code == 0
    assert "in front" not in stop.standard_error


def test_goodall_stop_says_antigravity_was_used_but_its_sessions_are_not_in_the_timeline(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    heartbeat = work_blocks.record_heartbeat(
        eval_account.log_directory,
        BLOCK_START + timedelta(minutes=5),
        antigravity_conversation="5b7c9d1e-2f3a-4b5c-8d6e-7f8091a2b3c4",
    )
    assert heartbeat is not None

    stop = run_goodall(["stop"], BLOCK_END)

    assert stop.exit_code == 0
    printed = " ".join(stop.standard_error.split())
    assert "1 Antigravity conversation was active during this work block" in printed


def test_goodall_stop_gives_no_gap_warning_and_no_error_when_the_timeline_cannot_be_built(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)
    make_the_build_meet_an_error_nobody_expected(monkeypatch)

    stop = run_goodall(["stop"], BLOCK_END)

    assert stop.exit_code == 0
    assert "in front" not in stop.standard_error
    assert "Traceback" not in stop.everything_printed


def test_goodall_status_warns_of_the_claude_app_for_a_work_block_goodall_closed_itself(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)
    last_heartbeat_at = BLOCK_START + timedelta(minutes=30)
    assert work_blocks.record_heartbeat(eval_account.log_directory, last_heartbeat_at) is not None
    # Nobody stopped it, and nothing happened in it for longer than the idle limit.
    later = last_heartbeat_at + work_blocks.IDLE_LIMIT + timedelta(minutes=1)

    status = run_goodall(["status"], later)

    assert "was left running" in " ".join(status.standard_output.split())
    assert_claude_app_warning_shown(status)


def test_goodall_pause_warns_of_the_claude_app_for_a_forgotten_work_block_it_closes(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)
    last_heartbeat_at = BLOCK_START + timedelta(minutes=30)
    assert work_blocks.record_heartbeat(eval_account.log_directory, last_heartbeat_at) is not None
    later = last_heartbeat_at + work_blocks.IDLE_LIMIT + timedelta(minutes=1)

    pause = run_goodall(["pause"], later)

    assert pause.exit_code == 0, pause.everything_printed
    assert_claude_app_warning_shown(pause)


def test_signing_out_stops_the_work_block_without_warning_of_its_gaps(eval_account: EvalAccount) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)

    # What goodall runs when the person signs out; its output goes to a log nobody reads then.
    stop = run_goodall(["stop", "--background", "sign-out"], BLOCK_END)

    assert stop.exit_code == 0, stop.everything_printed
    assert "in front" not in stop.everything_printed


def test_goodall_check_time_limit_closes_a_work_block_without_warning_of_its_gaps(
    eval_account: EvalAccount,
) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)

    # Nobody reads what the menu bar helper's background check prints.
    check = run_goodall(["check-time-limit"], AFTER_THE_IDLE_LIMIT)

    assert "in front" not in check.everything_printed


# The last heartbeat of the work block these tests leave running, and a moment past its idle limit.
LAST_HEARTBEAT_AT = BLOCK_START + timedelta(minutes=30)
AFTER_THE_IDLE_LIMIT = LAST_HEARTBEAT_AT + work_blocks.IDLE_LIMIT + timedelta(minutes=1)


def close_a_forgotten_work_block_by_check_time_limit(eval_account: EvalAccount) -> None:
    """Start a work block with the Claude app in front, leave it idle, and let goodall check-time-limit close it."""
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    claude_app_in_front_for_24_minutes(eval_account, BLOCK_START)
    assert work_blocks.record_heartbeat(eval_account.log_directory, LAST_HEARTBEAT_AT) is not None
    check = run_goodall(["check-time-limit"], AFTER_THE_IDLE_LIMIT)
    assert check.exit_code == 0, check.everything_printed


def test_goodall_status_gives_the_gap_warnings_of_a_work_block_check_time_limit_closed_once(
    eval_account: EvalAccount,
) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)

    status = run_goodall(["status"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=5))
    status_again = run_goodall(["status"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=6))

    # The closing paragraph comes first, so "this work block" in the warning reads as that one.
    assert "was left running" in " ".join(status.standard_output.split())
    assert_claude_app_warning_shown(status)
    assert "was left running" not in status_again.everything_printed
    assert "in front" not in status_again.everything_printed


def test_goodall_status_json_leaves_the_held_gap_warnings_for_a_person(eval_account: EvalAccount) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)

    status_json = run_goodall(["status", "--json"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=5))
    status = run_goodall(["status"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=6))

    # A program reads --json; the document has no place for the paragraph that names the work block.
    assert "application_in_front_without_agent_session" not in warning_kinds(json.loads(status_json.standard_output))
    assert_claude_app_warning_shown(status)


def test_goodall_stop_in_a_terminal_gives_the_held_gap_warnings(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)
    a_second_check = run_goodall(["check-time-limit"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=1))
    monkeypatch.setenv("GOODALL_RUN_BY", "menu-bar-icon")
    assert run_goodall(["start"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=2)).exit_code == 0
    monkeypatch.delenv("GOODALL_RUN_BY")

    stop = run_goodall(["stop"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=5))

    assert "in front" not in a_second_check.everything_printed
    assert "was left running" in " ".join(stop.standard_output.split())
    assert_claude_app_warning_shown(stop)


def test_a_start_and_stop_from_the_menu_bar_icon_do_not_use_up_the_held_gap_warnings(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)
    # What the menu bar icon's helper sets on every goodall it runs; it reads none of their output.
    monkeypatch.setenv("GOODALL_RUN_BY", "menu-bar-icon")
    start = run_goodall(["start"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=5))
    stop = run_goodall(["stop"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=10))
    monkeypatch.delenv("GOODALL_RUN_BY")

    status = run_goodall(["status"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=15))

    assert start.exit_code == 0, start.everything_printed
    assert stop.exit_code == 0, stop.everything_printed
    assert "was left running" not in start.everything_printed + stop.everything_printed
    assert "was left running" in " ".join(status.standard_output.split())
    assert_claude_app_warning_shown(status)


def test_a_background_start_and_stop_do_not_use_up_the_held_gap_warnings(eval_account: EvalAccount) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)

    # What goodall runs when the person signs in and out; their output goes to a log nobody reads then.
    start = run_goodall(["start", "--background", "sign-in"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=5))
    stop = run_goodall(["stop", "--background", "sign-out"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=10))
    status = run_goodall(["status"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=15))

    assert start.exit_code == 0, start.everything_printed
    assert stop.exit_code == 0, stop.everything_printed
    assert "was left running" not in start.everything_printed + stop.everything_printed
    assert_claude_app_warning_shown(status)


def test_goodall_start_in_a_terminal_gives_the_held_gap_warnings(eval_account: EvalAccount) -> None:
    close_a_forgotten_work_block_by_check_time_limit(eval_account)

    start = run_goodall(["start"], AFTER_THE_IDLE_LIMIT + timedelta(minutes=5))

    assert start.exit_code == 0, start.everything_printed
    assert "was left running" in " ".join(start.standard_output.split())
    assert_claude_app_warning_shown(start)


def test_goodall_timeline_says_nothing_of_the_claude_app_when_a_session_from_it_is_in_the_work_block(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)

    document = timeline_as_json([], BLOCK_END + timedelta(minutes=1))

    assert warning_kinds(document) == []


def test_goodall_timeline_says_antigravity_was_used_but_its_sessions_are_not_in_the_timeline(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # An Antigravity conversation's hook left its id in a heartbeat;
    # ActivityWatch saw no Antigravity window (it ran in a terminal, say).
    conversation = "5b7c9d1e-2f3a-4b5c-8d6e-7f8091a2b3c4"
    heartbeat = work_blocks.record_heartbeat(
        eval_account.log_directory, BLOCK_START + timedelta(minutes=5), antigravity_conversation=conversation
    )
    assert heartbeat is not None
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    document = timeline_as_json([], BLOCK_END + timedelta(minutes=1))

    assert warning_kinds(document) == ["agent_sessions_not_in_timeline"]
    warnings = document["warnings"]
    assert isinstance(warnings, list)
    assert "Antigravity" in warnings[0]["what_happened"]
    assert conversation not in json.dumps(document)


# ---------------------------------------------------------------------------
# The work block still running, up to the moment asked


def files_and_contents(folder: Path) -> dict[str, bytes]:
    """Every file under a folder, by its path inside it, with what it holds: to show a command changed nothing."""
    found = {}
    for path in sorted(folder.rglob("*")):
        # The lock goodall takes while it builds a running work block's timeline is left, empty, as every lock is.
        if path.is_file() and path.parent.name != "locks":
            found[path.relative_to(folder).as_posix()] = path.read_bytes()
    return found


def test_goodall_timeline_during_a_work_block_shows_it_up_to_the_moment_asked_and_changes_nothing(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # 09:35:00 to 09:36:10: the Claude session, and a note at 09:40.
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    write_record(
        eval_account,
        records.build_note(
            "ada-lovelace", BLOCK_START + timedelta(minutes=10), BLOCK_START + timedelta(minutes=10), NOTE_TEXT
        ),
    )
    log_directory_before = files_and_contents(eval_account.log_directory)
    asked_at = BLOCK_START + timedelta(minutes=12)

    timeline_run = run_goodall(["timeline"], asked_at)

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    assert rows_shown(timeline_run) == [
        "human typed_prompt claude_desktop_code_tab",
        "ai thinking claude_desktop_code_tab",
        "ai tool_call WebSearch claude_desktop_code_tab",
        "harness tool_result WebSearch ok claude_desktop_code_tab",
        "ai tool_call mcp_tool claude_desktop_code_tab",
        "harness tool_result mcp_tool error claude_desktop_code_tab",
        "ai message_text claude_desktop_code_tab",
        "human note record_repo",
    ]
    printed = " ".join(timeline_run.standard_output.split())
    assert "still running" in printed
    assert_nothing_private_in(timeline_run.everything_printed)
    # Nothing about the work block changed, no copy was made, and the scratch folder is gone.
    assert files_and_contents(eval_account.log_directory) == log_directory_before
    status = run_goodall(["status", "--json"], asked_at)
    assert json.loads(status.standard_output)["work_block_active"] is True


def test_goodall_timeline_json_says_the_work_block_is_still_running_and_when_it_was_asked(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    asked_at = BLOCK_START + timedelta(minutes=12)

    document = timeline_as_json([], asked_at)

    work_block = document["work_block"]
    assert isinstance(work_block, dict)
    assert work_block["active"] is True
    assert work_block["started_at"] == "2026-11-16T09:30:00.000000Z"
    assert work_block["ended_at"] is None
    assert work_block["end_state"] is None
    assert work_block["shown_until_at"] == "2026-11-16T09:42:00.000000Z"
    assert sorted(document) == ["entries", "entries_not_shown", "failures", "rule_versions", "warnings", "work_block"]
    assert document["warnings"] == []
    entries = document["entries"]
    assert isinstance(entries, list)
    assert len(entries) == 7


def test_the_active_work_blocks_id_shows_it_and_an_ended_work_blocks_id_still_shows_that_one(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    ended = timeline_as_json([], BLOCK_END + timedelta(minutes=1))["work_block"]
    assert isinstance(ended, dict)
    assert ended["active"] is False
    assert ended["shown_until_at"] == ended["ended_at"]
    afternoon = BLOCK_END + timedelta(hours=4)
    assert run_goodall(["start"], afternoon).exit_code == 0
    active = timeline_as_json([], afternoon + timedelta(minutes=5))["work_block"]
    assert isinstance(active, dict)

    by_id = timeline_as_json([str(active["id"])], afternoon + timedelta(minutes=5))["work_block"]
    earlier = timeline_as_json([str(ended["id"])], afternoon + timedelta(minutes=5))["work_block"]

    assert isinstance(by_id, dict) and isinstance(earlier, dict)
    assert by_id["active"] is True
    assert by_id["id"] == active["id"]
    assert earlier["active"] is False
    assert earlier["id"] == ended["id"]


def test_what_is_written_after_the_moment_asked_is_not_shown(eval_account: EvalAccount) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # The session's lines are at 09:35:00, 09:35:10 and so on, every ten seconds.
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))

    document = timeline_as_json([], BLOCK_START + timedelta(minutes=5, seconds=15))

    entries = document["entries"]
    assert isinstance(entries, list)
    assert [entry["kind"] for entry in entries] == ["typed_prompt", "thinking"]


def test_an_agent_sessions_entries_keep_their_event_addresses_once_the_work_block_ends(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    while_running = entries_by_event_address(timeline_as_json(["--all"], BLOCK_START + timedelta(minutes=12)))
    assert run_goodall(["stop"], BLOCK_END).exit_code == 0

    once_ended = entries_by_event_address(timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1)))

    assert len(while_running) == 8
    assert set(while_running) <= set(once_ended)


def include_activitywatch(eval_account: EvalAccount) -> None:
    """Make the eval one that includes ActivityWatch, with its port and identifier in local settings."""
    eval_config = eval_account.record_repo / "eval.toml"
    eval_config.write_text(
        eval_config.read_text().replace(
            'description = "A test eval."\n', 'description = "A test eval."\nactivitywatch = true\n'
        )
    )
    git(eval_account.record_repo, "commit", "--quiet", "-am", "Include ActivityWatch")
    settings = eval_account.config_directory / "local-settings.toml"
    settings.write_text(
        settings.read_text() + f'activitywatch_port = {PORT}\nactivitywatch_device_id = "{DEVICE_ID}"\n'
    )


def test_a_running_work_blocks_window_activity_is_asked_of_activitywatch_and_no_copy_is_kept(
    eval_account: EvalAccount,
) -> None:
    include_activitywatch(eval_account)
    server = SimulatedActivityWatch(device_id=DEVICE_ID)
    server.add_bucket(
        WINDOW_BUCKET_ID,
        "currentwindow",
        [
            activitywatch_event(1, BLOCK_START - timedelta(hours=2), 60.0, {"app": "Safari", "title": WINDOW_TITLE}),
            activitywatch_event(2, BLOCK_START + timedelta(minutes=1), 120.0, {"app": "Claude", "title": WINDOW_TITLE}),
        ],
    )
    assert run_goodall(["start"], BLOCK_START, server).exit_code == 0
    log_directory_before = files_and_contents(eval_account.log_directory)

    timeline_run = run_goodall(["timeline"], BLOCK_START + timedelta(minutes=12), server)

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    assert rows_shown(timeline_run) == ["human application_focus Claude (2 min) activitywatch"]
    # No Claude session is in the running work block, so the Claude app's time in front is named.
    assert "The Claude app was in front for 2 minutes of this work block" in timeline_run.standard_error
    assert_nothing_private_in(timeline_run.everything_printed)
    assert files_and_contents(eval_account.log_directory) == log_directory_before


def mixed_account_with_activitywatch(eval_account: EvalAccount) -> SimulatedActivityWatch:
    """A mixed account whose own ActivityWatch is included, holding window events inside the work block and outside."""
    include_activitywatch(eval_account)
    settings = eval_account.config_directory / "local-settings.toml"
    settings.write_text(settings.read_text() + 'account_mode = "mixed"\n')
    server = SimulatedActivityWatch(device_id=DEVICE_ID)
    server.add_bucket(
        WINDOW_BUCKET_ID,
        "currentwindow",
        [
            activitywatch_event(1, BLOCK_START - timedelta(hours=2), 600.0, {"app": "Safari", "title": WINDOW_TITLE}),
            # In front from four minutes before the work block until two minutes into it.
            activitywatch_event(2, BLOCK_START - timedelta(minutes=4), 360.0, {"app": "Claude", "title": WINDOW_TITLE}),
            activitywatch_event(3, BLOCK_START + timedelta(minutes=5), 180.0, {"app": "Safari", "title": WINDOW_TITLE}),
            activitywatch_event(4, BLOCK_END + timedelta(minutes=30), 300.0, {"app": "Safari", "title": WINDOW_TITLE}),
        ],
    )
    return server


def test_in_mixed_account_mode_a_running_work_block_shows_window_activity_from_its_start_only(
    eval_account: EvalAccount,
) -> None:
    # ADR 0021, amended 2026-12-12: nothing ActivityWatch recorded outside a work block is read, even to show it.
    server = mixed_account_with_activitywatch(eval_account)
    assert run_goodall(["start"], BLOCK_START, server).exit_code == 0
    log_directory_before = files_and_contents(eval_account.log_directory)
    server.requests.clear()

    timeline_run = run_goodall(["timeline"], BLOCK_START + timedelta(minutes=12), server)

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    assert rows_shown(timeline_run) == [
        "human application_focus Claude (2 min) activitywatch",
        "human application_focus Safari (3 min) activitywatch",
    ]
    events_requests = [request for request in server.requests if "/events" in request]
    assert events_requests != []
    for request in events_requests:
        assert "start=2026-11-16T09:30:00Z&end=2026-11-16T09:42:00Z" in request
    assert files_and_contents(eval_account.log_directory) == log_directory_before


def test_in_mixed_account_mode_an_ended_work_blocks_timeline_holds_window_activity_from_inside_it_only(
    eval_account: EvalAccount,
) -> None:
    server = mixed_account_with_activitywatch(eval_account)
    assert run_goodall(["start"], BLOCK_START, server).exit_code == 0
    assert run_goodall(["stop"], BLOCK_END, server).exit_code == 0

    timeline_run = run_goodall(["timeline"], BLOCK_END + timedelta(hours=1), server)

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    assert rows_shown(timeline_run) == [
        "human application_focus Claude (2 min) activitywatch",
        "human application_focus Safari (3 min) activitywatch",
    ]
    assert_nothing_private_in(timeline_run.everything_printed)


def test_a_running_work_block_is_shown_without_window_activity_when_activitywatch_does_not_answer(
    eval_account: EvalAccount,
) -> None:
    include_activitywatch(eval_account)
    server = SimulatedActivityWatch(device_id=DEVICE_ID)
    assert run_goodall(["start"], BLOCK_START, server).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    server.answering = False
    server.comes_up_when_opened = False

    timeline_run = run_goodall(["timeline", "--json"], BLOCK_START + timedelta(minutes=12), server)

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    document = json.loads(timeline_run.standard_output)

    entries = document["entries"]
    assert isinstance(entries, list)
    assert len(entries) == 7
    warnings = document["warnings"]
    assert isinstance(warnings, list)
    assert [warning["kind"] for warning in warnings] == ["timeline_activitywatch_left_out"]


def test_an_agent_session_a_person_deleted_is_not_shown_in_the_running_work_block(eval_account: EvalAccount) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    deleted_list = eval_account.log_directory / "transcript-sync" / "deleted-agent-sessions.json"
    deleted_list.parent.mkdir(parents=True, exist_ok=True)
    deleted_list.write_text(json.dumps({"deleted_agent_sessions": [{"app_family": "Claude", "id": CLAUDE_SESSION}]}))

    document = timeline_as_json([], BLOCK_START + timedelta(minutes=12))

    assert document["entries"] == []


def write_goodall_run_transcript(eval_account: EvalAccount, first_at: datetime) -> None:
    """Write the transcript of a session goodall started: one headless prompt, then a reply with no tool used."""
    shared = {"sessionId": GOODALL_SESSION, "entrypoint": "sdk-cli", "cwd": FILE_PATH, "version": "2.1.274"}
    lines: list[dict[str, object]] = [
        {**shared, "type": "user", "uuid": "g-1", "message": {"role": "user", "content": PROMPT_TEXT}},
        {**shared, **assistant_line("g-2", {"type": "text", "text": REPLY_TEXT})},
    ]
    for number, line in enumerate(lines):
        line["timestamp"] = claude_timestamp(first_at + timedelta(seconds=10 * number))
    transcript = eval_account.transcript.with_name(f"{GOODALL_SESSION}.jsonl")
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    last_written_at = first_at + timedelta(seconds=10)
    os.utime(transcript, (last_written_at.timestamp(), last_written_at.timestamp()))


def test_a_session_goodall_started_during_the_running_work_block_is_shown_as_goodalls_and_changes_nothing(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_goodall_started_record(eval_account, BLOCK_START + timedelta(minutes=5), None)
    write_goodall_run_transcript(eval_account, BLOCK_START + timedelta(minutes=5))
    log_directory_before = files_and_contents(eval_account.log_directory)

    timeline_run = run_goodall(["timeline"], BLOCK_START + timedelta(minutes=12))
    document = timeline_as_json([], BLOCK_START + timedelta(minutes=12))

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    # Only the mark: what goodall gave the model is not the person's work, as once the work block ends.
    assert rows_shown(timeline_run) == ["harness goodall_started_session work_block_summary goodall"]
    entries = document["entries"]
    assert isinstance(entries, list)
    [entry] = entries
    assert entry["raw_record"] == {
        "kept_in": "log_directory",
        "path": f"goodall-started-sessions/{GOODALL_SESSION}.json",
        "position": None,
        "content_block": None,
    }
    assert_nothing_private_in(timeline_run.everything_printed)
    assert files_and_contents(eval_account.log_directory) == log_directory_before


FORKED_SESSION = "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e"


def write_fork_of_goodall_run_transcript(eval_account: EvalAccount, first_at: datetime) -> None:
    """Write a fork of goodall's run: what `claude --resume <id> --fork-session` copies, then a typed prompt.

    The copied assistant line names goodall's session as its `requestSessionId`
    (Beads memory claude-fork-session-transcript-2026-12-16).
    """
    shared = {"sessionId": FORKED_SESSION, "entrypoint": "sdk-cli", "cwd": FILE_PATH, "version": "2.1.274"}
    assistant = {**shared, **assistant_line("f-2", {"type": "text", "text": REPLY_TEXT})}
    assistant["requestSessionId"] = GOODALL_SESSION
    lines: list[dict[str, object]] = [
        {**shared, "type": "user", "uuid": "f-1", "message": {"role": "user", "content": PROMPT_TEXT}},
        assistant,
        {
            **shared,
            "entrypoint": "cli",
            "type": "user",
            "uuid": "f-3",
            "message": {"role": "user", "content": "A typed follow-up."},
        },
    ]
    for number, line in enumerate(lines):
        line["timestamp"] = claude_timestamp(first_at + timedelta(seconds=10 * number))
    transcript = eval_account.transcript.with_name(f"{FORKED_SESSION}.jsonl")
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    last_written_at = first_at + timedelta(seconds=20)
    os.utime(transcript, (last_written_at.timestamp(), last_written_at.timestamp()))


def test_a_fork_of_a_session_goodall_started_is_not_shown_as_the_persons_in_the_running_work_block(
    eval_account: EvalAccount,
) -> None:
    # The ended work block keeps such a fork apart from transcripts/ (goodall-qroj), so the running one must too.
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_goodall_started_record(eval_account, BLOCK_START + timedelta(minutes=5), None)
    write_goodall_run_transcript(eval_account, BLOCK_START + timedelta(minutes=5))
    write_fork_of_goodall_run_transcript(eval_account, BLOCK_START + timedelta(minutes=6))

    timeline_run = run_goodall(["timeline"], BLOCK_START + timedelta(minutes=12))

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    assert rows_shown(timeline_run) == ["harness goodall_started_session work_block_summary goodall"]
    assert_nothing_private_in(timeline_run.everything_printed)


def test_a_record_its_transcript_does_not_bear_out_shows_the_session_as_the_persons_while_running(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # A record naming the person's own session, which opens in the desktop app with tools used.
    folder = eval_account.log_directory / "goodall-started-sessions"
    folder.mkdir()
    values = {
        "schema_version": 1,
        "app_family": "Claude",
        "agent_session_id": CLAUDE_SESSION,
        "started_at": "2026-11-16T09:35:00Z",
        "purpose": "work_block_summary",
        "work_block_id": None,
    }
    (folder / f"{CLAUDE_SESSION}.json").write_text(json.dumps(values) + "\n")
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    log_directory_before = files_and_contents(eval_account.log_directory)

    document = timeline_as_json([], BLOCK_START + timedelta(minutes=12))

    entries = document["entries"]
    assert isinstance(entries, list)
    kinds = [entry["kind"] for entry in entries]
    assert "goodall_started_session" not in kinds
    assert len(entries) == 7
    # The note that the record is not borne out is capture's to write, when the work block ends.
    assert files_and_contents(eval_account.log_directory) == log_directory_before


def test_a_record_capture_noted_as_not_matching_makes_no_entry_in_the_running_work_block(
    eval_account: EvalAccount,
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_goodall_started_record(eval_account, BLOCK_START + timedelta(minutes=5), None)
    notes = eval_account.log_directory / "transcript-sync" / "goodall-started-sessions-not-matching"
    notes.mkdir(parents=True)
    note = {"schema_version": 1, "agent_session_id": GOODALL_SESSION, "noticed_at": "2026-11-16T09:36:00Z"}
    (notes / f"{GOODALL_SESSION}.json").write_text(json.dumps(note) + "\n")

    document = timeline_as_json([], BLOCK_START + timedelta(minutes=12))

    assert document["entries"] == []


def test_a_scratch_folder_left_by_a_goodall_that_was_killed_is_removed_by_the_next(eval_account: EvalAccount) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    left_behind = eval_account.log_directory / "timeline" / "active-work-block" / "transcripts" / "stale.jsonl"
    left_behind.parent.mkdir(parents=True)
    left_behind.write_text("{}\n")

    document = timeline_as_json([], BLOCK_START + timedelta(minutes=12))

    assert document["entries"] == []
    assert not (eval_account.log_directory / "timeline" / "active-work-block").exists()


def test_what_is_written_in_the_second_after_the_moment_asked_is_not_shown(eval_account: EvalAccount) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    # The session's lines are at 09:35:00, 09:35:10 and so on: asked half a second before the second line.
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))

    document = timeline_as_json([], BLOCK_START + timedelta(minutes=5, seconds=9, milliseconds=500))

    entries = document["entries"]
    assert isinstance(entries, list)
    assert [entry["kind"] for entry in entries] == ["typed_prompt"]


def test_a_work_block_nobody_stopped_is_named_as_waiting_to_be_closed_rather_than_as_an_unknown_id(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account)
    afternoon = BLOCK_END + timedelta(hours=4)
    assert run_goodall(["start"], afternoon).exit_code == 0
    forgotten = timeline_as_json([], afternoon + timedelta(minutes=5))["work_block"]
    assert isinstance(forgotten, dict)
    next_morning = afternoon + timedelta(hours=20)

    by_id = run_goodall(["timeline", "--json", str(forgotten["id"])], next_morning)
    without_id = run_goodall(["timeline", "--json"], next_morning)

    for timeline_run in [by_id, without_id]:
        assert timeline_run.exit_code == 1, timeline_run.everything_printed
        failures = json.loads(timeline_run.standard_output)["failures"]
        assert [failure["kind"] for failure in failures] == ["timeline_work_block_not_closed"]
        assert "goodall status" in failures[0]["what_to_do_next"]


def test_a_scratch_folder_that_cannot_be_removed_is_a_warning_that_says_where_it_is(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    scratch_folder = eval_account.log_directory / "timeline" / "active-work-block"
    build_in_scratch_folder = timeline_active.build_in_scratch_folder

    def build_then_lock_a_folder(*arguments: object) -> object:
        built = build_in_scratch_folder(*arguments)  # type: ignore[arg-type]
        # A folder this account cannot write to: what it holds cannot be deleted.
        (scratch_folder / "transcripts").chmod(0o500)
        return built

    monkeypatch.setattr(timeline_active, "build_in_scratch_folder", build_then_lock_a_folder)
    try:
        timeline_run = run_goodall(["timeline", "--json"], BLOCK_START + timedelta(minutes=12))
    finally:
        (scratch_folder / "transcripts").chmod(0o700)

    assert timeline_run.exit_code == 0, timeline_run.everything_printed
    document = json.loads(timeline_run.standard_output)
    entries = document["entries"]
    assert isinstance(entries, list)
    assert len(entries) == 7
    warnings = document["warnings"]
    assert [warning["kind"] for warning in warnings] == ["timeline_scratch_folder_left"]
    assert str(scratch_folder) in warnings[0]["what_happened"]


# ---------------------------------------------------------------------------
# Reads and changes of a Claude agent session's memory


# Claude Code keeps a project's agent memory in its config folder, under
# `projects/<project folder>/memory/`. The paths are private text: the
# timeline says that memory was read or changed, never which file.
MEMORY_FOLDER = f"/Users/ada/.claude/projects/{PROJECT_FOLDER_NAME}/memory"
MEMORY_FILE = f"{MEMORY_FOLDER}/SYNTHETIC-feedback.md"
NEW_MEMORY_FILE = f"{MEMORY_FOLDER}/SYNTHETIC-project.md"
MEMORY_INDEX = f"{MEMORY_FOLDER}/MEMORY.md"


def tool_call_and_result(
    call_id: str, tool_name: str, tool_input: dict[str, object]
) -> tuple[dict[str, object], dict[str, object]]:
    """A tool the model asked for, on one line, and what came back, on the next."""
    call = assistant_line(f"a-{call_id}", {"type": "tool_use", "id": call_id, "name": tool_name, "input": tool_input})
    result = tool_result_line(
        f"u-{call_id}", {"type": "tool_result", "tool_use_id": call_id, "content": "SYNTHETIC tool output"}
    )
    return call, result


def run_a_work_block_with_memory(eval_account: EvalAccount, backups: dict[str, str] | None = None) -> None:
    """Start a work block in which the agent reads, writes and edits its memory and reads one ordinary file; stop it.

    Lines 1 and 2 read a memory file, 3 and 4 write a new one, 5 and 6 edit
    the memory index, and 7 and 8 read an ordinary file. `backups`, when
    given, are Claude Code's file-edit backups of the session, by file name
    (`<file key>@v<version>`), written where Claude Code keeps them.
    """
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    asked_at = BLOCK_START + timedelta(minutes=5)
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "cli", "version": "2.1.274"}
    pairs = [
        tool_call_and_result("toolu_m1", "Read", {"file_path": MEMORY_FILE}),
        tool_call_and_result("toolu_m2", "Write", {"file_path": NEW_MEMORY_FILE, "content": "SYNTHETIC memory"}),
        tool_call_and_result(
            "toolu_m3", "Edit", {"file_path": MEMORY_INDEX, "old_string": "SYNTHETIC", "new_string": "SYNTHETIC two"}
        ),
        tool_call_and_result("toolu_m4", "Read", {"file_path": FILE_PATH}),
    ]
    lines: list[dict[str, object]] = []
    for call, result in pairs:
        lines.append(call)
        lines.append(result)
    timed_lines = []
    for number, line in enumerate(lines):
        timed_lines.append({**shared, **line, "timestamp": claude_timestamp(asked_at + timedelta(seconds=10 * number))})
    write_transcript(eval_account, timed_lines, asked_at + timedelta(seconds=10 * (len(lines) - 1)))
    if backups is not None:
        backups_folder = eval_account.claude_config_directory / "file-history" / CLAUDE_SESSION
        backups_folder.mkdir(parents=True)
        for backup_name, text in backups.items():
            (backups_folder / backup_name).write_text(text)
    stop = run_goodall(["stop"], BLOCK_END)
    assert stop.exit_code == 0, stop.everything_printed
    assert "WARN" not in stop.standard_error, stop.standard_error


def file_key_of(file_path: str) -> str:
    """The name Claude Code gives a file's backups: the first 16 hex digits of the SHA-256 of its path."""
    return hashlib.sha256(file_path.encode("utf-8")).hexdigest()[:16]


MEMORY_INDEX_BEFORE_EDIT = "SYNTHETIC memory index before the edit\n"


def test_a_change_to_agent_memory_points_at_the_backup_that_holds_the_memory_before_it_and_goodall_logs_prints_it(
    eval_account: EvalAccount,
) -> None:
    # Claude Code took version 1 of the memory index just before the agent's
    # first edit of it. The new memory file the agent wrote had no earlier
    # text, so Claude Code kept no backup of it.
    run_a_work_block_with_memory(eval_account, {f"{file_key_of(MEMORY_INDEX)}@v1": MEMORY_INDEX_BEFORE_EDIT})

    run = run_goodall(["timeline", "--json"], BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == 0, run.everything_printed
    entries = json.loads(run.standard_output)["entries"]
    before = []
    for entry in entries:
        before.append((entry["raw_record"]["position"], entry["kind"], entry["memory_before"]))
    backup_path = None
    for position, kind, memory_before in before:
        if (position, kind) == (5, "tool_call"):
            assert memory_before is not None
            assert memory_before["kept_in"] == "log_directory"
            backup_path = memory_before["path"]
    assert backup_path is not None
    assert backup_path.startswith("claude-config/")
    assert backup_path.endswith(f"/file-history/{CLAUDE_SESSION}/{file_key_of(MEMORY_INDEX)}@v1")
    assert [memory_before for position, kind, memory_before in before if (position, kind) != (5, "tool_call")] == [
        None
    ] * 7
    assert MEMORY_INDEX_BEFORE_EDIT not in run.everything_printed

    raw = run_goodall(["logs", "--raw", backup_path], BLOCK_END + timedelta(minutes=2))

    assert raw.exit_code == 0, raw.everything_printed
    assert raw.standard_output == MEMORY_INDEX_BEFORE_EDIT


def test_goodall_timeline_pointers_name_the_backup_that_holds_the_memory_before_a_change(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block_with_memory(eval_account, {f"{file_key_of(MEMORY_INDEX)}@v1": MEMORY_INDEX_BEFORE_EDIT})

    run = run_goodall(["timeline", "--pointers"], BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == 0, run.everything_printed
    backup_name = f"file-history/{CLAUDE_SESSION}/{file_key_of(MEMORY_INDEX)}@v1"
    lines_naming_the_backup = []
    for line in run.standard_output.splitlines():
        if backup_name in line:
            lines_naming_the_backup.append(line)
    assert len(lines_naming_the_backup) == 1
    assert "memory_edit" in lines_naming_the_backup[0]
    assert "tool_call" in lines_naming_the_backup[0]


def test_goodall_timeline_marks_each_read_write_and_edit_of_agent_memory_on_its_tool_call_and_result(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block_with_memory(eval_account)

    run = run_goodall(["timeline", "--json"], BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == 0, run.everything_printed
    entries = json.loads(run.standard_output)["entries"]
    marked = []
    for entry in entries:
        marked.append((entry["raw_record"]["position"], entry["kind"], entry["tool"], entry["memory_access"]))
    assert marked == [
        (1, "tool_call", "Read", "read"),
        (2, "tool_result", "Read", "read"),
        (3, "tool_call", "Write", "write"),
        (4, "tool_result", "Write", "write"),
        (5, "tool_call", "Edit", "edit"),
        (6, "tool_result", "Edit", "edit"),
        (7, "tool_call", "Read", None),
        (8, "tool_result", "Read", None),
    ]
    assert_nothing_private_in(run.everything_printed)


def test_goodall_timeline_shows_agent_memory_accesses_in_its_rows(eval_account: EvalAccount) -> None:
    run_a_work_block_with_memory(eval_account)

    run = run_goodall(["timeline"], BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == 0, run.everything_printed
    assert rows_shown(run) == [
        "ai tool_call Read memory_read claude_code_terminal",
        "harness tool_result Read ok memory_read claude_code_terminal",
        "ai tool_call Write memory_write claude_code_terminal",
        "harness tool_result Write ok memory_write claude_code_terminal",
        "ai tool_call Edit memory_edit claude_code_terminal",
        "harness tool_result Edit ok memory_edit claude_code_terminal",
        "ai tool_call Read claude_code_terminal",
        "harness tool_result Read ok claude_code_terminal",
    ]
    assert_nothing_private_in(run.everything_printed)


def test_marking_agent_memory_moves_no_entrys_event_address_and_changes_nothing_else_about_it(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block_with_memory(eval_account)
    with_the_rule = entries_by_event_address(timeline_as_json(["--all"], BLOCK_END + timedelta(minutes=1)))

    # Rules from before memory was marked: no path is a memory path.
    monkeypatch.setattr(timeline_claude, "is_memory_path", lambda path: False)
    without_the_rule = entries_by_event_address(
        timeline_as_json(["--all", "--rebuild"], BLOCK_END + timedelta(minutes=2))
    )

    assert set(with_the_rule) == set(without_the_rule)
    marked_count = 0
    for address, entry in with_the_rule.items():
        if entry["memory_access"] is not None:
            marked_count += 1
        assert {**entry, "memory_access": None} == without_the_rule[address]
    assert marked_count == 6


def test_a_work_block_left_idle_before_its_deadline_is_not_said_to_have_reached_its_time_limit() -> None:
    # Two-hour limit, last heartbeat at 09:40, asked at 13:00: the next settling closes it at 09:40 as
    # inferred, so the failure must not say it reached its time limit (goodall-fs9.30).
    started_at = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
    running_record = records.build_work_block_record(
        contributor_id="ada-lovelace",
        workstream="research",
        started_at=started_at,
        machine=records.MachineFacts("ada-mac", "26.1", "0.1.0", None),
        time_limit_minutes=120,
    )
    forgotten = work_blocks.RunningWorkBlock(running_record, last_heartbeat_at=started_at + timedelta(minutes=10))

    idle = timeline_command.work_block_not_closed_failure(forgotten, started_at + timedelta(hours=3, minutes=30))
    timed_out = timeline_command.work_block_not_closed_failure(
        dataclasses.replace(forgotten, last_heartbeat_at=started_at + timedelta(minutes=115)),
        started_at + timedelta(hours=2, minutes=30),
    )

    assert "was left running" in idle.what_happened
    assert "reached its time limit" in timed_out.what_happened


# ---------------------------------------------------------------------------
# The model that wrote each entry (goodall-4ev6.9)


def model_line(entry_id: str, model: str | None, content: list[dict[str, object]]) -> dict[str, object]:
    """An assistant line whose message names `model`, or names none when it is None."""
    message: dict[str, object] = {"role": "assistant", "content": content}
    if model is not None:
        message["model"] = model
    return {"type": "assistant", "uuid": entry_id, "message": message}


def claude_lines_with_two_models() -> list[dict[str, object]]:
    """A Claude session in which two models answer, Claude Code writes one line itself, and an unlisted model answers.

    Lines: 1 the person's prompt, 2 thinking and a tool call by
    claude-opus-5-5, 3 the tool's result, 4 a reply by claude-sonnet-5-5,
    5 a line Claude Code wrote without calling a model (`<synthetic>`),
    6 a reply by a model goodall does not list.
    """
    return [
        {
            "type": "user",
            "uuid": "u-1",
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": PROMPT_TEXT},
        },
        model_line(
            "a-2",
            "claude-opus-5-5",
            [
                {"type": "thinking", "thinking": THINKING_TEXT, "signature": "synthetic"},
                {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": FILE_PATH}},
            ],
        ),
        tool_result_line("u-3", {"type": "tool_result", "tool_use_id": "toolu_1", "content": FILE_PATH}),
        model_line("a-4", "claude-sonnet-5-5", [{"type": "text", "text": REPLY_TEXT}]),
        model_line("a-5", "<synthetic>", [{"type": "text", "text": REPLY_TEXT}]),
        model_line("a-6", "SYNTHETIC-unreleased-model", [{"type": "text", "text": REPLY_TEXT}]),
    ]


def codex_records_whose_model_changes(first_at: datetime) -> list[dict[str, object]]:
    """A Codex thread of two turns: the first by a model goodall does not list, the second by gpt-6-luna.

    Lines: 1 session_meta, 2 turn_context (unlisted model), 3 the person's
    prompt, 4 reasoning, 5 a tool call, 6 its output, 7 turn_context
    (gpt-6-luna), 8 the person's prompt, 9 the reply.
    """
    thread = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
    payloads: list[tuple[str, dict[str, object]]] = [
        (
            "session_meta",
            {"id": thread, "session_id": thread, "cwd": "/Users/ada/work", "originator": "codex-tui", "source": "cli"},
        ),
        ("turn_context", {"turn_id": "turn-1", "cwd": "/Users/ada/work", "model": "SYNTHETIC-codex-model"}),
        (
            "response_item",
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": PROMPT_TEXT}]},
        ),
        ("response_item", {"type": "reasoning", "summary": [], "encrypted_content": "Zml4dHVyZQ=="}),
        ("response_item", {"type": "custom_tool_call", "call_id": "call_1", "name": "exec", "input": FILE_PATH}),
        ("response_item", {"type": "custom_tool_call_output", "call_id": "call_1", "output": FILE_PATH}),
        ("turn_context", {"turn_id": "turn-2", "cwd": "/Users/ada/work", "model": "gpt-6-luna"}),
        (
            "response_item",
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": PROMPT_TEXT}]},
        ),
        (
            "response_item",
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": REPLY_TEXT}]},
        ),
    ]
    records_written = []
    for ordinal, (record_type, payload) in enumerate(payloads):
        moment = first_at + timedelta(seconds=ordinal)
        records_written.append(
            {"timestamp": claude_timestamp(moment), "type": record_type, "ordinal": ordinal, "payload": payload}
        )
    return records_written


def test_goodall_timeline_names_the_model_that_wrote_each_entry_and_none_for_prompts_and_tool_results(
    eval_account: EvalAccount, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    rollout = (
        home
        / ".codex"
        / "sessions"
        / "2026"
        / "11"
        / "16"
        / "rollout-2026-11-16T09-40-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl"
    )
    rollout.parent.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    assert run_goodall(["start"], BLOCK_START).exit_code == 0
    asked_at = BLOCK_START + timedelta(minutes=5)
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "cli", "version": "2.1.274"}
    timed_lines = []
    for number, line in enumerate(claude_lines_with_two_models()):
        timed_lines.append({**shared, **line, "timestamp": claude_timestamp(asked_at + timedelta(seconds=10 * number))})
    write_transcript(eval_account, timed_lines, asked_at + timedelta(minutes=1))
    rollout.write_text(
        "".join(
            json.dumps(record) + "\n" for record in codex_records_whose_model_changes(asked_at + timedelta(minutes=5))
        )
    )
    last_written = (asked_at + timedelta(minutes=6)).timestamp()
    os.utime(rollout, (last_written, last_written))
    stop = run_goodall(["stop"], BLOCK_END)
    assert stop.exit_code == 0, stop.everything_printed

    run = run_goodall(["timeline", "--all", "--json"], BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == 0, run.everything_printed
    entries = json.loads(run.standard_output)["entries"]
    models = []
    for entry in entries:
        models.append((entry["source"], entry["raw_record"]["position"], entry["kind"], entry["model"]))
    assert models == [
        ("claude", 1, "typed_prompt", None),
        ("claude", 2, "thinking", "claude-opus-5-5"),
        ("claude", 2, "tool_call", "claude-opus-5-5"),
        ("claude", 3, "tool_result", None),
        ("claude", 4, "message_text", "claude-sonnet-5-5"),
        ("claude", 5, "message_text", None),
        ("claude", 6, "message_text", "other_model"),
        ("codex", 3, "typed_prompt", None),
        ("codex", 4, "thinking", "other_model"),
        ("codex", 5, "tool_call", "other_model"),
        ("codex", 6, "tool_result", None),
        ("codex", 8, "typed_prompt", None),
        ("codex", 9, "message_text", "gpt-6-luna"),
    ]
    assert_nothing_private_in(run.everything_printed)
    assert_every_column_holds_only_what_it_may(eval_account.timeline_file)

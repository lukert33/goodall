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

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.terminal import Terminal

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
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def claude_timestamp(moment: datetime) -> str:
    """A moment as the Claude family writes it: UTC to the millisecond, ending in Z."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


SHARED_FIELDS: dict[str, object] = {
    "sessionId": CLAUDE_SESSION,
    "entrypoint": "cli",
    "version": "2.1.274",
    "cwd": "/Users/ada/work",
}


def prompt_line(uuid: str, text: str, at: datetime) -> dict[str, object]:
    """A prompt the person typed."""
    return {
        **SHARED_FIELDS,
        "type": "user",
        "uuid": uuid,
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": text},
        "timestamp": claude_timestamp(at),
    }


def snapshot_line(prompt_uuid: str, at: datetime, backed_up_versions: dict[int, datetime]) -> dict[str, object]:
    """The file-history snapshot after a prompt, naming FILE_PATH's latest backup when one is given.

    `backed_up_versions` maps the version named to when it was taken; it
    holds at most one entry, since a snapshot names one backup of a file.
    """
    backups: dict[str, object] = {}
    for version, backed_up_at in backed_up_versions.items():
        backups["SYNTHETIC-PATH/shortlist.md"] = {
            "backupFileName": f"{FILE_KEY}@v{version}",
            "version": version,
            "backupTime": claude_timestamp(backed_up_at),
        }
    return {
        "type": "file-history-snapshot",
        "messageId": prompt_uuid,
        "isSnapshotUpdate": False,
        "snapshot": {"messageId": prompt_uuid, "trackedFileBackups": backups, "timestamp": claude_timestamp(at)},
    }


def tool_call_line(
    uuid: str, tool_use_id: str, name: str, tool_input: dict[str, object], at: datetime
) -> dict[str, object]:
    """The agent's call to a tool, after a line of its own words."""
    return {
        **SHARED_FIELDS,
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


def edit_line(uuid: str, tool_use_id: str, old_string: str, new_string: str, at: datetime) -> dict[str, object]:
    """The agent's call to Edit on FILE_PATH."""
    tool_input: dict[str, object] = {"file_path": FILE_PATH, "old_string": old_string, "new_string": new_string}
    return tool_call_line(uuid, tool_use_id, "Edit", tool_input, at)


def tool_result_line(uuid: str, tool_use_id: str, is_error: bool, at: datetime) -> dict[str, object]:
    """What a tool reported back."""
    return {
        **SHARED_FIELDS,
        "type": "user",
        "uuid": uuid,
        "message": {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": tool_use_id, "content": "SYNTHETIC-RESULT", "is_error": is_error}
            ],
        },
        "timestamp": claude_timestamp(at),
    }


def edited_text_file_line(uuid: str, at: datetime) -> dict[str, object]:
    """The attachment Claude Code writes when it notices FILE_PATH changed outside the agent."""
    return {
        **SHARED_FIELDS,
        "type": "attachment",
        "uuid": uuid,
        "attachment": {"type": "edited_text_file", "filename": FILE_PATH, "snippet": "SYNTHETIC-SNIPPET"},
        "timestamp": claude_timestamp(at),
    }


SECOND_PROMPT_AT = SESSION_START + timedelta(minutes=2)


def session_lines() -> list[dict[str, object]]:
    """Two turns: the agent edits the file after the first prompt, and rewrites it, failing, after the second."""
    return [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),  # line 1
        snapshot_line("u-1", SESSION_START, {}),  # line 2
        edit_line("a-3", "toolu_edit", "SYNTHETIC-OLD", "SYNTHETIC-NEW", SESSION_START + timedelta(seconds=10)),
        tool_result_line("u-4", "toolu_edit", False, SESSION_START + timedelta(seconds=11)),  # line 4
        prompt_line("u-5", SECOND_PROMPT, SECOND_PROMPT_AT),  # line 5
        snapshot_line("u-5", SECOND_PROMPT_AT, {2: SECOND_PROMPT_AT}),  # line 6
        tool_call_line(  # line 7
            "a-7",
            "toolu_write",
            "Write",
            {"file_path": FILE_PATH, "content": "SYNTHETIC-CONTENT"},
            SECOND_PROMPT_AT + timedelta(seconds=10),
        ),
        tool_result_line("u-8", "toolu_write", True, SECOND_PROMPT_AT + timedelta(seconds=11)),  # line 8
    ]


# FILE_PATH's backups in session_lines, by version: before the agent's first edit, and as the first turn left it.
SESSION_BACKUPS = {
    1: "SYNTHETIC-SHORTLIST\nSYNTHETIC-OLD\n",
    2: "SYNTHETIC-SHORTLIST\nSYNTHETIC-NEW\n",
}


def write_claude_session(
    eval_account: EvalAccount, lines: list[dict[str, object]] | None = None, backups: dict[int, str] | None = None
) -> None:
    """Write a Claude session, and FILE_PATH's file-history backups by version, where Claude Code would.

    By default, session_lines and SESSION_BACKUPS.
    """
    if lines is None:
        lines = session_lines()
    if backups is None:
        backups = SESSION_BACKUPS
    transcript = eval_account.claude_config_directory / "projects" / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    backups_folder = eval_account.claude_config_directory / "file-history" / CLAUDE_SESSION
    backups_folder.mkdir(parents=True)
    for version, text in backups.items():
        (backups_folder / f"{FILE_KEY}@v{version}").write_text(text)
    last_written_at = (SESSION_START + timedelta(minutes=3)).timestamp()
    os.utime(transcript, (last_written_at, last_written_at))


def run_a_work_block(
    eval_account: EvalAccount, lines: list[dict[str, object]] | None = None, backups: dict[int, str] | None = None
) -> None:
    """Start a work block, hold a Claude session in it, and stop it, which copies it and builds the timeline."""
    start = run_goodall(["start"], BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, lines, backups)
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


# The outcome columns of an edit with no later version to follow it into.
NOTHING_FOLLOWED = {
    "lines_surviving": None,
    "lines_reworked": None,
    "lines_restored": None,
    "survival": None,
    "rework": None,
    "restoration": None,
    "large_rework": None,
    "changed_later_by": None,
}

# The sufficiency columns of an edit with no later version: it cannot be analyzed.
NOT_ANALYZABLE = {"later_state_observed": 0, "analyzable": 0}

# SESSION_BACKUPS' two versions, as the before-states of session_lines' two edits. Each is 34 characters, two of
# them hyphens, and four words (synthetic, shortlist, synthetic, then old or new): three distinct, no function
# word, no digit, and too few for a 5-gram.
SHORTLIST_DOCUMENT = {
    "file_category": "everyday",
    "before_naturalness": 0.0,
    "before_numeric_fraction": 0.0,
    "before_vocabulary_richness": 0.75,
    "before_repetitiveness": 0.0,
    "before_structural_density": 2 / 34,
}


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
    assert document["rules_version"] == "5"
    counts = document["counts"]
    assert isinstance(counts, dict)
    # The sufficiency counts come after these; their own tests read them.
    first_counts = {}
    for name in list(counts)[:25]:
        first_counts[name] = counts[name]
    assert first_counts == {
        "delegated_edits": 2,
        "with_instruction": 2,
        "with_before_state": 2,
        "with_after_state": 1,
        "replay_matches": 1,
        "replay_differs": 0,
        "replay_not_replayable": 0,
        "replay_no_after_state": 1,
        "changed_outside_agent": 0,
        "with_later_versions": 0,
        "lines_basis_replay": 1,
        "lines_basis_replay_and_after_backup": 0,
        "lines_basis_backups_and_edit_input": 0,
        "lines_basis_not_measured": 1,
        "lines_written": 0,
        "lines_surviving": 0,
        "lines_reworked": 0,
        "lines_removed": 0,
        "lines_restored": 0,
        "large_rework": 0,
        "lines_reworked_in_large_rework": 0,
        "changed_later_by_outside_agent": 0,
        "changed_later_by_agent_after_human_prompt": 0,
        "changed_later_by_agent_unprompted": 0,
        "changed_later_by_unknown": 0,
    }
    # Neither edit has a later version, so neither is analyzable.
    assert (counts["edits_lacking_later_state"], counts["analyzable_edits"]) == (2, 0)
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
            "after_backup_version": 2,
            "after_state_found": 1,
            "replay_outcome": "matches",
            "replay_failure_reason": None,
            "difference_lines_added": 0,
            "difference_lines_removed": 0,
            "changed_outside_agent": 0,
            "edited_text_file_notices": 0,
            # No backup after the after-state, so nothing is said of what became of the edit.
            "lines_basis": "replay",
            "lines_written": 1,
            "lines_removed": 1,
            "later_versions_observed": 0,
            **NOTHING_FOLLOWED,
            **NOT_ANALYZABLE,
            **SHORTLIST_DOCUMENT,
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
            "after_backup_version": None,
            "after_state_found": 0,
            "replay_outcome": "no_after_state",
            "replay_failure_reason": None,
            "difference_lines_added": None,
            "difference_lines_removed": None,
            "changed_outside_agent": 0,
            "edited_text_file_notices": 0,
            "lines_basis": "not_measured",
            "lines_written": None,
            "lines_removed": None,
            "later_versions_observed": 0,
            **NOTHING_FOLLOWED,
            **NOT_ANALYZABLE,
            **SHORTLIST_DOCUMENT,
        },
    ]
    # The raw records, the timeline and the record repo are as they were.
    assert fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder) == log_directory_before


@pytest.mark.parametrize(
    ("first_prompt_change", "prompt_kind"),
    [
        ({"textNotTyped": True}, "relayed_prompt"),
        (
            {"message": {"role": "user", "content": "<pasted_content id='1'>SYNTHETIC</pasted_content> fix it"}},
            "wrapped_prompt",
        ),
    ],
)
def test_a_relayed_or_wrapped_prompt_is_an_edits_instruction(
    eval_account: EvalAccount, first_prompt_change: dict[str, object], prompt_kind: str
) -> None:
    # The attribution rules tell these apart from a typed prompt, but each
    # still reached the agent from the person, so an edit after it was
    # made on its instruction.
    lines = session_lines()
    lines[0] = {**lines[0], **first_prompt_change}
    run_a_work_block(eval_account, lines)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    output = Path(str(analyze.json_document()["output"]))
    first_edit = read_rows(output, "delegated_edits")[0]
    assert (first_edit["prompt_position"], first_edit["prompt_kind"], first_edit["instruction_found"]) == (
        1,
        prompt_kind,
        1,
    )


def test_the_document_fidelity_database_holds_no_text_a_person_or_a_website_wrote(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    database_bytes = Path(str(analyze.json_document()["output"])).read_bytes()
    for private_text in PRIVATE_TEXTS:
        assert private_text.encode("utf-8") not in database_bytes
    for private_text in PRIVATE_TEXTS:
        assert private_text not in analyze.everything_printed


# ---------------------------------------------------------------------------
# The replay check: each file's edits in a turn, applied to its before-state
# and compared with the backup Claude Code took after them.

REPLAY_COLUMNS = (
    "position",
    "before_backup_version",
    "after_backup_version",
    "after_state_found",
    "replay_outcome",
    "replay_failure_reason",
    "difference_lines_added",
    "difference_lines_removed",
    "changed_outside_agent",
    "edited_text_file_notices",
)


def analyze_replays(eval_account: EvalAccount) -> list[tuple[object, ...]]:
    """Run `goodall analyze document_fidelity --json` and return each edit's replay columns, in REPLAY_COLUMNS order."""
    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)
    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    rows = read_rows(Path(str(analyze.json_document()["output"])), "delegated_edits")
    replays = []
    for row in rows:
        replays.append(tuple(row[column] for column in REPLAY_COLUMNS))
    return replays


def one_turn_then_a_prompt(turn_lines: list[dict[str, object]]) -> list[dict[str, object]]:
    """A prompt, the turn's lines, and a second prompt whose snapshot names backup 2 of FILE_PATH, taken then."""
    return [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-1", SESSION_START, {}),
        *turn_lines,
        prompt_line("u-9", SECOND_PROMPT, SECOND_PROMPT_AT),
        snapshot_line("u-9", SECOND_PROMPT_AT, {2: SECOND_PROMPT_AT}),
    ]


def seconds_in(seconds: int) -> datetime:
    """A moment `seconds` after the session's first prompt."""
    return SESSION_START + timedelta(seconds=seconds)


def test_an_edit_that_alone_explains_the_next_backup_replays_as_matching(eval_account: EvalAccount) -> None:
    lines = one_turn_then_a_prompt(
        [
            edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-NEW", seconds_in(10)),
            tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
        ]
    )
    run_a_work_block(eval_account, lines, {1: "SYNTHETIC-OLD\n", 2: "SYNTHETIC-NEW\n"})
    log_directory_before = fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder)

    assert analyze_replays(eval_account) == [(3, 1, 2, 1, "matches", None, 0, 0, 0, 0)]
    # The replay read the transcript and the backups, and changed neither.
    assert fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder) == log_directory_before


def test_two_edits_of_one_file_in_one_turn_replay_in_order_from_the_backup_the_turn_began_with(
    eval_account: EvalAccount,
) -> None:
    # The second edit's old string exists only once the first edit has been applied.
    lines = one_turn_then_a_prompt(
        [
            edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-MIDDLE", seconds_in(10)),
            tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
            edit_line("a-5", "toolu_2", "SYNTHETIC-MIDDLE", "SYNTHETIC-NEW", seconds_in(20)),
            tool_result_line("u-6", "toolu_2", False, seconds_in(21)),
        ]
    )
    run_a_work_block(eval_account, lines, {1: "SYNTHETIC-OLD\n", 2: "SYNTHETIC-NEW\n"})

    assert analyze_replays(eval_account) == [
        (3, 1, 2, 1, "matches", None, 0, 0, 0, 0),
        (5, 1, 2, 1, "matches", None, 0, 0, 0, 0),
    ]


def test_a_change_the_person_made_between_backups_makes_the_replay_differ_and_is_outside_the_agent(
    eval_account: EvalAccount,
) -> None:
    lines = one_turn_then_a_prompt(
        [
            edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-NEW", seconds_in(10)),
            tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
        ]
    )
    # Before the next prompt, the person added a line in their editor.
    backups = {1: "SYNTHETIC-OLD\n", 2: "SYNTHETIC-NEW\nSYNTHETIC-PERSON-LINE\n"}
    run_a_work_block(eval_account, lines, backups)

    assert analyze_replays(eval_account) == [(3, 1, 2, 1, "differs", None, 1, 0, 1, 0)]


def test_an_edited_text_file_attachment_marks_the_edit_as_changed_outside_the_agent(eval_account: EvalAccount) -> None:
    # No later prompt, so no later backup: the attachment is the only sign of the change.
    lines = [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-1", SESSION_START, {}),
        edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-NEW", seconds_in(10)),
        tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
        edited_text_file_line("t-5", seconds_in(30)),
    ]
    run_a_work_block(eval_account, lines, {1: "SYNTHETIC-OLD\n"})

    assert analyze_replays(eval_account) == [(3, 1, None, 0, "no_after_state", None, None, None, 1, 1)]


def test_an_edit_whose_tool_reported_an_error_is_not_applied_in_the_replay(eval_account: EvalAccount) -> None:
    lines = one_turn_then_a_prompt(
        [
            edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-NEW", seconds_in(10)),
            tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
            # Its old string is not in the file, so Claude Code refused it and left the file as it was.
            edit_line("a-5", "toolu_2", "SYNTHETIC-ABSENT", "SYNTHETIC-OTHER", seconds_in(20)),
            tool_result_line("u-6", "toolu_2", True, seconds_in(21)),
        ]
    )
    run_a_work_block(eval_account, lines, {1: "SYNTHETIC-OLD\n", 2: "SYNTHETIC-NEW\n"})

    assert analyze_replays(eval_account) == [
        (3, 1, 2, 1, "matches", None, 0, 0, 0, 0),
        (5, 1, 2, 1, "matches", None, 0, 0, 0, 0),
    ]


def test_an_edit_with_no_later_backup_has_no_after_state(eval_account: EvalAccount) -> None:
    lines = [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-1", SESSION_START, {}),
        edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-NEW", seconds_in(10)),
        tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
    ]
    run_a_work_block(eval_account, lines, {1: "SYNTHETIC-OLD\n"})

    assert analyze_replays(eval_account) == [(3, 1, None, 0, "no_after_state", None, None, None, 0, 0)]


# ---------------------------------------------------------------------------
# What became of each edit: its lines followed through the file's later
# backups, the ones Claude Code took after the edit's after-state.

OUTCOME_COLUMNS = (
    "position",
    "lines_basis",
    "lines_written",
    "lines_removed",
    "later_versions_observed",
    "lines_surviving",
    "lines_reworked",
    "lines_restored",
    "survival",
    "rework",
    "restoration",
    "large_rework",
    "changed_later_by",
)

THIRD_PROMPT = "SYNTHETIC-PROMPT put the first domain back"
THIRD_PROMPT_AT = SESSION_START + timedelta(minutes=4)


def analyze_outcomes(eval_account: EvalAccount) -> tuple[dict[str, object], list[tuple[object, ...]]]:
    """Run `goodall analyze document_fidelity --json`; return its counts and each edit's OUTCOME_COLUMNS, in order."""
    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)
    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    document = analyze.json_document()
    rows = read_rows(Path(str(document["output"])), "delegated_edits")
    outcomes = []
    for row in rows:
        outcomes.append(tuple(row[column] for column in OUTCOME_COLUMNS))
    counts = document["counts"]
    assert isinstance(counts, dict)
    return counts, outcomes


def prompt_and_backup(uuid: str, text: str, at: datetime, version: int) -> list[dict[str, object]]:
    """A prompt, and the snapshot after it naming FILE_PATH's backup `version`, taken as the prompt was sent."""
    return [prompt_line(uuid, text, at), snapshot_line(uuid, at, {version: at})]


def one_edit_then_two_backups(old_string: str, new_string: str) -> list[dict[str, object]]:
    """The agent edits FILE_PATH after the first prompt; the second and third prompts find backups 2 and 3."""
    return [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),  # line 1
        snapshot_line("u-1", SESSION_START, {}),  # line 2
        edit_line("a-3", "toolu_1", old_string, new_string, seconds_in(10)),  # line 3
        tool_result_line("u-4", "toolu_1", False, seconds_in(11)),  # line 4
        *prompt_and_backup("u-5", SECOND_PROMPT, SECOND_PROMPT_AT, 2),  # lines 5 and 6
        *prompt_and_backup("u-7", THIRD_PROMPT, THIRD_PROMPT_AT, 3),  # lines 7 and 8
    ]


def test_an_edit_kept_untouched_in_a_later_version_fully_survives(eval_account: EvalAccount) -> None:
    lines = one_edit_then_two_backups("SYNTHETIC-OLD", "SYNTHETIC-NEW")
    backups = {
        1: "SYNTHETIC-TITLE\nSYNTHETIC-OLD\n",
        2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW\n",
        # The person added a line of their own. Their editor also left trailing
        # spaces and a Windows line ending on the agent's line, which is not rework.
        3: "SYNTHETIC-TITLE\nSYNTHETIC-NEW  \r\nSYNTHETIC-PERSON-LINE\n",
    }
    run_a_work_block(eval_account, lines, backups)
    log_directory_before = fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder)

    counts, outcomes = analyze_outcomes(eval_account)

    assert outcomes == [(3, "replay", 1, 1, 1, 1, 0, 0, 1.0, 0.0, 0.0, 0, None)]
    assert counts["with_later_versions"] == 1
    assert (counts["lines_written"], counts["lines_surviving"], counts["lines_reworked"]) == (1, 1, 0)
    # Following the edit read the backups and changed none of them.
    assert fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder) == log_directory_before


def test_an_edit_whose_lines_a_person_later_rewrote_is_reworked_outside_the_agent(eval_account: EvalAccount) -> None:
    lines = one_edit_then_two_backups("SYNTHETIC-OLD", "SYNTHETIC-NEW")
    # Between the second and third prompts the person rewrote the agent's line;
    # the agent made no edit of the file in between.
    backups = {
        1: "SYNTHETIC-TITLE\nSYNTHETIC-OLD\n",
        2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW\n",
        3: "SYNTHETIC-TITLE\nSYNTHETIC-PERSON-REWRITE\n",
    }
    run_a_work_block(eval_account, lines, backups)

    counts, outcomes = analyze_outcomes(eval_account)

    assert outcomes == [(3, "replay", 1, 1, 1, 0, 1, 0, 0.0, 1.0, 0.0, 1, "outside_agent")]
    assert counts["changed_later_by_outside_agent"] == 1


def test_an_edit_a_later_prompted_agent_edit_partly_reverted_is_partly_restored(eval_account: EvalAccount) -> None:
    lines = [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-1", SESSION_START, {}),
        edit_line(  # line 3
            "a-3",
            "toolu_1",
            "SYNTHETIC-OLD-A\nSYNTHETIC-OLD-B",
            "SYNTHETIC-NEW-A\nSYNTHETIC-NEW-B",
            seconds_in(10),
        ),
        tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
        *prompt_and_backup("u-5", SECOND_PROMPT, SECOND_PROMPT_AT, 2),
        # The person asked for the first line back, and the agent put it back.
        edit_line("a-7", "toolu_2", "SYNTHETIC-NEW-A", "SYNTHETIC-OLD-A", SECOND_PROMPT_AT + timedelta(seconds=10)),
        tool_result_line("u-8", "toolu_2", False, SECOND_PROMPT_AT + timedelta(seconds=11)),
        *prompt_and_backup("u-9", THIRD_PROMPT, THIRD_PROMPT_AT, 3),
    ]
    backups = {
        1: "SYNTHETIC-TITLE\nSYNTHETIC-OLD-A\nSYNTHETIC-OLD-B\n",
        2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW-A\nSYNTHETIC-NEW-B\n",
        3: "SYNTHETIC-TITLE\nSYNTHETIC-OLD-A\nSYNTHETIC-NEW-B\n",
    }
    run_a_work_block(eval_account, lines, backups)

    counts, outcomes = analyze_outcomes(eval_account)

    assert outcomes == [
        (3, "replay", 2, 2, 1, 1, 1, 1, 0.5, 0.5, 0.5, 1, "agent_after_human_prompt"),
        # The reverting edit has no backup after its own, so nothing is said of it.
        (7, "replay", 1, 1, 0, None, None, None, None, None, None, None, None),
    ]
    assert (counts["lines_removed"], counts["lines_restored"]) == (2, 1)
    assert counts["changed_later_by_agent_after_human_prompt"] == 1


def test_rework_above_a_tenth_of_an_edits_lines_is_large_and_the_counts_say_how_much_rework_was_large(
    eval_account: EvalAccount,
) -> None:
    ten_lines = "".join(f"SYNTHETIC-A{number}\n" for number in range(10))
    twenty_lines = "".join(f"SYNTHETIC-B{number}\n" for number in range(20))
    lines = [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-1", SESSION_START, {}),
        edit_line("a-3", "toolu_1", "SYNTHETIC-OLD-A\n", ten_lines, seconds_in(10)),  # line 3
        tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
        edit_line("a-5", "toolu_2", "SYNTHETIC-OLD-B\n", twenty_lines, seconds_in(20)),  # line 5
        tool_result_line("u-6", "toolu_2", False, seconds_in(21)),
        *prompt_and_backup("u-7", SECOND_PROMPT, SECOND_PROMPT_AT, 2),
        *prompt_and_backup("u-9", THIRD_PROMPT, THIRD_PROMPT_AT, 3),
    ]
    # The person rewrote two of the first edit's ten lines (20%) and one of the second's twenty (5%).
    reworked_ten = ten_lines.replace("SYNTHETIC-A0\nSYNTHETIC-A1\n", "SYNTHETIC-P0\nSYNTHETIC-P1\n")
    reworked_twenty = twenty_lines.replace("SYNTHETIC-B0\n", "SYNTHETIC-P2\n")
    backups = {
        1: "SYNTHETIC-OLD-A\nSYNTHETIC-OLD-B\n",
        2: ten_lines + twenty_lines,
        3: reworked_ten + reworked_twenty,
    }
    run_a_work_block(eval_account, lines, backups)

    counts, outcomes = analyze_outcomes(eval_account)

    assert outcomes == [
        (3, "replay", 10, 1, 1, 8, 2, 0, 0.8, 0.2, 0.0, 1, "outside_agent"),
        (5, "replay", 20, 1, 1, 19, 1, 0, 0.95, 0.05, 0.0, 0, "outside_agent"),
    ]
    assert counts["large_rework"] == 1
    assert (counts["lines_reworked"], counts["lines_reworked_in_large_rework"]) == (3, 2)


def test_an_edit_with_no_later_versions_reports_nothing_about_survival_rather_than_full_survival(
    eval_account: EvalAccount,
) -> None:
    lines = one_turn_then_a_prompt(
        [
            edit_line("a-3", "toolu_1", "SYNTHETIC-OLD", "SYNTHETIC-NEW", seconds_in(10)),
            tool_result_line("u-4", "toolu_1", False, seconds_in(11)),
        ]
    )
    run_a_work_block(eval_account, lines, {1: "SYNTHETIC-OLD\n", 2: "SYNTHETIC-NEW\n"})

    counts, outcomes = analyze_outcomes(eval_account)

    assert outcomes == [(3, "replay", 1, 1, 0, None, None, None, None, None, None, None, None)]
    assert counts["with_later_versions"] == 0
    assert counts["lines_written"] == 0


def test_when_the_replay_differs_only_the_agents_lines_that_reached_the_after_backup_are_followed(
    eval_account: EvalAccount,
) -> None:
    lines = one_edit_then_two_backups("SYNTHETIC-OLD", "SYNTHETIC-NEW-1\nSYNTHETIC-NEW-2")
    backups = {
        1: "SYNTHETIC-TITLE\nSYNTHETIC-OLD\n",
        # Before the next prompt the person rewrote the agent's second line, so
        # it never reached a backup as the agent wrote it.
        2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW-1\nSYNTHETIC-PERSON\n",
        3: "SYNTHETIC-TITLE\nSYNTHETIC-NEW-1\nSYNTHETIC-PERSON\nSYNTHETIC-MORE\n",
    }
    run_a_work_block(eval_account, lines, backups)

    counts, outcomes = analyze_outcomes(eval_account)

    assert outcomes == [(3, "replay_and_after_backup", 1, 1, 1, 1, 0, 0, 1.0, 0.0, 0.0, 0, None)]
    assert counts["lines_basis_replay_and_after_backup"] == 1


def test_an_edit_that_cannot_be_replayed_is_measured_from_its_backups_and_its_own_input(
    eval_account: EvalAccount,
) -> None:
    lines = one_edit_then_two_backups("SYNTHETIC-OLD", "SYNTHETIC-NEW")
    backups = {
        # The person changed DRAFT to OLD after the backup and before the agent's
        # edit, so the edit's old string is not in the before-state.
        1: "SYNTHETIC-TITLE\nSYNTHETIC-DRAFT\n",
        2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW\n",
        3: "SYNTHETIC-TITLE\nSYNTHETIC-NEW\nSYNTHETIC-MORE\n",
    }
    run_a_work_block(eval_account, lines, backups)

    counts, outcomes = analyze_outcomes(eval_account)

    # DRAFT was removed between the backups, but the edit's input never named it.
    assert outcomes == [(3, "backups_and_edit_input", 1, 0, 1, 1, 0, 0, 1.0, 0.0, None, 0, None)]
    assert counts["lines_basis_backups_and_edit_input"] == 1


# ---------------------------------------------------------------------------
# The sufficiency report: how much of the agent's delegation the layer can tie
# to an outcome, and how much it cannot. Most of a research-heavy work block
# is web research, shell commands and subagents, which no edit stands for.


def tool_result_after(uuid: str, tool_use_id: str, at: datetime) -> dict[str, object]:
    """A successful result, one second after its call."""
    return tool_result_line(uuid, tool_use_id, False, at + timedelta(seconds=1))


def mixed_session_lines() -> list[dict[str, object]]:
    """Research, a shell command, a subagent, a read and one edit; the person later reverts one of the edit's lines.

    One web search comes before the work block began, so it is outside every work block.
    """
    before_the_block = BLOCK_START - timedelta(minutes=2)
    return [
        tool_call_line("a-1", "toolu_early", "WebSearch", {"query": "SYNTHETIC-QUERY"}, before_the_block),
        tool_result_after("u-2", "toolu_early", before_the_block),
        prompt_line("u-3", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-3", SESSION_START, {}),
        tool_call_line("a-5", "toolu_search", "WebSearch", {"query": "SYNTHETIC-QUERY"}, seconds_in(2)),
        tool_result_after("u-6", "toolu_search", seconds_in(2)),
        tool_call_line("a-7", "toolu_fetch", "WebFetch", {"url": "https://example.org/SYNTHETIC"}, seconds_in(4)),
        tool_result_after("u-8", "toolu_fetch", seconds_in(4)),
        tool_call_line("a-9", "toolu_bash", "Bash", {"command": "SYNTHETIC-COMMAND"}, seconds_in(6)),
        tool_result_after("u-10", "toolu_bash", seconds_in(6)),
        tool_call_line("a-11", "toolu_agent", "Agent", {"prompt": "SYNTHETIC-TASK"}, seconds_in(8)),
        tool_result_after("u-12", "toolu_agent", seconds_in(8)),
        tool_call_line("a-13", "toolu_read", "Read", {"file_path": FILE_PATH}, seconds_in(10)),
        tool_result_after("u-14", "toolu_read", seconds_in(10)),
        edit_line(
            "a-15", "toolu_edit", "SYNTHETIC-OLD-A\nSYNTHETIC-OLD-B", "SYNTHETIC-NEW-A\nSYNTHETIC-NEW-B", seconds_in(12)
        ),
        tool_result_after("u-16", "toolu_edit", seconds_in(12)),
        *prompt_and_backup("u-17", SECOND_PROMPT, SECOND_PROMPT_AT, 2),
        *prompt_and_backup("u-19", THIRD_PROMPT, THIRD_PROMPT_AT, 3),
    ]


# The person put back the first line the agent replaced, in their editor.
MIXED_SESSION_BACKUPS = {
    1: "SYNTHETIC-TITLE\nSYNTHETIC-OLD-A\nSYNTHETIC-OLD-B\n",
    2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW-A\nSYNTHETIC-NEW-B\n",
    3: "SYNTHETIC-TITLE\nSYNTHETIC-OLD-A\nSYNTHETIC-NEW-B\n",
}


def printed_words(run: GoodallRun) -> str:
    """Standard output with its wrapping undone, so a sentence can be looked for whole."""
    return " ".join(run.standard_output.split())


def test_the_sufficiency_counts_say_how_much_delegation_is_tied_to_an_outcome_in_a_mixed_session(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account, mixed_session_lines(), MIXED_SESSION_BACKUPS)
    log_directory_before = fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    document = analyze.json_document()
    counts = document["counts"]
    assert isinstance(counts, dict)
    expected = {
        "delegated_edits": 1,
        "edits_lacking_instruction": 0,
        "edits_lacking_before_state": 0,
        "edits_lacking_after_state": 0,
        "edits_lacking_measured_lines": 0,
        "edits_lacking_later_state": 0,
        "analyzable_edits": 1,
        "analyzable_lines_written": 2,
        "analyzable_lines_surviving": 1,
        "analyzable_lines_reworked": 1,
        "analyzable_lines_removed": 2,
        "analyzable_lines_restored": 1,
        "ai_tool_calls": 7,
        "ai_tool_calls_file_edit": 1,
        "ai_tool_calls_file_read": 1,
        "ai_tool_calls_shell": 1,
        "ai_tool_calls_web_research": 3,
        "ai_tool_calls_subagent": 1,
        "ai_tool_calls_other": 0,
        "tool_group_tied_to_an_outcome_file_edit": 1,
        "tool_group_tied_to_an_outcome_file_read": 0,
        "tool_group_tied_to_an_outcome_shell": 0,
        "tool_group_tied_to_an_outcome_web_research": 0,
        "tool_group_tied_to_an_outcome_subagent": 0,
        "tool_group_tied_to_an_outcome_other": 0,
        "ai_tool_calls_tied_to_an_outcome": 1,
        "ai_tool_calls_not_tied_to_an_outcome": 6,
        "ai_tool_calls_in_subagents": 0,
        "ai_tool_calls_outside_work_blocks": 1,
        "delegated_edits_outside_work_blocks": 0,
        "bash_calls": 1,
        "changed_later_by_outside_agent": 1,
        "edits_with_edited_text_file_notices": 0,
        "timeline_entries_from_activitywatch": 0,
        "timeline_entries_from_record_repo": 0,
        "work_blocks": 1,
    }
    for name, value in expected.items():
        assert (name, counts.get(name)) == (name, value)
    assert counts["timeline_entries_from_claude"] > 0
    # The same counts are in the database, one row per measure, and nothing else is.
    rows = read_rows(Path(str(document["output"])), "sufficiency")
    stored = {}
    for row in rows:
        assert set(row) == {"id", "name", "value"}
        stored[row["name"]] = row["value"]
    assert stored == counts
    assert fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder) == log_directory_before


def test_goodall_analyze_document_fidelity_prints_a_headline_built_from_the_counts(eval_account: EvalAccount) -> None:
    run_a_work_block(eval_account, mixed_session_lines(), MIXED_SESSION_BACKUPS)

    analyze = run_goodall(["analyze", "document_fidelity"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    printed = printed_words(analyze)
    assert (
        "1 delegated edit; 100% analyzable; of those, 50% of agent-written lines survived, 50% were reworked, "
        "50% of removed lines were restored." in printed
    )
    assert (
        "6 other delegation events (3 web research, 1 shell, 1 subagent, 1 file read) are not tied to an outcome "
        "by this layer." in printed
    )
    assert "1 Bash call" in printed
    assert "1 agent tool call was outside every work block" in printed
    assert "rules version 5" in printed
    for private_text in PRIVATE_TEXTS:
        assert private_text not in analyze.everything_printed


def test_with_no_delegated_edits_the_headline_says_so_and_reports_the_other_delegation(
    eval_account: EvalAccount,
) -> None:
    lines = [
        prompt_line("u-1", FIRST_PROMPT, SESSION_START),
        snapshot_line("u-1", SESSION_START, {}),
        tool_call_line("a-3", "toolu_search", "WebSearch", {"query": "SYNTHETIC-QUERY"}, seconds_in(2)),
        tool_result_after("u-4", "toolu_search", seconds_in(2)),
        tool_call_line("a-5", "toolu_fetch", "WebFetch", {"url": "https://example.org/SYNTHETIC"}, seconds_in(4)),
        tool_result_after("u-6", "toolu_fetch", seconds_in(4)),
        tool_call_line("a-7", "toolu_bash", "Bash", {"command": "SYNTHETIC-COMMAND"}, seconds_in(6)),
        tool_result_after("u-8", "toolu_bash", seconds_in(6)),
    ]
    run_a_work_block(eval_account, lines, {})

    analyze = run_goodall(["analyze", "document_fidelity"], ANALYZED_AT)
    as_json = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    printed = printed_words(analyze)
    assert "No delegated edits" in printed
    assert "not measurable" in printed
    assert "0%" not in printed
    assert "3 other delegation events (2 web research, 1 shell) are not tied to an outcome by this layer." in printed
    counts = as_json.json_document()["counts"]
    assert isinstance(counts, dict)
    assert (counts["delegated_edits"], counts["analyzable_edits"], counts["analyzable_lines_written"]) == (0, 0, 0)
    assert (counts["ai_tool_calls_web_research"], counts["ai_tool_calls_shell"]) == (2, 1)


def test_an_edit_missing_its_before_state_is_not_analyzable_and_its_shares_are_not_measurable(
    eval_account: EvalAccount,
) -> None:
    lines = one_edit_then_two_backups("SYNTHETIC-OLD", "SYNTHETIC-NEW")
    # Claude Code's first backup of the file is missing from the copy.
    backups = {2: "SYNTHETIC-TITLE\nSYNTHETIC-NEW\n", 3: "SYNTHETIC-TITLE\nSYNTHETIC-NEW\nSYNTHETIC-MORE\n"}
    run_a_work_block(eval_account, lines, backups)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)
    printed = printed_words(run_goodall(["analyze", "document_fidelity"], ANALYZED_AT))

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    document = analyze.json_document()
    counts = document["counts"]
    assert isinstance(counts, dict)
    assert counts["edits_lacking_before_state"] == 1
    assert counts["edits_lacking_measured_lines"] == 1
    assert counts["edits_lacking_instruction"] == 0
    assert counts["edits_lacking_later_state"] == 0
    assert counts["analyzable_edits"] == 0
    [row] = read_rows(Path(str(document["output"])), "delegated_edits")
    sufficiency_columns = ("instruction_found", "before_state_found", "after_state_found", "later_state_observed")
    assert tuple(row[column] for column in sufficiency_columns) == (1, 0, 1, 1)
    assert row["analyzable"] == 0
    assert (
        "1 delegated edit; 0% analyzable; of those, survival of agent-written lines is not measurable, rework is "
        "not measurable, restoration of removed lines is not measurable." in printed
    )
    # With no before-state there is nothing to describe, but the file's name still gives its category.
    for column in CHARACTERISTIC_COLUMNS:
        assert (column, row[column]) == (column, None)
    assert row["file_category"] == "everyday"


# ---------------------------------------------------------------------------
# The before-state's characteristics, as DELEGATE-52 describes a document, and
# the edited file's category, so outcomes can be read by kind of document.

CHARACTERISTIC_COLUMNS = (
    "before_naturalness",
    "before_numeric_fraction",
    "before_vocabulary_richness",
    "before_repetitiveness",
    "before_structural_density",
)


def test_each_edit_with_a_before_state_records_its_characteristics_and_the_files_category(
    eval_account: EvalAccount,
) -> None:
    run_a_work_block(eval_account, mixed_session_lines(), MIXED_SESSION_BACKUPS)

    analyze = run_goodall(["analyze", "document_fidelity", "--json"], ANALYZED_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    [row] = read_rows(Path(str(analyze.json_document()["output"])), "delegated_edits")
    # The before-state, "SYNTHETIC-TITLE\nSYNTHETIC-OLD-A\nSYNTHETIC-OLD-B\n", is 48 characters. Its eight
    # words are synthetic, title, synthetic, old, a, synthetic, old, b: five distinct, one ("a") a function
    # word, and their four 5-grams all differ. Five characters are hyphens; none is a digit.
    assert row["before_naturalness"] == pytest.approx((1 / 8) / 0.45)
    assert row["before_numeric_fraction"] == 0.0
    assert row["before_vocabulary_richness"] == pytest.approx(5 / 8)
    assert row["before_repetitiveness"] == 0.0
    assert row["before_structural_density"] == pytest.approx(5 / 48)
    # shortlist.md: Markdown is in DELEGATE-52's everyday category. Only the category is kept, never the name.
    assert row["file_category"] == "everyday"

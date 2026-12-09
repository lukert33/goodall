"""Unit tests for the document_fidelity layer's delegated_edits module: finding and joining delegated edits.

Most tests write synthetic transcripts and file-history backups where
goodall.capture.claude_family copies them in the log directory, build the timeline
from them with goodall.attribution.timeline, run the layer's build function, and read
its `delegated_edits` table. The rest test one rule's function directly.
Every record here is synthetic.
"""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

import pytest

from goodall.analysis.analysis_layers import document_fidelity
from goodall.analysis.analysis_layers.document_fidelity import delegated_edits
from goodall.analysis.analysis_layers.document_fidelity.delegated_edits import NamedBackup, NoticedChange
from goodall.analysis.analysis_layers.layer import LayerInputs
from goodall.attribution import timeline

PROJECT_FOLDER_NAME = "-Users-ada-work"
CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
OTHER_CLAUDE_SESSION = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
CONFIG_COPY_FOLDER_NAME = "-Users-ada--claude"
FILE_PATH = "/Users/ada/work/SYNTHETIC-PATH/notes.md"
FILE_KEY = hashlib.sha256(FILE_PATH.encode("utf-8")).hexdigest()[:16]
STARTED_AT = datetime(2026, 11, 16, 9, 35, tzinfo=UTC)


def at(seconds: int) -> str:
    """A time `seconds` after STARTED_AT, as the Claude family writes it."""
    moment = STARTED_AT + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def typed_prompt(seconds: int, uuid: str = "u-prompt") -> dict[str, object]:
    return {
        "type": "user",
        "uuid": uuid,
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": "SYNTHETIC-PROMPT"},
        "timestamp": at(seconds),
    }


def sdk_prompt(seconds: int) -> dict[str, object]:
    return {
        "type": "user",
        "uuid": "u-sdk",
        "turnOrigin": "sdk",
        "message": {"role": "user", "content": "SYNTHETIC-PROMPT"},
        "timestamp": at(seconds),
    }


def tool_call(seconds: int, tool_use_id: str, name: str, tool_input: dict[str, object]) -> dict[str, object]:
    return {
        "type": "assistant",
        "uuid": f"a-{tool_use_id}",
        "message": {
            "role": "assistant",
            "model": "example-model",
            "content": [{"type": "tool_use", "id": tool_use_id, "name": name, "input": tool_input}],
        },
        "timestamp": at(seconds),
    }


def edit(seconds: int, tool_use_id: str, file_path: str = FILE_PATH) -> dict[str, object]:
    return tool_call(seconds, tool_use_id, "Edit", {"file_path": file_path, "old_string": "a", "new_string": "b"})


def tool_result(
    seconds: int, tool_use_id: str, is_error: bool = False, more: dict[str, object] | None = None
) -> dict[str, object]:
    return {
        "type": "user",
        "uuid": f"u-{tool_use_id}",
        "message": {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": tool_use_id, "content": "SYNTHETIC", "is_error": is_error}
            ],
        },
        "timestamp": at(seconds),
        **(more or {}),
    }


def edited_text_file(seconds: int, file_path: str = FILE_PATH) -> dict[str, object]:
    """The attachment Claude Code writes when it notices a file changed outside the agent."""
    return {
        "type": "attachment",
        "uuid": f"t-{seconds}",
        "attachment": {"type": "edited_text_file", "filename": file_path, "snippet": "SYNTHETIC"},
        "timestamp": at(seconds),
    }


def snapshot(backups: dict[str, tuple[str | None, int, int]]) -> dict[str, object]:
    """A file-history snapshot line: each file's backup as (backupFileName, version, seconds after STARTED_AT)."""
    tracked: dict[str, object] = {}
    for file_name, (backup_file_name, version, seconds) in backups.items():
        tracked[file_name] = {"backupFileName": backup_file_name, "version": version, "backupTime": at(seconds)}
    return {
        "type": "file-history-snapshot",
        "messageId": "u-prompt",
        "isSnapshotUpdate": False,
        "snapshot": {"messageId": "u-prompt", "trackedFileBackups": tracked, "timestamp": at(0)},
    }


@pytest.fixture
def log_directory(tmp_path: Path) -> Path:
    folder = tmp_path / "logs"
    (folder / "transcripts" / PROJECT_FOLDER_NAME).mkdir(parents=True)
    return folder


def write_transcript(log_directory: Path, lines: list[dict[str, object]], relative_path: str | None = None) -> Path:
    """Write a transcript where goodall copies a Claude session's: by default, CLAUDE_SESSION's own."""
    if relative_path is None:
        relative_path = f"{CLAUDE_SESSION}.jsonl"
    transcript = log_directory / "transcripts" / PROJECT_FOLDER_NAME / relative_path
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return transcript


def write_backup(log_directory: Path, version: int, claude_session: str = CLAUDE_SESSION) -> None:
    """Write a file-history backup of FILE_PATH where goodall copies Claude Code's."""
    backups = log_directory / "claude-config" / CONFIG_COPY_FOLDER_NAME / "file-history" / claude_session
    backups.mkdir(parents=True, exist_ok=True)
    (backups / f"{FILE_KEY}@v{version}").write_text(f"SYNTHETIC version {version}\n")


def analyze(log_directory: Path, tmp_path: Path) -> tuple[dict[str, int], list[dict[str, object]]]:
    """Build the timeline from the log directory, run the layer over it, and return its counts and rows."""
    record_repo = tmp_path / "records"
    record_repo.mkdir(exist_ok=True)
    built = timeline.build_timeline(log_directory, record_repo, STARTED_AT + timedelta(hours=1))
    assert built.built, built.problems
    output_file = tmp_path / "document_fidelity.sqlite3"
    output_file.unlink(missing_ok=True)
    counts = document_fidelity.build(LayerInputs(built.timeline_file, {}, log_directory, record_repo, output_file))
    connection = sqlite3.connect(output_file)
    connection.row_factory = sqlite3.Row
    try:
        rows = [dict(row) for row in connection.execute("SELECT * FROM delegated_edits ORDER BY id")]
    finally:
        connection.close()
    return counts, rows


# ---------------------------------------------------------------------------
# Which tool calls are delegated edits


def test_only_the_agents_edit_write_multiedit_and_notebookedit_calls_are_delegated_edits(
    log_directory: Path, tmp_path: Path
) -> None:
    write_transcript(
        log_directory,
        [
            typed_prompt(0),
            tool_call(1, "toolu_read", "Read", {"file_path": FILE_PATH}),
            tool_call(2, "toolu_bash", "Bash", {"command": "echo SYNTHETIC > notes.md"}),
            edit(3, "toolu_edit"),
            tool_call(4, "toolu_multi", "MultiEdit", {"file_path": FILE_PATH, "edits": []}),
            tool_call(5, "toolu_write", "Write", {"file_path": FILE_PATH, "content": "SYNTHETIC"}),
            tool_call(6, "toolu_notebook", "NotebookEdit", {"notebook_path": FILE_PATH, "new_source": "SYNTHETIC"}),
        ],
    )

    counts, rows = analyze(log_directory, tmp_path)

    assert [row["tool_name"] for row in rows] == ["Edit", "MultiEdit", "Write", "NotebookEdit"]
    assert [row["position"] for row in rows] == [4, 5, 6, 7]
    assert {row["file_key"] for row in rows} == {FILE_KEY}
    assert counts["delegated_edits"] == 4


# ---------------------------------------------------------------------------
# (a) The instruction


def test_the_instruction_is_the_last_prompt_the_person_typed_before_the_edit_in_its_own_transcript(
    log_directory: Path, tmp_path: Path
) -> None:
    write_transcript(
        log_directory,
        [typed_prompt(0, "u-1"), typed_prompt(10, "u-2"), edit(20, "toolu_1"), typed_prompt(30, "u-3")],
    )
    write_transcript(log_directory, [typed_prompt(15, "u-other")], f"{OTHER_CLAUDE_SESSION}.jsonl")

    counts, rows = analyze(log_directory, tmp_path)

    assert [(row["prompt_position"], row["prompt_kind"], row["instruction_found"]) for row in rows] == [
        (2, "typed_prompt", 1)
    ]
    assert rows[0]["prompt_path"] == f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl"
    assert counts["with_instruction"] == 1


def test_an_edit_with_no_prompt_from_the_person_before_it_has_no_instruction(
    log_directory: Path, tmp_path: Path
) -> None:
    # A prompt a program sent through the SDK has no actor in the timeline, so it is not the person's instruction.
    write_transcript(log_directory, [sdk_prompt(0), edit(10, "toolu_1")])

    counts, rows = analyze(log_directory, tmp_path)

    assert rows[0]["instruction_found"] == 0
    for column in ("prompt_kept_in", "prompt_path", "prompt_position", "prompt_content_block", "prompt_kind"):
        assert rows[0][column] is None
    assert counts["with_instruction"] == 0


# ---------------------------------------------------------------------------
# (b) The tool result


def test_the_result_is_the_tool_result_that_names_the_edits_tool_use_id_and_says_whether_it_was_an_error(
    log_directory: Path, tmp_path: Path
) -> None:
    write_transcript(
        log_directory,
        [
            typed_prompt(0),
            edit(1, "toolu_1"),
            edit(2, "toolu_2"),
            tool_result(3, "toolu_2", is_error=True),
            tool_result(4, "toolu_1"),
        ],
    )

    _, rows = analyze(log_directory, tmp_path)

    assert [(row["result_position"], row["result_content_block"], row["result_kind"]) for row in rows] == [
        (5, 0, "tool_result"),
        (4, 0, "tool_result"),
    ]
    assert [row["result_outcome"] for row in rows] == ["ok", "error"]


def test_a_result_that_carries_the_persons_approval_points_at_the_approval(log_directory: Path, tmp_path: Path) -> None:
    approval: dict[str, object] = {
        "permissionDecision": {"decision": "accept", "source": "user_temporary", "grantScope": "once"}
    }
    write_transcript(log_directory, [typed_prompt(0), edit(1, "toolu_1"), tool_result(2, "toolu_1", more=approval)])

    _, rows = analyze(log_directory, tmp_path)

    assert (rows[0]["result_position"], rows[0]["result_content_block"], rows[0]["result_kind"]) == (
        3,
        None,
        "tool_call_approval_once",
    )
    assert rows[0]["result_outcome"] == "ok"


def test_an_edit_whose_result_never_came_has_no_result(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(log_directory, [typed_prompt(0), edit(1, "toolu_1")])

    _, rows = analyze(log_directory, tmp_path)

    assert rows[0]["result_outcome"] == "no_result"
    for column in ("result_kept_in", "result_path", "result_position", "result_content_block", "result_kind"):
        assert rows[0][column] is None


# ---------------------------------------------------------------------------
# (c) The before-state


def test_the_before_state_is_the_latest_backup_named_at_or_before_the_edit(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(
        log_directory,
        [
            typed_prompt(0),
            snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 0)}),
            edit(10, "toolu_1"),
            typed_prompt(20),
            snapshot({"notes.md": (f"{FILE_KEY}@v3", 3, 20)}),
            edit(20, "toolu_2"),
        ],
    )
    for version in (1, 2, 3):
        write_backup(log_directory, version)

    counts, rows = analyze(log_directory, tmp_path)

    assert [(row["before_backup_version"], row["before_state_found"]) for row in rows] == [(2, 1), (3, 1)]
    assert counts["with_before_state"] == 2


def test_with_no_backup_named_yet_the_before_state_is_the_first_backup_claude_code_took_at_the_first_edit(
    log_directory: Path, tmp_path: Path
) -> None:
    write_transcript(
        log_directory,
        [
            typed_prompt(0),
            edit(10, "toolu_1"),
            edit(11, "toolu_2"),
            typed_prompt(20),
            snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 20)}),
        ],
    )
    write_backup(log_directory, 1)
    write_backup(log_directory, 2)

    _, rows = analyze(log_directory, tmp_path)

    assert [(row["before_backup_version"], row["before_state_found"]) for row in rows] == [(1, 1), (1, 1)]


def test_a_file_the_agent_created_has_no_before_state(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(
        log_directory,
        [typed_prompt(0), tool_call(1, "toolu_1", "Write", {"file_path": FILE_PATH, "content": "SYNTHETIC"})],
    )

    counts, rows = analyze(log_directory, tmp_path)

    assert (rows[0]["file_key"], rows[0]["before_backup_version"], rows[0]["before_state_found"]) == (
        FILE_KEY,
        None,
        0,
    )
    assert counts["with_before_state"] == 0


def test_a_backup_named_in_a_snapshot_but_not_copied_keeps_its_version_and_is_not_found(
    log_directory: Path, tmp_path: Path
) -> None:
    write_transcript(
        log_directory, [typed_prompt(0), snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 0)}), edit(10, "toolu_1")]
    )
    write_backup(log_directory, 1)

    _, rows = analyze(log_directory, tmp_path)

    assert (rows[0]["before_backup_version"], rows[0]["before_state_found"]) == (2, 0)


def test_a_subagents_edit_reads_the_backups_its_claude_session_names(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(
        log_directory, [typed_prompt(0), snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 0)}), edit(5, "toolu_1")]
    )
    write_transcript(
        log_directory,
        [edit(10, "toolu_sub"), tool_result(11, "toolu_sub")],
        f"{CLAUDE_SESSION}/subagents/agent-example.jsonl",
    )
    write_backup(log_directory, 2)

    _, rows = analyze(log_directory, tmp_path)

    subagent_rows = [row for row in rows if "subagents" in str(row["path"])]
    assert len(subagent_rows) == 1
    assert (subagent_rows[0]["before_backup_version"], subagent_rows[0]["before_state_found"]) == (2, 1)
    assert (subagent_rows[0]["result_position"], subagent_rows[0]["result_outcome"]) == (2, "ok")


# ---------------------------------------------------------------------------
# One rule at a time


def test_a_files_key_is_the_first_16_hex_digits_of_the_sha256_of_its_path_as_claude_code_names_its_backups() -> None:
    assert delegated_edits.file_key_for("/Users/ada/notes.md") == "c7894c93aabd48fe"


def test_choose_before_backup_takes_the_latest_backup_of_that_file_at_or_before_the_edit() -> None:
    def moment(seconds: int) -> datetime:
        return STARTED_AT + timedelta(seconds=seconds)

    named = [
        NamedBackup(FILE_KEY, 2, moment(10)),
        NamedBackup(FILE_KEY, 3, moment(20)),
        NamedBackup("0123456789abcdef", 5, moment(15)),
    ]

    assert delegated_edits.choose_before_backup(named, FILE_KEY, moment(15), first_backup_kept=True) == 2
    assert delegated_edits.choose_before_backup(named, FILE_KEY, moment(20), first_backup_kept=True) == 3
    assert delegated_edits.choose_before_backup(named, FILE_KEY, moment(5), first_backup_kept=True) == 1
    assert delegated_edits.choose_before_backup(named, FILE_KEY, moment(5), first_backup_kept=False) is None


def test_reading_a_transcript_counts_lines_as_the_timeline_does_and_skips_what_it_cannot_read(tmp_path: Path) -> None:
    transcript = tmp_path / "transcript.jsonl"
    lines = [
        "",
        "not JSON",
        json.dumps(edit(1, "toolu_1")),
        json.dumps(tool_result(2, "toolu_1", is_error=True)),
        json.dumps(snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 0), "gone.md": (None, 3, 0)})),
        json.dumps(edited_text_file(7)),
    ]
    transcript.write_text("\n".join(lines) + "\n")

    facts = delegated_edits.read_transcript_facts(transcript)

    edit_input = {"file_path": FILE_PATH, "old_string": "a", "new_string": "b"}
    assert facts.edit_calls == {(3, 0): delegated_edits.EditCall("toolu_1", FILE_PATH, edit_input)}
    assert facts.results_by_tool_use_id == {"toolu_1": delegated_edits.ToolResultBlock(4, 0, True)}
    assert facts.named_backups == [NamedBackup(FILE_KEY, 2, STARTED_AT)]
    assert facts.edited_text_files == [NoticedChange(FILE_KEY, STARTED_AT + timedelta(seconds=7))]


def test_choose_after_backup_takes_the_earliest_backup_of_that_file_taken_after_the_turns_last_edit() -> None:
    def moment(seconds: int) -> datetime:
        return STARTED_AT + timedelta(seconds=seconds)

    # Each snapshot repeats the latest backup until a newer one is taken, so v2 is named twice.
    named = [
        NamedBackup(FILE_KEY, 2, moment(10)),
        NamedBackup(FILE_KEY, 2, moment(10)),
        NamedBackup(FILE_KEY, 4, moment(40)),
        NamedBackup(FILE_KEY, 3, moment(30)),
        NamedBackup("0123456789abcdef", 5, moment(20)),
    ]

    assert delegated_edits.choose_after_backup(named, FILE_KEY, moment(5)) == 2
    assert delegated_edits.choose_after_backup(named, FILE_KEY, moment(10)) == 3
    assert delegated_edits.choose_after_backup(named, FILE_KEY, moment(35)) == 4
    assert delegated_edits.choose_after_backup(named, FILE_KEY, moment(40)) is None


def test_an_edited_text_file_notice_counts_for_a_files_edits_until_the_agent_next_edits_it_after_a_new_backup(
    log_directory: Path, tmp_path: Path
) -> None:
    write_transcript(
        log_directory,
        [
            typed_prompt(0),
            edit(10, "toolu_1"),
            tool_result(11, "toolu_1"),
            edited_text_file(15),
            edited_text_file(16, "/Users/ada/work/SYNTHETIC-PATH/other.md"),
            typed_prompt(20),
            snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 20)}),
            edited_text_file(22),
            edit(25, "toolu_2"),
            tool_result(26, "toolu_2"),
            edited_text_file(30),
        ],
    )
    write_backup(log_directory, 1)
    write_backup(log_directory, 2)

    counts, rows = analyze(log_directory, tmp_path)

    assert [(row["before_backup_version"], row["edited_text_file_notices"]) for row in rows] == [(1, 2), (2, 1)]
    assert [row["changed_outside_agent"] for row in rows] == [1, 1]
    assert counts["changed_outside_agent"] == 2


def test_an_edit_that_names_no_file_cannot_be_replayed(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(
        log_directory,
        [typed_prompt(0), tool_call(1, "toolu_1", "Edit", {"old_string": "a"}), tool_result(2, "toolu_1")],
    )

    _, rows = analyze(log_directory, tmp_path)

    assert (rows[0]["replay_outcome"], rows[0]["replay_failure_reason"]) == ("not_replayable", "no_file_path")


def test_a_file_the_agent_created_with_write_replays_from_nothing(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(
        log_directory,
        [
            typed_prompt(0),
            tool_call(1, "toolu_1", "Write", {"file_path": FILE_PATH, "content": "SYNTHETIC version 2\n"}),
            tool_result(2, "toolu_1"),
            typed_prompt(20),
            snapshot({"notes.md": (f"{FILE_KEY}@v2", 2, 20)}),
        ],
    )
    write_backup(log_directory, 2)

    _, rows = analyze(log_directory, tmp_path)

    assert (rows[0]["before_backup_version"], rows[0]["after_backup_version"], rows[0]["replay_outcome"]) == (
        None,
        2,
        "matches",
    )


def test_a_backup_that_is_not_utf8_text_cannot_be_replayed(log_directory: Path, tmp_path: Path) -> None:
    write_transcript(log_directory, [typed_prompt(0), edit(10, "toolu_1"), tool_result(11, "toolu_1")])
    backups = log_directory / "claude-config" / CONFIG_COPY_FOLDER_NAME / "file-history" / CLAUDE_SESSION
    backups.mkdir(parents=True)
    (backups / f"{FILE_KEY}@v1").write_bytes(b"\xff\xfe\x00a")

    _, rows = analyze(log_directory, tmp_path)

    assert (rows[0]["replay_outcome"], rows[0]["replay_failure_reason"]) == ("not_replayable", "not_text")


def test_a_subagents_transcript_belongs_to_the_claude_session_whose_folder_holds_it() -> None:
    main = PurePosixPath(f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl")
    subagent = PurePosixPath(f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}/subagents/agent-example.jsonl")

    assert delegated_edits.claude_session_transcript(main) == (CLAUDE_SESSION, main)
    assert delegated_edits.claude_session_transcript(subagent) == (CLAUDE_SESSION, main)

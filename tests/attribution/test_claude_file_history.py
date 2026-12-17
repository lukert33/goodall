"""Tests for goodall.attribution.claude_file_history: naming, choosing and finding Claude Code's file-edit backups.

The timeline and the document-fidelity layer both rely on these rules, so
they are tested here, one rule at a time, with made-up keys and times. The
backups are empty files: nothing here reads a backup's text.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

from goodall.attribution import claude_file_history
from goodall.attribution.claude_file_history import NamedBackup

CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
PROJECT_FOLDER_NAME = "-Users-ada-work"
FILE_KEY = "c7894c93aabd48fe"
OTHER_FILE_KEY = "0123456789abcdef"
STARTED_AT = datetime(2026, 11, 16, 9, 35, tzinfo=UTC)


def moment(seconds: int) -> datetime:
    return STARTED_AT + timedelta(seconds=seconds)


def test_a_files_key_is_the_first_16_hex_digits_of_the_sha256_of_its_path_as_claude_code_names_its_backups() -> None:
    assert claude_file_history.file_key_for("/Users/ada/notes.md") == FILE_KEY


def test_choose_before_backup_takes_the_latest_backup_of_that_file_at_or_before_the_change() -> None:
    named = [
        NamedBackup(FILE_KEY, 2, moment(10)),
        NamedBackup(FILE_KEY, 3, moment(20)),
        NamedBackup(OTHER_FILE_KEY, 5, moment(15)),
    ]

    assert claude_file_history.choose_before_backup(named, FILE_KEY, moment(15), first_backup_kept=True) == 2
    assert claude_file_history.choose_before_backup(named, FILE_KEY, moment(20), first_backup_kept=True) == 3
    assert claude_file_history.choose_before_backup(named, FILE_KEY, moment(5), first_backup_kept=True) == 1
    assert claude_file_history.choose_before_backup(named, FILE_KEY, moment(5), first_backup_kept=False) is None


def test_choose_after_backup_takes_the_earliest_backup_of_that_file_taken_after_the_last_change() -> None:
    # Each snapshot repeats the latest backup until a newer one is taken, so v2 is named twice.
    named = [
        NamedBackup(FILE_KEY, 2, moment(10)),
        NamedBackup(FILE_KEY, 2, moment(10)),
        NamedBackup(FILE_KEY, 4, moment(40)),
        NamedBackup(FILE_KEY, 3, moment(30)),
        NamedBackup(OTHER_FILE_KEY, 5, moment(20)),
    ]

    assert claude_file_history.choose_after_backup(named, FILE_KEY, moment(5)) == 2
    assert claude_file_history.choose_after_backup(named, FILE_KEY, moment(10)) == 3
    assert claude_file_history.choose_after_backup(named, FILE_KEY, moment(35)) == 4
    assert claude_file_history.choose_after_backup(named, FILE_KEY, moment(40)) is None


def test_a_snapshot_line_names_each_backup_it_keeps_and_passes_over_a_file_with_no_copy() -> None:
    snapshot_line: dict[str, object] = {
        "type": "file-history-snapshot",
        "snapshot": {
            "trackedFileBackups": {
                "SYNTHETIC-PATH/notes.md": {
                    "backupFileName": f"{FILE_KEY}@v2",
                    "version": 2,
                    "backupTime": "2026-11-16T09:35:00.000Z",
                },
                "SYNTHETIC-PATH/gone.md": {"backupFileName": None, "version": 3, "backupTime": "2026-11-16T09:35:00Z"},
                "SYNTHETIC-PATH/no-zone.md": {
                    "backupFileName": f"{OTHER_FILE_KEY}@v1",
                    "version": 1,
                    "backupTime": "2026-11-16T09:35:00",
                },
            }
        },
    }

    assert claude_file_history.backups_named_in(snapshot_line) == [NamedBackup(FILE_KEY, 2, STARTED_AT)]


def test_a_line_that_is_not_a_snapshot_names_no_backup_even_when_it_holds_one_in_the_same_shape() -> None:
    lookalike: dict[str, object] = {
        "type": "user",
        "snapshot": {"trackedFileBackups": {"a": {"backupFileName": f"{FILE_KEY}@v2", "version": 2}}},
    }

    assert claude_file_history.backups_named_in(lookalike) == []


def test_a_subagents_transcript_belongs_to_the_claude_session_whose_folder_holds_it() -> None:
    main = PurePosixPath(f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl")
    subagent = PurePosixPath(f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}/subagents/agent-example.jsonl")

    assert claude_file_history.claude_session_transcript(main) == (CLAUDE_SESSION, main)
    assert claude_file_history.claude_session_transcript(subagent) == (CLAUDE_SESSION, main)
    assert claude_file_history.claude_session_transcript(PurePosixPath("codex/sessions/rollout.jsonl")) is None


def test_a_backup_is_found_in_any_config_folders_copy_by_its_path_inside_the_log_directory(tmp_path: Path) -> None:
    backups = tmp_path / "claude-config" / "-Users-ada-.claude" / "file-history" / CLAUDE_SESSION
    backups.mkdir(parents=True)
    (backups / f"{FILE_KEY}@v2").write_text("")
    (tmp_path / "claude-config" / "-Users-ada-other-config").mkdir()

    found = claude_file_history.find_backup(tmp_path, CLAUDE_SESSION, FILE_KEY, 2)

    assert found == PurePosixPath(f"claude-config/-Users-ada-.claude/file-history/{CLAUDE_SESSION}/{FILE_KEY}@v2")
    assert claude_file_history.find_backup(tmp_path, CLAUDE_SESSION, FILE_KEY, 1) is None
    assert claude_file_history.find_backup(tmp_path, "another-session", FILE_KEY, 2) is None


def test_no_backup_is_found_when_no_config_folder_was_copied(tmp_path: Path) -> None:
    assert claude_file_history.find_backup(tmp_path, CLAUDE_SESSION, FILE_KEY, 1) is None

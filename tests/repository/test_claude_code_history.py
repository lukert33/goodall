"""Tests of the synthetic Claude Code history that the backfill's tests stand on (tests/claude_code_history.py).

The history is only useful if goodall's own readers take it for the real
thing: the human-action rules find the actions it claims to hold, git says
which repository each folder is part of, and each file's modification time
matches its last record. These tests hold it to that.
"""

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from claude_code_history import SyntheticHistory, encoded_project_folder_name, write_synthetic_history
from goodall.attribution.actor_labels import label_transcript
from goodall.attribution.human_actions import parse_human_actions
from goodall.capture import records
from goodall.capture.codex_family import ROLLOUT_NAME_PATTERN


def git_common_folder(folder: Path) -> Path:
    """The repository's shared git folder, as goodall will ask for it."""
    completed = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(completed.stdout.strip())


def last_record_time(transcript: Path) -> datetime:
    last_timestamp = ""
    for line in transcript.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if "timestamp" in record:
            last_timestamp = record["timestamp"]
    return datetime.fromisoformat(last_timestamp.replace("Z", "+00:00"))


@pytest.fixture
def history(tmp_path: Path) -> SyntheticHistory:
    return write_synthetic_history(tmp_path / "home")


def test_each_session_is_filed_under_its_folder_as_claude_code_encodes_it(history: SyntheticHistory) -> None:
    for session in history.sessions.values():
        if session.transcript is None:
            continue
        expected = history.projects_folder / encoded_project_folder_name(session.cwd) / f"{session.id}.jsonl"
        assert session.transcript == expected
        assert session.transcript.is_file()


def test_the_folder_name_replaces_every_character_but_letters_and_digits() -> None:
    assert encoded_project_folder_name(Path("/Users/ada/my_repo.v2/.claude")) == "-Users-ada-my-repo-v2--claude"


def test_worktrees_share_the_main_checkouts_git_folder(history: SyntheticHistory) -> None:
    main_checkout = history.sessions["main_checkout"].cwd
    for name in ("first_worktree", "second_worktree"):
        worktree = history.sessions[name].cwd
        assert worktree.parent == main_checkout / ".claude" / "worktrees"
        assert git_common_folder(worktree) == git_common_folder(main_checkout)
    assert git_common_folder(main_checkout) == main_checkout / ".git"


def test_the_second_repository_and_the_plain_folder_are_apart_from_the_first(history: SyntheticHistory) -> None:
    second_repository = history.sessions["second_repository"].cwd
    assert git_common_folder(second_repository) == second_repository / ".git"
    plain_folder = history.sessions["plain_folder"].cwd
    completed = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=plain_folder, capture_output=True)
    assert completed.returncode != 0


def test_a_deleted_worktree_keeps_its_transcript_but_not_its_folder(history: SyntheticHistory) -> None:
    session = history.sessions["deleted_worktree"]
    assert not session.cwd.exists()
    assert str(session.cwd).startswith(str(history.sessions["main_checkout"].cwd / ".claude" / "worktrees"))
    assert session.transcript is not None and session.transcript.is_file()


def test_every_record_names_its_session_folder_and_entrypoint(history: SyntheticHistory) -> None:
    entrypoints = set()
    for session in history.sessions.values():
        if session.transcript is None:
            continue
        for line in session.transcript.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            assert record["sessionId"] == session.id
            assert record["cwd"] == str(session.cwd)
            assert record["entrypoint"] == session.entrypoint
        entrypoints.add(session.entrypoint)
    assert entrypoints == {"claude-desktop", "cli", "sdk-cli"}


def test_session_ids_have_the_form_goodall_takes_for_a_claude_session(history: SyntheticHistory) -> None:
    for session in history.sessions.values():
        assert records.CLAUDE_SESSION_ID_PATTERN.fullmatch(session.id)


def test_the_human_action_rules_find_every_kind_of_action_the_main_session_holds(history: SyntheticHistory) -> None:
    transcript = history.sessions["main_checkout"].transcript
    assert transcript is not None
    parse_result = parse_human_actions(transcript)
    kinds = set()
    for action in parse_result.actions:
        kinds.add(action.kind)
    assert {"typed_prompt", "interruption", "tool_call_rejection", "slash_command"} <= kinds
    assert parse_result.unfamiliar_entries == []


def test_the_actor_labels_find_a_message_from_another_agent(history: SyntheticHistory) -> None:
    transcript = history.sessions["main_checkout"].transcript
    assert transcript is not None
    labeled = label_transcript(transcript)
    rules = set()
    for entry_label in labeled.labels:
        rules.add(entry_label.rule_name)
    assert "another_agent_sent_message" in rules
    assert labeled.unmatched == []


def test_the_main_session_spans_several_days_and_has_a_subagent(history: SyntheticHistory) -> None:
    session = history.sessions["main_checkout"]
    assert (session.last_at - session.first_at).days >= 2
    assert len(session.subagent_transcripts) == 1
    subagent_transcript = session.subagent_transcripts[0]
    assert session.transcript is not None
    assert subagent_transcript.parent == session.transcript.with_suffix("") / "subagents"
    for line in subagent_transcript.read_text(encoding="utf-8").splitlines():
        assert json.loads(line)["isSidechain"] is True


def test_each_files_modification_time_is_its_last_records_time(history: SyntheticHistory) -> None:
    transcripts = []
    for session in history.sessions.values():
        if session.transcript is not None:
            transcripts.append(session.transcript)
        transcripts.extend(session.subagent_transcripts)
    for transcript in transcripts:
        modified_at = datetime.fromtimestamp(os.stat(transcript).st_mtime, tz=UTC)
        assert modified_at == last_record_time(transcript)


def test_a_desktop_session_file_names_a_session_whose_transcript_is_missing(history: SyntheticHistory) -> None:
    session = history.sessions["transcript_missing"]
    assert session.transcript is None
    assert session.desktop_session_file is not None
    assert "claude-code-sessions" in session.desktop_session_file.parts
    metadata = json.loads(session.desktop_session_file.read_text(encoding="utf-8"))
    assert metadata["cliSessionId"] == session.id
    assert metadata["cwd"] == str(session.cwd)
    assert metadata["createdAt"] < metadata["lastActivityAt"]
    for transcript in history.projects_folder.rglob(f"{session.id}.jsonl"):
        raise AssertionError(f"found a transcript that should be missing: {transcript}")


def test_codex_has_a_plain_rollout_and_a_compressed_placeholder(history: SyntheticHistory) -> None:
    assert ROLLOUT_NAME_PATTERN.fullmatch(history.codex_rollout.name)
    assert ROLLOUT_NAME_PATTERN.fullmatch(history.compressed_codex_rollout.name)
    assert history.compressed_codex_rollout.name.endswith(".jsonl.zst")
    first_record = json.loads(history.codex_rollout.read_text(encoding="utf-8").splitlines()[0])
    assert first_record["type"] == "session_meta"


def test_everything_is_written_inside_the_home_folder_it_was_given(history: SyntheticHistory) -> None:
    every_place = [history.projects_folder, history.codex_rollout, history.compressed_codex_rollout]
    for session in history.sessions.values():
        every_place.append(session.cwd)
        if session.desktop_session_file is not None:
            every_place.append(session.desktop_session_file)
    for place in every_place:
        assert place.is_relative_to(history.home)

"""Unit tests for goodall.capture.claude_family: finding Claude sessions, reading their times, copying their files.

tests/capture/test_agent_session_copies.py drives the whole thing through `goodall
start` and `goodall stop`; these tests pin each piece on its own. Every
file is synthetic and inside tmp_path; the key names are the ones seen in
the development account on 2026-11-26 (docs/capture/source-applications.md).
"""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from deeply_nested_json import nested_too_deep

from goodall.capture import claude_family
from goodall.capture.source_applications import AgentSession

CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
OTHER_SESSION = "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3"
PROJECT_FOLDER_NAME = "-Users-ada-work"
STARTED_AT = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
ENDED_AT = datetime(2026, 11, 16, 10, 30, tzinfo=UTC)
NOW = datetime(2026, 11, 16, 10, 30, 5, tzinfo=UTC)


@dataclass(frozen=True)
class Folders:
    """A synthetic Claude config folder and a log directory, both inside tmp_path."""

    config_folder: Path
    log_directory: Path

    @property
    def project_folder(self) -> Path:
        return self.config_folder / "projects" / PROJECT_FOLDER_NAME

    @property
    def transcript(self) -> Path:
        return self.project_folder / f"{CLAUDE_SESSION}.jsonl"

    @property
    def agent_session(self) -> AgentSession:
        return AgentSession(id=CLAUDE_SESSION, folder=self.project_folder)


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Folders:
    """The folders, with CLAUDE_CONFIG_DIR naming the synthetic config folder, by its real path."""
    config_folder = (tmp_path / "claude-config").resolve()
    made = Folders(config_folder, tmp_path / "logs")
    made.project_folder.mkdir(parents=True)
    made.log_directory.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config_folder))
    return made


def record(moment: datetime | None, **other_fields: object) -> bytes:
    """One synthetic transcript record on a line, with a `timestamp` as the Claude family writes it, or without one."""
    fields: dict[str, object] = {"type": "user", **other_fields}
    if moment is not None:
        fields["timestamp"] = moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + "250Z"
    return json.dumps(fields).encode("utf-8") + b"\n"


def write_changed_at(path: Path, contents: bytes, changed_at: datetime) -> None:
    """Write a file whose modification time is `changed_at`, not the real clock's."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    os.utime(path, (changed_at.timestamp(), changed_at.timestamp()))


# ---------------------------------------------------------------------------
# A record's time


def test_a_records_time_is_its_top_level_timestamp() -> None:
    line = (
        b'{"type":"assistant","timestamp":"2026-11-16T09:35:00.123Z","message":{"timestamp":"1999-01-01T00:00:00Z"}}\n'
    )

    assert claude_family.record_time(line) == datetime(2026, 11, 16, 9, 35, 0, 123000, tzinfo=UTC)


@pytest.mark.parametrize(
    "line",
    [
        b'{"type":"custom-title","customTitle":"synthetic"}\n',
        b'{"type":"user","timestamp":1794821700}\n',
        b'{"type":"user","timestamp":"yesterday"}\n',
        # No zone: goodall guesses none.
        b'{"type":"user","timestamp":"2026-11-16T09:35:00"}\n',
        b'["2026-11-16T09:35:00Z"]\n',
        b"{cut short\n",
        b'{"type":"user","timestamp":"2026-11-16T09:35:00Z","text":"\xff"}\n',
        b"\n",
    ],
)
def test_a_line_without_a_time_goodall_can_trust_carries_none(line: bytes) -> None:
    assert claude_family.record_time(line) is None


# ---------------------------------------------------------------------------
# Which Claude sessions belong to a work block


def test_a_claude_session_with_a_record_inside_the_work_block_belongs_to_it(folders: Folders) -> None:
    inside = STARTED_AT + timedelta(minutes=10)
    contents = record(STARTED_AT - timedelta(days=1)) + record(None) + record(inside)
    write_changed_at(folders.transcript, contents, inside)

    assert claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)


def test_a_claude_session_whose_records_are_all_before_or_after_the_work_block_does_not_belong_to_it(
    folders: Folders,
) -> None:
    after = ENDED_AT + timedelta(minutes=10)
    contents = record(STARTED_AT - timedelta(minutes=10)) + record(None) + record(after)
    write_changed_at(folders.transcript, contents, after)

    assert not claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)


def test_a_record_in_a_subagents_transcript_counts_and_one_in_a_tool_result_does_not(folders: Folders) -> None:
    inside = STARTED_AT + timedelta(minutes=10)
    write_changed_at(folders.transcript, record(STARTED_AT - timedelta(hours=2)), inside)
    session_folder = folders.project_folder / CLAUDE_SESSION
    # A tool's saved output can hold anything, a `timestamp` included.
    write_changed_at(session_folder / "tool-results" / "saved.jsonl", record(inside), inside)

    assert not claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)

    write_changed_at(session_folder / "subagents" / "agent-a1b2c3d4.jsonl", record(inside), inside)

    assert claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)


def test_a_transcript_last_changed_before_the_work_block_began_is_not_opened(folders: Folders) -> None:
    write_changed_at(folders.transcript, record(STARTED_AT - timedelta(hours=1)), STARTED_AT - timedelta(hours=1))
    # Unreadable, so opening it would raise.
    folders.transcript.chmod(0o000)
    try:
        assert not claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)
    finally:
        folders.transcript.chmod(0o600)


def test_a_transcript_that_cannot_be_read_raises_rather_than_leave_the_session_out_quietly(folders: Folders) -> None:
    inside = STARTED_AT + timedelta(minutes=10)
    write_changed_at(folders.transcript, record(inside), inside)
    folders.transcript.chmod(0o000)
    try:
        with pytest.raises(PermissionError):
            claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)
    finally:
        folders.transcript.chmod(0o600)


def test_a_claude_session_with_a_folder_but_no_transcript_has_no_record_inside(folders: Folders) -> None:
    (folders.project_folder / CLAUDE_SESSION).mkdir()

    assert not claude_family.has_record_inside(folders.agent_session, STARTED_AT, ENDED_AT)


# ---------------------------------------------------------------------------
# Finding Claude sessions


def test_every_claude_session_in_every_project_folder_is_found_and_other_files_are_not(folders: Folders) -> None:
    folders.transcript.write_bytes(b"")
    other_project_folder = folders.config_folder / "projects" / "-Users-ada-elsewhere"
    # A Claude session that has only its folder so far.
    (other_project_folder / OTHER_SESSION).mkdir(parents=True)
    (other_project_folder / "notes.jsonl").write_bytes(b"{}\n")
    (other_project_folder / "memory").mkdir()

    found = claude_family.find_agent_sessions(folders.log_directory)

    assert found.problems == []
    assert found.agent_sessions == [
        AgentSession(id=OTHER_SESSION, folder=other_project_folder),
        AgentSession(id=CLAUDE_SESSION, folder=folders.project_folder),
    ]


def test_a_claude_session_is_found_once_however_many_ways_its_config_folder_is_known(
    folders: Folders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders.transcript.write_bytes(b"")
    linked_config_folder = tmp_path / "linked-claude-config"
    linked_config_folder.symlink_to(folders.config_folder)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(linked_config_folder))
    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)
    claude_family.remember_claude_config_folder(folders.log_directory, tmp_path / "gone")

    found = claude_family.find_agent_sessions(folders.log_directory)

    assert found.problems == []
    assert found.agent_sessions == [AgentSession(id=CLAUDE_SESSION, folder=folders.project_folder)]


def test_claude_sessions_are_found_in_the_default_folder_and_in_one_a_hook_remembered(
    folders: Folders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A terminal where CLAUDE_CONFIG_DIR is not set at all.
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    folders.transcript.write_bytes(b"")
    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)
    default_project_folder = Path(os.environ["HOME"]).resolve() / ".claude" / "projects" / PROJECT_FOLDER_NAME
    default_project_folder.mkdir(parents=True)
    (default_project_folder / f"{OTHER_SESSION}.jsonl").write_bytes(b"")

    found = claude_family.find_agent_sessions(folders.log_directory)

    assert found.problems == []
    assert found.agent_sessions == [
        AgentSession(id=OTHER_SESSION, folder=default_project_folder),
        AgentSession(id=CLAUDE_SESSION, folder=folders.project_folder),
    ]


def test_a_project_folder_that_cannot_be_read_is_reported_and_the_rest_still_found(folders: Folders) -> None:
    folders.transcript.write_bytes(b"")
    locked_project_folder = folders.config_folder / "projects" / "-Users-ada-locked"
    locked_project_folder.mkdir()
    locked_project_folder.chmod(0o000)
    try:
        found = claude_family.find_agent_sessions(folders.log_directory)
    finally:
        locked_project_folder.chmod(0o700)

    assert found.agent_sessions == [AgentSession(id=CLAUDE_SESSION, folder=folders.project_folder)]
    assert found.problems == ["The Claude project folder -Users-ada-locked: Permission denied."]


def test_a_projects_folder_that_is_a_symbolic_link_is_reported_and_not_followed(
    folders: Folders, tmp_path: Path
) -> None:
    folders.transcript.write_bytes(b"")
    moved_projects_folder = tmp_path / "moved-projects"
    (folders.config_folder / "projects").rename(moved_projects_folder)
    (folders.config_folder / "projects").symlink_to(moved_projects_folder)

    found = claude_family.find_agent_sessions(folders.log_directory)

    assert found.agent_sessions == []
    [problem] = found.problems
    assert "is a symbolic link, which goodall does not follow" in problem


# ---------------------------------------------------------------------------
# Copying one Claude session


def files_and_bytes(folder: Path) -> dict[str, bytes]:
    """Every file under `folder`, by its path relative to `folder`, with its exact contents."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found[str(path.relative_to(folder))] = path.read_bytes()
    return found


def test_everything_the_family_keeps_for_a_claude_session_is_copied_in_its_own_layout_and_nothing_else(
    folders: Folders,
) -> None:
    in_projects = {
        f"{CLAUDE_SESSION}.jsonl": b'{"type":"user"}\n\xff\n',
        f"{CLAUDE_SESSION}/custom-title.json": b'{"customTitle":"synthetic"}\n',
        f"{CLAUDE_SESSION}/subagents/agent-a1b2c3d4.jsonl": b'{"type":"assistant"}\n',
        f"{CLAUDE_SESSION}/subagents/agent-a1b2c3d4.meta.json": b"{}\n",
        f"{CLAUDE_SESSION}/tool-results/toolu_01.txt": b"3 passed\n",
        f"{CLAUDE_SESSION}/tool-results/pdf-01/page-1.png": b"\x89PNG synthetic",
    }
    # Another Claude session in the same project, which is not the one copied,
    # and the project's memory, which every Claude session in it shares.
    not_copied_in_projects = {
        f"{OTHER_SESSION}.jsonl": b'{"type":"user"}\n',
        "MEMORY.md": b"# Memory\n",
        "memory/MEMORY.md": b"- synthetic note\n",
        "memory/notes.md": b"synthetic note\n",
    }
    for relative_path, contents in {**in_projects, **not_copied_in_projects}.items():
        path = folders.project_folder / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    in_config_folder = {
        f"file-history/{CLAUDE_SESSION}/a1b2c3@v1": b"before the edit\n",
    }
    not_copied = {
        # The prompt history holds every prompt typed in the account, in a work block or not.
        "history.jsonl": b'{"display":"synthetic prompt"}\n',
        "settings.json": b'{"env":{}}\n',
        ".credentials.json": b'{"synthetic":"not a real credential"}\n',
        f"file-history/{OTHER_SESSION}/d4e5f6@v1": b"another session's backup\n",
        f"session-env/{CLAUDE_SESSION}/env": b"synthetic\n",
    }
    for relative_path, contents in {**in_config_folder, **not_copied}.items():
        path = folders.config_folder / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)

    copying = claude_family.copy_agent_session(folders.agent_session, folders.log_directory, NOW)

    assert copying.skipped == []
    assert files_and_bytes(folders.log_directory / "transcripts") == {
        f"{PROJECT_FOLDER_NAME}/{relative_path}": contents for relative_path, contents in in_projects.items()
    }
    config_copies_name = claude_family.mirror_folder_name(folders.config_folder)
    assert files_and_bytes(folders.log_directory / "claude-config") == {
        f"{config_copies_name}/{relative_path}": contents for relative_path, contents in in_config_folder.items()
    }


def test_copied_claude_sessions_are_found_in_the_log_directory_and_read_as_the_originals_are(
    folders: Folders,
) -> None:
    write_changed_at(folders.transcript, record(STARTED_AT + timedelta(minutes=5)), STARTED_AT + timedelta(minutes=5))
    claude_family.copy_agent_session(folders.agent_session, folders.log_directory, NOW)

    found = claude_family.find_copied_agent_sessions(folders.log_directory)

    copies_project_folder = folders.log_directory / "transcripts" / PROJECT_FOLDER_NAME
    assert found.agent_sessions == [AgentSession(id=CLAUDE_SESSION, folder=copies_project_folder, is_copy=True)]
    assert found.problems == []
    assert claude_family.has_record_inside(found.agent_sessions[0], STARTED_AT, ENDED_AT)


def test_with_nothing_copied_no_copied_claude_session_is_found(folders: Folders) -> None:
    assert claude_family.find_copied_agent_sessions(folders.log_directory).agent_sessions == []


def test_the_copied_places_of_a_claude_session_are_its_own_copies_and_never_a_shared_one(folders: Folders) -> None:
    log_directory = folders.log_directory
    config_copies_name = claude_family.mirror_folder_name(folders.config_folder)
    owned = [
        f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
        f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}/tool-results/a.txt",
        f"superseded-transcripts/20261116T120000.000000Z/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
        f"claude-config/{config_copies_name}/file-history/{CLAUDE_SESSION}/a@v1",
        f"superseded-claude-config/20261116T120000.000000Z/{config_copies_name}/file-history/{CLAUDE_SESSION}/a@v1",
    ]
    shared_or_another_sessions = [
        f"transcripts/{PROJECT_FOLDER_NAME}/{OTHER_SESSION}.jsonl",
        f"transcripts/{PROJECT_FOLDER_NAME}/MEMORY.md",
        f"claude-config/{config_copies_name}/history.jsonl",
        f"claude-config/{config_copies_name}/file-history/{OTHER_SESSION}/b@v1",
    ]
    for relative_path in owned + shared_or_another_sessions:
        path = log_directory / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic\n")

    places = claude_family.copied_places(log_directory, CLAUDE_SESSION)

    assert sorted(str(place.relative_to(log_directory)) for place in places) == [
        f"claude-config/{config_copies_name}/file-history/{CLAUDE_SESSION}",
        f"superseded-claude-config/20261116T120000.000000Z/{config_copies_name}/file-history/{CLAUDE_SESSION}",
        f"superseded-transcripts/20261116T120000.000000Z/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
        f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}",
        f"transcripts/{PROJECT_FOLDER_NAME}/{CLAUDE_SESSION}.jsonl",
    ]


def test_an_id_that_is_not_a_claude_session_id_has_no_copied_places(folders: Folders) -> None:
    (folders.log_directory / "transcripts" / PROJECT_FOLDER_NAME).mkdir(parents=True)

    assert claude_family.copied_places(folders.log_directory, "..") == []


def test_the_allow_list_for_the_claude_config_folder_names_only_a_claude_sessions_file_edit_backups() -> None:
    # Widening this list means reading more of a folder that holds credentials:
    # it takes a decision, and this test changing with it. The prompt history
    # was on it until 2026-12-04 (ADR 0015).
    assert claude_family.CLAUDE_CONFIG_FOLDER_ALLOW_LIST == ["file-history/<session id>"]


def test_the_family_tells_the_baseline_its_name_and_the_folders_that_hold_its_copies() -> None:
    assert claude_family.APP_FAMILY.name == "Claude"
    assert claude_family.APP_FAMILY.copies_folder_names == ("transcripts", "claude-config")


# ---------------------------------------------------------------------------
# Remembering where hooks found Claude Code


def remembered_folders(log_directory: Path) -> list[str]:
    remembered_file = log_directory / "transcript-sync" / "claude-config-folders.json"
    remembered: list[str] = json.loads(remembered_file.read_text())["claude_config_folders"]
    return remembered


def test_remembering_a_folder_already_remembered_leaves_the_file_untouched(folders: Folders) -> None:
    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)
    remembered_file = folders.log_directory / "transcript-sync" / "claude-config-folders.json"
    inode_before = remembered_file.stat().st_ino

    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)

    assert remembered_folders(folders.log_directory) == [str(folders.config_folder)]
    assert remembered_file.stat().st_ino == inode_before


def test_remembered_folders_never_grow_past_the_limit_and_the_oldest_is_forgotten_first(
    folders: Folders, tmp_path: Path
) -> None:
    folder_count = claude_family.REMEMBERED_FOLDERS_LIMIT + 3
    for number in range(folder_count):
        claude_family.remember_claude_config_folder(folders.log_directory, tmp_path / f"claude-{number}")

    remembered = remembered_folders(folders.log_directory)

    assert len(remembered) == claude_family.REMEMBERED_FOLDERS_LIMIT
    assert remembered[0] == str(tmp_path / "claude-3")
    assert remembered[-1] == str(tmp_path / f"claude-{folder_count - 1}")


def test_a_remembered_folders_file_that_cannot_be_read_as_json_is_replaced(folders: Folders) -> None:
    sync_folder = folders.log_directory / "transcript-sync"
    sync_folder.mkdir()
    (sync_folder / "claude-config-folders.json").write_text('{"claude_config_folders": ["cut sh')

    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)

    assert remembered_folders(folders.log_directory) == [str(folders.config_folder)]


def test_hooks_remembering_different_folders_at_the_same_moment_lose_none_of_them(
    folders: Folders, tmp_path: Path
) -> None:
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from goodall.capture import claude_family\n"
        "claude_family.remember_claude_config_folder(Path(sys.argv[1]), Path(sys.argv[2]))\n"
    )
    processes = []
    for number in range(8):
        config_folder = tmp_path / f"claude-{number}"
        processes.append(
            subprocess.Popen([sys.executable, "-c", script, str(folders.log_directory), str(config_folder)])
        )
    for process in processes:
        assert process.wait(timeout=30) == 0

    expected = [str(tmp_path / f"claude-{number}") for number in range(8)]
    assert sorted(remembered_folders(folders.log_directory)) == sorted(expected)


def test_a_claude_config_dir_naming_a_user_that_does_not_exist_is_passed_over(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders.transcript.write_bytes(b"")
    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~no-such-user-of-this-mac/claude")

    found = claude_family.find_agent_sessions(folders.log_directory)

    assert found.problems == []
    assert found.agent_sessions == [AgentSession(id=CLAUDE_SESSION, folder=folders.project_folder)]


def test_a_claude_config_folder_that_is_a_loop_of_symbolic_links_is_reported_and_the_others_are_still_searched(
    folders: Folders, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders.transcript.write_bytes(b"")
    claude_family.remember_claude_config_folder(folders.log_directory, folders.config_folder)
    (tmp_path / "one").symlink_to(tmp_path / "two")
    (tmp_path / "two").symlink_to(tmp_path / "one")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "one"))

    found = claude_family.find_agent_sessions(folders.log_directory)

    assert found.agent_sessions == [AgentSession(id=CLAUDE_SESSION, folder=folders.project_folder)]
    [problem] = found.problems
    assert str(tmp_path / "one") in problem


# ---------------------------------------------------------------------------
# Whether a Claude session opens as goodall's own run does


def prompt(entrypoint: str, content: object = "Summarize this synthetic work block.", **other_fields: object) -> bytes:
    """A user record carrying a prompt, as the Claude family writes it."""
    return record(STARTED_AT, entrypoint=entrypoint, message={"role": "user", "content": content}, **other_fields)


def reply(*blocks: dict[str, object]) -> bytes:
    """An assistant record holding `blocks`, as a headless run writes it."""
    return record(STARTED_AT, type="assistant", entrypoint="sdk-cli", message={"role": "assistant", "content": blocks})


TEXT_BLOCK: dict[str, object] = {"type": "text", "text": "A synthetic summary."}
TOOL_USE_BLOCK: dict[str, object] = {"type": "tool_use", "id": "toolu_synthetic", "name": "Bash", "input": {}}

# The opening of a real headless one-prompt run, by record type, as seen in
# the development account on 2026-12-09 (keys only; values synthetic).
HEADLESS_RUN = (
    record(STARTED_AT, type="session-owner")
    + record(STARTED_AT, type="queue-operation")
    + record(STARTED_AT, type="queue-operation")
    + record(STARTED_AT, type="attachment", entrypoint="sdk-cli")
    + prompt("sdk-cli")
    + record(STARTED_AT, type="attachment", entrypoint="sdk-cli")
    + record(None, type="last-prompt")
    + reply(TEXT_BLOCK)
    + record(STARTED_AT, type="attachment", entrypoint="sdk-cli")
    + record(STARTED_AT, type="system", entrypoint="sdk-cli")
    + record(None, type="cost-state")
)


def test_a_headless_one_prompt_run_with_tools_off_opens_as_goodalls_run(folders: Folders) -> None:
    folders.transcript.write_bytes(HEADLESS_RUN)

    assert claude_family.opens_as_goodall_run(folders.agent_session)


def test_a_prompt_given_as_a_list_of_text_blocks_still_counts_as_a_prompt(folders: Folders) -> None:
    folders.transcript.write_bytes(prompt("sdk-cli", [{"type": "text", "text": "Summarize."}]) + reply(TEXT_BLOCK))

    assert claude_family.opens_as_goodall_run(folders.agent_session)


@pytest.mark.parametrize("entrypoint", ["cli", "claude-desktop"])
def test_a_session_begun_in_a_terminal_or_the_desktop_app_does_not_open_as_goodalls_run(
    folders: Folders, entrypoint: str
) -> None:
    folders.transcript.write_bytes(prompt(entrypoint) + reply(TEXT_BLOCK))

    assert not claude_family.opens_as_goodall_run(folders.agent_session)


def test_a_headless_run_that_used_a_tool_before_its_next_prompt_does_not_open_as_goodalls_run(
    folders: Folders,
) -> None:
    # Goodall runs its sessions with tools off.
    tool_result = prompt("sdk-cli", [{"type": "tool_result", "tool_use_id": "toolu_synthetic", "content": "ok"}])
    folders.transcript.write_bytes(prompt("sdk-cli") + reply(TOOL_USE_BLOCK) + tool_result + reply(TEXT_BLOCK))

    assert not claude_family.opens_as_goodall_run(folders.agent_session)


def test_tools_used_after_a_person_resumed_goodalls_run_do_not_change_how_it_opens(folders: Folders) -> None:
    # Only the opening is read: a person may resume goodall's session and
    # work in it, and it still opens with what goodall gave the model.
    later = prompt("cli", "Now fix the bug.") + reply(TOOL_USE_BLOCK)
    folders.transcript.write_bytes(HEADLESS_RUN + later)

    assert claude_family.opens_as_goodall_run(folders.agent_session)


def test_a_session_that_opens_with_a_tool_result_or_an_assistant_record_does_not_open_as_goodalls_run(
    folders: Folders,
) -> None:
    folders.transcript.write_bytes(reply(TEXT_BLOCK) + prompt("sdk-cli"))
    assert not claude_family.opens_as_goodall_run(folders.agent_session)

    tool_result = prompt("sdk-cli", [{"type": "tool_result", "tool_use_id": "toolu_synthetic", "content": "ok"}])
    folders.transcript.write_bytes(tool_result + reply(TEXT_BLOCK))
    assert not claude_family.opens_as_goodall_run(folders.agent_session)


def test_lines_that_are_not_json_objects_are_passed_over(folders: Folders) -> None:
    folders.transcript.write_bytes(b"not json\n[1, 2]\n\xff\xfe\n" + prompt("sdk-cli") + reply(TEXT_BLOCK))

    assert claude_family.opens_as_goodall_run(folders.agent_session)


def test_a_line_nested_too_deep_to_parse_makes_the_session_not_open_as_goodalls_run(folders: Folders) -> None:
    # Python's json raises RecursionError, not ValueError, on such a line.
    # It could hide a tool use, so the session is taken for the person's.
    too_deep = nested_too_deep().encode("utf-8") + b"\n"
    folders.transcript.write_bytes(prompt("sdk-cli") + too_deep + reply(TEXT_BLOCK))

    assert not claude_family.opens_as_goodall_run(folders.agent_session)


def test_a_session_with_no_transcript_or_an_empty_one_does_not_open_as_goodalls_run(folders: Folders) -> None:
    assert not claude_family.opens_as_goodall_run(folders.agent_session)

    folders.transcript.write_bytes(b"")
    assert not claude_family.opens_as_goodall_run(folders.agent_session)


# The session a fork was made from. `claude --resume <id> --fork-session`
# copies the opening under the new id, and its assistant line names the
# session it was asked in (Beads memory claude-fork-session-transcript-2026-12-16).
PARENT_SESSION = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"


def forked_reply(request_session: str) -> bytes:
    """An assistant record copied into a fork, naming the session it was asked in."""
    return record(
        STARTED_AT,
        type="assistant",
        entrypoint="sdk-cli",
        requestSessionId=request_session,
        message={"role": "assistant", "content": [TEXT_BLOCK]},
    )


def test_a_fork_names_the_session_it_was_made_from(folders: Folders) -> None:
    folders.transcript.write_bytes(prompt("sdk-cli") + forked_reply(PARENT_SESSION) + prompt("cli", "Go on."))

    assert claude_family.forked_from(folders.agent_session) == PARENT_SESSION


def test_a_session_that_was_not_forked_names_no_session(folders: Folders) -> None:
    folders.transcript.write_bytes(HEADLESS_RUN)
    assert claude_family.forked_from(folders.agent_session) is None

    # A request made in the session itself is not a fork.
    folders.transcript.write_bytes(prompt("sdk-cli") + forked_reply(CLAUDE_SESSION))
    assert claude_family.forked_from(folders.agent_session) is None


def test_only_the_opening_is_read_for_the_session_a_fork_was_made_from(folders: Folders) -> None:
    # What goodall gave the model is in the opening; a later line naming
    # another session says nothing about how this one began.
    later = prompt("cli", "Now fix the bug.") + forked_reply(PARENT_SESSION)
    folders.transcript.write_bytes(HEADLESS_RUN + later)

    assert claude_family.forked_from(folders.agent_session) is None


def test_a_session_with_no_transcript_names_no_session_it_was_forked_from(folders: Folders) -> None:
    assert claude_family.forked_from(folders.agent_session) is None


# ---------------------------------------------------------------------------
# The Claude Code version a work block's sessions ran (goodall-79i)


def versioned_line(written_at: datetime, version: object) -> str:
    timestamp = written_at.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return json.dumps({"type": "assistant", "timestamp": timestamp, "version": version}) + "\n"


def test_the_version_is_that_of_the_newest_record_inside_the_work_block(folders: Folders) -> None:
    folders.transcript.write_text(
        versioned_line(STARTED_AT + timedelta(minutes=40), "2.1.335")
        + versioned_line(STARTED_AT + timedelta(minutes=10), "2.1.334")
        # After the work block ended: an agent still writing after goodall stop.
        + versioned_line(ENDED_AT + timedelta(minutes=5), "2.1.336")
    )

    version = claude_family.claude_code_version_inside(folders.log_directory, (CLAUDE_SESSION,), STARTED_AT, ENDED_AT)

    assert version == "2.1.335"


def test_lines_that_say_nothing_of_a_version_are_passed_over(folders: Folders) -> None:
    folders.transcript.write_text(
        versioned_line(STARTED_AT + timedelta(minutes=10), "2.1.335")
        + "not json\n"
        + "[" * 200_000
        + "\n"
        + versioned_line(STARTED_AT + timedelta(minutes=20), 2)
        + versioned_line(STARTED_AT + timedelta(minutes=30), "")
        + json.dumps({"type": "last-prompt", "version": "9.9.9"})
        + "\n"
    )

    version = claude_family.claude_code_version_inside(folders.log_directory, (CLAUDE_SESSION,), STARTED_AT, ENDED_AT)

    assert version == "2.1.335"


def test_only_the_sessions_asked_about_are_read(folders: Folders) -> None:
    other_transcript = folders.project_folder / f"{OTHER_SESSION}.jsonl"
    other_transcript.write_text(versioned_line(STARTED_AT + timedelta(minutes=10), "2.1.335"))

    version = claude_family.claude_code_version_inside(folders.log_directory, (CLAUDE_SESSION,), STARTED_AT, ENDED_AT)

    assert version is None


def test_an_unreadable_transcript_gives_no_version_and_raises_nothing(folders: Folders) -> None:
    folders.transcript.write_text(versioned_line(STARTED_AT + timedelta(minutes=10), "2.1.335"))
    folders.transcript.chmod(0)
    try:
        version = claude_family.claude_code_version_inside(
            folders.log_directory, (CLAUDE_SESSION,), STARTED_AT, ENDED_AT
        )
    finally:
        folders.transcript.chmod(0o600)

    assert version is None

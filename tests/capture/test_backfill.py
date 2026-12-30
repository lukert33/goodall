"""Outside-in tests for `goodall backfill --dry-run`, driven through `cli.main`.

Each test runs goodall against the synthetic history
(tests/claude_code_history.py), whose home folder is inside `tmp_path`:
HOME and CLAUDE_CONFIG_DIR point there, so no test reads the real home
folder. Its repositories are real, and the fake runner lets git run for
real, so git answers as it would on a Mac. Every word in the history is
made up, so a test may name one to check that goodall never prints it.

This Mac's local time is set to UTC unless a test says otherwise, so a
date given to --since or --until has a known meaning.
"""

import contextlib
import gzip
import io
import json
import os
import shutil
import time
import zlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from antigravity_history import (
    CONVERSATION,
    MADE_UP_CONTENT,
    OTHER_CONVERSATION,
    step_bytes,
    write_antigravity_chunks,
    write_antigravity_conversation,
)
from claude_code_history import (
    RecordWriter,
    SyntheticHistory,
    encoded_project_folder_name,
    make_repository,
    resume_as_a_person,
    set_modification_time,
    set_up_goodall,
    timestamp_text,
    write_goodall_started_record,
    write_session,
    write_synthetic_history,
)
from goodall.capture import backfill_inventory, codex_family
from goodall.capture.backfill_inventory import FoundSession, Inventory, Selection, find_history, merged_session
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal


def set_local_time_zone(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv("TZ", name)
    time.tzset()


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SyntheticHistory]:
    """The synthetic history, with goodall pointed at it and local time set to UTC."""
    synthetic_history = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(synthetic_history.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(synthetic_history.claude_config_folder))
    # No eval is set up: goodall's own settings folder is empty.
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "no-goodall-settings"))
    set_local_time_zone(monkeypatch, "UTC")
    yield synthetic_history
    monkeypatch.undo()
    time.tzset()


def run_goodall(arguments: list[str]) -> tuple[int, str, str]:
    """Run goodall with a captured terminal; returns the exit code, standard output and standard error."""
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner())
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


def backfill_json(arguments: list[str]) -> dict[str, Any]:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run", "--json", *arguments])
    assert exit_code == exit_codes.SUCCESS
    document = json.loads(output)
    assert isinstance(document, dict)
    return document


def repositories_by_path(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_path = {}
    for repository in document["repositories"]:
        by_path[repository["repository"]] = repository
    return by_path


def example_app(history: SyntheticHistory) -> Path:
    return history.home / "work" / "example-app"


def example_library(history: SyntheticHistory) -> Path:
    return history.home / "work" / "example-library"


def everything_under(folder: Path) -> dict[str, tuple[int, int]]:
    """Every file and folder inside `folder`, with its size and the time it was last changed."""
    found = {}
    for path in sorted(folder.rglob("*")):
        status = path.lstat()
        found[str(path)] = (status.st_size, status.st_mtime_ns)
    return found


# ---------------------------------------------------------------------------
# What it lists
# ---------------------------------------------------------------------------


def test_dry_run_lists_each_repository_with_its_sessions(history: SyntheticHistory) -> None:
    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])

    assert exit_code == exit_codes.SUCCESS
    assert standard_error == ""
    assert str(example_app(history)) in output
    assert str(example_library(history)) in output
    # The main checkout, two worktrees and a worktree since removed are one repository.
    assert "4 (3 interactive, 1 headless)" in output
    assert "3 (2026-11-30, 2026-12-01, 2026-12-02)" in output
    assert "Nothing was copied" in output
    # No session in the history is kept in two project folders, so nothing is said about them.
    assert "more than one of Claude Code's project folders" not in output


def test_dry_run_json_has_a_stable_shape(history: SyntheticHistory) -> None:
    document = backfill_json([])

    assert sorted(document) == [
        "antigravity",
        "asked",
        "codex",
        "dry_run",
        "failures",
        "found",
        "goodall_started_session_count",
        "problems",
        "repositories",
        "unattributed",
        "unattributed_session_count",
        "unmatched_folders",
    ]
    assert document["dry_run"] is True
    assert document["asked"] == {
        "since": None,
        "until": None,
        "repos": [],
        "excludes": [],
        "include_unattributed": False,
    }
    assert document["problems"] == []
    assert document["failures"] == []
    assert document["unmatched_folders"] == []
    assert document["unattributed"] is None
    assert document["unattributed_session_count"] == 1
    assert document["goodall_started_session_count"] == 0

    main_checkout = history.sessions["main_checkout"]
    second_repository = history.sessions["second_repository"]
    assert document["found"] == {
        "session_count": 5,
        "first_record_at": main_checkout.first_at.isoformat(),
        # The main checkout's session ran for three days, and ends after the second repository's.
        "last_record_at": main_checkout.last_at.isoformat(),
        "sessions_in_more_than_one_project_folder_count": 0,
    }
    assert document["repositories"] == [
        {
            "repository": str(example_app(history)),
            "session_count": 4,
            "interactive_session_count": 3,
            "headless_session_count": 1,
            "other_session_count": 0,
            "first_record_at": main_checkout.first_at.isoformat(),
            "last_record_at": main_checkout.last_at.isoformat(),
            "active_days": ["2026-11-30", "2026-12-01", "2026-12-02"],
            "transcript_gone_session_count": 1,
        },
        {
            "repository": str(example_library(history)),
            "session_count": 1,
            "interactive_session_count": 1,
            "headless_session_count": 0,
            "other_session_count": 0,
            "first_record_at": second_repository.first_at.isoformat(),
            "last_record_at": second_repository.last_at.isoformat(),
            "active_days": ["2026-12-02"],
            "transcript_gone_session_count": 0,
        },
    ]


def test_dry_run_says_the_range_asked_and_found_and_that_claude_code_deletes_transcripts(
    history: SyntheticHistory,
) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run", "--since", "2026-11-01", "--until", "2026-12-31"])

    assert exit_code == exit_codes.SUCCESS
    joined = " ".join(output.split())
    assert "Asked for: 2026-11-01 to 2026-12-31." in joined
    assert "Found: records from 2026-11-30 09:01 to 2026-12-02 09:04, in 5 sessions." in joined
    assert "Claude Code deletes transcripts by its own retention settings" in joined


def test_dry_run_says_a_session_the_desktop_app_knows_whose_transcript_is_gone(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])

    assert exit_code == exit_codes.SUCCESS
    assert "Transcript gone" in output
    assert "1 session" in output


def test_a_desktop_session_whose_transcript_is_still_there_is_not_called_gone(history: SyntheticHistory) -> None:
    desktop_session_file = history.sessions["transcript_missing"].desktop_session_file
    assert desktop_session_file is not None
    metadata = json.loads(desktop_session_file.read_text(encoding="utf-8"))
    metadata["cliSessionId"] = history.sessions["first_worktree"].id
    desktop_session_file.write_text(json.dumps(metadata), encoding="utf-8")

    document = backfill_json([])

    assert repositories_by_path(document)[str(example_app(history))]["transcript_gone_session_count"] == 0


def point_desktop_session_at(history: SyntheticHistory, session_id: str) -> None:
    """Make the desktop app's one session file name `session_id` in place of the session whose transcript is gone."""
    desktop_session_file = history.sessions["transcript_missing"].desktop_session_file
    assert desktop_session_file is not None
    metadata = json.loads(desktop_session_file.read_text(encoding="utf-8"))
    metadata["cliSessionId"] = session_id
    desktop_session_file.write_text(json.dumps(metadata), encoding="utf-8")


def test_a_session_whose_project_folder_cannot_be_read_is_not_called_gone(history: SyntheticHistory) -> None:
    transcript = history.sessions["first_worktree"].transcript
    assert transcript is not None
    point_desktop_session_at(history, history.sessions["first_worktree"].id)
    project_folder = transcript.parent
    project_folder.chmod(0o000)
    try:
        document = backfill_json([])
    finally:
        project_folder.chmod(0o700)

    for repository in document["repositories"]:
        assert repository["transcript_gone_session_count"] == 0
    assert any(str(project_folder) in problem for problem in document["problems"])


def test_a_session_folder_left_with_no_transcript_is_called_gone_when_the_desktop_app_names_it(
    history: SyntheticHistory,
) -> None:
    # Seen on a real Mac (goodall-98y5): a session's folder holding only
    # tool-results/, with no <id>.jsonl beside it or anywhere else.
    missing_id = history.sessions["transcript_missing"].id
    project_folder = history.projects_folder / encoded_project_folder_name(example_app(history))
    (project_folder / missing_id / "tool-results").mkdir(parents=True)

    document = backfill_json([])

    assert repositories_by_path(document)[str(example_app(history))]["transcript_gone_session_count"] == 1


def test_a_subagents_folder_that_cannot_be_read_is_a_warning_naming_it(history: SyntheticHistory) -> None:
    transcript = history.sessions["second_repository"].transcript
    assert transcript is not None
    subagents_folder = transcript.parent / history.sessions["second_repository"].id / "subagents"
    subagents_folder.mkdir(parents=True)
    subagents_folder.chmod(0o000)
    try:
        exit_code, _, standard_error = run_goodall(["backfill", "--dry-run"])
        document = backfill_json([])
    finally:
        subagents_folder.chmod(0o700)

    assert exit_code == exit_codes.SUCCESS
    assert "WARN" in standard_error
    assert len(document["problems"]) == 1
    assert str(subagents_folder) in document["problems"][0]


# ---------------------------------------------------------------------------
# What it never does
# ---------------------------------------------------------------------------


def test_dry_run_writes_nothing(history: SyntheticHistory, tmp_path: Path) -> None:
    before = everything_under(tmp_path)

    run_goodall(["backfill", "--dry-run"])
    run_goodall(["backfill", "--dry-run", "--json", "--include-unattributed"])

    assert everything_under(tmp_path) == before


def test_dry_run_never_prints_what_anyone_wrote_nor_a_folder_that_is_no_repository(history: SyntheticHistory) -> None:
    printed = ""
    for arguments in [[], ["--json"], ["--include-unattributed"], ["--json", "--include-unattributed"]]:
        exit_code, output, standard_error = run_goodall(["backfill", "--dry-run", *arguments])
        assert exit_code == exit_codes.SUCCESS
        printed = printed + output + standard_error

    for made_up_text in ["greeting", "essay", "example files", "An example session", "example-skill", "toolu_"]:
        assert made_up_text not in printed
    assert str(history.home / "work" / "notes") not in printed
    for session in history.sessions.values():
        assert session.id not in printed


def test_backfill_without_dry_run_says_copying_is_not_built_and_exits_1(history: SyntheticHistory) -> None:
    exit_code, output, standard_error = run_goodall(["backfill", "--since", "2026-11-30"])

    assert exit_code == exit_codes.ERROR
    assert output == ""
    assert "not built yet" in standard_error
    assert "goodall backfill --dry-run" in standard_error


def test_dry_run_with_no_claude_code_history_says_so_and_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_home = tmp_path / "empty-home"
    empty_home.mkdir()
    monkeypatch.setenv("HOME", str(empty_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(empty_home / ".claude"))

    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])

    assert exit_code == exit_codes.SUCCESS
    assert "No Claude Code sessions were found" in output
    assert list(empty_home.iterdir()) == []


# ---------------------------------------------------------------------------
# --since and --until
# ---------------------------------------------------------------------------


def test_since_keeps_only_sessions_with_a_record_on_or_after_that_day(history: SyntheticHistory) -> None:
    document = backfill_json(["--since", "2026-12-02"])

    repositories = repositories_by_path(document)
    # Only the main checkout's session, which ran for three days, has a record that late.
    assert repositories[str(example_app(history))]["session_count"] == 1
    assert repositories[str(example_app(history))]["active_days"] == ["2026-12-02"]
    assert repositories[str(example_app(history))]["transcript_gone_session_count"] == 0
    assert repositories[str(example_library(history))]["session_count"] == 1
    assert document["asked"]["since"] == "2026-12-02"
    assert document["unattributed_session_count"] == 0


def test_until_includes_the_whole_of_that_day_and_nothing_after(history: SyntheticHistory) -> None:
    document = backfill_json(["--until", "2026-11-30"])

    repositories = repositories_by_path(document)
    assert sorted(repositories) == [str(example_app(history))]
    assert repositories[str(example_app(history))]["session_count"] == 3
    assert repositories[str(example_app(history))]["active_days"] == ["2026-11-30"]
    assert repositories[str(example_app(history))]["last_record_at"].startswith("2026-11-30T09:01")


def test_a_session_is_in_range_by_its_records_times_not_its_files_time(history: SyntheticHistory) -> None:
    transcript = history.sessions["second_repository"].transcript
    assert transcript is not None
    # As though the file had been touched long after its last record.
    much_later = datetime(2027, 3, 1, tzinfo=UTC).timestamp()
    os.utime(transcript, (much_later, much_later))

    document = backfill_json(["--since", "2026-12-03"])

    assert document["repositories"] == []
    assert document["found"] == {
        "session_count": 0,
        "first_record_at": None,
        "last_record_at": None,
        "sessions_in_more_than_one_project_folder_count": 0,
    }


def test_dates_are_days_in_this_macs_local_time(history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch) -> None:
    # 09:01 UTC on 30 November is 23:01 on 29 November in Honolulu.
    set_local_time_zone(monkeypatch, "Pacific/Honolulu")

    document = backfill_json(["--until", "2026-11-29"])

    repository = repositories_by_path(document)[str(example_app(history))]
    assert repository["session_count"] == 3
    assert repository["active_days"] == ["2026-11-29"]


@pytest.mark.parametrize(
    "arguments",
    [
        ["--since", "yesterday"],
        ["--until", "2026-13-01"],
        ["--since", "2026-12-02", "--until", "2026-12-01"],
        ["--since", "0001-01-01"],
        ["--until", "9999-12-31"],
    ],
)
def test_a_date_goodall_cannot_use_is_a_usage_error_that_says_what_to_type(
    history: SyntheticHistory, arguments: list[str]
) -> None:
    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run", *arguments])

    assert exit_code == exit_codes.USAGE_ERROR
    assert output == ""
    assert "2026-12-01" in standard_error or "YYYY-MM-DD" in standard_error


# ---------------------------------------------------------------------------
# --repo, --exclude and --include-unattributed
# ---------------------------------------------------------------------------


def test_repo_lists_only_the_repositories_named(history: SyntheticHistory) -> None:
    document = backfill_json(["--repo", str(example_library(history))])

    assert sorted(repositories_by_path(document)) == [str(example_library(history))]
    assert document["asked"]["repos"] == [str(example_library(history))]
    assert document["unattributed_session_count"] == 0


def test_repo_may_be_given_twice(history: SyntheticHistory) -> None:
    document = backfill_json(["--repo", str(example_library(history)), "--repo", str(example_app(history))])

    assert sorted(repositories_by_path(document)) == [str(example_app(history)), str(example_library(history))]


def test_repo_naming_one_worktree_lists_only_the_sessions_that_worked_there(history: SyntheticHistory) -> None:
    document = backfill_json(["--repo", str(history.sessions["first_worktree"].cwd)])

    repositories = repositories_by_path(document)
    assert sorted(repositories) == [str(example_app(history))]
    assert repositories[str(example_app(history))]["session_count"] == 1
    assert repositories[str(example_app(history))]["transcript_gone_session_count"] == 0


def test_exclude_leaves_a_repository_and_all_its_worktrees_out(history: SyntheticHistory) -> None:
    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run", "--exclude", str(example_app(history))])

    assert exit_code == exit_codes.SUCCESS
    assert str(example_app(history)) not in output + standard_error
    assert str(example_library(history)) in output


def test_exclude_wins_over_repo(history: SyntheticHistory) -> None:
    document = backfill_json(["--repo", str(example_app(history)), "--exclude", str(example_app(history))])

    assert document["repositories"] == []


def test_a_repo_folder_may_be_given_relative_to_where_goodall_runs(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(history.home / "work")

    document = backfill_json(["--repo", "example-library"])

    assert sorted(repositories_by_path(document)) == [str(example_library(history))]


def test_a_folder_given_that_covers_no_session_is_named_so_an_empty_list_is_explained(
    history: SyntheticHistory,
) -> None:
    # On a disk that ignores case this folder exists, yet no session's records spell it this way.
    wrongly_cased = history.home / "work" / "Example-Library"

    exit_code, output, _ = run_goodall(["backfill", "--dry-run", "--repo", str(wrongly_cased)])
    document = backfill_json(["--repo", str(wrongly_cased)])

    assert exit_code == exit_codes.SUCCESS
    assert "No session or Codex thread in the range asked worked in" in output
    assert str(wrongly_cased) in " ".join(output.split())
    assert document["unmatched_folders"] == [str(wrongly_cased)]


def test_a_folder_that_holds_several_repositories_stands_for_them_all(history: SyntheticHistory) -> None:
    document = backfill_json(["--repo", str(history.home / "work")])

    assert sorted(repositories_by_path(document)) == [str(example_app(history)), str(example_library(history))]
    assert document["unattributed_session_count"] == 1
    assert document["unmatched_folders"] == []


def test_unattributed_sessions_are_counted_but_left_out_unless_asked_for(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])

    assert exit_code == exit_codes.SUCCESS
    assert "--include-unattributed" in output
    assert "Unattributed" not in output


def test_include_unattributed_lists_them_as_one_group_without_their_folders(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run", "--include-unattributed"])
    document = backfill_json(["--include-unattributed"])

    assert exit_code == exit_codes.SUCCESS
    assert "Unattributed" in output
    plain_folder = history.sessions["plain_folder"]
    assert document["unattributed"] == {
        "session_count": 1,
        "interactive_session_count": 1,
        "headless_session_count": 0,
        "other_session_count": 0,
        "first_record_at": plain_folder.first_at.isoformat(),
        "last_record_at": plain_folder.last_at.isoformat(),
        "active_days": ["2026-12-01"],
        "transcript_gone_session_count": 0,
    }
    assert document["found"]["session_count"] == 6


# ---------------------------------------------------------------------------
# Sessions goodall started itself (ADR 0038)
# ---------------------------------------------------------------------------


def use_goodall_settings(history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Set goodall up on this account, as an eval account is; returns its log directory."""
    log_directory = set_up_goodall(history.home)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(history.home / "goodall-config"))
    return log_directory


def test_a_session_goodall_started_is_left_out_and_counted(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)

    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert standard_error == ""
    # The SDK session in the second worktree was goodall's own, so example-app has three left.
    assert "3 (3 interactive, 0 headless)" in output
    assert "1 session goodall started itself" in output
    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 3
    assert document["goodall_started_session_count"] == 1
    assert document["found"]["session_count"] == 4


def make_fork_of(parent_id: str, parent_transcript: Path, fork_id: str) -> Path:
    """Write the transcript `claude --resume <parent> --fork-session` writes: the parent's lines, under a new id.

    Each copied line takes the fork's session id, and the copied assistant
    line gains `requestSessionId` naming the parent (Beads memory
    claude-fork-session-transcript-2026-12-16).
    """
    fork_lines = []
    for line in parent_transcript.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        record["sessionId"] = fork_id
        if record.get("type") == "assistant":
            record["requestSessionId"] = parent_id
        fork_lines.append(json.dumps(record))
    fork_transcript = parent_transcript.parent / f"{fork_id}.jsonl"
    fork_transcript.write_text("\n".join(fork_lines) + "\n", encoding="utf-8")
    return fork_transcript


def test_a_fork_of_a_session_goodall_started_is_left_out_and_counted_with_goodalls_own(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)

    def one_prompt_no_tools(writer: RecordWriter) -> None:
        # Not typed_prompt: that marks a person's prompt, and goodall's run has none.
        writer.add("user", {"role": "user", "content": "Summarize this synthetic work block."})
        writer.reply("A synthetic summary.")

    # Goodall's own run is one prompt with tools off; only such an opening bears out a fork (forked_from).
    goodall_session = write_session(
        history.projects_folder,
        "abcdef12-3456-4789-8abc-def123456789",
        history.sessions["second_worktree"].cwd,
        "sdk-cli",
        history.sessions["second_worktree"].first_at,
        fill=one_prompt_no_tools,
    )
    assert goodall_session.transcript is not None
    write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)
    make_fork_of(goodall_session.id, goodall_session.transcript, "99999999-9999-4999-8999-999999999999")

    document = backfill_json([])

    assert document["goodall_started_session_count"] == 2
    # Neither goodall's run nor its fork is counted: the history's own sessions are what is left.
    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 4
    assert document["found"]["session_count"] == 5


def test_a_fork_of_a_session_the_person_worked_in_is_kept(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_goodall_settings(history, monkeypatch)
    person_session = history.sessions["main_checkout"]
    assert person_session.transcript is not None
    make_fork_of(person_session.id, person_session.transcript, "99999999-9999-4999-8999-999999999999")

    document = backfill_json([])

    assert document["goodall_started_session_count"] == 0
    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 5


def test_a_session_goodall_started_that_a_person_resumed_is_kept_whole(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)
    resume_as_a_person(goodall_session, goodall_session.last_at + timedelta(hours=1))

    document = backfill_json([])

    example_app_counts = repositories_by_path(document)[str(example_app(history))]
    assert example_app_counts["session_count"] == 4
    # Counted by its first entrypoint, as every session is.
    assert example_app_counts["headless_session_count"] == 1
    assert document["goodall_started_session_count"] == 0


def test_with_no_local_settings_no_session_is_left_out(history: SyntheticHistory, tmp_path: Path) -> None:
    # A log directory goodall's settings do not name: before setup, goodall has started nothing.
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(
        tmp_path / "a-log-directory-not-in-settings", goodall_session.id, goodall_session.first_at
    )

    exit_code, _, standard_error = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert standard_error == ""
    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 4
    assert document["goodall_started_session_count"] == 0


def test_records_goodall_cannot_list_are_a_warning_and_nothing_is_left_out(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    record = write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)
    record.parent.chmod(0o000)
    try:
        exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
        document = backfill_json([])
    finally:
        record.parent.chmod(0o700)

    assert exit_code == exit_codes.SUCCESS
    assert "4 (3 interactive, 1 headless)" in output
    assert "WARN" in standard_error
    assert str(record.parent) in standard_error
    assert document["goodall_started_session_count"] == 0
    assert any(str(record.parent) in problem for problem in document["problems"])


def test_local_settings_goodall_cannot_read_are_a_warning_and_nothing_is_left_out(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_goodall_settings(history, monkeypatch)
    (history.home / "goodall-config" / "local-settings.toml").write_text("this is not toml = = =\n")

    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])

    assert exit_code == exit_codes.SUCCESS
    assert "4 (3 interactive, 1 headless)" in output
    assert "WARN" in standard_error
    assert "local-settings.toml" in standard_error


def test_a_log_directory_that_is_not_there_is_a_warning_and_nothing_is_left_out(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    log_directory.rmdir()

    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])

    assert exit_code == exit_codes.SUCCESS
    assert "4 (3 interactive, 1 headless)" in output
    assert "WARN" in standard_error
    assert str(log_directory) in " ".join(standard_error.split())


def test_a_record_goodall_cannot_read_is_a_warning_and_the_others_are_still_left_out(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)
    # A record a newer goodall wrote, in a shape this one does not know.
    other_record = write_goodall_started_record(
        log_directory, history.sessions["first_worktree"].id, goodall_session.first_at
    )
    other_record.write_text(json.dumps({"schema_version": 2}), encoding="utf-8")

    exit_code, _, standard_error = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert "WARN" in standard_error
    assert document["goodall_started_session_count"] == 1
    assert len(document["problems"]) == 1
    assert str(other_record) in document["problems"][0]


def test_a_codex_thread_goodall_started_is_left_out_and_counted(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    first_worktree = history.sessions["first_worktree"].cwd
    started_at = datetime(2026, 11, 30, 14, 0, tzinfo=UTC)
    write_rollout(history.codex_home, CODEX_THREAD_IN_APP, first_worktree, [started_at])
    write_goodall_started_record(log_directory, CODEX_THREAD_IN_APP, started_at, app_family="Codex")
    # The same id under another app family is no record of this thread.
    write_goodall_started_record(log_directory, history.sessions["first_worktree"].id, started_at, app_family="Codex")

    document = backfill_json([])

    assert codex_repositories_by_path(document) == {}
    assert document["codex"]["goodall_started_thread_count"] == 1
    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 4


def test_find_history_leaves_out_only_the_sessions_it_is_given(history: SyntheticHistory) -> None:
    goodall_session = history.sessions["second_worktree"]

    inventory = find_history(
        Selection(),
        FakeRunner(),
        history.projects_folder,
        backfill_inventory.desktop_sessions_folder(),
        goodall_started={("Claude", goodall_session.id)},
    )

    found_ids = []
    for repository_history in inventory.listed_histories(include_unattributed=True):
        for session in repository_history.sessions:
            found_ids.append(session.id)
    assert goodall_session.id not in found_ids
    assert len(found_ids) == 5
    assert inventory.goodall_started_session_count == 1


# ---------------------------------------------------------------------------
# A session kept in two project folders (Beads issue goodall-638z)
#
# Claude Code sometimes keeps one session's transcript under two project
# folders, both files named for the session. Each test copies the second
# repository's session into a folder named to sort before every project
# folder the history has (EARLIER_FOLDER) or after them (LATER_FOLDER).
# ---------------------------------------------------------------------------

EARLIER_FOLDER = "-0-earlier-folder"
LATER_FOLDER = "-z-later-folder"
TWO_FOLDERS_LINE = "1 listed session has its transcript in more than one of Claude Code's project folders"


def keep_a_copy(
    history: SyntheticHistory,
    project_folder_name: str,
    cwd: Path | None = None,
    moved_by: timedelta = timedelta(0),
    entrypoint: str | None = None,
) -> Path:
    """Copy the second repository's session into another project folder, as Claude Code sometimes does.

    `cwd` and `entrypoint` replace what each copied record names, and
    `moved_by` moves every record's time, so the copy can place in another
    folder, or hold records the original does not.
    """
    original = history.sessions["second_repository"].transcript
    assert original is not None
    lines = []
    latest = None
    for line in original.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if cwd is not None:
            record["cwd"] = str(cwd)
        if entrypoint is not None:
            record["entrypoint"] = entrypoint
        moment = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")) + moved_by
        record["timestamp"] = timestamp_text(moment)
        latest = moment
        lines.append(json.dumps(record))
    assert latest is not None
    copy = history.projects_folder / project_folder_name / original.name
    copy.parent.mkdir(parents=True)
    copy.write_text("\n".join(lines) + "\n", encoding="utf-8")
    set_modification_time(copy, latest)
    return copy


def test_a_session_kept_in_two_project_folders_of_one_repository_is_counted_once(
    history: SyntheticHistory,
) -> None:
    # The copy has the same records two days later: a session resumed from another folder.
    keep_a_copy(history, LATER_FOLDER, moved_by=timedelta(days=2))

    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    joined = " ".join(output.split())
    assert "in 5 sessions." in joined
    assert TWO_FOLDERS_LINE in joined
    library = repositories_by_path(document)[str(example_library(history))]
    assert library["session_count"] == 1
    assert library["interactive_session_count"] == 1
    # Its times and days are of both copies.
    assert library["active_days"] == ["2026-12-02", "2026-12-04"]
    second_repository = history.sessions["second_repository"]
    assert library["first_record_at"] == second_repository.first_at.isoformat()
    assert library["last_record_at"] == (second_repository.last_at + timedelta(days=2)).isoformat()
    assert document["found"]["session_count"] == 5
    assert document["found"]["sessions_in_more_than_one_project_folder_count"] == 1


def test_a_session_kept_in_two_repositories_folders_goes_where_its_first_folder_by_path_places_it(
    history: SyntheticHistory,
) -> None:
    keep_a_copy(history, EARLIER_FOLDER, cwd=example_app(history))

    document = backfill_json([])

    repositories = repositories_by_path(document)
    assert sorted(repositories) == [str(example_app(history))]
    assert repositories[str(example_app(history))]["session_count"] == 5
    assert repositories[str(example_app(history))]["interactive_session_count"] == 4
    assert document["found"]["session_count"] == 5
    assert document["found"]["sessions_in_more_than_one_project_folder_count"] == 1


def test_a_copy_in_a_later_folder_by_path_does_not_move_its_session(history: SyntheticHistory) -> None:
    keep_a_copy(history, LATER_FOLDER, cwd=example_app(history))

    document = backfill_json([])

    repositories = repositories_by_path(document)
    assert repositories[str(example_app(history))]["session_count"] == 4
    assert repositories[str(example_library(history))]["session_count"] == 1
    assert document["found"]["session_count"] == 5


def test_a_session_whose_first_copy_has_no_repository_is_unattributed_and_counted_once(
    history: SyntheticHistory,
) -> None:
    keep_a_copy(history, EARLIER_FOLDER, cwd=history.home / "work" / "notes")

    document = backfill_json([])
    with_unattributed = backfill_json(["--include-unattributed"])

    assert sorted(repositories_by_path(document)) == [str(example_app(history))]
    assert document["unattributed_session_count"] == 2
    assert document["found"]["session_count"] == 4
    assert with_unattributed["unattributed"]["session_count"] == 2
    assert with_unattributed["found"]["session_count"] == 6
    assert with_unattributed["found"]["sessions_in_more_than_one_project_folder_count"] == 1


def test_a_session_whose_first_copy_has_a_repository_is_not_also_unattributed(history: SyntheticHistory) -> None:
    keep_a_copy(history, LATER_FOLDER, cwd=history.home / "work" / "notes")

    document = backfill_json(["--include-unattributed"])

    assert repositories_by_path(document)[str(example_library(history))]["session_count"] == 1
    assert document["unattributed_session_count"] == 1
    assert document["found"]["session_count"] == 6


def test_repo_and_exclude_match_only_the_copy_that_places_the_session(history: SyntheticHistory) -> None:
    keep_a_copy(history, EARLIER_FOLDER, cwd=example_app(history))

    only_library = backfill_json(["--repo", str(example_library(history))])
    only_app = backfill_json(["--repo", str(example_app(history))])
    without_library = backfill_json(["--exclude", str(example_library(history))])

    assert only_library["repositories"] == []
    assert only_library["found"]["session_count"] == 0
    assert only_library["unmatched_folders"] == [str(example_library(history))]
    assert repositories_by_path(only_app)[str(example_app(history))]["session_count"] == 5
    assert repositories_by_path(without_library)[str(example_app(history))]["session_count"] == 5


def test_a_copy_with_no_record_in_the_range_neither_places_nor_counts_its_session(
    history: SyntheticHistory,
) -> None:
    # The earlier folder's copy holds records ten days later than the original's.
    keep_a_copy(history, EARLIER_FOLDER, cwd=example_app(history), moved_by=timedelta(days=10))

    before_the_copy = backfill_json(["--until", "2026-12-05"])
    only_the_copy = backfill_json(["--since", "2026-12-10"])

    repositories = repositories_by_path(before_the_copy)
    assert repositories[str(example_app(history))]["session_count"] == 4
    assert repositories[str(example_library(history))]["session_count"] == 1
    assert before_the_copy["found"]["sessions_in_more_than_one_project_folder_count"] == 0
    assert sorted(repositories_by_path(only_the_copy)) == [str(example_app(history))]
    assert only_the_copy["found"]["session_count"] == 1
    assert only_the_copy["found"]["sessions_in_more_than_one_project_folder_count"] == 0


def test_find_history_keeps_every_copys_transcript_and_the_first_copys_facts(history: SyntheticHistory) -> None:
    copy = keep_a_copy(history, EARLIER_FOLDER, cwd=example_app(history), entrypoint="sdk-cli")

    inventory = find_history(
        Selection(), FakeRunner(), history.projects_folder, backfill_inventory.desktop_sessions_folder()
    )

    session_id = history.sessions["second_repository"].id
    found = []
    for listed_history in inventory.listed_histories(include_unattributed=True):
        for session in listed_history.sessions:
            if session.id == session_id:
                found.append(session)
    assert len(found) == 1
    session = found[0]
    assert session.transcript == copy
    assert session.transcripts == [copy, history.sessions["second_repository"].transcript]
    assert session.entrypoint == "sdk-cli"
    assert session.cwd == example_app(history)
    assert session.repository == example_app(history)
    # A record of the original names an interactive entrypoint, so a person worked in the session.
    assert session.has_interactive_record


def test_the_first_copy_is_first_by_path_compared_folder_by_folder() -> None:
    moment = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    # As one string "/projects/a-b" comes first, because "-" sorts before "/";
    # folder by folder "a" comes before "a-b".
    nested = FoundSession(
        id="example",
        transcript=Path("/projects/a/b/example.jsonl"),
        first_record_at=moment,
        last_record_at=moment,
        active_days=set(),
        entrypoint="cli",
    )
    flat = FoundSession(
        id="example",
        transcript=Path("/projects/a-b/example.jsonl"),
        first_record_at=moment,
        last_record_at=moment,
        active_days=set(),
        entrypoint="sdk-cli",
    )

    merged = merged_session([flat, nested])

    assert merged.transcript == Path("/projects/a/b/example.jsonl")
    assert merged.entrypoint == "cli"
    assert merged.transcripts == [Path("/projects/a/b/example.jsonl"), Path("/projects/a-b/example.jsonl")]


# ---------------------------------------------------------------------------
# Records in shapes nobody expected
# ---------------------------------------------------------------------------


def test_a_transcript_that_cannot_be_read_is_a_warning_and_the_rest_is_listed(history: SyntheticHistory) -> None:
    transcript = history.sessions["second_repository"].transcript
    assert transcript is not None
    transcript.chmod(0o000)
    try:
        exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
        document = backfill_json([])
    finally:
        transcript.chmod(0o600)

    assert exit_code == exit_codes.SUCCESS
    assert str(example_app(history)) in output
    assert "WARN" in standard_error
    assert str(transcript) in standard_error
    assert len(document["problems"]) == 1


def test_only_a_records_own_timestamp_counts(history: SyntheticHistory) -> None:
    transcript = history.sessions["second_repository"].transcript
    assert transcript is not None
    lines = [
        # A time inside what someone wrote, on a record with no time of its own.
        json.dumps({"type": "summary", "message": {"timestamp": "2027-01-05T10:00:00.000Z"}}),
        # A time with no zone, which goodall does not guess.
        json.dumps({"type": "user", "timestamp": "2027-01-06T10:00:00"}),
        'not json at all, though it says "timestamp"',
    ]
    with transcript.open("a", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")

    document = backfill_json([])

    library = repositories_by_path(document)[str(example_library(history))]
    assert library["active_days"] == ["2026-12-02"]


def test_a_fork_is_in_range_by_its_own_records_not_the_ones_it_copied(history: SyntheticHistory) -> None:
    # A fork's transcript begins with copies of its parent's lines, still
    # naming the parent's session and at the parent's times.
    main_transcript = history.sessions["main_checkout"].transcript
    assert main_transcript is not None
    copied_lines = main_transcript.read_text(encoding="utf-8").splitlines()[:4]
    fork_id = "88888888-8888-4888-8888-888888888888"
    own_line = json.loads(copied_lines[0])
    own_line.update({"sessionId": fork_id, "uuid": "fork-0001", "timestamp": "2026-12-05T09:00:00.000Z"})
    fork_transcript = main_transcript.parent / f"{fork_id}.jsonl"
    fork_transcript.write_text("\n".join([*copied_lines, json.dumps(own_line)]) + "\n", encoding="utf-8")

    first_day = backfill_json(["--since", "2026-11-30", "--until", "2026-11-30"])
    fifth_day = backfill_json(["--since", "2026-12-05", "--until", "2026-12-05"])
    whole = backfill_json([])

    assert first_day["found"]["session_count"] == 3
    assert fifth_day["found"]["session_count"] == 1
    app = repositories_by_path(whole)[str(example_app(history))]
    assert app["session_count"] == 5
    assert "2026-12-05" in app["active_days"]


def test_a_fork_whose_only_own_record_has_no_time_is_not_found_at_its_parents_times(
    history: SyntheticHistory,
) -> None:
    main_transcript = history.sessions["main_checkout"].transcript
    assert main_transcript is not None
    copied_lines = main_transcript.read_text(encoding="utf-8").splitlines()[:4]
    fork_id = "77777777-7777-4777-8777-777777777777"
    own_line = json.dumps({"type": "custom-title", "sessionId": fork_id, "customTitle": "An example title"})
    fork_transcript = main_transcript.parent / f"{fork_id}.jsonl"
    fork_transcript.write_text("\n".join([*copied_lines, own_line]) + "\n", encoding="utf-8")

    document = backfill_json([])

    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 4


def test_a_transcript_whose_records_all_name_another_session_is_read_as_its_own(history: SyntheticHistory) -> None:
    # A renamed file: no record names the session the file is named for, so none is taken for a copy.
    library_transcript = history.sessions["second_repository"].transcript
    assert library_transcript is not None
    renamed = library_transcript.parent / "99999999-9999-4999-8999-999999999999.jsonl"
    renamed.write_bytes(library_transcript.read_bytes())

    document = backfill_json([])

    assert repositories_by_path(document)[str(example_library(history))]["session_count"] == 2


def test_a_record_stamped_at_the_edge_of_time_does_not_stop_the_listing(history: SyntheticHistory) -> None:
    transcript = history.sessions["second_repository"].transcript
    assert transcript is not None
    lines = [
        json.dumps({"type": "user", "timestamp": "0001-01-01T00:00:00+14:00"}),
        json.dumps({"type": "user", "timestamp": "9999-12-31T23:59:59-12:00"}),
    ]
    with transcript.open("a", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")

    exit_code, _, _ = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert repositories_by_path(document)[str(example_library(history))]["active_days"] == ["2026-12-02"]


def test_an_entrypoint_goodall_does_not_know_is_counted_as_other(history: SyntheticHistory) -> None:
    transcript = history.sessions["second_repository"].transcript
    assert transcript is not None
    text = transcript.read_text(encoding="utf-8")
    transcript.write_text(text.replace('"entrypoint": "cli"', '"entrypoint": "made-up-application"'), encoding="utf-8")

    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    library = repositories_by_path(document)[str(example_library(history))]
    assert library["interactive_session_count"] == 0
    assert library["other_session_count"] == 1
    assert exit_code == exit_codes.SUCCESS
    assert "1 (0 interactive, 0 headless, 1 other)" in output


# ---------------------------------------------------------------------------
# The inventory itself, for the commands that choose sessions with the same flags
# ---------------------------------------------------------------------------


def test_find_history_names_each_listed_sessions_transcript(history: SyntheticHistory) -> None:
    selection = Selection(repos=(example_library(history),))

    inventory = find_history(
        selection,
        FakeRunner(),
        history.projects_folder,
        backfill_inventory.desktop_sessions_folder(),
    )

    transcripts = []
    for listed_history in inventory.listed_histories(include_unattributed=False):
        for session in listed_history.sessions:
            transcripts.append(session.transcript)
    assert transcripts == [history.sessions["second_repository"].transcript]


def test_listed_histories_add_the_unattributed_group_last_and_only_when_asked_for(
    history: SyntheticHistory,
) -> None:
    inventory = find_history(
        Selection(),
        FakeRunner(),
        history.projects_folder,
        backfill_inventory.desktop_sessions_folder(),
    )

    without_unattributed = inventory.listed_histories(include_unattributed=False)
    with_unattributed = inventory.listed_histories(include_unattributed=True)

    assert without_unattributed == inventory.repositories
    assert with_unattributed == [*inventory.repositories, inventory.unattributed]


def test_listed_histories_leave_out_an_empty_unattributed_group_even_when_asked_for() -> None:
    inventory = Inventory()

    assert inventory.listed_histories(include_unattributed=True) == []


# ---------------------------------------------------------------------------
# Codex threads (Beads issue goodall-1wj.10)
#
# The synthetic history's Codex folder holds one plain thread whose folder
# is no repository (`/work/example`, which is not on this Mac) and one
# compressed placeholder. A test that needs a thread in a repository writes
# one with write_rollout.
# ---------------------------------------------------------------------------


def write_rollout(
    codex_home: Path, thread_id: str, cwd: Path, moments: list[datetime], folder_name: str = "sessions"
) -> Path:
    """A plain rollout file whose session_meta names `cwd`, with a record at each moment, last changed at the last."""
    first = moments[0]
    name = f"rollout-{first.strftime('%Y-%m-%dT%H-%M-%S')}-{thread_id}.jsonl"
    if folder_name == "sessions":
        rollout = codex_home / "sessions" / first.strftime("%Y") / first.strftime("%m") / first.strftime("%d") / name
    else:
        rollout = codex_home / folder_name / name
    rollout.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        {
            "timestamp": timestamp_text(first),
            "type": "session_meta",
            "payload": {"id": thread_id, "cwd": str(cwd), "originator": "Codex Desktop", "source": "vscode"},
        }
    ]
    for moment in moments[1:]:
        lines.append(
            {
                "timestamp": timestamp_text(moment),
                "type": "response_item",
                "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "kumquat"}]},
            }
        )
    text = ""
    for line in lines:
        text += json.dumps(line) + "\n"
    rollout.write_text(text, encoding="utf-8")
    set_modification_time(rollout, moments[-1])
    return rollout


CODEX_THREAD_IN_APP = "019ae5b2-7c41-7d83-9f0a-0000000000a1"


def codex_repositories_by_path(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_path = {}
    for repository in document["codex"]["repositories"]:
        by_path[repository["repository"]] = repository
    return by_path


def test_dry_run_lists_codex_threads_by_the_repository_they_worked_in(history: SyntheticHistory) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    write_rollout(
        history.codex_home,
        CODEX_THREAD_IN_APP,
        first_worktree,
        [datetime(2026, 11, 30, 14, 0, tzinfo=UTC), datetime(2026, 12, 2, 15, 30, tzinfo=UTC)],
    )

    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert standard_error == ""
    assert "Codex threads" in output
    assert codex_repositories_by_path(document) == {
        str(example_app(history)): {
            "repository": str(example_app(history)),
            "thread_count": 1,
            "first_record_at": "2026-11-30T14:00:00+00:00",
            "last_record_at": "2026-12-02T15:30:00+00:00",
            "active_days": ["2026-11-30", "2026-12-02"],
        }
    }
    assert document["codex"]["found"] == {
        "thread_count": 1,
        "first_record_at": "2026-11-30T14:00:00+00:00",
        "last_record_at": "2026-12-02T15:30:00+00:00",
    }
    # Claude Code's sessions are counted as before, apart from the threads.
    assert repositories_by_path(document)[str(example_app(history))]["session_count"] == 4


def test_a_codex_thread_is_in_range_by_its_records_times(history: SyntheticHistory) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    rollout = write_rollout(
        history.codex_home,
        CODEX_THREAD_IN_APP,
        first_worktree,
        [datetime(2026, 11, 30, 14, 0, tzinfo=UTC), datetime(2026, 12, 2, 15, 30, tzinfo=UTC)],
    )
    # A file touched long after its last record does not bring the thread into a later range.
    set_modification_time(rollout, datetime(2026, 12, 20, tzinfo=UTC))

    only_the_second = backfill_json(["--since", "2026-12-02"])
    after_both = backfill_json(["--since", "2026-12-03"])
    before_both = backfill_json(["--until", "2026-11-29"])

    app_thread = codex_repositories_by_path(only_the_second)[str(example_app(history))]
    assert app_thread["active_days"] == ["2026-12-02"]
    assert app_thread["first_record_at"] == "2026-12-02T15:30:00+00:00"
    assert after_both["codex"]["repositories"] == []
    assert before_both["codex"]["repositories"] == []


def test_a_codex_thread_whose_folder_is_no_repository_is_unattributed(history: SyntheticHistory) -> None:
    without = backfill_json([])
    with_unattributed = backfill_json(["--include-unattributed"])
    exit_code, output, _ = run_goodall(["backfill", "--dry-run", "--include-unattributed"])

    assert without["codex"]["unattributed_thread_count"] == 1
    assert without["codex"]["unattributed"] is None
    assert with_unattributed["codex"]["unattributed"] == {
        "thread_count": 1,
        "first_record_at": "2026-12-01T09:30:00+00:00",
        "last_record_at": "2026-12-01T09:30:01+00:00",
        "active_days": ["2026-12-01"],
    }
    assert with_unattributed["codex"]["found"]["thread_count"] == 1
    assert exit_code == exit_codes.SUCCESS
    # The thread's folder is no repository, so it is never printed.
    assert "/work/example\n" not in output
    assert not output.startswith("/work/example") and " /work/example" not in output


@pytest.fixture
def without_zstd(monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall runs on a Python without compression.zstd, as on 3.12 and 3.13."""
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: None)


@pytest.fixture
def with_zstd_stand_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall runs on a Python with compression.zstd, played here by gzip, which every Python has."""
    stand_in = SimpleNamespace(
        ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"),
        ZstdError=gzip.BadGzipFile,
    )
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)


def compress_rollout(rollout: Path) -> Path:
    """Compress a plain rollout file as Codex does after seven days, with gzip standing in for zstd.

    The plain file is replaced by `<name>.zst`, last changed when the plain
    one was.
    """
    last_changed = rollout.stat().st_mtime
    compressed = rollout.with_name(rollout.name + ".zst")
    compressed.write_bytes(gzip.compress(rollout.read_bytes()))
    rollout.unlink()
    os.utime(compressed, (last_changed, last_changed))
    return compressed


@pytest.mark.usefixtures("without_zstd")
def test_a_compressed_codex_thread_is_found_and_unreadable_never_guessed(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])
    everything = backfill_json([])
    # The compressed file was last changed on 2 December, so it holds nothing from the 3rd on.
    after_it_changed = backfill_json(["--since", "2026-12-03"])

    assert exit_code == exit_codes.SUCCESS
    assert everything["codex"]["unreadable_thread_count"] == 1
    assert after_it_changed["codex"]["unreadable_thread_count"] == 0
    joined = " ".join(output.split())
    assert "1 Codex thread found that goodall cannot read" in joined
    assert "goodall cannot read a compressed file on this version of Python" in joined
    # It is in no repository and no count of threads listed.
    assert everything["codex"]["found"]["thread_count"] == 0
    assert everything["codex"]["unattributed_thread_count"] == 1


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_codex_thread_is_listed_by_its_repository_from_its_records(
    history: SyntheticHistory,
) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    compress_rollout(
        write_rollout(
            history.codex_home,
            CODEX_THREAD_IN_APP,
            first_worktree,
            [datetime(2026, 11, 20, 14, 0, tzinfo=UTC), datetime(2026, 11, 21, 15, 30, tzinfo=UTC)],
        )
    )

    document = backfill_json(["--since", "2026-11-21"])

    assert codex_repositories_by_path(document) == {
        str(example_app(history)): {
            "repository": str(example_app(history)),
            "thread_count": 1,
            "first_record_at": "2026-11-21T15:30:00+00:00",
            "last_record_at": "2026-11-21T15:30:00+00:00",
            "active_days": ["2026-11-21"],
        }
    }
    # The synthetic history's placeholder is not compressed data, so it alone is unreadable.
    assert document["codex"]["unreadable_thread_count"] == 1


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_listed_codex_thread_counts_the_days_in_its_compressed_file_too(
    history: SyntheticHistory,
) -> None:
    # A reverted thread: an older file Codex compressed, and a later plain one.
    first_worktree = history.sessions["first_worktree"].cwd
    compress_rollout(
        write_rollout(
            history.codex_home, CODEX_THREAD_IN_APP, first_worktree, [datetime(2026, 11, 20, 14, 0, tzinfo=UTC)]
        )
    )
    write_rollout(history.codex_home, CODEX_THREAD_IN_APP, first_worktree, [datetime(2026, 11, 30, 9, 0, tzinfo=UTC)])

    document = backfill_json([])

    app_thread = codex_repositories_by_path(document)[str(example_app(history))]
    assert app_thread["thread_count"] == 1
    assert app_thread["active_days"] == ["2026-11-20", "2026-11-30"]


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_file_that_is_not_whole_is_unreadable_and_says_so(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])
    everything = backfill_json([])
    after_it_changed = backfill_json(["--since", "2026-12-03"])

    assert exit_code == exit_codes.SUCCESS
    assert everything["codex"]["unreadable_thread_count"] == 1
    assert after_it_changed["codex"]["unreadable_thread_count"] == 0
    joined = " ".join(output.split())
    assert "1 Codex thread found that goodall cannot read" in joined
    assert "cut short or damaged" in joined
    assert "on this version of Python" not in joined


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_file_cut_short_is_listed_by_the_records_before_the_cut_and_counted_unreadable(
    history: SyntheticHistory,
) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    compressed = compress_rollout(
        write_rollout(
            history.codex_home,
            CODEX_THREAD_IN_APP,
            first_worktree,
            [datetime(2026, 11, 20, 14, 0, tzinfo=UTC), datetime(2026, 11, 21, 15, 30, tzinfo=UTC)],
        )
    )
    last_changed = compressed.stat().st_mtime
    whole = compressed.read_bytes()
    # gzip writes its data in one block, so cut the compressed bytes and rebuild a
    # stream that holds the first line whole and then ends without its trailer.
    plain = gzip.decompress(whole)
    first_line = plain.split(b"\n", 1)[0] + b"\n"
    compressor = zlib.compressobj(wbits=31)
    compressed.write_bytes(compressor.compress(first_line) + compressor.flush(zlib.Z_SYNC_FLUSH))
    os.utime(compressed, (last_changed, last_changed))

    document = backfill_json([])

    app_thread = codex_repositories_by_path(document)[str(example_app(history))]
    assert app_thread["active_days"] == ["2026-11-20"]
    # Listed, so not among the unreadable: only the synthetic history's placeholder is.
    assert document["codex"]["unreadable_thread_count"] == 1


@pytest.mark.usefixtures("with_zstd_stand_in")
def test_with_zstd_a_compressed_thread_with_nothing_in_range_is_neither_listed_nor_unreadable(
    history: SyntheticHistory,
) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    compressed = compress_rollout(
        write_rollout(
            history.codex_home, CODEX_THREAD_IN_APP, first_worktree, [datetime(2026, 11, 20, 14, 0, tzinfo=UTC)]
        )
    )
    # Touched after its last record, so its time alone cannot rule it out.
    set_modification_time(compressed, datetime(2026, 12, 5, tzinfo=UTC))

    document = backfill_json(["--since", "2026-12-04"])

    assert document["codex"]["repositories"] == []
    assert document["codex"]["unreadable_thread_count"] == 0


def test_repo_and_exclude_choose_codex_threads_too(history: SyntheticHistory) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    write_rollout(
        history.codex_home,
        CODEX_THREAD_IN_APP,
        first_worktree,
        [datetime(2026, 11, 30, 14, 0, tzinfo=UTC)],
    )
    only_library = backfill_json(["--repo", str(example_library(history))])
    without_app = backfill_json(["--exclude", str(example_app(history))])
    only_app = backfill_json(["--repo", str(example_app(history))])

    assert only_library["codex"]["repositories"] == []
    assert without_app["codex"]["repositories"] == []
    assert list(codex_repositories_by_path(only_app)) == [str(example_app(history))]


def test_a_folder_that_covers_only_a_codex_thread_is_not_called_unmatched(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    only_codex = tmp_path / "home" / "work" / "codex-only"
    make_repository(only_codex)
    write_rollout(history.codex_home, CODEX_THREAD_IN_APP, only_codex, [datetime(2026, 11, 30, 14, 0, tzinfo=UTC)])

    document = backfill_json(["--repo", str(only_codex)])

    assert document["unmatched_folders"] == []
    assert list(codex_repositories_by_path(document)) == [str(only_codex)]


def test_an_archived_codex_thread_is_listed(history: SyntheticHistory) -> None:
    write_rollout(
        history.codex_home,
        CODEX_THREAD_IN_APP,
        history.sessions["first_worktree"].cwd,
        [datetime(2026, 11, 30, 14, 0, tzinfo=UTC)],
        folder_name="archived_sessions",
    )

    document = backfill_json([])

    assert codex_repositories_by_path(document)[str(example_app(history))]["thread_count"] == 1


def test_dry_run_never_prints_what_a_codex_thread_holds_nor_its_id(history: SyntheticHistory) -> None:
    write_rollout(
        history.codex_home,
        CODEX_THREAD_IN_APP,
        history.sessions["first_worktree"].cwd,
        [datetime(2026, 11, 30, 14, 0, tzinfo=UTC), datetime(2026, 11, 30, 14, 5, tzinfo=UTC)],
    )
    printed = ""
    for arguments in [[], ["--json"], ["--include-unattributed"], ["--json", "--include-unattributed"]]:
        exit_code, output, standard_error = run_goodall(["backfill", "--dry-run", *arguments])
        assert exit_code == exit_codes.SUCCESS
        printed = printed + output + standard_error

    assert "kumquat" not in printed
    assert CODEX_THREAD_IN_APP not in printed
    assert "rollout-" not in printed


def test_a_codex_rollout_that_cannot_be_read_is_a_warning_and_the_rest_is_listed(history: SyntheticHistory) -> None:
    history.codex_rollout.chmod(0)
    try:
        exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
        document = backfill_json([])
    finally:
        history.codex_rollout.chmod(0o600)

    assert exit_code == exit_codes.SUCCESS
    assert str(history.codex_rollout) in standard_error
    assert len(document["problems"]) == 1
    assert str(example_app(history)) in output


def test_dry_run_with_no_codex_folder_says_no_codex_threads_were_found(history: SyntheticHistory) -> None:
    shutil.rmtree(history.codex_home)

    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert "No Codex threads were found" in " ".join(output.split())
    assert document["codex"] == {
        "found": {"thread_count": 0, "first_record_at": None, "last_record_at": None},
        "repositories": [],
        "unattributed": None,
        "unattributed_thread_count": 0,
        "unreadable_thread_count": 0,
        "goodall_started_thread_count": 0,
    }


def test_a_codex_thread_keeps_its_repository_when_its_session_meta_is_in_a_file_older_than_the_range(
    history: SyntheticHistory,
) -> None:
    first_worktree = history.sessions["first_worktree"].cwd
    write_rollout(history.codex_home, CODEX_THREAD_IN_APP, first_worktree, [datetime(2026, 11, 30, 14, 0, tzinfo=UTC)])
    # A reverted thread's later file, with no session_meta of its own, written after the range began.
    later_name = f"rollout-2026-12-02T15-00-00-{CODEX_THREAD_IN_APP}_019ae5b2-7c41-7d83-9f0a-0000000000b1.jsonl"
    later_rollout = history.codex_home / "sessions" / "2026" / "12" / "02" / later_name
    later_rollout.parent.mkdir(parents=True, exist_ok=True)
    later_record = {"timestamp": "2026-12-02T15:00:00.000Z", "type": "turn_context", "payload": {}}
    later_rollout.write_text(json.dumps(later_record) + "\n", encoding="utf-8")
    set_modification_time(later_rollout, datetime(2026, 12, 2, 15, 0, tzinfo=UTC))

    document = backfill_json(["--since", "2026-12-01", "--repo", str(example_app(history))])

    assert codex_repositories_by_path(document)[str(example_app(history))]["active_days"] == ["2026-12-02"]
    assert document["unmatched_folders"] == []


def test_a_codex_rollout_gone_between_listing_and_reading_is_passed_over_without_a_warning(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    def gone(rollout_file: Path, selection: Selection, times: object) -> None:
        raise FileNotFoundError(rollout_file)

    monkeypatch.setattr(backfill_inventory, "read_rollout_records", gone)

    document = backfill_json([])

    assert document["problems"] == []


# ---------------------------------------------------------------------------
# Antigravity conversations (Beads issue goodall-r6f9)


def test_dry_run_lists_antigravity_conversations_in_one_group_of_their_own(history: SyntheticHistory) -> None:
    write_antigravity_conversation(
        history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC), datetime(2026, 12, 1, 10, 5, tzinfo=UTC)]
    )
    write_antigravity_conversation(
        history.home,
        [datetime(2026, 12, 2, 16, 0, tzinfo=UTC), datetime(2026, 12, 2, 16, 30, tzinfo=UTC)],
        conversation=OTHER_CONVERSATION,
        application_folder_name="antigravity-cli",
    )

    exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert standard_error == ""
    joined = " ".join(output.split())
    assert "Antigravity conversations on this Mac" in joined
    assert "Antigravity keeps no folder for a conversation" in joined
    assert "2 (2026-12-01, 2026-12-02)" in joined
    assert document["antigravity"] == {
        "found": {
            "conversation_count": 2,
            "first_record_at": "2026-12-01T10:00:00+00:00",
            "last_record_at": "2026-12-02T16:30:00+00:00",
        },
        "active_days": ["2026-12-01", "2026-12-02"],
    }


def test_repo_and_exclude_do_not_choose_antigravity_conversations(history: SyntheticHistory) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)])

    only_library = backfill_json(["--repo", str(example_library(history))])
    without_app = backfill_json(["--exclude", str(example_app(history))])

    assert only_library["antigravity"]["found"]["conversation_count"] == 1
    assert without_app["antigravity"]["found"]["conversation_count"] == 1


def test_an_antigravity_conversation_is_in_range_by_its_steps_times(history: SyntheticHistory) -> None:
    write_antigravity_conversation(
        history.home, [datetime(2026, 11, 30, 10, 0, tzinfo=UTC), datetime(2026, 12, 2, 10, 0, tzinfo=UTC)]
    )

    last_day = backfill_json(["--since", "2026-12-02"])
    between = backfill_json(["--since", "2026-12-01", "--until", "2026-12-01"])

    assert last_day["antigravity"]["found"]["conversation_count"] == 1
    assert last_day["antigravity"]["active_days"] == ["2026-12-02"]
    assert between["antigravity"]["found"]["conversation_count"] == 0


def test_an_antigravity_conversation_with_its_steps_in_chunks_alone_is_listed(history: SyntheticHistory) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)], in_chunks_only=True)

    document = backfill_json([])

    assert document["antigravity"]["found"]["conversation_count"] == 1


def test_an_antigravity_step_cut_across_two_chunks_inside_a_character_is_listed(history: SyntheticHistory) -> None:
    moment = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    step = step_bytes(moment)
    cut = step.index("é".encode()) + 1
    write_antigravity_chunks(history.home, [step[:cut], step[cut:]], moment)

    document = backfill_json([])

    assert document["antigravity"]["found"]["conversation_count"] == 1
    assert document["antigravity"]["active_days"] == ["2026-12-01"]


def test_a_half_written_last_antigravity_chunk_is_not_a_step(history: SyntheticHistory) -> None:
    moment = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    write_antigravity_chunks(history.home, [step_bytes(moment).rstrip(b"\n")], moment)

    document = backfill_json([])

    assert document["antigravity"]["found"]["conversation_count"] == 0


def test_dry_run_never_prints_what_an_antigravity_step_holds_nor_its_conversation_id(
    history: SyntheticHistory,
) -> None:
    transcript = write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)])

    _, output, standard_error = run_goodall(["backfill", "--dry-run", "--include-unattributed"])
    _, json_output, _ = run_goodall(["backfill", "--dry-run", "--json"])

    for printed in (output, standard_error, json_output):
        assert MADE_UP_CONTENT not in printed
        assert CONVERSATION not in printed
        assert str(transcript) not in printed


def test_an_antigravity_transcript_that_cannot_be_read_is_a_warning_naming_the_file(
    history: SyntheticHistory,
) -> None:
    transcript = write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)])
    transcript.chmod(0)
    try:
        exit_code, output, standard_error = run_goodall(["backfill", "--dry-run"])
    finally:
        transcript.chmod(0o600)

    assert exit_code == exit_codes.SUCCESS
    assert str(transcript) in standard_error
    assert MADE_UP_CONTENT not in standard_error
    assert "No Antigravity conversations were found" in " ".join(output.split())


def test_an_antigravity_folder_that_is_a_symbolic_link_is_not_followed(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    write_antigravity_conversation(elsewhere, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)])
    (history.home / ".gemini").mkdir()
    (history.home / ".gemini" / "antigravity").symlink_to(elsewhere / ".gemini" / "antigravity")

    document = backfill_json([])

    assert document["antigravity"]["found"]["conversation_count"] == 0
    assert len(document["problems"]) == 1
    assert "symbolic link" in document["problems"][0]


def test_dry_run_with_no_antigravity_folder_says_none_were_found(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_goodall(["backfill", "--dry-run"])
    document = backfill_json([])

    assert exit_code == exit_codes.SUCCESS
    assert "No Antigravity conversations were found" in " ".join(output.split())
    assert document["antigravity"] == {
        "found": {"conversation_count": 0, "first_record_at": None, "last_record_at": None},
        "active_days": [],
    }


def test_find_history_keeps_where_each_antigravity_conversation_is(history: SyntheticHistory) -> None:
    write_antigravity_conversation(
        history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)], application_folder_name="antigravity-ide"
    )

    inventory = find_history(
        Selection(), FakeRunner(), history.projects_folder, backfill_inventory.desktop_sessions_folder()
    )

    [conversation] = inventory.antigravity.conversations
    assert conversation.id == CONVERSATION
    assert conversation.application_folder_name == "antigravity-ide"
    assert conversation.application_folder == history.home / ".gemini" / "antigravity-ide"


@pytest.mark.parametrize("command", ["backfill", "report"])
def test_help_says_folders_do_not_choose_antigravity_conversations(command: str) -> None:
    help_output = io.StringIO()
    with contextlib.redirect_stdout(help_output):
        cli.main([command, "--help"], runner=FakeRunner())

    assert (
        "Antigravity keeps no folder for a conversation, so --repo and --exclude do not choose its conversations"
        in " ".join(help_output.getvalue().split())
    )

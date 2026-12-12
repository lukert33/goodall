"""Tests of the preview timeline: a timeline built straight from Claude Code's projects folder, read in place.

The preview report (Beads issue goodall-1wj.5) calls
goodall.attribution.timeline_preview.build_preview_timeline the way these tests
do: with the projects folder, the session files the backfill chose, a range
of time and a folder to write in. The history read is the synthetic one in
tests/claude_code_history.py, written inside `tmp_path`, with HOME and
CLAUDE_CONFIG_DIR pointed there so the real home folder is never in reach.
Every word in it is made up.
"""

import hashlib
import os
import shutil
import sqlite3
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from antigravity_history import (
    CONVERSATION,
    MADE_UP_CONTENT,
    OTHER_CONVERSATION,
    write_antigravity_conversation,
)
from claude_code_history import HISTORY_STARTS_AT, SyntheticHistory, write_synthetic_history
from goodall.attribution import timeline, timeline_preview
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, IN_CODEX_HOME, IN_GEMINI_FOLDER
from goodall.capture import codex_family

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
WHOLE_HISTORY = (HISTORY_STARTS_AT - timedelta(days=1), HISTORY_STARTS_AT + timedelta(days=7))

# Made-up texts the synthetic history holds in prompts, replies, tool inputs and tool output.
TEXTS_IN_THE_HISTORY = (
    "Please add a greeting function to the example module.",
    "I added the greeting function.",
    "Write a long example essay.",
    "config.yml",
    "Survey the example folder.",
    "./example.txt",
    "An example message from another session.",
)


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticHistory:
    written = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(written.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(written.claude_config_folder))
    return written


@pytest.fixture
def output_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "report"
    folder.mkdir()
    return folder


def fingerprint(folder: Path) -> dict[str, tuple[int, int, int, str]]:
    """Every file and folder under `folder`: its mode, size, modification time and, for a file, its bytes' hash."""
    found = {}
    for path in sorted(folder.rglob("*")):
        status = path.lstat()
        digest = ""
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        found[str(path.relative_to(folder))] = (status.st_mode, status.st_size, status.st_mtime_ns, digest)
    return found


def pointed_at(timeline_file: Path) -> list[tuple[str, str]]:
    """Every raw record the timeline points into, as (kept_in, path), sorted."""
    connection = sqlite3.connect(timeline_file)
    try:
        return sorted(connection.execute("SELECT kept_in, path FROM raw_records"))
    finally:
        connection.close()


def test_a_preview_reads_every_session_in_place_and_points_into_the_projects_folder(
    history: SyntheticHistory, output_folder: Path
) -> None:
    result = timeline_preview.build_preview_timeline(history.projects_folder, None, *WHOLE_HISTORY, output_folder, NOW)

    assert result.built, result.problems
    assert result.problems == []
    assert result.timeline_file == output_folder / "preview" / "timeline.sqlite3"
    expected = []
    for session in history.sessions.values():
        for transcript in [session.transcript, *session.subagent_transcripts]:
            if transcript is not None:
                expected.append((IN_CLAUDE_PROJECTS, transcript.relative_to(history.projects_folder).as_posix()))
    assert pointed_at(result.timeline_file) == sorted(expected)
    entries = timeline.read_entries_overlapping(result.timeline_file, *WHOLE_HISTORY)
    assert len(entries) == result.entry_count > 0
    kinds = {entry.kind for entry in entries}
    assert {"typed_prompt", "tool_call", "tool_result", "message_text", "tool_call_rejection"} <= kinds
    assert any(entry.in_subagent for entry in entries)


def test_a_preview_reads_only_the_session_files_it_is_given_with_their_subagents(
    history: SyntheticHistory, output_folder: Path
) -> None:
    main_checkout = history.sessions["main_checkout"]
    plain_folder = history.sessions["plain_folder"]
    assert main_checkout.transcript is not None and plain_folder.transcript is not None

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [main_checkout.transcript, plain_folder.transcript],
        *WHOLE_HISTORY,
        output_folder,
        NOW,
    )

    assert result.built, result.problems
    expected = []
    for transcript in [main_checkout.transcript, *main_checkout.subagent_transcripts, plain_folder.transcript]:
        expected.append((IN_CLAUDE_PROJECTS, transcript.relative_to(history.projects_folder).as_posix()))
    assert pointed_at(result.timeline_file) == sorted(expected)


def test_a_preview_keeps_only_the_entries_inside_its_range(history: SyntheticHistory, output_folder: Path) -> None:
    main_checkout = history.sessions["main_checkout"]
    assert main_checkout.transcript is not None
    first_day = (HISTORY_STARTS_AT, HISTORY_STARTS_AT + timedelta(hours=12))

    result = timeline_preview.build_preview_timeline(
        history.projects_folder, [main_checkout.transcript], *first_day, output_folder, NOW
    )

    assert result.built, result.problems
    everything = timeline.read_entries_overlapping(result.timeline_file, *WHOLE_HISTORY)
    assert everything != []
    for entry in everything:
        assert first_day[0] <= entry.started_at <= first_day[1]
    # The second day's interruption is in the transcript but outside the range.
    assert "interruption" not in {entry.kind for entry in everything}


def test_building_a_preview_changes_nothing_in_the_projects_folder(
    history: SyntheticHistory, output_folder: Path
) -> None:
    before = fingerprint(history.claude_config_folder)

    result = timeline_preview.build_preview_timeline(history.projects_folder, None, *WHOLE_HISTORY, output_folder, NOW)

    assert result.built, result.problems
    assert fingerprint(history.claude_config_folder) == before


def test_a_preview_never_writes_over_the_evals_timeline(history: SyntheticHistory, tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    timeline.write_timeline(log_directory, dict(timeline.VERSIONS), [], [])
    eval_timeline = timeline.timeline_file_in(log_directory)
    eval_timeline_bytes = eval_timeline.read_bytes()

    result = timeline_preview.build_preview_timeline(history.projects_folder, None, *WHOLE_HISTORY, log_directory, NOW)

    assert result.built, result.problems
    assert result.timeline_file != eval_timeline
    assert eval_timeline.read_bytes() == eval_timeline_bytes


def test_a_preview_holds_no_text_anyone_wrote_and_only_its_owner_can_read_it(
    history: SyntheticHistory, output_folder: Path
) -> None:
    result = timeline_preview.build_preview_timeline(history.projects_folder, None, *WHOLE_HISTORY, output_folder, NOW)

    assert result.built, result.problems
    contents = result.timeline_file.read_bytes()
    for text in TEXTS_IN_THE_HISTORY:
        assert text.encode("utf-8") not in contents
    assert stat.S_IMODE(os.stat(result.timeline_file).st_mode) == 0o600


def test_a_preview_is_never_written_inside_the_projects_folder(history: SyntheticHistory) -> None:
    before = fingerprint(history.claude_config_folder)

    result = timeline_preview.build_preview_timeline(
        history.projects_folder, None, *WHOLE_HISTORY, history.projects_folder, NOW
    )

    assert not result.built
    assert len(result.problems) == 1
    assert "inside a folder it reads" in result.problems[0]
    assert fingerprint(history.claude_config_folder) == before


def test_a_session_kept_in_two_project_folders_is_in_the_preview_once_from_the_first_by_path(
    history: SyntheticHistory, output_folder: Path
) -> None:
    # Claude Code sometimes keeps one session's transcript under two project
    # folders, both named for the session.
    main_checkout = history.sessions["main_checkout"]
    assert main_checkout.transcript is not None
    first_copy = main_checkout.transcript
    second_copy = history.projects_folder / f"{first_copy.parent.name}-moved" / first_copy.name
    second_copy.parent.mkdir()
    shutil.copy2(first_copy, second_copy)
    once = timeline_preview.build_preview_timeline(
        history.projects_folder, [first_copy], *WHOLE_HISTORY, output_folder, NOW
    )
    assert once.built, once.problems
    entries_from_one_copy = timeline.read_entries_overlapping(once.timeline_file, *WHOLE_HISTORY)

    both = timeline_preview.build_preview_timeline(
        history.projects_folder, [second_copy, first_copy], *WHOLE_HISTORY, output_folder, NOW
    )

    assert both.built, both.problems
    entries = timeline.read_entries_overlapping(both.timeline_file, *WHOLE_HISTORY)
    assert len(entries) == len(entries_from_one_copy)
    typed_prompts = [entry for entry in entries if entry.kind == "typed_prompt"]
    assert len(typed_prompts) == 3
    first_path = first_copy.relative_to(history.projects_folder).as_posix()
    for entry in entries:
        if not entry.in_subagent:
            assert str(entry.raw_record.path) == first_path


# A Codex thread read in place from Codex's own folder (goodall-1wj.15). The
# rollout is the synthetic fixture tests/fixtures/codex_rollouts/exec_thread.jsonl,
# whose records are on 16 November 2026, two weeks before the Claude history.
CODEX_FIXTURE = Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "exec_thread.jsonl"
CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
CODEX_ROLLOUT_INSIDE = f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{CODEX_THREAD}.jsonl"
CODEX_AND_CLAUDE = (datetime(2026, 11, 15, tzinfo=UTC), WHOLE_HISTORY[1])
# Made-up texts the Codex fixture holds in its prompt, replies and tool input and output.
TEXTS_IN_THE_CODEX_ROLLOUT = (
    "Fixture prompt: say hello.",
    "Fixture commentary.",
    "Fixture answer, part one.",
    "echo fixture",
)


def place_codex_thread(history: SyntheticHistory) -> Path:
    """Put the Codex fixture in the synthetic Codex home, where Codex keeps a thread begun that day."""
    rollout = history.codex_home / CODEX_ROLLOUT_INSIDE
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_bytes(CODEX_FIXTURE.read_bytes())
    return rollout


def test_a_preview_reads_the_chosen_codex_threads_in_place_alongside_the_claude_sessions(
    history: SyntheticHistory, output_folder: Path
) -> None:
    place_codex_thread(history)
    main_checkout = history.sessions["main_checkout"]
    assert main_checkout.transcript is not None

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [main_checkout.transcript],
        *CODEX_AND_CLAUDE,
        output_folder,
        NOW,
        codex_folder=history.codex_home,
        codex_threads=[CODEX_THREAD],
    )

    assert result.built, result.problems
    assert result.problems == []
    pointers = pointed_at(result.timeline_file)
    assert (IN_CODEX_HOME, CODEX_ROLLOUT_INSIDE) in pointers
    # The synthetic home's other Codex thread was not chosen, so it is not read.
    other_rollout = history.codex_rollout.relative_to(history.codex_home).as_posix()
    assert (IN_CODEX_HOME, other_rollout) not in pointers
    entries = timeline.read_entries_overlapping(result.timeline_file, *CODEX_AND_CLAUDE)
    codex_entries = [entry for entry in entries if entry.source == "codex"]
    claude_entries = [entry for entry in entries if entry.source == "claude"]
    assert claude_entries != []
    assert {entry.kind for entry in codex_entries} >= {"sdk_prompt", "tool_call", "tool_result", "message_text"}
    for entry in codex_entries:
        assert entry.raw_record.kept_in == IN_CODEX_HOME
        assert str(entry.raw_record.path) == CODEX_ROLLOUT_INSIDE
    for entry in claude_entries:
        assert entry.raw_record.kept_in == IN_CLAUDE_PROJECTS


def test_a_preview_keeps_only_the_codex_entries_inside_its_range(
    history: SyntheticHistory, output_folder: Path
) -> None:
    place_codex_thread(history)

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [],
        *WHOLE_HISTORY,
        output_folder,
        NOW,
        codex_folder=history.codex_home,
        codex_threads=[CODEX_THREAD],
    )

    assert result.built, result.problems
    assert timeline.read_entries_overlapping(result.timeline_file, *CODEX_AND_CLAUDE) == []


def test_reading_codex_threads_for_a_preview_changes_nothing_in_codexs_folder_and_keeps_no_text(
    history: SyntheticHistory, output_folder: Path
) -> None:
    place_codex_thread(history)
    before = fingerprint(history.codex_home)

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [],
        *CODEX_AND_CLAUDE,
        output_folder,
        NOW,
        codex_folder=history.codex_home,
        codex_threads=None,
    )

    assert result.built, result.problems
    assert result.entry_count > 0
    assert fingerprint(history.codex_home) == before
    contents = result.timeline_file.read_bytes()
    for text in TEXTS_IN_THE_CODEX_ROLLOUT:
        assert text.encode("utf-8") not in contents
        for problem in result.problems:
            assert text not in problem


def test_without_zstd_a_compressed_codex_rollout_is_found_but_not_read_and_says_so(
    history: SyntheticHistory, output_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A Python before 3.14 has no compression.zstd (Codex rule 7).
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: None)
    compressed_thread = codex_family.thread_of_rollout(history.compressed_codex_rollout)
    assert compressed_thread is not None

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [],
        *CODEX_AND_CLAUDE,
        output_folder,
        NOW,
        codex_folder=history.codex_home,
        codex_threads=[compressed_thread],
    )

    assert result.built, result.problems
    assert len(result.problems) == 1
    assert "1 compressed Codex rollout file(s) in Codex's own folder" in result.problems[0]
    assert pointed_at(result.timeline_file) == []


def test_a_preview_is_never_written_inside_codexs_folder(history: SyntheticHistory) -> None:
    place_codex_thread(history)
    before = fingerprint(history.codex_home)

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [],
        *CODEX_AND_CLAUDE,
        history.codex_home,
        NOW,
        codex_folder=history.codex_home,
        codex_threads=None,
    )

    assert not result.built
    assert len(result.problems) == 1
    assert "inside a folder it reads" in result.problems[0]
    assert fingerprint(history.codex_home) == before


# ---------------------------------------------------------------------------
# Antigravity conversations, read in place from ~/.gemini (Beads issue goodall-r6f9)

ANTIGRAVITY_DAY = (datetime(2026, 12, 1, 0, 0, tzinfo=UTC), datetime(2026, 12, 1, 23, 59, 59, tzinfo=UTC))


def test_a_preview_reads_the_chosen_antigravity_conversations_in_place(
    history: SyntheticHistory, output_folder: Path
) -> None:
    write_antigravity_conversation(
        history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC), datetime(2026, 12, 1, 10, 5, tzinfo=UTC)]
    )
    write_antigravity_conversation(
        history.home, [datetime(2026, 12, 1, 11, 0, tzinfo=UTC)], conversation=OTHER_CONVERSATION
    )
    gemini_folder = history.home / ".gemini"
    before = fingerprint(gemini_folder)

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [],
        *ANTIGRAVITY_DAY,
        output_folder,
        NOW,
        gemini_folder=gemini_folder,
        antigravity_conversations=[("antigravity", CONVERSATION)],
    )

    assert result.built, result.problems
    assert result.problems == []
    transcript_inside = f"antigravity/brain/{CONVERSATION}/.system_generated/logs/transcript_full.jsonl"
    assert pointed_at(result.timeline_file) == [(IN_GEMINI_FOLDER, transcript_inside)]
    entries = timeline.read_entries_overlapping(result.timeline_file, *ANTIGRAVITY_DAY)
    assert len(entries) == 2
    for entry in entries:
        assert entry.source == "antigravity"
        assert entry.kind == "entry"
        assert entry.actor is None
        assert entry.label_rule is None
        assert entry.source_application == "antigravity_app"
    assert [entry.position for entry in entries] == [1, 2]
    assert [entry.line_type for entry in entries] == ["USER_INPUT", "PLANNER_RESPONSE"]
    assert fingerprint(gemini_folder) == before
    assert MADE_UP_CONTENT.encode() not in result.timeline_file.read_bytes()


def test_a_preview_is_never_written_inside_the_gemini_folder(history: SyntheticHistory) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 10, 0, tzinfo=UTC)])
    gemini_folder = history.home / ".gemini"
    before = fingerprint(gemini_folder)

    result = timeline_preview.build_preview_timeline(
        history.projects_folder,
        [],
        *ANTIGRAVITY_DAY,
        gemini_folder,
        NOW,
        gemini_folder=gemini_folder,
        antigravity_conversations=None,
    )

    assert not result.built
    assert "inside a folder it reads" in result.problems[0]
    assert fingerprint(gemini_folder) == before

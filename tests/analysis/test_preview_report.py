"""Tests of the preview report: `goodall report` over Claude Code's own history, read in place.

The history is the synthetic one in tests/claude_code_history.py, written
inside `tmp_path`, with HOME and CLAUDE_CONFIG_DIR pointed there so the real
home folder is never in reach. Its repositories are real, so real git places
each session. Local time is UTC for every test, so a date on the command
line has one meaning.

What the history holds, as the report should see it:

- example-app: the main checkout's session (three days, cli, with an
  interruption and a rejected tool call), two worktrees' sessions (desktop
  and SDK), a removed worktree's session (desktop), and a session the
  desktop app knows of whose transcript is gone.
- example-library: one session.
- notes: a folder that is no repository, so its session is unattributed.
"""

import io
import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from claude_code_history import SyntheticHistory, write_synthetic_history
from goodall.analysis import preview_report
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, RawRecordPointer, TimelineEntry
from goodall.command_line.cli import main
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
WHOLE_HISTORY = ["--since", "2026-11-29", "--until", "2026-12-07"]

# Made-up texts the synthetic history holds in prompts, replies, tool inputs and tool output.
TEXTS_IN_THE_HISTORY = (
    "Please add a greeting function to the example module.",
    "I added the greeting function.",
    "Write a long example essay.",
    "Tidy up the example configuration file.",
    "config.yml",
    "Survey the example folder.",
    "An example message from another session.",
    "An example session",
    "write the example twice",
)


@pytest.fixture
def utc_local_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Make this Mac's local time UTC, so a date on the command line has a known meaning."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, utc_local_time: None) -> SyntheticHistory:
    written = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(written.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(written.claude_config_folder))
    return written


def run_report(arguments: list[str]) -> tuple[int, str, str]:
    output = io.StringIO()
    errors = io.StringIO()
    exit_code = main(["report", *arguments], terminal=Terminal(output, errors), runner=FakeRunner(), clock=lambda: NOW)
    return exit_code, output.getvalue(), errors.getvalue()


def report_document(arguments: list[str]) -> dict[str, Any]:
    exit_code, output, errors = run_report([*arguments, "--json"])
    assert exit_code == exit_codes.SUCCESS, errors
    document: dict[str, Any] = json.loads(output)
    return document


def repository_named(document: dict[str, Any], folder: Path) -> dict[str, Any]:
    for repository in document["repositories"]:
        if repository["repository"] == str(folder):
            found: dict[str, Any] = repository
            return found
    raise AssertionError(f"no repository {folder} in the report")


def write_desktop_metadata(history: SyntheticHistory, session_id: str, **fields: object) -> Path:
    """Another of the desktop app's session files, for a session whose transcript is there."""
    desktop_file = history.sessions["transcript_missing"].desktop_session_file
    assert desktop_file is not None
    metadata_file = desktop_file.parent / f"local_{session_id}.json"
    metadata_file.write_text(json.dumps({"cliSessionId": session_id, **fields}), encoding="utf-8")
    return metadata_file


def test_the_report_says_preview_and_lists_each_section_in_order(history: SyntheticHistory) -> None:
    exit_code, output, errors = run_report(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS, errors
    assert output.lower().startswith("preview")
    headings = ["Coverage", "By repository", "Steer", "Oversight moments"]
    places = [output.index(heading) for heading in headings]
    assert places == sorted(places)
    assert str(history.home / "work" / "example-app") in output


def test_the_report_holds_no_text_anyone_wrote_and_makes_no_claim_it_may_not(history: SyntheticHistory) -> None:
    _, output, _ = run_report(WHOLE_HISTORY)
    _, json_output, _ = run_report([*WHOLE_HISTORY, "--json"])

    for text in TEXTS_IN_THE_HISTORY:
        assert text not in output
        assert text not in json_output
    for words in ("you worked", "mistake", "anonymous", "human share"):
        assert words not in output.lower()
        assert words not in json_output.lower()


def test_the_report_reads_in_place_and_changes_nothing_in_the_history(history: SyntheticHistory) -> None:
    before = sorted((path, path.stat().st_mtime_ns, path.stat().st_size) for path in history.home.rglob("*"))

    report_document(WHOLE_HISTORY)

    after = sorted((path, path.stat().st_mtime_ns, path.stat().st_size) for path in history.home.rglob("*"))
    assert after == before


def test_coverage_says_the_range_asked_and_found_and_what_was_not_read(history: SyntheticHistory) -> None:
    document = report_document(WHOLE_HISTORY)

    assert document["preview"] is True
    coverage = document["coverage"]
    assert coverage["range_asked"] == {
        "since": "2026-11-29",
        "until": "2026-12-07",
        "started_at": "2026-11-29T00:00:00Z",
        "ended_at": "2026-12-07T23:59:59Z",
    }
    assert coverage["range_found"]["first_record_at"] == "2026-11-30T09:01:00Z"
    assert coverage["range_found"]["last_record_at"].startswith("2026-12-02T")
    assert coverage["sessions_found"] == 5
    assert coverage["sessions_known_to_be_gone"] == 1
    assert "codex" in coverage["sources_not_read"]


def test_each_repository_counts_its_sessions_days_and_hours_with_agent_activity(history: SyntheticHistory) -> None:
    document = report_document(WHOLE_HISTORY)

    app = repository_named(document, history.home / "work" / "example-app")
    assert app["sessions"] == 4
    assert app["interactive_sessions"] == 3
    assert app["headless_sessions"] == 1
    assert app["active_days"] == 3
    assert app["sessions_known_to_be_gone"] == 1
    assert app["hours_with_agent_activity"] > 0
    library = repository_named(document, history.home / "work" / "example-library")
    assert library["sessions"] == 1
    assert library["active_days"] == 1
    assert len(document["repositories"]) == 2


def test_an_unattributed_session_is_left_out_unless_asked_for(history: SyntheticHistory) -> None:
    without = report_document(WHOLE_HISTORY)
    with_unattributed = report_document([*WHOLE_HISTORY, "--include-unattributed"])

    assert None not in [repository["repository"] for repository in without["repositories"]]
    unattributed = [repository for repository in with_unattributed["repositories"] if repository["repository"] is None]
    assert len(unattributed) == 1
    assert unattributed[0]["sessions"] == 1


def test_repo_keeps_only_that_repository_and_exclude_leaves_one_out(history: SyntheticHistory) -> None:
    app_folder = history.home / "work" / "example-app"
    library_folder = history.home / "work" / "example-library"

    only_app = report_document([*WHOLE_HISTORY, "--repo", str(app_folder)])
    without_library = report_document([*WHOLE_HISTORY, "--exclude", str(library_folder)])

    assert [repository["repository"] for repository in only_app["repositories"]] == [str(app_folder)]
    assert only_app["coverage"]["sessions_found"] == 4
    assert [repository["repository"] for repository in without_library["repositories"]] == [str(app_folder)]


def test_since_and_until_keep_only_sessions_with_a_record_in_range(history: SyntheticHistory) -> None:
    # Only the third day: the main checkout's last day and the library's session.
    document = report_document(["--since", "2026-12-02", "--until", "2026-12-02"])

    assert document["coverage"]["sessions_found"] == 2
    app = repository_named(document, history.home / "work" / "example-app")
    assert app["sessions"] == 1
    assert app["active_days"] == 1


def test_steer_splits_prompts_by_who_sent_them_and_never_gives_one_share(history: SyntheticHistory) -> None:
    document = report_document(WHOLE_HISTORY)

    steer = document["steer"]
    assert steer["prompts"] == {
        "typed_in_sessions_the_person_started": 7,
        "marked_typed_in_sessions_another_agent_or_the_app_started": 0,
        "sent_by_another_agent_or_a_program": 1,
        "undecided": 0,
    }
    assert steer["sessions_with_desktop_metadata"] == 0
    assert steer["prompts_marked_human_with_unusual_delivery"] == 0
    assert steer["actions_by_category"]["directed_the_agent"] == 7
    assert steer["actions_by_category"]["stopped_the_agent"] == 1
    assert steer["actions_by_category"]["approved_or_refused"] == 1
    assert steer["actions_by_category"]["steered_the_tool"] == 1


def test_prompts_in_a_session_the_desktop_app_says_another_agent_started_get_their_own_line(
    history: SyntheticHistory,
) -> None:
    main_checkout = history.sessions["main_checkout"].id
    write_desktop_metadata(history, main_checkout, spawnedFrom={"sessionId": "an-example-parent"})

    document = report_document(WHOLE_HISTORY)

    prompts = document["steer"]["prompts"]
    assert prompts["typed_in_sessions_the_person_started"] == 4
    assert prompts["marked_typed_in_sessions_another_agent_or_the_app_started"] == 3
    assert document["steer"]["sessions_with_desktop_metadata"] == 1


def test_oversight_moments_point_at_their_file_and_line(history: SyntheticHistory) -> None:
    document = report_document(WHOLE_HISTORY)

    main_transcript = history.sessions["main_checkout"].transcript
    moments = document["oversight"]
    assert {"kind": "interruption", "at": moments[0]["at"], "file": str(main_transcript), "line": 7} in moments
    assert {"kind": "tool_call_rejection", "at": moments[1]["at"], "file": str(main_transcript), "line": 10} in moments
    assert len(moments) == 2
    _, output, _ = run_report(WHOLE_HISTORY)
    assert f"{main_transcript}:7" in output


def test_an_empty_range_says_so_and_still_succeeds(history: SyntheticHistory) -> None:
    exit_code, output, errors = run_report(["--since", "2025-01-01", "--until", "2025-01-02"])

    assert exit_code == exit_codes.SUCCESS, errors
    assert "No Claude Code session" in output


def test_a_since_after_until_is_a_usage_error(history: SyntheticHistory) -> None:
    exit_code, _, errors = run_report(["--since", "2026-12-07", "--until", "2026-12-01"])

    assert exit_code == exit_codes.USAGE_ERROR
    assert "--since" in errors


def test_a_date_that_is_not_a_date_is_a_usage_error(history: SyntheticHistory) -> None:
    exit_code, _, _ = run_report(["--since", "last week"])
    json_exit_code, output, _ = run_report(["--since", "last week", "--json"])

    assert exit_code == exit_codes.USAGE_ERROR
    assert json_exit_code == exit_codes.USAGE_ERROR
    assert json.loads(output)["failures"][0]["kind"] == "report_date_invalid"


def test_a_since_after_until_keeps_the_reports_own_failure_kind(history: SyntheticHistory) -> None:
    exit_code, output, _ = run_report(["--since", "2026-12-07", "--until", "2026-12-01", "--json"])

    assert exit_code == exit_codes.USAGE_ERROR
    assert json.loads(output)["failures"][0]["kind"] == "report_range_backwards"


# Unit tests of the pieces.


def test_hours_with_agent_activity_join_records_up_to_fifteen_minutes_apart_and_cut_longer_gaps() -> None:
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    moments = [
        start,
        start + timedelta(minutes=10),
        start + timedelta(minutes=25),  # 15 minutes after the one before: joined
        start + timedelta(hours=2),  # a gap over 15 minutes: cut
        start + timedelta(hours=2, minutes=30),  # cut again, alone: no time of its own
    ]

    seconds = preview_report.seconds_with_activity(moments)

    assert seconds == 25 * 60


def test_unusual_delivery_reads_only_whether_the_keys_are_there(tmp_path: Path) -> None:
    transcript = tmp_path / "project" / "session.jsonl"
    transcript.parent.mkdir()
    lines = [
        {"type": "user", "message": {"content": "An example prompt."}},
        {"type": "user", "sentAtMs": 1, "message": {"content": "An example prompt."}},
        {"type": "user", "textNotTyped": True, "message": {"content": "An example prompt."}},
        {"type": "user", "message": {"content": "textNotTyped sentAtMs queueSkipSlashCommands"}},
    ]
    transcript.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")

    count = preview_report.count_unusual_deliveries(tmp_path, {Path("project/session.jsonl"): [1, 2, 3, 4]})

    assert count == 2


def test_a_fork_is_not_found_in_a_range_that_holds_only_the_lines_it_copied(history: SyntheticHistory) -> None:
    main_transcript = history.sessions["main_checkout"].transcript
    assert main_transcript is not None
    copied_lines = main_transcript.read_text(encoding="utf-8").splitlines()[:4]
    fork_id = "88888888-8888-4888-8888-888888888888"
    own_line = json.loads(copied_lines[0])
    own_line.update({"sessionId": fork_id, "uuid": "fork-0001", "timestamp": "2026-12-05T09:00:00.000Z"})
    fork_transcript = main_transcript.parent / f"{fork_id}.jsonl"
    fork_transcript.write_text("\n".join([*copied_lines, json.dumps(own_line)]) + "\n", encoding="utf-8")

    first_day = report_document(["--since", "2026-11-30", "--until", "2026-11-30"])
    fifth_day = report_document(["--since", "2026-12-05", "--until", "2026-12-05"])

    assert first_day["coverage"]["sessions_found"] == 3
    assert fifth_day["coverage"]["sessions_found"] == 1


def test_repo_given_a_worktree_keeps_only_the_sessions_that_worked_there(history: SyntheticHistory) -> None:
    # The backfill's rule: only a repository's main checkout stands for all of it.
    worktree = history.sessions["first_worktree"].cwd

    document = report_document([*WHOLE_HISTORY, "--repo", str(worktree)])

    app = repository_named(document, history.home / "work" / "example-app")
    assert app["sessions"] == 1


def backfill_document(arguments: list[str]) -> dict[str, Any]:
    output = io.StringIO()
    errors = io.StringIO()
    terminal = Terminal(output, errors)
    exit_code = main(["backfill", "--dry-run", "--json", *arguments], terminal=terminal, runner=FakeRunner())
    assert exit_code == exit_codes.SUCCESS, errors.getvalue()
    document: dict[str, Any] = json.loads(output.getvalue())
    return document


def sessions_by_repository_in_backfill(document: dict[str, Any]) -> dict[str | None, tuple[int, int, list[str]]]:
    found: dict[str | None, tuple[int, int, list[str]]] = {}
    groups = [*document["repositories"]]
    if document["unattributed"] is not None and (
        document["unattributed"]["session_count"] or document["unattributed"]["transcript_gone_session_count"]
    ):
        groups.append({**document["unattributed"], "repository": None})
    for group in groups:
        found[group["repository"]] = (
            group["session_count"],
            group["transcript_gone_session_count"],
            group["active_days"],
        )
    return found


def sessions_by_repository_in_report(document: dict[str, Any]) -> dict[str | None, tuple[int, int, int]]:
    found: dict[str | None, tuple[int, int, int]] = {}
    for repository in document["repositories"]:
        found[repository["repository"]] = (
            repository["sessions"],
            repository["sessions_known_to_be_gone"],
            repository["active_days"],
        )
    return found


@pytest.mark.parametrize(
    "flags",
    [
        [],
        WHOLE_HISTORY,
        ["--since", "2026-12-02", "--until", "2026-12-02"],
        ["--since", "2026-12-01"],
        ["--until", "2026-11-30"],
        ["--include-unattributed"],
        ["--repo", "{first_worktree}"],
        ["--repo", "{work}"],
        ["--exclude", "{library}"],
    ],
)
def test_the_report_and_the_backfill_list_the_same_sessions_for_the_same_flags(
    history: SyntheticHistory, flags: list[str]
) -> None:
    folders = {
        "first_worktree": str(history.sessions["first_worktree"].cwd),
        "work": str(history.home / "work"),
        "library": str(history.home / "work" / "example-library"),
    }
    typed = []
    for flag in flags:
        typed.append(flag.format(**folders))

    backfill = sessions_by_repository_in_backfill(backfill_document(typed))
    report = sessions_by_repository_in_report(report_document(typed))

    assert backfill, "the synthetic history should hold sessions for these flags"
    assert sorted(backfill, key=str) == sorted(report, key=str)
    for repository, (sessions, gone, days) in backfill.items():
        assert report[repository] == (sessions, gone, len(days))


def test_the_text_table_has_a_column_for_every_kind_of_session(history: SyntheticHistory) -> None:
    _, output, _ = run_report(WHOLE_HISTORY)

    for heading in ("Terminal or app", "SDK", "Other"):
        assert heading in output


def test_records_of_one_interruption_written_together_count_as_one_moment() -> None:
    pointer = RawRecordPointer(IN_CLAUDE_PROJECTS, PurePosixPath("project/session.jsonl"))
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def interruption(at: datetime, line: int) -> TimelineEntry:
        return TimelineEntry(
            started_at=at,
            duration_seconds=None,
            source="claude",
            kind="interruption",
            actor="human",
            raw_record=pointer,
            position=line,
            category="stopped_the_agent",
        )

    entries = [
        interruption(start, 7),
        interruption(start + timedelta(seconds=1), 8),
        interruption(start + timedelta(minutes=1), 20),
    ]

    moments = preview_report.oversight_moments(Path("/projects"), entries)

    assert [moment.line for moment in moments] == [7, 20]

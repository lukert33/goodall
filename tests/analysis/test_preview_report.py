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

import gzip
import io
import json
import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any

import pytest

from antigravity_history import (
    CONVERSATION,
    MADE_UP_CONTENT,
    OTHER_CONVERSATION,
    write_antigravity_conversation,
)
from claude_code_history import (
    SyntheticHistory,
    resume_as_a_person,
    set_up_goodall,
    write_goodall_started_record,
    write_synthetic_history,
)
from goodall.analysis import preview_report, report_activity
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, RawRecordPointer, TimelineEntry
from goodall.capture import codex_family, records
from goodall.capture.backfill_inventory import Selection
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
    # No eval is set up unless a test sets one up: goodall's own settings folder is empty.
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "no-goodall-settings"))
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
    assert "antigravity" not in coverage["sources_not_read"]
    assert coverage["antigravity_conversations_found"] == 0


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


def use_goodall_settings(history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Set goodall up on this account, as an eval account is; returns its log directory."""
    log_directory = set_up_goodall(history.home)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(history.home / "goodall-config"))
    return log_directory


def test_a_session_goodall_started_is_left_out_of_every_count_and_said_so(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)

    document = report_document(WHOLE_HISTORY)
    exit_code, output, _ = run_report(WHOLE_HISTORY)

    assert document["coverage"]["sessions_found"] == 4
    assert document["coverage"]["goodall_started_sessions_left_out"] == 1
    app = repository_named(document, history.home / "work" / "example-app")
    assert app["sessions"] == 3
    assert app["headless_sessions"] == 0
    assert document["problems"] == []
    assert exit_code == exit_codes.SUCCESS
    assert "because goodall started them itself: Claude Code sessions, 1;" in " ".join(output.split())


def test_a_session_goodall_started_that_a_person_resumed_is_counted_as_theirs(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)
    resume_as_a_person(goodall_session, goodall_session.last_at + timedelta(hours=1))

    document = report_document(WHOLE_HISTORY)

    assert document["coverage"]["sessions_found"] == 5
    assert document["coverage"]["goodall_started_sessions_left_out"] == 0


def test_with_no_local_settings_the_report_leaves_no_session_out(history: SyntheticHistory, tmp_path: Path) -> None:
    goodall_session = history.sessions["second_worktree"]
    write_goodall_started_record(
        tmp_path / "a-log-directory-not-in-settings", goodall_session.id, goodall_session.first_at
    )

    document = report_document(WHOLE_HISTORY)

    assert document["coverage"]["sessions_found"] == 5
    assert document["coverage"]["goodall_started_sessions_left_out"] == 0
    assert document["coverage"]["goodall_started_codex_threads_left_out"] == 0
    assert document["problems"] == []


def test_records_the_report_cannot_list_are_a_problem_and_leave_nothing_out(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    goodall_session = history.sessions["second_worktree"]
    record = write_goodall_started_record(log_directory, goodall_session.id, goodall_session.first_at)
    record.parent.chmod(0o000)
    try:
        document = report_document(WHOLE_HISTORY)
    finally:
        record.parent.chmod(0o700)

    assert document["coverage"]["sessions_found"] == 5
    assert len(document["problems"]) == 1
    assert str(record.parent) in document["problems"][0]


def test_local_settings_the_report_cannot_read_are_shown_as_a_problem(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_goodall_settings(history, monkeypatch)
    settings_file = history.home / "goodall-config" / "local-settings.toml"
    settings_file.write_text("this is not toml = = =\n", encoding="utf-8")

    exit_code, output, errors = run_report(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS, errors
    assert str(settings_file) in " ".join(output.split())
    assert "No session goodall started itself was left out" in " ".join(output.split())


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
    terminal = "claude_code_terminal"
    first = {"kind": "interruption", "at": moments[0]["at"], "file": str(main_transcript), "line": 7}
    second = {"kind": "tool_call_rejection", "at": moments[1]["at"], "file": str(main_transcript), "line": 10}
    assert {**first, "agent_app": terminal} in moments
    assert {**second, "agent_app": terminal} in moments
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


# The keys of the JSON document as docs/analysis/preview-report.md gives them,
# by where each object sits: "repositories[]" is each repository,
# "oversight[]" each oversight moment, "agent_apps[]", "days[]" and
# "models[]" each agent app's, local day's and model's counts, and
# "activity.days[]" each local day's time from ActivityWatch's copies. The keys under `actions_by_category`
# are categories, not part of the shape, so that object is a leaf here.
JSON_KEYS_BY_PLACE = {
    "": {
        "preview",
        "schema_version",
        "report_rules_version",
        "timeline_rules_version",
        "coverage",
        "repositories",
        "antigravity",
        "steer",
        "oversight",
        "agent_apps",
        "days",
        "models",
        "activity",
        "problems",
    },
    "activity": {"why_none", "covers", "days"},
    "activity.days[]": {
        "day",
        "work_block_seconds",
        "applications",
        "away_from_keyboard_seconds",
        "not_watched_seconds",
    },
    "activity.days[].applications[]": {"application", "seconds"},
    "coverage": {
        "range_asked",
        "range_found",
        "sessions_found",
        "sessions_known_to_be_gone",
        "unattributed_sessions_left_out",
        "codex_threads_found",
        "codex_threads_unreadable",
        "unattributed_codex_threads_left_out",
        "goodall_started_sessions_left_out",
        "goodall_started_codex_threads_left_out",
        "antigravity_conversations_found",
        "unmatched_folders",
        "sources_not_read",
    },
    "coverage.range_asked": {"since", "until", "started_at", "ended_at"},
    "coverage.range_found": {"first_record_at", "last_record_at"},
    "repositories[]": {
        "repository",
        "sessions",
        "interactive_sessions",
        "headless_sessions",
        "other_sessions",
        "codex_threads",
        "active_days",
        "hours_with_agent_activity",
        "first_record_at",
        "last_record_at",
        "sessions_known_to_be_gone",
    },
    "antigravity": {
        "conversations",
        "active_days",
        "hours_with_agent_activity",
        "timeline_entries",
        "first_record_at",
        "last_record_at",
    },
    "steer": {
        "actions_by_category",
        "prompts",
        "sessions_with_desktop_metadata",
        "prompts_marked_human_with_unusual_delivery",
    },
    "steer.prompts": {
        "typed_in_sessions_the_person_started",
        "marked_typed_in_sessions_another_agent_or_the_app_started",
        "sent_by_another_agent_or_a_program",
        "undecided",
    },
    "oversight[]": {"kind", "at", "file", "line", "agent_app"},
    "agent_apps[]": {
        "agent_app",
        "sessions",
        "timeline_entries",
        "hours_with_agent_activity",
        "actions_by_category",
        "prompts",
    },
    "agent_apps[].prompts": {
        "typed_in_sessions_the_person_started",
        "marked_typed_in_sessions_another_agent_or_the_app_started",
        "sent_by_another_agent_or_a_program",
        "undecided",
    },
    "models[]": {
        "model",
        "sessions",
        "timeline_entries",
        "hours_with_agent_activity",
        "actions_by_category",
        "prompts",
    },
    "models[].prompts": {
        "typed_in_sessions_the_person_started",
        "marked_typed_in_sessions_another_agent_or_the_app_started",
        "sent_by_another_agent_or_a_program",
        "undecided",
    },
    "days[]": {
        "day",
        "sessions",
        "timeline_entries",
        "hours_with_agent_activity",
        "actions_by_category",
        "prompts",
    },
    "days[].prompts": {
        "typed_in_sessions_the_person_started",
        "marked_typed_in_sessions_another_agent_or_the_app_started",
        "sent_by_another_agent_or_a_program",
        "undecided",
    },
}

# The keys of the document `goodall report --json` writes when it shows no report.
FAILURE_JSON_KEYS = {"preview", "schema_version", "failures", "problems"}


def objects_by_place(document: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Each object of the document that JSON_KEYS_BY_PLACE pins, with its place."""
    found = [("", document)]
    coverage = document["coverage"]
    found.append(("coverage", coverage))
    found.append(("coverage.range_asked", coverage["range_asked"]))
    found.append(("coverage.range_found", coverage["range_found"]))
    for repository in document["repositories"]:
        found.append(("repositories[]", repository))
    found.append(("antigravity", document["antigravity"]))
    found.append(("steer", document["steer"]))
    found.append(("steer.prompts", document["steer"]["prompts"]))
    for moment in document["oversight"]:
        found.append(("oversight[]", moment))
    for agent_app in document["agent_apps"]:
        found.append(("agent_apps[]", agent_app))
        found.append(("agent_apps[].prompts", agent_app["prompts"]))
    for day in document["days"]:
        found.append(("days[]", day))
        found.append(("days[].prompts", day["prompts"]))
    for model in document["models"]:
        found.append(("models[]", model))
        found.append(("models[].prompts", model["prompts"]))
    found.append(("activity", document["activity"]))
    for activity_day in document["activity"]["days"]:
        found.append(("activity.days[]", activity_day))
        for application in activity_day["applications"]:
            found.append(("activity.days[].applications[]", application))
    return found


def test_the_json_document_keeps_every_key_it_has_promised(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_activitywatch_copies(history, monkeypatch)
    document = report_document(WHOLE_HISTORY)

    places_seen = set()
    for place, json_object in objects_by_place(document):
        places_seen.add(place)
        missing = JSON_KEYS_BY_PLACE[place] - json_object.keys()
        assert not missing, f"{place or 'the top level'} lost {sorted(missing)}: raise schema_version first"
    assert places_seen == set(JSON_KEYS_BY_PLACE)


def test_the_json_document_carries_a_shape_version_apart_from_the_rules_version(history: SyntheticHistory) -> None:
    document = report_document(WHOLE_HISTORY)

    assert document["schema_version"] == preview_report.REPORT_SCHEMA_VERSION == 1
    assert document["report_rules_version"] == preview_report.REPORT_RULES_VERSION


def test_a_usage_error_as_json_carries_the_shape_version(history: SyntheticHistory) -> None:
    _, output, _ = run_report(["--since", "last week", "--json"])

    document = json.loads(output)
    assert document.keys() == FAILURE_JSON_KEYS
    assert document["schema_version"] == preview_report.REPORT_SCHEMA_VERSION


def test_a_preview_not_built_as_json_carries_the_shape_version(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_report, "preview_entries", lambda *arguments, **keywords: None)

    exit_code, output, _ = run_report([*WHOLE_HISTORY, "--json"])

    document = json.loads(output)
    assert exit_code == exit_codes.ERROR
    assert document.keys() == FAILURE_JSON_KEYS
    assert document["schema_version"] == preview_report.REPORT_SCHEMA_VERSION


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


def test_a_session_kept_in_two_project_folders_is_read_from_both(history: SyntheticHistory) -> None:
    # Claude Code sometimes keeps one session's transcript under two project
    # folders. This copy, in a folder after the original's by path, holds
    # the same work a day later, as entries of its own (goodall-638z).
    original = history.sessions["second_repository"].transcript
    assert original is not None
    lines = []
    for line in original.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        record["uuid"] = "resumed-" + record["uuid"]
        if record["parentUuid"] is not None:
            record["parentUuid"] = "resumed-" + record["parentUuid"]
        moment = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")) + timedelta(days=1)
        record["timestamp"] = moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        lines.append(json.dumps(record))
    copy = history.claude_config_folder / "projects" / "-z-later-folder" / original.name
    copy.parent.mkdir(parents=True)
    copy.write_text("\n".join(lines) + "\n", encoding="utf-8")

    document = report_document(WHOLE_HISTORY)

    library = repository_named(document, history.home / "work" / "example-library")
    assert library["sessions"] == 1
    assert library["active_days"] == 2
    # The copy's prompt is read as well as the original's.
    assert document["steer"]["prompts"]["typed_in_sessions_the_person_started"] == 8


def copy_transcript_into_a_later_folder(history: SyntheticHistory, session: str, cwd: Path | None = None) -> Path:
    """A verbatim copy of a session's transcript in a project folder after its own by path, as Claude Code keeps one.

    With `cwd`, every line of the copy names that working folder instead,
    as a copy kept after the session's folder moved does.
    """
    original = history.sessions[session].transcript
    assert original is not None
    lines = []
    for line in original.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if cwd is not None and "cwd" in record:
            record["cwd"] = str(cwd)
        lines.append(json.dumps(record))
    copy = history.claude_config_folder / "projects" / "-z-later-folder" / original.name
    copy.parent.mkdir(parents=True)
    copy.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return copy


def test_a_session_kept_in_two_folders_of_one_repository_is_counted_once_in_every_section(
    history: SyntheticHistory,
) -> None:
    # The main checkout's session has an interruption and a rejected tool
    # call, and the desktop app keeps a file about it.
    write_desktop_metadata(history, history.sessions["main_checkout"].id, spawnedFrom={"sessionId": "a-parent"})
    with_one_copy = report_document(WHOLE_HISTORY)
    _, text_with_one_copy, _ = run_report(WHOLE_HISTORY)

    copy_transcript_into_a_later_folder(history, "main_checkout")

    assert report_document(WHOLE_HISTORY) == with_one_copy
    _, text_with_two_copies, _ = run_report(WHOLE_HISTORY)
    assert text_with_two_copies == text_with_one_copy


def test_a_session_kept_in_two_repositories_is_counted_once_where_its_first_folder_places_it(
    history: SyntheticHistory,
) -> None:
    write_desktop_metadata(history, history.sessions["main_checkout"].id, spawnedFrom={"sessionId": "a-parent"})
    with_one_copy = report_document(WHOLE_HISTORY)

    copy_transcript_into_a_later_folder(history, "main_checkout", cwd=history.home / "work" / "example-library")

    assert report_document(WHOLE_HISTORY) == with_one_copy


def test_a_line_with_no_uuid_kept_in_both_copies_is_counted_once_from_each(history: SyntheticHistory) -> None:
    # The timeline matches a line in two copies by its session and uuid
    # (goodall-gfyf). A line with neither cannot be matched, and the report
    # cannot tell it from two lines, so it counts both: a limit
    # docs/analysis/preview-report.md states.
    original = history.sessions["second_repository"].transcript
    assert original is not None
    first_line = json.loads(original.read_text(encoding="utf-8").splitlines()[0])
    # A prompt the person typed, as the session's first line is, with no uuid or session id.
    unmatched_line = dict(first_line)
    del unmatched_line["uuid"]
    del unmatched_line["sessionId"]
    with original.open("a", encoding="utf-8") as transcript:
        transcript.write(json.dumps(unmatched_line) + "\n")
    with_one_copy = report_document(WHOLE_HISTORY)

    copy_transcript_into_a_later_folder(history, "second_repository")

    with_two_copies = report_document(WHOLE_HISTORY)
    assert with_two_copies["coverage"] == with_one_copy["coverage"]
    assert with_two_copies["repositories"] == with_one_copy["repositories"]
    prompts_with_one_copy = sum(with_one_copy["steer"]["prompts"].values())
    assert sum(with_two_copies["steer"]["prompts"].values()) == prompts_with_one_copy + 1


def test_records_of_one_interruption_in_two_copies_of_a_session_count_as_one_moment() -> None:
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    entries = []
    for project, at in (("project-a", start), ("project-b", start + timedelta(seconds=1))):
        entries.append(
            TimelineEntry(
                started_at=at,
                duration_seconds=None,
                source="claude",
                kind="interruption",
                actor="human",
                raw_record=RawRecordPointer(IN_CLAUDE_PROJECTS, PurePosixPath(f"{project}/session.jsonl")),
                position=7,
                category="stopped_the_agent",
            )
        )

    moments = preview_report.oversight_moments(Path("/projects"), entries)

    assert [moment.file for moment in moments] == [Path("/projects/project-a/session.jsonl")]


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


# Codex threads (goodall-1wj.14). Each is one of the synthetic fixtures in
# tests/fixtures/codex_rollouts, moved to a day inside WHOLE_HISTORY and
# into one of the synthetic history's repositories. The tui fixture's
# thread is a person's (originator codex-tui, one typed prompt); the exec
# fixture's was started by `codex exec` (one prompt from a script or a
# person, so its sender is not marked).
CODEX_FIXTURES = Path(__file__).parent.parent / "fixtures" / "codex_rollouts"
CODEX_FIXTURE_DAY = "2026-11-16T09:35"
CODEX_FIXTURE_FOLDER = "/Users/ada/work"
TUI_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
EXEC_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f61"
# Made-up texts the Codex fixtures hold in prompts, replies and tool input and output.
TEXTS_IN_THE_CODEX_FIXTURES = (
    "Fixture prompt: say hello.",
    "Fixture commentary.",
    "Fixture answer, part one.",
    "echo fixture",
)


def place_codex_thread(codex_home: Path, fixture_name: str, thread_id: str, day: str, working_folder: Path) -> Path:
    """Write a fixture's rollout into a Codex folder as `thread_id`, on `day` (YYYY-MM-DD), in `working_folder`."""
    text = (CODEX_FIXTURES / fixture_name).read_text(encoding="utf-8")
    fixture_thread = None
    for line in text.splitlines():
        record = json.loads(line)
        if record.get("type") == "session_meta":
            fixture_thread = record["payload"]["id"]
            break
    assert fixture_thread is not None
    text = text.replace(fixture_thread, thread_id)
    text = text.replace(CODEX_FIXTURE_DAY, f"{day}T09:35")
    text = text.replace(CODEX_FIXTURE_FOLDER, str(working_folder))
    year, month, day_of_month = day.split("-")
    rollout = codex_home / "sessions" / year / month / day_of_month / f"rollout-{day}T09-35-00-{thread_id}.jsonl"
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_text(text, encoding="utf-8")
    return rollout


def place_codex_threads(history: SyntheticHistory) -> None:
    """A person's Codex thread in example-app on 3 December, a `codex exec` one in example-library on 4 December."""
    place_codex_thread(
        history.codex_home, "tui_thread.jsonl", TUI_THREAD, "2026-12-03", history.home / "work" / "example-app"
    )
    place_codex_thread(
        history.codex_home, "exec_thread.jsonl", EXEC_THREAD, "2026-12-04", history.home / "work" / "example-library"
    )


def test_codex_threads_are_read_and_counted_in_coverage(history: SyntheticHistory) -> None:
    place_codex_threads(history)

    coverage = report_document(WHOLE_HISTORY)["coverage"]

    assert "codex" not in coverage["sources_not_read"]
    assert coverage["codex_threads_found"] == 2
    # The synthetic history's compressed placeholder may hold a record in the range, and cannot be read.
    assert coverage["codex_threads_unreadable"] == 1
    # The synthetic history's own plain thread worked in a folder that is no repository.
    assert coverage["unattributed_codex_threads_left_out"] == 1
    assert coverage["sessions_found"] == 5
    assert coverage["range_found"]["last_record_at"].startswith("2026-12-04T09:35")


def unreadable_line(output: str) -> str:
    """The coverage fact that counts the Codex threads goodall could not read, its wrapped words joined.

    It runs from its label to the next fact, "Not read".
    """
    joined = " ".join(output.split())
    start = joined.index("Codex, unreadable")
    return joined[start : joined.index("Not read", start)]


def test_without_zstd_an_unreadable_codex_thread_is_put_down_to_this_python(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Python 3.12 and 3.13 have no compression.zstd.
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: None)

    exit_code, output, _ = run_report(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS
    line = unreadable_line(output)
    assert "1 thread (compressed by Codex, and goodall cannot read a compressed file on this version of Python)" in line
    assert "yet" not in line


def test_with_zstd_an_unreadable_codex_thread_is_put_down_to_a_damaged_file(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A Python with compression.zstd, played by gzip, which every Python has.
    # The synthetic history's compressed placeholder is not gzip data, so it reads as damaged.
    stand_in = SimpleNamespace(
        ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"),
        ZstdError=gzip.BadGzipFile,
    )
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)

    exit_code, output, _ = run_report(WHOLE_HISTORY)

    assert exit_code == exit_codes.SUCCESS
    line = unreadable_line(output)
    assert "1 thread (compressed by Codex, and its file is cut short or damaged)" in line
    assert "version of Python" not in line


def test_each_repository_counts_its_codex_threads_and_their_days_and_hours(history: SyntheticHistory) -> None:
    before = report_document(WHOLE_HISTORY)
    place_codex_threads(history)

    document = report_document(WHOLE_HISTORY)

    app = repository_named(document, history.home / "work" / "example-app")
    assert app["codex_threads"] == 1
    assert app["sessions"] == 4
    assert app["active_days"] == 4
    assert (
        app["hours_with_agent_activity"]
        >= repository_named(before, history.home / "work" / "example-app")["hours_with_agent_activity"]
    )
    library = repository_named(document, history.home / "work" / "example-library")
    assert library["codex_threads"] == 1
    assert library["active_days"] == 2
    assert library["last_record_at"].startswith("2026-12-04T09:35")


def test_a_codex_thread_in_a_repository_with_no_claude_session_gets_a_line_of_its_own(
    history: SyntheticHistory,
) -> None:
    other_repository = history.home / "work" / "example-app"
    place_codex_thread(history.codex_home, "tui_thread.jsonl", TUI_THREAD, "2026-12-03", other_repository)

    document = report_document(["--since", "2026-12-03", "--until", "2026-12-03"])

    assert document["coverage"]["sessions_found"] == 0
    assert document["coverage"]["codex_threads_found"] == 1
    app = repository_named(document, other_repository)
    assert (app["sessions"], app["codex_threads"], app["active_days"]) == (0, 1, 1)


def test_an_unattributed_codex_thread_is_counted_only_when_asked_for(history: SyntheticHistory) -> None:
    document = report_document([*WHOLE_HISTORY, "--include-unattributed"])

    unattributed = [repository for repository in document["repositories"] if repository["repository"] is None]
    assert len(unattributed) == 1
    assert (unattributed[0]["sessions"], unattributed[0]["codex_threads"]) == (1, 1)
    assert document["coverage"]["unattributed_codex_threads_left_out"] == 0


def test_codex_prompts_join_the_steer_lines_by_who_the_rollout_says_sent_them(history: SyntheticHistory) -> None:
    before = report_document(WHOLE_HISTORY)["steer"]
    place_codex_threads(history)

    steer = report_document(WHOLE_HISTORY)["steer"]

    typed_before = before["prompts"][preview_report.TYPED_BY_THE_PERSON]
    undecided_before = before["prompts"][preview_report.UNDECIDED]
    # The tui thread's prompt is marked as the person's.
    assert steer["prompts"][preview_report.TYPED_BY_THE_PERSON] == typed_before + 1
    # `codex exec` takes a prompt from a script or a person, so the exec thread's is undecided.
    assert steer["prompts"][preview_report.UNDECIDED] == undecided_before + 1
    assert steer["prompts"][preview_report.SENT_BY_ANOTHER] == before["prompts"][preview_report.SENT_BY_ANOTHER]
    assert steer["prompts_marked_human_with_unusual_delivery"] == before["prompts_marked_human_with_unusual_delivery"]
    directed_before = before["actions_by_category"].get("directed_the_agent", 0)
    assert steer["actions_by_category"]["directed_the_agent"] == directed_before + 1


def test_prompts_between_the_agents_of_one_codex_run_are_not_counted(history: SyntheticHistory) -> None:
    before = report_document(WHOLE_HISTORY)["steer"]["prompts"]
    app_folder = history.home / "work" / "example-app"
    place_codex_thread(history.codex_home, "subagent_thread.jsonl", TUI_THREAD, "2026-12-03", app_folder)
    place_codex_thread(history.codex_home, "agent_message_thread.jsonl", EXEC_THREAD, "2026-12-03", app_folder)

    document = report_document(WHOLE_HISTORY)

    assert repository_named(document, app_folder)["codex_threads"] == 2
    prompts = document["steer"]["prompts"]
    # The agent message thread was started by `codex exec`, whose one prompt is undecided; the
    # message another agent sent it, and every prompt of the subagent's thread, are not counted.
    assert prompts[preview_report.UNDECIDED] == before[preview_report.UNDECIDED] + 1
    for line in (preview_report.TYPED_BY_THE_PERSON, preview_report.SENT_BY_ANOTHER):
        assert prompts[line] == before[line]


def test_a_codex_thread_reported_holds_no_text_and_its_folder_is_left_unchanged(history: SyntheticHistory) -> None:
    place_codex_threads(history)
    before = sorted((path, path.stat().st_mtime_ns, path.stat().st_size) for path in history.codex_home.rglob("*"))

    _, output, _ = run_report(WHOLE_HISTORY)
    _, json_output, _ = run_report([*WHOLE_HISTORY, "--json"])

    after = sorted((path, path.stat().st_mtime_ns, path.stat().st_size) for path in history.codex_home.rglob("*"))
    assert after == before
    for text in TEXTS_IN_THE_CODEX_FIXTURES:
        assert text not in output
        assert text not in json_output
    assert "Codex threads" in output


def test_codex_threads_in_two_codex_folders_are_each_read_from_their_own(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    claude_only = report_document(["--since", "2026-12-02", "--until", "2026-12-04"])["steer"]["prompts"]
    other_codex_home = history.home / "other-codex"
    monkeypatch.setenv("CODEX_HOME", str(other_codex_home))
    place_codex_thread(
        history.codex_home, "tui_thread.jsonl", TUI_THREAD, "2026-12-03", history.home / "work" / "example-app"
    )
    place_codex_thread(
        other_codex_home, "exec_thread.jsonl", EXEC_THREAD, "2026-12-04", history.home / "work" / "example-app"
    )

    # The range holds the main checkout's last Claude day too, so reading Claude twice would show.
    document = report_document(["--since", "2026-12-02", "--until", "2026-12-04"])

    app = repository_named(document, history.home / "work" / "example-app")
    assert (app["sessions"], app["codex_threads"], app["active_days"]) == (1, 2, 3)
    prompts = document["steer"]["prompts"]
    assert prompts[preview_report.TYPED_BY_THE_PERSON] == claude_only[preview_report.TYPED_BY_THE_PERSON] + 1
    assert prompts[preview_report.UNDECIDED] == claude_only[preview_report.UNDECIDED] + 1


def rewrite_replayed_lines(rollout: Path, keep: bool) -> None:
    """Move a subagent rollout's replayed lines ten minutes before its own work, or drop them.

    Codex stamps the replay of a parent's history at fork time, so a
    replay can sit minutes from the subagent's own records. The lines
    from the `session_meta` records to `subagent_history_start_ordinal`
    are the replay.
    """
    kept_lines = []
    start_ordinal = None
    for line in rollout.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if start_ordinal is None:
            start_ordinal = record["payload"]["subagent_history_start_ordinal"]
        is_replay = record["type"] != "session_meta" and record["ordinal"] < start_ordinal
        if is_replay and not keep:
            continue
        if is_replay:
            record["timestamp"] = record["timestamp"].replace("T09:35", "T09:25")
        kept_lines.append(json.dumps(record))
    rollout.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")


def test_history_replayed_into_a_codex_subagent_is_left_out_as_a_forks_copies_are(
    history: SyntheticHistory,
) -> None:
    app_folder = history.home / "work" / "example-app"
    the_day = ["--since", "2026-12-03", "--until", "2026-12-03"]
    rollout = place_codex_thread(
        history.codex_home, "subagent_thread_with_replayed_history.jsonl", TUI_THREAD, "2026-12-03", app_folder
    )
    rewrite_replayed_lines(rollout, keep=False)
    without_replay = report_document(the_day)

    rollout = place_codex_thread(
        history.codex_home, "subagent_thread_with_replayed_history.jsonl", TUI_THREAD, "2026-12-03", app_folder
    )
    rewrite_replayed_lines(rollout, keep=True)
    with_replay = report_document(the_day)

    # The replay is the parent's work: it adds no time, prompt or oversight moment to the subagent's thread.
    assert (
        repository_named(with_replay, app_folder)["hours_with_agent_activity"]
        == repository_named(without_replay, app_folder)["hours_with_agent_activity"]
    )
    assert with_replay["steer"] == without_replay["steer"]
    assert with_replay["oversight"] == without_replay["oversight"]


# ---------------------------------------------------------------------------
# Antigravity conversations (Beads issue goodall-r6f9)


def place_antigravity_conversations(history: SyntheticHistory) -> None:
    """Two made-up conversations on 2026-12-01: three steps five minutes apart in the app, one step in `agy`."""
    write_antigravity_conversation(
        history.home,
        [
            datetime(2026, 12, 1, 15, 0, tzinfo=UTC),
            datetime(2026, 12, 1, 15, 5, tzinfo=UTC),
            datetime(2026, 12, 1, 15, 10, tzinfo=UTC),
        ],
    )
    write_antigravity_conversation(
        history.home,
        [datetime(2026, 12, 3, 8, 0, tzinfo=UTC)],
        conversation=OTHER_CONVERSATION,
        application_folder_name="antigravity-cli",
    )


def test_antigravity_conversations_are_counted_in_one_group_of_their_own(history: SyntheticHistory) -> None:
    place_antigravity_conversations(history)

    document = report_document(WHOLE_HISTORY)

    assert document["coverage"]["antigravity_conversations_found"] == 2
    assert document["antigravity"] == {
        "conversations": 2,
        "active_days": 2,
        "hours_with_agent_activity": round(10 / 60, 2),
        "timeline_entries": 4,
        "first_record_at": "2026-12-01T15:00:00Z",
        "last_record_at": "2026-12-03T08:00:00Z",
    }
    # No repository line is given to Antigravity: it keeps no folder for a conversation.
    assert len(document["repositories"]) == 2
    assert document["coverage"]["range_found"]["last_record_at"] == "2026-12-03T08:00:00Z"


def test_repo_does_not_choose_antigravity_conversations_and_the_report_says_so(history: SyntheticHistory) -> None:
    place_antigravity_conversations(history)

    exit_code, output, errors = run_report([*WHOLE_HISTORY, "--repo", str(history.home / "work" / "example-library")])
    document = report_document([*WHOLE_HISTORY, "--repo", str(history.home / "work" / "example-library")])

    assert exit_code == exit_codes.SUCCESS, errors
    assert document["antigravity"]["conversations"] == 2
    joined = " ".join(output.split())
    assert "Antigravity keeps no folder for a conversation" in joined
    assert "Antigravity's steps are counted, not yet read for who sent them" in joined


def test_antigravity_steps_join_neither_steer_nor_oversight(history: SyntheticHistory) -> None:
    without = report_document(WHOLE_HISTORY)
    place_antigravity_conversations(history)

    with_antigravity = report_document(WHOLE_HISTORY)

    assert with_antigravity["steer"] == without["steer"]
    assert with_antigravity["oversight"] == without["oversight"]


def test_only_antigravity_history_in_the_range_is_still_a_report(history: SyntheticHistory) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 6, 9, 0, tzinfo=UTC)])

    exit_code, output, errors = run_report(["--since", "2026-12-06", "--until", "2026-12-06"])

    assert exit_code == exit_codes.SUCCESS, errors
    joined = " ".join(output.split())
    assert "No Claude Code session or Codex thread has a record" not in joined
    assert "Antigravity" in joined


def test_an_antigravity_conversation_reported_holds_no_text_and_its_folder_is_left_unchanged(
    history: SyntheticHistory,
) -> None:
    place_antigravity_conversations(history)
    gemini_folder = history.home / ".gemini"
    before = sorted((path, path.stat().st_mtime_ns, path.stat().st_size) for path in gemini_folder.rglob("*"))

    _, output, errors = run_report(WHOLE_HISTORY)
    _, json_output, _ = run_report([*WHOLE_HISTORY, "--json"])

    after = sorted((path, path.stat().st_mtime_ns, path.stat().st_size) for path in gemini_folder.rglob("*"))
    assert after == before
    for printed in (output, errors, json_output):
        assert MADE_UP_CONTENT not in printed
        assert CONVERSATION not in printed


# ---------------------------------------------------------------------------
# By agent app and by local day (Beads issue goodall-4ev6.8, rule 13)


def added_up(breakdowns: list[dict[str, Any]], key: str) -> dict[str, int]:
    """The `actions_by_category` or `prompts` of every breakdown, added up key by key."""
    totals: dict[str, int] = {}
    for breakdown in breakdowns:
        for name, count in breakdown[key].items():
            totals[name] = totals.get(name, 0) + count
    return totals


def without_zeros(counts: dict[str, int]) -> dict[str, int]:
    kept = {}
    for name, count in counts.items():
        if count:
            kept[name] = count
    return kept


@pytest.mark.parametrize("extra_flags", [[], ["--include-unattributed"]])
def test_the_counts_by_agent_app_and_by_day_each_add_up_to_the_whole(
    history: SyntheticHistory, extra_flags: list[str]
) -> None:
    place_codex_threads(history)
    place_antigravity_conversations(history)

    document = report_document([*WHOLE_HISTORY, *extra_flags])

    coverage = document["coverage"]
    agent_apps = document["agent_apps"]
    days = document["days"]
    all_sessions = (
        coverage["sessions_found"] + coverage["codex_threads_found"] + coverage["antigravity_conversations_found"]
    )
    assert sum(agent_app["sessions"] for agent_app in agent_apps) == all_sessions
    # A session counts on each day it has an entry, so the days' sessions add up to at least as many.
    assert sum(day["sessions"] for day in days) >= all_sessions
    for breakdowns in (agent_apps, days):
        assert without_zeros(added_up(breakdowns, "actions_by_category")) == document["steer"]["actions_by_category"]
        assert added_up(breakdowns, "prompts") == document["steer"]["prompts"]
    entries_by_agent_app = sum(agent_app["timeline_entries"] for agent_app in agent_apps)
    assert entries_by_agent_app == sum(day["timeline_entries"] for day in days)
    antigravity_entries = 0
    for agent_app in agent_apps:
        if agent_app["agent_app"] is not None and agent_app["agent_app"].startswith("antigravity_"):
            antigravity_entries += agent_app["timeline_entries"]
    assert antigravity_entries == document["antigravity"]["timeline_entries"]
    # Each number is rounded to the hundredth of an hour, so the sums may differ by half a hundredth each.
    whole_hours = [repository["hours_with_agent_activity"] for repository in document["repositories"]]
    whole_hours.append(document["antigravity"]["hours_with_agent_activity"])
    for breakdowns in (agent_apps, days):
        parts = [breakdown["hours_with_agent_activity"] for breakdown in breakdowns]
        assert abs(sum(parts) - sum(whole_hours)) <= 0.005 * (len(parts) + len(whole_hours))
    assert sum(whole_hours) > 0


def test_each_agent_app_is_named_by_the_timelines_word_for_it(history: SyntheticHistory) -> None:
    place_codex_threads(history)
    place_antigravity_conversations(history)

    agent_apps = report_document(WHOLE_HISTORY)["agent_apps"]

    by_name = {agent_app["agent_app"]: agent_app for agent_app in agent_apps}
    assert [agent_app["agent_app"] for agent_app in agent_apps] == sorted(by_name)
    for claude_app in ("claude_code_terminal", "claude_desktop_code_tab", "claude_code_sdk"):
        assert by_name[claude_app]["sessions"] >= 1
    assert by_name["codex_tui"]["sessions"] == 1
    assert by_name["codex_tui"]["prompts"][preview_report.TYPED_BY_THE_PERSON] == 1
    assert by_name["codex_exec"]["sessions"] == 1
    assert by_name["codex_exec"]["prompts"][preview_report.UNDECIDED] == 1
    # Antigravity is an agent app of its own, by the folder that keeps the conversation.
    assert by_name["antigravity_app"]["sessions"] == 1
    assert by_name["antigravity_app"]["timeline_entries"] == 3
    assert by_name["antigravity_app"]["hours_with_agent_activity"] == round(10 / 60, 2)
    assert by_name["antigravity_cli"]["sessions"] == 1
    assert by_name["antigravity_cli"]["timeline_entries"] == 1


def test_each_day_is_a_local_calendar_day_and_a_session_counts_on_every_day_it_has_an_entry(
    history: SyntheticHistory,
) -> None:
    place_antigravity_conversations(history)

    document = report_document(WHOLE_HISTORY)

    days = document["days"]
    names = [day["day"] for day in days]
    assert names == sorted(names)
    assert "2026-12-01" in names
    for name in names:
        assert datetime.strptime(name, "%Y-%m-%d").strftime("%Y-%m-%d") == name
    # The main checkout's session has records on three days, and counts on each of them,
    # so the days' sessions add up to more than the sessions found.
    coverage = document["coverage"]
    all_sessions = coverage["sessions_found"] + coverage["antigravity_conversations_found"]
    assert sum(day["sessions"] for day in days) >= all_sessions + 2


def test_a_session_with_no_entry_that_names_an_agent_app_counts_under_null(history: SyntheticHistory) -> None:
    # The synthetic history's own Codex thread, unattributed, holds only records the timeline makes no entry of.
    document = report_document([*WHOLE_HISTORY, "--include-unattributed"])

    agent_apps = document["agent_apps"]
    assert agent_apps[-1]["agent_app"] is None
    assert (agent_apps[-1]["sessions"], agent_apps[-1]["timeline_entries"]) == (1, 0)


def test_each_oversight_moment_names_its_agent_app(history: SyntheticHistory) -> None:
    oversight = report_document(WHOLE_HISTORY)["oversight"]

    assert oversight
    for moment in oversight:
        assert moment["agent_app"] == "claude_code_terminal"


def test_an_unattributed_session_stays_out_of_the_breakdowns_unless_asked_for(history: SyntheticHistory) -> None:
    left_out = report_document(WHOLE_HISTORY)
    asked_for = report_document([*WHOLE_HISTORY, "--include-unattributed"])

    def entries(document: dict[str, Any]) -> int:
        return sum(agent_app["timeline_entries"] for agent_app in document["agent_apps"])

    def sessions(document: dict[str, Any]) -> int:
        return sum(agent_app["sessions"] for agent_app in document["agent_apps"])

    coverage = left_out["coverage"]
    left_out_count = coverage["unattributed_sessions_left_out"] + coverage["unattributed_codex_threads_left_out"]
    assert left_out_count == 2
    assert sessions(asked_for) == sessions(left_out) + left_out_count
    assert entries(asked_for) > entries(left_out)


def test_a_gap_that_crosses_midnight_adds_its_time_to_the_day_and_agent_app_it_ends_in() -> None:
    def entry(at: datetime, agent_app: str) -> TimelineEntry:
        return TimelineEntry(
            started_at=at,
            duration_seconds=None,
            source="claude",
            kind="tool_call",
            actor="ai",
            raw_record=RawRecordPointer(IN_CLAUDE_PROJECTS, PurePosixPath("project/session.jsonl")),
            position=1,
            source_application=agent_app,
        )

    entries = [
        entry(datetime(2026, 12, 1, 23, 50, tzinfo=UTC), "claude_code_terminal"),
        entry(datetime(2026, 12, 1, 23, 55, tzinfo=UTC), "claude_code_terminal"),
        entry(datetime(2026, 12, 2, 0, 5, tzinfo=UTC), "claude_desktop_code_tab"),
        entry(datetime(2026, 12, 2, 1, 0, tzinfo=UTC), "claude_desktop_code_tab"),  # over 15 minutes: adds nothing
    ]
    breakdowns = preview_report.Breakdowns()

    breakdowns.credit_activity(entries)

    by_day = {str(day): breakdown.seconds_with_agent_activity for day, breakdown in breakdowns.by_day.items()}
    assert by_day == {"2026-12-01": 5 * 60, "2026-12-02": 10 * 60}
    by_agent_app = {}
    for agent_app, breakdown in breakdowns.by_agent_app.items():
        by_agent_app[agent_app] = breakdown.seconds_with_agent_activity
    assert by_agent_app == {"claude_code_terminal": 5 * 60, "claude_desktop_code_tab": 10 * 60}
    assert sum(by_day.values()) == preview_report.seconds_with_activity([each.started_at for each in entries])


# ---------------------------------------------------------------------------
# By model (Beads issue goodall-4ev6.10, rule 14)

FIRST_MODEL = "claude-opus-5-5"
SECOND_MODEL = "claude-sonnet-5-5"
CODEX_MODEL = "gpt-6-luna"


def give_the_main_checkout_two_models(history: SyntheticHistory) -> None:
    """Rewrite the main checkout's assistant lines: the first model, then the second, and one `<synthetic>` line.

    The synthetic history writes `example-model`, which the timeline names
    `other_model`; this gives one session a switch of model, and a line
    Claude Code wrote without calling a model.
    """
    transcript = history.sessions["main_checkout"].transcript
    assert transcript is not None
    records = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
    assistant_places = []
    for place, record in enumerate(records):
        if record["type"] == "assistant":
            assistant_places.append(place)
    assert len(assistant_places) >= 3
    half = len(assistant_places) // 2
    for count, place in enumerate(assistant_places):
        records[place]["message"]["model"] = FIRST_MODEL if count < half else SECOND_MODEL
    records[assistant_places[-1]]["message"]["model"] = "<synthetic>"
    modification_time = transcript.stat().st_mtime
    transcript.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
    os.utime(transcript, (modification_time, modification_time))


def place_codex_thread_that_switches_model(history: SyntheticHistory) -> None:
    """The person's Codex thread: its first turn names one model, and its last answer follows a turn naming another."""
    rollout = place_codex_thread(
        history.codex_home, "tui_thread.jsonl", TUI_THREAD, "2026-12-03", history.home / "work" / "example-app"
    )
    lines = []
    for line in rollout.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["type"] == "turn_context":
            record["payload"]["model"] = CODEX_MODEL
        if record["type"] == "response_item" and record["payload"].get("type") == "web_search_call":
            switch = {
                "timestamp": record["timestamp"],
                "type": "turn_context",
                "ordinal": record["ordinal"],
                "payload": {"turn_id": "turn-2", "cwd": str(history.home / "work" / "example-app"), "model": "x"},
            }
            lines.append(json.dumps(switch))
        lines.append(json.dumps(record))
    rollout.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_the_counts_by_model_add_up_to_the_whole_and_a_session_counts_under_each_model(
    history: SyntheticHistory,
) -> None:
    give_the_main_checkout_two_models(history)
    place_codex_thread_that_switches_model(history)
    place_antigravity_conversations(history)

    document = report_document(WHOLE_HISTORY)

    models = document["models"]
    by_name = {model["model"]: model for model in models}
    named = [model["model"] for model in models if model["model"] is not None]
    assert [model["model"] for model in models] == [*sorted(named), None]
    assert {FIRST_MODEL, SECOND_MODEL, CODEX_MODEL, "other_model"} <= set(by_name)
    # `<synthetic>` is no model: its line counts under null.
    assert "<synthetic>" not in by_name
    # The main checkout's session switched model, so it counts under both; the Codex thread too.
    assert by_name[FIRST_MODEL]["sessions"] >= 1
    assert by_name[SECOND_MODEL]["sessions"] >= 1
    assert by_name[CODEX_MODEL]["sessions"] == 1
    # Antigravity's steps name no model, and every session here holds a model-less prompt, yet only a
    # session none of whose entries names a model counts under null: the two conversations.
    assert by_name[None]["sessions"] == 2
    coverage = document["coverage"]
    all_sessions = (
        coverage["sessions_found"] + coverage["codex_threads_found"] + coverage["antigravity_conversations_found"]
    )
    assert sum(model["sessions"] for model in models) > all_sessions

    agent_apps = document["agent_apps"]
    assert sum(model["timeline_entries"] for model in models) == sum(app["timeline_entries"] for app in agent_apps)
    assert without_zeros(added_up(models, "actions_by_category")) == document["steer"]["actions_by_category"]
    assert added_up(models, "prompts") == document["steer"]["prompts"]
    whole_hours = [repository["hours_with_agent_activity"] for repository in document["repositories"]]
    whole_hours.append(document["antigravity"]["hours_with_agent_activity"])
    parts = [model["hours_with_agent_activity"] for model in models]
    assert abs(sum(parts) - sum(whole_hours)) <= 0.005 * (len(parts) + len(whole_hours))


def test_prompts_and_the_persons_actions_count_under_no_model(history: SyntheticHistory) -> None:
    give_the_main_checkout_two_models(history)
    place_codex_thread_that_switches_model(history)

    document = report_document(WHOLE_HISTORY)

    for model in document["models"]:
        if model["model"] is None:
            assert model["prompts"] == document["steer"]["prompts"]
            assert model["actions_by_category"] == document["steer"]["actions_by_category"]
        else:
            assert sum(model["prompts"].values()) == 0
            assert model["actions_by_category"] == {}


# ActivityWatch's time by application, from the eval's copies in the log directory (rule 15).
# Every application name, title and address here is made up.
AW_HOSTNAME = "SYNTHETIC-hostname"
AW_WINDOW_BUCKET = f"aw-watcher-window_{AW_HOSTNAME}"
AW_AFK_BUCKET = f"aw-watcher-afk_{AW_HOSTNAME}"
PRIVATE_TITLE = "SYNTHETIC private window title"
PRIVATE_ADDRESS = "https://example.invalid/synthetic-private-page"
PRIVATE_APPLICATION = "Synthetic Unlisted App"


def aw_event(event_id: int, at: str, seconds: float, data: dict[str, object]) -> dict[str, object]:
    return {"id": event_id, "timestamp": at, "duration": seconds, "data": data}


def write_activitywatch_copy(log_directory: Path, copy_name: str, buckets: dict[str, tuple[str, list[object]]]) -> None:
    """One copy of ActivityWatch's data, in the layout goodall.capture.activitywatch_copies leaves."""
    copy_folder = log_directory / "activitywatch" / copy_name
    (copy_folder / "events").mkdir(parents=True)
    listed: dict[str, object] = {}
    for bucket_id, (bucket_type, events) in buckets.items():
        listed[bucket_id] = {"id": bucket_id, "type": bucket_type, "hostname": AW_HOSTNAME}
        (copy_folder / "events" / f"{bucket_id}.json").write_text(json.dumps(events), encoding="utf-8")
    (copy_folder / "buckets.json").write_text(json.dumps(listed), encoding="utf-8")


def write_ended_work_block(record_repo: Path, started_at: datetime, ended_at: datetime, suffix: str) -> None:
    """A work block's record in the record repo, ended."""
    machine = records.MachineFacts("synthetic-mac", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace", "synthetic-workstream", started_at, machine, ended_at=ended_at, end_state="clean", suffix=suffix
    )
    record_file = record_repo / records.relative_path_for(record)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(record), encoding="utf-8")


def use_activitywatch_copies(history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Goodall set up, one work block on 1 December from 09:00 to 10:00, and a copy of what ActivityWatch saw.

    Inside the work block: Terminal for 25 minutes, then nothing in front
    for 5, an unlisted application for 20 minutes of which 5 were away
    from the keyboard, and Safari, on a private page, from 09:50 to 10:10,
    so 10 minutes of it fall inside. On 2 December, outside every work
    block, Terminal again.
    """
    log_directory = use_goodall_settings(history, monkeypatch)
    write_ended_work_block(
        history.home / "records",
        datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        "0a1b2c3d",
    )
    window_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 1500, {"app": "Terminal", "title": PRIVATE_TITLE}),
        aw_event(2, "2026-12-01T09:30:00+00:00", 1200, {"app": PRIVATE_APPLICATION, "title": PRIVATE_TITLE}),
        aw_event(
            3, "2026-12-01T09:50:00+00:00", 1200, {"app": "Safari", "title": PRIVATE_TITLE, "url": PRIVATE_ADDRESS}
        ),
        aw_event(4, "2026-12-02T09:00:00+00:00", 600, {"app": "Terminal", "title": PRIVATE_TITLE}),
    ]
    afk_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 2400, {"status": "not-afk"}),
        aw_event(2, "2026-12-01T09:40:00+00:00", 300, {"status": "afk"}),
    ]
    write_activitywatch_copy(
        log_directory,
        "20261201T100500.000000Z",
        {AW_WINDOW_BUCKET: ("currentwindow", window_events), AW_AFK_BUCKET: ("afkstatus", afk_events)},
    )
    return log_directory


def test_the_json_gives_time_by_application_and_away_for_each_day_inside_work_blocks(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_activitywatch_copies(history, monkeypatch)

    document = report_document(WHOLE_HISTORY)

    activity = document["activity"]
    assert activity["why_none"] is None
    assert activity["covers"] == "work_blocks_only"
    assert activity["days"] == [
        {
            "day": "2026-12-01",
            "work_block_seconds": 3600,
            "applications": [
                {"application": "Terminal", "seconds": 1500},
                {"application": "other_application", "seconds": 900},
                {"application": "Safari", "seconds": 600},
            ],
            "away_from_keyboard_seconds": 300,
            "not_watched_seconds": 300,
        }
    ]


def test_each_days_parts_add_up_to_its_time_inside_work_blocks(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_activitywatch_copies(history, monkeypatch)

    document = report_document(WHOLE_HISTORY)

    for day in document["activity"]["days"]:
        parts = day["away_from_keyboard_seconds"] + day["not_watched_seconds"]
        for application in day["applications"]:
            parts += application["seconds"]
        assert parts == day["work_block_seconds"]


def test_no_window_title_address_or_unlisted_application_reaches_the_json(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_activitywatch_copies(history, monkeypatch)

    exit_code, output, errors = run_report([*WHOLE_HISTORY, "--json"])

    assert exit_code == exit_codes.SUCCESS, errors
    for private in (PRIVATE_TITLE, PRIVATE_ADDRESS, PRIVATE_APPLICATION, "example.invalid"):
        assert private not in output


def test_the_activity_follows_the_days_asked(history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch) -> None:
    use_activitywatch_copies(history, monkeypatch)

    document = report_document(["--since", "2026-12-02", "--until", "2026-12-07"])

    assert document["activity"]["why_none"] is None
    assert document["activity"]["days"] == []


def test_the_text_output_is_unchanged_by_activitywatch_copies(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, without_copies, _ = run_report(WHOLE_HISTORY)
    use_activitywatch_copies(history, monkeypatch)

    _, with_copies, _ = run_report(WHOLE_HISTORY)

    assert with_copies == without_copies


def test_with_no_local_settings_the_activity_says_why_there_is_none(history: SyntheticHistory) -> None:
    document = report_document(WHOLE_HISTORY)

    assert document["activity"] == {"why_none": "no_local_settings", "covers": "work_blocks_only", "days": []}


def test_with_no_activitywatch_copies_the_activity_says_why_there_is_none(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_goodall_settings(history, monkeypatch)

    document = report_document(WHOLE_HISTORY)

    assert document["activity"]["why_none"] == "no_activitywatch_copies"
    assert document["activity"]["days"] == []


def test_a_log_directory_that_is_not_there_is_why_there_is_no_activity(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_directory = use_goodall_settings(history, monkeypatch)
    log_directory.rmdir()

    document = report_document(WHOLE_HISTORY)

    assert document["activity"]["why_none"] == "log_directory_not_found"
    assert document["activity"]["days"] == []


def test_a_work_block_across_midnight_counts_toward_each_day_and_each_day_adds_up(tmp_path: Path) -> None:
    log_directory = tmp_path / "logs"
    record_repo = tmp_path / "records"
    write_ended_work_block(
        record_repo, datetime(2026, 12, 1, 23, 30, tzinfo=UTC), datetime(2026, 12, 2, 0, 30, tzinfo=UTC), "1a2b3c4d"
    )
    window_events: list[object] = [
        aw_event(1, "2026-12-01T23:40:00+00:00", 1800, {"app": "Terminal", "title": PRIVATE_TITLE}),
    ]
    write_activitywatch_copy(
        log_directory, "20261202T003500.000000Z", {AW_WINDOW_BUCKET: ("currentwindow", window_events)}
    )
    problems: list[str] = []

    activity = report_activity.activity_in(log_directory, record_repo, Selection(), problems, UTC)

    assert problems == []
    assert report_activity.activity_as_json(activity)["days"] == [
        {
            "day": "2026-12-01",
            "work_block_seconds": 1800,
            "applications": [{"application": "Terminal", "seconds": 1200}],
            "away_from_keyboard_seconds": 0,
            "not_watched_seconds": 600,
        },
        {
            "day": "2026-12-02",
            "work_block_seconds": 1800,
            "applications": [{"application": "Terminal", "seconds": 600}],
            "away_from_keyboard_seconds": 0,
            "not_watched_seconds": 1200,
        },
    ]

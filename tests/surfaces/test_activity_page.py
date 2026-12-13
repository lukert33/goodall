"""Tests of `goodall activity`, run as a person would run it, against a made-up account in both account modes.

The account is docs/outreach/demo_activity.py's: five work blocks on three
days of one week, with notes, a marked mistake, copies of ActivityWatch's
data and, in mixed account mode, agent sessions outside any work block.
"""

import stat
from pathlib import Path
from typing import Any

import pytest
from page_accessibility import fields_without_a_name

from activity_account import demo_activity, make_account, page_document, run_activity
from goodall.core import exit_codes
from goodall.core.derived_folders import TIMELINE_FOLDER_NAME
from goodall.surfaces import activity_sources
from work_block_account import git

demo = demo_activity()


def seconds_of(rows: list[dict[str, Any]], application: str) -> int:
    total = 0
    for row in rows:
        if row["application"] == application:
            total += row["seconds"]
    return total


def test_activity_writes_the_page_opens_it_and_says_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)

    run = run_activity()

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    [page] = run.opened_pages
    assert page.exists(), "the page must still be there after the command returns, for the browser"
    assert str(page) in run.standard_output
    document = page_document(run.page_texts[0])
    assert document["account_mode"] == "dedicated"
    assert document["eval_name"] == demo.EVAL_NAME
    # The page covers the days the record covers, not a fixed number of days back from today.
    assert document["first_day"] == demo.FIRST_DAY.isoformat()
    assert document["last_day"] == demo.THIRD_DAY.isoformat()
    assert sorted(block["id"] for block in document["work_blocks"]) == sorted(account.work_block_ids)
    assert document["workstreams"] == ["writing", "planning"] or document["workstreams"] == ["planning", "writing"]


def test_time_by_application_comes_from_activitywatchs_copies_with_idle_time_set_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_account(tmp_path, monkeypatch)

    document = page_document(run_activity().page_texts[0])

    application_time = document["application_time"]
    assert application_time["why_not"] is None
    assert {row["day"] for row in application_time["rows"]} == {"2026-12-05", "2026-12-07", "2026-12-11"}
    # Each of the five work blocks has a quarter of an hour away from the keyboard, counted for no application.
    assert sum(idle["seconds"] for idle in application_time["idle"]) == 5 * 900
    total_minutes = 90 + 80 + 135 + 50 + 150
    at_the_keyboard = sum(row["seconds"] for row in application_time["rows"])
    assert at_the_keyboard == total_minutes * 60 - 5 * 900
    assert seconds_of(application_time["rows"], "Claude") > seconds_of(application_time["rows"], "Safari") > 0
    # A window title is in the page for the row that is opened, never in a row's own line.
    claude = next(row for row in application_time["rows"] if row["application"] == "Claude")
    assert claude["titles"][0]["title"].startswith("Garden planner")


def test_agent_sessions_are_counted_by_tool_with_who_acted_and_their_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)

    document = page_document(run_activity().page_texts[0])

    rows = document["agent_sessions"]
    assert {row["tool"] for row in rows} == {"Claude Code", "Codex"}
    claude_rows = [row for row in rows if row["tool"] == "Claude Code"]
    assert len({row["session"] for row in claude_rows}) == len(account.recorded_session_ids)
    first = next(row for row in claude_rows if row["work_block_id"] == account.work_block_ids[0])
    # Three prompts by the person; for each, two tool calls and a reply by the agent. A tool's result is no step.
    assert (first["person_steps"], first["agent_steps"]) == (3, 9)
    assert first["project"] == demo.PLANNER
    assert first["workstream"] == "planning"
    assert all(row["recorded"] for row in rows)


def test_a_work_block_carries_its_notes_mistakes_and_what_was_asked_for_the_row_that_is_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)

    document = page_document(run_activity().page_texts[0])

    third = next(block for block in document["work_blocks"] if block["id"] == account.work_block_ids[2])
    assert third["day"] == "2026-12-07"
    assert third["seconds"] == 135 * 60
    assert third["workstream"] == "planning"
    assert [mistake["text"] for mistake in third["mistakes"]] == [demo.MISTAKE_TEXT]
    assert [note["text"] for note in third["notes"]] == [demo.SECOND_NOTE_TEXT]
    assert [asked["text"] for asked in third["asked"]] == demo.PLANNING_PROMPTS[1:]


def test_in_mixed_account_mode_the_sessions_outside_work_blocks_are_counted_and_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch, account_mode="mixed")

    document = page_document(run_activity().page_texts[0])

    assert document["account_mode"] == "mixed"
    rows = document["agent_sessions"]
    outside = [row for row in rows if not row["recorded"]]
    # Four Claude Code sessions, a Codex thread and an Antigravity conversation, none of them in a work block.
    assert sorted(row["tool"] for row in outside) == ["Antigravity", "Claude Code", "Claude Code", "Claude Code"] + [
        "Claude Code",
        "Codex",
    ]
    assert all(row["work_block_id"] is None for row in outside)
    assert all(row["person_steps"] + row["agent_steps"] + row["unlabeled_steps"] == 0 for row in outside)
    assert {row["project"] for row in outside if row["tool"] == "Claude Code"} == set(demo.OUTSIDE_PROJECTS)
    # A session a work block recorded is also in Claude Code's own folder; it is counted once.
    recorded_claude = {row["session"] for row in rows if row["recorded"] and row["tool"] == "Claude Code"}
    assert len(recorded_claude) == len(account.recorded_session_ids)
    # Every bit of time by application fell inside a work block: copies hold nothing else.
    for row in document["application_time"]["rows"]:
        assert row["work_block_seconds"] == row["seconds"]


def test_an_eval_without_activitywatch_says_so_in_one_line_and_the_rest_of_the_page_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_account(tmp_path, monkeypatch, account_mode="mixed", activitywatch=False)

    run = run_activity()

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    document = page_document(run.page_texts[0])
    assert document["application_time"] == {"why_not": activity_sources.NOT_IN_THIS_EVAL, "rows": [], "idle": []}
    assert "goodall activitywatch add" in activity_sources.NOT_IN_THIS_EVAL
    assert len(document["work_blocks"]) == 5
    assert document["agent_sessions"]


def test_the_terminal_never_shows_an_application_a_title_a_note_a_mistake_or_a_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_account(tmp_path, monkeypatch, account_mode="mixed")

    run = run_activity()

    private_words = [demo.NOTE_TEXT, demo.MISTAKE_TEXT, *demo.PLANNING_PROMPTS, "Garden planner", "Safari"]
    private_words.extend(demo.OUTSIDE_PROJECTS)
    for words in private_words:
        assert words in run.page_texts[0] or words in demo.OUTSIDE_PROJECTS
        assert words not in run.everything_printed


def test_the_page_is_private_kept_in_the_timelines_folder_and_the_record_repo_stays_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)

    [page] = run_activity().opened_pages

    assert stat.S_IMODE(page.stat().st_mode) == 0o600
    assert stat.S_IMODE(page.parent.stat().st_mode) == 0o700
    assert page.parent.parent == account.log_directory / TIMELINE_FOLDER_NAME
    assert git(account.record_repo, "status", "--porcelain") == ""


def test_inside_claude_code_it_refuses_and_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account(tmp_path, monkeypatch)
    monkeypatch.setenv("CLAUDECODE", "1")

    run = run_activity()

    assert run.exit_code == exit_codes.ERROR
    assert run.opened_pages == []
    assert "goodall activity" in run.standard_error
    assert not (account.log_directory / TIMELINE_FOLDER_NAME).exists()


def test_with_nothing_recorded_it_says_so_and_what_to_do_next(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account(tmp_path, monkeypatch)
    for folder in ["work-blocks", "notes", "mistakes"]:
        for record_file in (account.record_repo / folder).iterdir():
            record_file.unlink()
    for folder in ["transcripts", "codex", "activitywatch"]:
        for leftover in sorted((account.log_directory / folder).rglob("*"), reverse=True):
            leftover.unlink() if leftover.is_file() else leftover.rmdir()

    run = run_activity()

    assert run.exit_code == exit_codes.ERROR
    assert run.opened_pages == []
    assert "goodall start" in run.standard_error


def test_every_field_on_the_page_has_an_accessible_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_account(tmp_path, monkeypatch)

    assert fields_without_a_name(run_activity().page_texts[0]) == []


def test_in_mixed_account_mode_the_range_runs_from_the_first_work_block_to_the_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_account(tmp_path, monkeypatch, account_mode="mixed")
    original = activity_sources.sessions_outside_the_record

    def with_an_older_session(*arguments: Any) -> list[dict[str, Any]]:
        rows = original(*arguments)
        rows.append(dict(rows[0], day="2026-11-20"))
        return rows

    monkeypatch.setattr(activity_sources, "sessions_outside_the_record", with_an_older_session)

    document = page_document(run_activity().page_texts[0])

    assert document["first_day"] == demo.FIRST_DAY.isoformat()
    assert document["last_day"] == demo.THIRD_DAY.isoformat()

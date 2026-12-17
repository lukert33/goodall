"""Tests of the work block summary's factual part (goodall.attribution.work_block_summary).

The account is a made-up one (tests/work_block_account.py), and the
timeline is built from it by goodall's own code, so these tests also
prove that an entry's pointer leads back to the text it stands for.
"""

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from goodall.attribution import timeline, work_block_summary
from goodall.capture import codex_family
from work_block_account import (
    MISTAKE_TEXT,
    NOTE_TEXT,
    PROJECT_FOLDER,
    PROMPT_TEXT,
    REPLY_TEXT,
    SESSION_ID,
    Account,
    make_account,
    write_work_block,
)

STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
LATER_AT = datetime(2026, 12, 7, 14, 0, 0, tzinfo=UTC)
LATER_SESSION_ID = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    return make_account(tmp_path, monkeypatch)


def summaries_of(account: Account) -> list[work_block_summary.WorkBlockSummary]:
    build = timeline.build_timeline(account.log_directory, account.record_repo, NOW)
    assert build.built, build.problems
    return work_block_summary.summarize_work_blocks(account.log_directory, account.record_repo, build.timeline_file)


def test_a_work_block_is_summarized_in_time_order_with_what_was_asked_done_and_by_whom(account: Account) -> None:
    write_work_block(account, STARTED_AT, with_note=True, with_mistake=True)

    [summary] = summaries_of(account)

    rows = []
    for row in summary.rows:
        rows.append((row.actor, row.kind, row.text))
    assert rows == [
        ("human", "prompt", PROMPT_TEXT),
        ("ai", "tool_run", None),
        ("ai", "reply", REPLY_TEXT),
        ("human", "note", NOTE_TEXT),
        ("human", "mistake", MISTAKE_TEXT),
    ]
    times = [row.at for row in summary.rows]
    assert times == sorted(times)


def test_a_marked_mistakes_row_names_its_impact_as_mistake_impact(account: Account) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    [summary] = summaries_of(account)

    [mistake_row] = [row for row in summary.rows if row.kind == "mistake"]
    assert mistake_row.detail == "Mistake impact: unknown. Made by: unknown. Caught: unknown."


def test_consecutive_tool_calls_become_one_row_naming_each_tool_and_counting_failures(account: Account) -> None:
    write_work_block(account, STARTED_AT)

    [summary] = summaries_of(account)

    [tool_row] = [row for row in summary.rows if row.kind == "tool_run"]
    assert tool_row.what == "Used Read and Bash, 1 of 2 failed"
    assert tool_row.text is None


def test_private_reasoning_is_not_shown_and_is_counted_as_left_out(account: Account) -> None:
    write_work_block(account, STARTED_AT)

    [summary] = summaries_of(account)

    assert "Private reasoning" not in json.dumps(work_block_summary.as_json(summary))
    assert summary.left_out["reasoning"] == 1


def test_the_workstream_and_when_it_ran_come_from_the_work_blocks_record(account: Account) -> None:
    work_block_id = write_work_block(account, STARTED_AT, minutes=45)

    [summary] = summaries_of(account)

    assert summary.id == work_block_id
    assert summary.workstream == "research"
    assert summary.ended_at - summary.started_at == timedelta(minutes=45)
    assert summary.end_state == "clean"


def test_work_blocks_are_newest_first_and_only_the_most_recent_ones_are_summarized(account: Account) -> None:
    first_id = write_work_block(account, STARTED_AT)
    second_id = write_work_block(account, LATER_AT, session_id=LATER_SESSION_ID)

    everything = summaries_of(account)
    limited = work_block_summary.summarize_work_blocks(
        account.log_directory,
        account.record_repo,
        timeline.timeline_file_in(account.log_directory),
        limit=1,
    )

    assert [summary.id for summary in everything] == [second_id, first_id]
    assert [summary.id for summary in limited] == [second_id]


def test_a_text_longer_than_the_limit_is_cut_and_says_so(account: Account) -> None:
    long_prompt = "word " * 1000
    write_work_block(account, STARTED_AT, prompt=long_prompt)

    [summary] = summaries_of(account)

    [prompt_row] = [row for row in summary.rows if row.kind == "prompt"]
    assert prompt_row.text is not None
    assert len(prompt_row.text) <= work_block_summary.MAXIMUM_TEXT_CHARACTERS + 1
    assert prompt_row.text.endswith("…")
    assert prompt_row.text_cut is True


def test_a_raw_record_that_cannot_be_read_gives_a_row_that_says_so_and_nothing_crashes(account: Account) -> None:
    write_work_block(account, STARTED_AT)
    build = timeline.build_timeline(account.log_directory, account.record_repo, NOW)
    assert build.built
    transcript = account.log_directory / "transcripts" / PROJECT_FOLDER / f"{SESSION_ID}.jsonl"
    transcript.unlink()

    summaries = work_block_summary.summarize_work_blocks(
        account.log_directory, account.record_repo, build.timeline_file
    )

    [summary] = summaries
    prompt_rows = [row for row in summary.rows if row.kind == "prompt"]
    assert len(prompt_rows) == 1
    assert prompt_rows[0].text is None
    assert prompt_rows[0].problem is not None
    assert "could not be read" in prompt_rows[0].problem
    assert summary.problems


def test_the_json_for_the_page_has_only_plain_values(account: Account) -> None:
    write_work_block(account, STARTED_AT, with_note=True)

    [summary] = summaries_of(account)

    document: dict[str, Any] = work_block_summary.as_json(summary)
    assert json.loads(json.dumps(document)) == document
    assert document["started_at"] == "2026-12-07T09:30:00.000000Z"
    assert document["rows"][0]["at"].endswith("Z")


def test_a_codex_threads_prompt_and_replies_are_read_from_its_rollout_file(account: Account) -> None:
    rollout_name = "rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl"
    fixture = Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "tui_thread.jsonl"
    rollout = account.log_directory / "codex" / "sessions" / "2026" / "11" / "16" / rollout_name
    rollout.parent.mkdir(parents=True)
    rollout.write_bytes(fixture.read_bytes())
    # A work block that ran from 09:30 to 10:00 on 16 November; the thread is inside it.
    write_work_block(account, datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC), session_id=LATER_SESSION_ID)

    [summary] = summaries_of(account)

    codex_rows = []
    for row in summary.rows:
        if row.text is not None and row.text.startswith("Fixture"):
            codex_rows.append((row.kind, row.text))
    assert codex_rows == [
        ("prompt", "Fixture prompt: say hello."),
        ("reply", "Fixture commentary."),
        ("reply", "Fixture answer, part one."),
        ("reply", "Fixture answer, part two."),
    ]
    assert "Fixture harness instructions." not in json.dumps(work_block_summary.as_json(summary))


def test_a_codex_threads_prompt_is_read_from_its_compressed_rollout_file(
    account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A Python with compression.zstd (3.14 and later), played by gzip as in
    # tests/attribution/test_timeline_codex.py.
    stand_in = SimpleNamespace(
        ZstdFile=lambda raw: gzip.GzipFile(fileobj=raw, mode="rb"),
        ZstdError=gzip.BadGzipFile,
    )
    monkeypatch.setattr(codex_family, "standard_library_zstd", lambda: stand_in)
    rollout_name = "rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl.zst"
    fixture = Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "tui_thread.jsonl"
    rollout = account.log_directory / "codex" / "sessions" / "2026" / "11" / "16" / rollout_name
    rollout.parent.mkdir(parents=True)
    rollout.write_bytes(gzip.compress(fixture.read_bytes()))
    write_work_block(account, datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC), session_id=LATER_SESSION_ID)

    [summary] = summaries_of(account)

    texts = [row.text for row in summary.rows]
    assert "Fixture prompt: say hello." in texts
    assert "Fixture answer, part two." in texts


FORK_SESSION_ID = "5e6f7a8b-9c0d-4e1f-8a2b-3c4d5e6f7a8b"
FORK_REPLY_TEXT = "The fork's own answer."


def test_a_forks_copies_of_its_parents_lines_add_no_row_and_no_count_and_are_counted_as_left_out(
    account: Account,
) -> None:
    write_work_block(account, STARTED_AT)
    without_fork = summaries_of(account)[0]
    parent = account.log_directory / "transcripts" / PROJECT_FOLDER / f"{SESSION_ID}.jsonl"
    # A fork's transcript begins with its parent's lines, verbatim, then goes on as itself.
    copied_lines = parent.read_text().splitlines()
    own_line = json.loads(copied_lines[-1])
    own_line.update({"sessionId": FORK_SESSION_ID, "uuid": "fork-a-1"})
    own_line["message"] = {
        "role": "assistant",
        "model": "example-model",
        "content": [{"type": "text", "text": FORK_REPLY_TEXT}],
    }
    own_line["timestamp"] = "2026-12-07T09:40:00.000Z"
    fork = parent.with_name(f"{FORK_SESSION_ID}.jsonl")
    fork.write_text("\n".join([*copied_lines, json.dumps(own_line)]) + "\n")

    [summary] = summaries_of(account)

    rows = []
    for row in summary.rows:
        rows.append((row.actor, row.kind, row.text))
    assert rows == [
        ("human", "prompt", PROMPT_TEXT),
        ("ai", "tool_run", None),
        ("ai", "reply", REPLY_TEXT),
        ("ai", "reply", FORK_REPLY_TEXT),
    ]
    assert summary.counts["replies"] == without_fork.counts["replies"] + 1
    assert summary.counts["tool_calls"] == without_fork.counts["tool_calls"]
    assert summary.left_out["reasoning"] == without_fork.left_out["reasoning"]
    assert summary.left_out["bookkeeping"] == without_fork.left_out["bookkeeping"]
    assert summary.left_out[work_block_summary.COPIES_LEFT_OUT] == len(copied_lines)


def test_history_replayed_into_a_codex_subagent_adds_no_row_and_no_count(account: Account) -> None:
    rollout_name = "rollout-2026-11-16T09-35-00-019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60.jsonl"
    fixture = (
        Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "subagent_thread_with_replayed_history.jsonl"
    )
    rollout = account.log_directory / "codex" / "sessions" / "2026" / "11" / "16" / rollout_name
    rollout.parent.mkdir(parents=True)
    rollout.write_bytes(fixture.read_bytes())
    write_work_block(account, datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC), session_id=LATER_SESSION_ID)

    [summary] = summaries_of(account)

    tool_runs = []
    replayed_text_shown = []
    for row in summary.rows:
        if row.kind == "tool_run" and row.in_subagent:
            tool_runs.append((row.actor, row.what))
        if row.actor == "harness" and row.kind in ("reply", "tool_run"):
            replayed_text_shown.append(row)
    assert replayed_text_shown == []
    assert "spawn_agent" not in [what for _, what in tool_runs]
    # One replayed reply, one replayed spawn_agent call and three replayed bookkeeping lines.
    assert summary.left_out[work_block_summary.COPIES_LEFT_OUT] == 5


def test_a_focus_row_writes_out_how_long_the_person_was_there_while_the_length_label_keeps_the_short_form() -> None:
    """The row is a phrase, so it is written out; `describe_seconds` stays for labels (goodall-naov)."""
    entry: Any = SimpleNamespace(application="Safari", kind="application_focus", duration_seconds=125.0)

    assert work_block_summary.describe_focus(entry) == "In Safari for 2 minutes and 5 seconds"
    assert work_block_summary.describe_seconds(125.0) == "2 min 5 s"

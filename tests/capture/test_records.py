"""Tests for goodall.capture.records: goodall's own records and their files.

These drive the module the way `goodall annotate` and the work-block
commands do: build a record, render it to the text of its file, parse that
text back, and validate it. They never touch the disk; the module works on
text and values only.

Expected values are written out as literals (a known file, a known name)
rather than recomputed the way the module computes them, so a test can
disagree with the code. The documented examples are read from
docs/capture/record-schemas.md, so the page cannot drift from the code.

The standard-library check starts a fresh Python with `subprocess` directly,
not through the package's runner: it tests the import itself, and a test
helper is outside the code the runner rule (AGENTS.md invariant 9) governs.
"""

import dataclasses
import json
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import records

ADA = "ada-lovelace"
MORNING = datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC)
LATER = datetime(2026, 11, 16, 11, 45, 10, tzinfo=UTC)


def test_work_block_record_survives_render_and_parse() -> None:
    work_block = records.build_work_block_record(
        contributor_id=ADA,
        workstream="research",
        started_at=MORNING,
        ended_at=LATER,
        end_state="clean",
        machine=records.MachineFacts(
            hostname="eval-mac-01",
            macos_version="26.1",
            goodall_version="0.0.1",
            claude_code_version="2.3.4",
        ),
        claude_session_ids=["0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"],
        suffix="0a1b2c3d",
    )

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    assert parsed.problems == []
    assert parsed.record == work_block


def test_an_unfinished_work_block_has_no_end() -> None:
    work_block = records.build_work_block_record(
        contributor_id=ADA,
        workstream="research",
        started_at=MORNING,
        machine=records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None),
        suffix="0a1b2c3d",
    )

    parsed = records.parse_work_block_record(records.render_record(work_block))

    assert parsed.problems == []
    assert parsed.record == work_block
    assert parsed.record.ended_at is None
    assert parsed.record.end_state is None


def test_a_work_block_off_macos_has_a_null_macos_version() -> None:
    # Goodall's tests run on Linux in CI, where there is no macOS version to
    # observe; the record says so with null rather than an invented value.
    work_block = records.build_work_block_record(
        contributor_id=ADA,
        workstream="research",
        started_at=MORNING,
        machine=records.MachineFacts("ci-runner", None, "0.0.1", None),
        suffix="0a1b2c3d",
    )

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    assert '"macos_version": null' in text
    assert parsed.problems == []
    assert parsed.record == work_block


# ---------------------------------------------------------------------------
# File names and folders
# ---------------------------------------------------------------------------


def test_record_id_starts_with_the_utc_time_then_the_contributor() -> None:
    record_id = records.make_record_id(MORNING, ADA, suffix="7f3a9c2e")

    assert record_id == "20261116T093000Z-ada-lovelace-7f3a9c2e"


def test_record_ids_from_the_same_contributor_in_the_same_second_differ() -> None:
    first = records.make_record_id(MORNING, ADA)
    second = records.make_record_id(MORNING, ADA)

    assert first != second


def test_record_ids_sort_in_time_order() -> None:
    earlier_but_later_in_the_alphabet = records.make_record_id(MORNING, "zoe-zed", suffix="ffffffff")
    later_but_earlier_in_the_alphabet = records.make_record_id(LATER, "ada-lovelace", suffix="00000000")

    assert sorted([later_but_earlier_in_the_alphabet, earlier_but_later_in_the_alphabet]) == [
        earlier_but_later_in_the_alphabet,
        later_but_earlier_in_the_alphabet,
    ]


def test_each_kind_of_record_has_its_own_folder_and_extension() -> None:
    note = records.build_note(ADA, MORNING, LATER, "Note.", suffix="7f3a9c2e")
    work_block = records.build_work_block_record(
        ADA, "research", MORNING, records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None), suffix="0a1b2c3d"
    )

    assert str(records.relative_path_for(note)) == "notes/20261116T093000Z-ada-lovelace-7f3a9c2e.md"
    assert str(records.relative_path_for(work_block)) == "work-blocks/20261116T093000Z-ada-lovelace-0a1b2c3d.json"


# ---------------------------------------------------------------------------
# Text that needs escaping survives the small TOML writer
# ---------------------------------------------------------------------------


def test_the_toml_writer_escapes_awkward_text_so_tomllib_reads_it_back() -> None:
    # Validation keeps today's header fields to plain identifiers, so no valid
    # record can carry this text. The writer is tested directly because it is
    # the last line of defense if a free-text header field is added later.
    awkward = 'quote " backslash \\ tab \t newline \n delete \x7f bell \x07 accent é'

    written = "value = " + records._toml_value(awkward)

    assert tomllib.loads(written)["value"] == awkward


def test_a_body_containing_the_header_fence_survives_render_and_parse() -> None:
    note = records.build_note(ADA, MORNING, MORNING, "Before\n+++\nafter", suffix="7f3a9c2e")

    parsed = records.parse_note(records.render_record(note))

    assert parsed.record == note


# ---------------------------------------------------------------------------
# Broken files give readable problems, never exceptions
# ---------------------------------------------------------------------------

GOOD_NOTE_TEXT = """+++
schema_version = 2
record_type = "note"
id = "20261116T093000Z-ada-lovelace-7f3a9c2e"
contributor_id = "ada-lovelace"
occurred_at = 2026-11-16T09:30:00Z
written_at = 2026-11-16T09:45:00Z
+++

A note.
"""


def only_problem(problems: list[records.RecordProblem]) -> records.RecordProblem:
    assert len(problems) == 1, problems
    return problems[0]


def test_a_file_without_a_header_is_reported() -> None:
    parsed = records.parse_note("Just a note.\n")

    assert parsed.record is None
    assert "put the metadata header first" in only_problem(parsed.problems).message


def test_a_header_that_is_never_closed_is_reported() -> None:
    parsed = records.parse_note("+++\nschema_version = 1\n\nA note.\n")

    assert parsed.record is None
    assert "add a `+++` line" in only_problem(parsed.problems).message


def test_invalid_toml_names_the_line_of_the_file() -> None:
    text = GOOD_NOTE_TEXT.replace('contributor_id = "ada-lovelace"', "contributor_id = ada-lovelace")

    parsed = records.parse_note(text)

    assert parsed.record is None
    assert "line 5 of the file" in only_problem(parsed.problems).message


def test_a_missing_field_is_reported_by_name() -> None:
    text = GOOD_NOTE_TEXT.replace('contributor_id = "ada-lovelace"\n', "")

    parsed = records.parse_note(text)

    assert parsed.record is None
    problem = only_problem(parsed.problems)
    assert problem.field == "contributor_id"
    assert "add it" in problem.message


def test_an_unknown_key_is_reported_but_the_record_is_still_read() -> None:
    text = GOOD_NOTE_TEXT.replace("written_at", 'contributer = "x"\nwritten_at')

    parsed = records.parse_note(text)

    assert parsed.record is not None
    problem = only_problem(parsed.problems)
    assert problem.field == "contributer"
    assert "correct its spelling" in problem.message


def test_a_file_of_the_wrong_kind_is_reported() -> None:
    parsed = records.parse_note(GOOD_NOTE_TEXT.replace('record_type = "note"', 'record_type = "work_block_fix"'))

    record_type_problems = [problem for problem in parsed.problems if problem.field == "record_type"]
    assert "move the file to the right folder" in only_problem(record_type_problems).message


def test_a_timestamp_without_a_time_zone_is_reported() -> None:
    text = GOOD_NOTE_TEXT.replace("2026-11-16T09:45:00Z", "2026-11-16T09:45:00")

    parsed = records.parse_note(text)

    problem = only_problem(parsed.problems)
    assert problem.field == "written_at"
    assert "has no time zone" in problem.message


def test_a_work_block_file_that_is_not_json_is_reported_with_its_line() -> None:
    parsed = records.parse_work_block_record('{\n  "schema_version": 1,\n  oops\n}\n')

    assert parsed.record is None
    assert "line 3" in only_problem(parsed.problems).message


def ended_work_block_with_telemetry(telemetry: str | None) -> records.WorkBlockRecord:
    return records.build_work_block_record(
        ADA,
        "research",
        MORNING,
        records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None),
        ended_at=LATER,
        end_state="clean",
        telemetry=telemetry,
        suffix="0a1b2c3d",
    )


@pytest.mark.parametrize("telemetry", ["captured", "incomplete", "missing"])
def test_a_work_block_says_whether_its_telemetry_was_captured(telemetry: str) -> None:
    work_block = ended_work_block_with_telemetry(telemetry)

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    assert f'"telemetry": "{telemetry}"' in text
    assert parsed.problems == []
    assert parsed.record == work_block


def test_a_work_block_record_written_before_telemetry_was_captured_still_reads() -> None:
    # Records already in record repos have no telemetry field; they read as
    # not saying, never as a problem.
    text = records.render_record(ended_work_block_with_telemetry(None))
    assert '"telemetry"' not in text

    parsed = records.parse_work_block_record(text)

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.telemetry is None


def work_block_in_account_mode(account_mode: str | None) -> records.WorkBlockRecord:
    return records.build_work_block_record(
        ADA,
        "research",
        MORNING,
        records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None),
        suffix="0a1b2c3d",
        account_mode=account_mode,
    )


@pytest.mark.parametrize("account_mode", ["dedicated", "mixed"])
def test_a_work_block_says_which_account_mode_it_was_recorded_in(account_mode: str) -> None:
    # ADR 0021: an analyst must always be able to tell the two modes apart.
    work_block = work_block_in_account_mode(account_mode)

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    assert f'"account_mode": "{account_mode}"' in text
    assert parsed.problems == []
    assert parsed.record == work_block


def test_a_work_block_record_written_before_account_modes_existed_still_reads() -> None:
    # Such a record was made in dedicated account mode, the only one there
    # was, but the record itself does not say, so goodall does not either.
    text = records.render_record(work_block_in_account_mode(None))
    assert '"account_mode"' not in text

    parsed = records.parse_work_block_record(text)

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.account_mode is None


def test_a_work_block_with_an_unknown_account_mode_is_refused() -> None:
    work_block = work_block_in_account_mode("personal")

    [problem] = records.validate_record(work_block)

    assert problem.field == "account_mode"
    assert "dedicated or mixed" in problem.message


def test_a_work_block_with_an_unknown_telemetry_value_is_refused() -> None:
    work_block = ended_work_block_with_telemetry("partly")

    [problem] = records.validate_record(work_block)

    assert problem.field == "telemetry"
    assert "captured, incomplete or missing" in problem.message


def test_a_work_block_that_continues_a_paused_one_names_it() -> None:
    work_block = dataclasses.replace(
        ended_work_block_with_telemetry(None), continues_work_block_id="20261116T080000Z-ada-lovelace-1a2b3c4d"
    )

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    assert '"continues_work_block_id": "20261116T080000Z-ada-lovelace-1a2b3c4d"' in text
    assert parsed.problems == []
    assert parsed.record == work_block


def test_a_work_block_record_carries_both_the_account_mode_and_the_work_block_it_continues() -> None:
    work_block = dataclasses.replace(
        ended_work_block_with_telemetry("captured"),
        account_mode="mixed",
        continues_work_block_id="20261116T080000Z-ada-lovelace-1a2b3c4d",
    )

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    assert records.validate_record(work_block) == []
    assert '"account_mode": "mixed"' in text
    assert '"continues_work_block_id": "20261116T080000Z-ada-lovelace-1a2b3c4d"' in text
    assert parsed.problems == []
    assert parsed.record == work_block


def test_a_work_block_that_continues_none_leaves_the_field_out_and_older_records_still_read() -> None:
    text = records.render_record(ended_work_block_with_telemetry(None))
    assert "continues_work_block_id" not in text

    parsed = records.parse_work_block_record(text)

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.continues_work_block_id is None


def test_a_work_block_that_continues_something_that_is_not_a_work_block_id_is_refused() -> None:
    work_block = dataclasses.replace(ended_work_block_with_telemetry(None), continues_work_block_id="the last one")

    [problem] = records.validate_record(work_block)

    assert problem.field == "continues_work_block_id"
    assert "is not a record id" in problem.message


def test_a_work_block_cannot_continue_itself() -> None:
    work_block = ended_work_block_with_telemetry(None)
    work_block = dataclasses.replace(work_block, continues_work_block_id=work_block.id)

    [problem] = records.validate_record(work_block)

    assert problem.field == "continues_work_block_id"
    assert "itself" in problem.message


def test_a_problem_inside_machine_facts_names_the_nested_field() -> None:
    work_block = records.build_work_block_record(
        ADA, "research", MORNING, records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None), suffix="0a1b2c3d"
    )
    text = records.render_record(work_block).replace('"hostname"', '"host_name"')

    parsed = records.parse_work_block_record(text)

    fields = sorted(problem.field for problem in parsed.problems)
    assert fields == ["machine.host_name", "machine.hostname"]


# ---------------------------------------------------------------------------
# Validation: values the schema does not allow
# ---------------------------------------------------------------------------

ROSTER = ["ada-lovelace", "grace-hopper"]
WORKSTREAMS = ["engineering", "research", "go-to-market"]
MACHINE = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", "2.3.4")


def good_work_block(**changes: object) -> records.WorkBlockRecord:
    """A valid, ended work block record, with any fields replaced by `changes`."""
    work_block = records.build_work_block_record(
        contributor_id=ADA,
        workstream="research",
        started_at=MORNING,
        machine=MACHINE,
        ended_at=LATER,
        end_state="clean",
        suffix="0a1b2c3d",
    )
    return dataclasses.replace(work_block, **changes)  # type: ignore[arg-type]


def problem_with(record: records.Record, field: str) -> records.RecordProblem:
    """Validate `record` against the example eval config and return its one problem with `field`."""
    problems = records.validate_record(record, contributor_ids=ROSTER, workstreams=WORKSTREAMS)
    return only_problem([problem for problem in problems if problem.field == field])


def test_valid_records_have_no_problems() -> None:
    valid_records: list[records.Record] = [good_note(), good_work_block()]
    for record in valid_records:
        assert records.validate_record(record, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_an_abnormal_work_block_may_have_the_unknown_workstream_though_the_eval_lists_no_such_workstream() -> None:
    work_block = good_work_block(workstream="unknown", end_state="abnormal")

    assert records.validate_record(work_block, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_only_an_abnormal_work_block_may_have_the_unknown_workstream() -> None:
    message = problem_with(good_work_block(workstream="unknown", end_state="clean"), "workstream").message

    assert "unknown" in message
    assert "abnormal" in message


def test_a_contributor_missing_from_the_roster_is_reported() -> None:
    message = problem_with(good_note(contributor_id="alan-turing"), "contributor_id").message

    assert "roster" in message


def test_a_contributor_id_that_is_an_email_address_is_refused_without_echoing_it() -> None:
    message = problem_with(good_note(contributor_id="ada@example.com"), "contributor_id").message

    assert "email address" in message
    assert "ada@example.com" not in message


def test_a_contributor_id_with_capitals_or_spaces_is_reported() -> None:
    message = problem_with(good_note(contributor_id="Ada Lovelace"), "contributor_id").message

    assert "lowercase letters, digits and hyphens" in message


def test_an_unknown_workstream_is_reported() -> None:
    message = problem_with(good_work_block(workstream="marketing"), "workstream").message

    assert "workstreams in eval.toml" in message


def test_an_unknown_end_state_is_reported() -> None:
    message = problem_with(good_work_block(end_state="crashed"), "end_state").message

    assert "clean, abnormal, inferred" in message


def test_an_end_time_without_an_end_state_is_reported() -> None:
    message = problem_with(good_work_block(end_state=None), "end_state").message

    assert "set both or neither" in message


def test_a_work_block_that_ends_before_it_starts_is_reported() -> None:
    message = problem_with(good_work_block(ended_at=datetime(2026, 11, 16, 8, 0, tzinfo=UTC)), "ended_at").message

    assert "before" in message


def test_a_timestamp_with_no_time_zone_is_reported_when_building_in_code() -> None:
    record = good_note(occurred_at=datetime(2026, 11, 16, 9, 30))

    assert "time zone" in problem_with(record, "occurred_at").message


def test_an_empty_body_is_reported() -> None:
    assert "write what happened" in problem_with(good_note(body=""), "body").message


def test_a_claude_session_that_is_not_a_session_id_is_reported() -> None:
    message = problem_with(good_work_block(claude_session_ids=("yesterday",)), "claude_session_ids").message

    assert "Claude Code session id" in message


def test_a_malformed_record_id_is_reported() -> None:
    record = good_note(id="my note")

    assert "20261116T093000Z-ada-lovelace-7f3a9c2e" in problem_with(record, "id").message


def test_a_record_from_a_newer_goodall_is_reported() -> None:
    record = good_note(schema_version=records.SCHEMA_VERSION + 1)

    assert "newer goodall" in problem_with(record, "schema_version").message


def test_an_email_address_in_a_notes_body_is_kept() -> None:
    # ADR 0031: a note's prose may hold an email address. Every structured
    # field still refuses one (the tests above and below).
    note = good_note(body="Fine.\nI emailed grace.hopper@example.com about it.")

    assert records.validate_record(note) == []


def test_an_email_address_in_the_body_of_an_older_file_read_as_a_note_is_kept() -> None:
    text = OLDER_INTERVENTION.rstrip("\n") + "\nI asked grace.hopper@example.com first.\n"

    parsed = records.parse_note(text)

    assert parsed.record is not None
    assert "grace.hopper@example.com" in parsed.record.body
    assert records.validate_record(parsed.record) == []


def test_a_secret_looking_value_in_a_body_is_refused_without_echoing_it() -> None:
    fake_key = "sk-ant-api03-" + "x" * 40
    message = problem_with(good_note(body=f"The agent printed {fake_key} oops"), "body").message

    assert "secret" in message
    assert fake_key not in message


@pytest.mark.parametrize(
    "fake_key",
    [
        "AIza" + "S" * 35,
        "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 20,
        "ops_" + "A" * 60,
        "xoxs-" + "0" * 12,
        "sk-" + "a" * 22,
    ],
    ids=["google", "jwt", "onepassword", "slack-legacy", "short-openai"],
)
def test_every_key_format_goodall_recognizes_is_refused_in_a_note(fake_key: str) -> None:
    message = problem_with(good_note(body=f"It printed {fake_key} oops"), "body").message

    assert "secret" in message
    assert fake_key not in message


def test_a_secret_looking_value_in_a_header_field_is_refused() -> None:
    fake_token = "ghp_" + "a" * 36
    record = good_note(work_block_id=fake_token)

    assert "secret" in problem_with(record, "work_block_id").message


def test_rendering_an_invalid_record_is_refused() -> None:
    with pytest.raises(ValueError, match="body is empty"):
        records.render_record(good_note(body=""))


# ---------------------------------------------------------------------------
# Work block fixes, and the workstream a work block counts towards
# ---------------------------------------------------------------------------

UNKNOWN_BLOCK_ID = "20261116T090000Z-ada-lovelace-0a1b2c3d"


def good_fix(**changes: object) -> records.WorkBlockFix:
    """A valid work block fix, with any fields replaced by `changes`."""
    fix = records.build_work_block_fix(
        contributor_id=ADA, written_at=LATER, work_block_id=UNKNOWN_BLOCK_ID, workstream="research", suffix="5e6f7a8b"
    )
    return dataclasses.replace(fix, **changes)  # type: ignore[arg-type]


def test_a_work_block_fix_survives_render_and_parse_and_is_named_from_when_it_was_written() -> None:
    fix = good_fix()

    text = records.render_record(fix)
    parsed = records.parse_work_block_fix(text)

    assert parsed.problems == []
    assert parsed.record == fix
    assert fix.id == "20261116T114510Z-ada-lovelace-5e6f7a8b"
    assert str(records.relative_path_for(fix)) == "work-block-fixes/20261116T114510Z-ada-lovelace-5e6f7a8b.json"


def test_a_misspelled_key_in_a_work_block_fix_is_reported() -> None:
    text = records.render_record(good_fix()).replace('"workstream"', '"work_stream"')

    parsed = records.parse_work_block_fix(text)

    assert sorted(problem.field for problem in parsed.problems) == ["work_stream"]


def test_a_work_block_fix_that_corrects_nothing_is_reported() -> None:
    message = problem_with(good_fix(workstream=None), "workstream").message

    assert "at least one corrected value" in message


def test_a_work_block_fix_may_not_set_the_unknown_workstream() -> None:
    message = problem_with(good_fix(workstream="unknown"), "workstream").message

    assert "placeholder" in message


def test_a_work_block_fix_to_a_workstream_the_eval_does_not_have_is_reported() -> None:
    message = problem_with(good_fix(workstream="sales"), "workstream").message

    assert "workstreams in eval.toml" in message


def test_a_work_block_fix_must_name_its_work_block_by_id() -> None:
    message = problem_with(good_fix(work_block_id="last tuesday"), "work_block_id").message

    assert "not a record id" in message


def test_a_work_block_fix_with_a_secret_is_refused_without_repeating_it() -> None:
    secret = "sk-" + "a" * 30
    message = problem_with(good_fix(work_block_id=secret), "work_block_id").message

    assert "secret" in message
    assert secret not in message


def test_a_work_block_counts_towards_its_own_workstream_until_a_fix_says_otherwise() -> None:
    unknown_block = good_work_block(id=UNKNOWN_BLOCK_ID, workstream="unknown", end_state="abnormal")
    other_block = good_work_block(id="20261116T130000Z-ada-lovelace-9a8b7c6d", workstream="engineering")

    workstreams = records.effective_workstreams([unknown_block, other_block], [])

    assert workstreams == {UNKNOWN_BLOCK_ID: "unknown", "20261116T130000Z-ada-lovelace-9a8b7c6d": "engineering"}


def test_the_latest_fix_of_a_work_block_wins_and_fixes_of_other_blocks_are_ignored() -> None:
    unknown_block = good_work_block(id=UNKNOWN_BLOCK_ID, workstream="unknown", end_state="abnormal")
    later_fix = good_fix(written_at=datetime(2026, 11, 17, 9, 0, tzinfo=UTC), workstream="go-to-market")
    earlier_fix = good_fix(written_at=datetime(2026, 11, 16, 12, 0, tzinfo=UTC), workstream="research")
    stray_fix = good_fix(work_block_id="20261101T090000Z-grace-hopper-11111111", workstream="engineering")

    # Given in no particular order, as files are found on disk.
    workstreams = records.effective_workstreams([unknown_block], [later_fix, stray_fix, earlier_fix])

    assert workstreams == {UNKNOWN_BLOCK_ID: "go-to-market"}


# ---------------------------------------------------------------------------
# Deleted work blocks
# ---------------------------------------------------------------------------

DELETED_BLOCK_ID = "20261116T090000Z-ada-lovelace-0a1b2c3d"
OTHER_BLOCK_ID = "20261116T140000Z-ada-lovelace-9e8d7c6b"


def test_a_deleted_work_block_keeps_its_id_and_its_file_name_and_says_only_when_it_was_deleted() -> None:
    deleted = records.build_deleted_work_block(
        work_block_id=DELETED_BLOCK_ID,
        contributor_id=ADA,
        deleted_at=LATER,
        other_work_block_ids_that_lost_transcripts=[OTHER_BLOCK_ID],
    )

    assert str(records.relative_path_for(deleted)) == f"work-blocks/{DELETED_BLOCK_ID}.json"
    parsed = records.parse_deleted_work_block(records.render_record(deleted))
    assert parsed.problems == []
    assert parsed.record == deleted
    assert sorted(json.loads(records.render_record(deleted))) == [
        "contributor_id",
        "deleted_at",
        "id",
        "other_work_block_ids_that_lost_transcripts",
        "record_type",
        "schema_version",
    ]


def test_a_deleted_work_block_naming_something_that_is_not_a_work_block_id_is_invalid() -> None:
    deleted = records.build_deleted_work_block(
        work_block_id=DELETED_BLOCK_ID,
        contributor_id=ADA,
        deleted_at=LATER,
        other_work_block_ids_that_lost_transcripts=["oops"],
    )

    [problem] = records.validate_record(deleted)
    assert problem.field == "other_work_block_ids_that_lost_transcripts"


# ---------------------------------------------------------------------------
# Teardowns
# ---------------------------------------------------------------------------


def test_a_teardown_says_what_goodall_removed_and_left_and_when_in_a_file_of_its_own() -> None:
    teardown = records.build_teardown(
        contributor_id=ADA,
        removed_at=LATER,
        removed=["claude_code_hooks", "local_settings"],
        left_in_place=["first_run_agent"],
        suffix="5e6f7a8b",
    )

    assert teardown.id == "20261116T114510Z-ada-lovelace-5e6f7a8b"
    assert str(records.relative_path_for(teardown)) == f"teardowns/{teardown.id}.json"
    parsed = records.parse_teardown(records.render_record(teardown))
    assert parsed.problems == []
    assert parsed.record == teardown
    assert records.json_record_type(records.render_record(teardown)) == "teardown"


def test_a_teardown_naming_something_goodall_never_installs_is_invalid() -> None:
    teardown = records.build_teardown(
        contributor_id=ADA, removed_at=LATER, removed=["record_repo"], left_in_place=[], suffix="5e6f7a8b"
    )

    [problem] = records.validate_record(teardown)
    assert problem.field == "removed"


def test_a_teardown_records_each_account_step_as_confirmed_skipped_or_not_built() -> None:
    teardown = records.build_teardown(
        contributor_id=ADA,
        removed_at=LATER,
        removed=["env_file"],
        left_in_place=[],
        account_steps=[
            records.AccountStep("final_export", "not_built"),
            records.AccountStep("revoke_secrets", "confirmed"),
            records.AccountStep("close_paid_accounts", "skipped"),
        ],
        suffix="5e6f7a8b",
    )

    text = records.render_record(teardown)
    parsed = records.parse_teardown(text)

    assert parsed.problems == []
    assert parsed.record == teardown
    assert json.loads(text)["account_steps"] == [
        {"step": "final_export", "outcome": "not_built"},
        {"step": "revoke_secrets", "outcome": "confirmed"},
        {"step": "close_paid_accounts", "outcome": "skipped"},
    ]
    assert records.validate_record(teardown) == []


def test_a_teardown_file_with_no_account_steps_is_read_as_having_none() -> None:
    teardown = records.build_teardown(
        contributor_id=ADA, removed_at=LATER, removed=["env_file"], left_in_place=[], suffix="5e6f7a8b"
    )
    earlier = json.loads(records.render_record(teardown))
    del earlier["account_steps"]

    parsed = records.parse_teardown(json.dumps(earlier))

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.account_steps == ()


def test_a_teardown_with_an_unknown_account_step_or_outcome_is_invalid() -> None:
    teardown = records.build_teardown(
        contributor_id=ADA,
        removed_at=LATER,
        removed=["env_file"],
        left_in_place=[],
        account_steps=[
            records.AccountStep("sell_the_laptop", "confirmed"),
            records.AccountStep("final_export", "done"),
        ],
        suffix="5e6f7a8b",
    )

    problems = records.validate_record(teardown)

    assert [problem.field for problem in problems] == ["account_steps.step", "account_steps.outcome"]


def test_a_teardown_written_by_a_newer_goodall_is_refused() -> None:
    teardown = records.build_teardown(
        contributor_id=ADA, removed_at=LATER, removed=["env_file"], left_in_place=[], suffix="5e6f7a8b"
    )
    newer = json.loads(records.render_record(teardown))
    newer["schema_version"] = records.SCHEMA_VERSION + 1

    parsed = records.parse_teardown(json.dumps(newer))

    assert parsed.record is not None
    assert [problem.field for problem in records.validate_record(parsed.record)] == ["schema_version"]


def test_the_record_type_of_a_file_is_read_without_parsing_the_rest() -> None:
    deleted = records.build_deleted_work_block(
        work_block_id=DELETED_BLOCK_ID,
        contributor_id=ADA,
        deleted_at=LATER,
        other_work_block_ids_that_lost_transcripts=[],
    )

    assert records.json_record_type(records.render_record(deleted)) == "deleted_work_block"
    assert records.json_record_type("not json") is None
    assert records.json_record_type("[1, 2]") is None


# ---------------------------------------------------------------------------
# Version 1 files, written before references were named `<thing>_id`
# ---------------------------------------------------------------------------

# One file of each kind, exactly as goodall wrote it at schema version 1.
VERSION_1_WORK_BLOCK = """{
  "schema_version": 1,
  "record_type": "work_block",
  "id": "20261116T093000Z-ada-lovelace-0a1b2c3d",
  "contributor": "ada-lovelace",
  "workstream": "research",
  "started_at": "2026-11-16T09:30:00Z",
  "ended_at": "2026-11-16T11:45:10Z",
  "end_state": "clean",
  "machine": {
    "hostname": "eval-mac-01",
    "macos_version": "26.1",
    "goodall_version": "0.0.1",
    "claude_code_version": "2.3.4"
  },
  "claude_sessions": [
    "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
  ],
  "account_mode": "dedicated",
  "continues_work_block": "20261116T080000Z-ada-lovelace-1a2b3c4d"
}
"""

VERSION_1_WORK_BLOCK_FIX = """{
  "schema_version": 1,
  "record_type": "work_block_fix",
  "id": "20261116T114510Z-ada-lovelace-5e6f7a8b",
  "contributor": "ada-lovelace",
  "written_at": "2026-11-16T11:45:10Z",
  "work_block": "20261116T090000Z-ada-lovelace-0a1b2c3d",
  "workstream": "research"
}
"""

VERSION_1_DELETED_WORK_BLOCK = """{
  "schema_version": 1,
  "record_type": "deleted_work_block",
  "id": "20261116T090000Z-ada-lovelace-0a1b2c3d",
  "contributor": "ada-lovelace",
  "deleted_at": "2026-11-16T11:45:10Z",
  "other_work_blocks_lost_transcripts": [
    "20261116T140000Z-ada-lovelace-9e8d7c6b"
  ]
}
"""

VERSION_1_JOURNAL_ENTRY = """+++
schema_version = 1
record_type = "journal_entry"
id = "20261116T093000Z-ada-lovelace-7f3a9c2e"
contributor = "ada-lovelace"
written_at = 2026-11-16T09:30:00Z
work_block = "20261116T090000Z-ada-lovelace-0a1b2c3d"
+++

Chose Postgres over SQLite.
"""

VERSION_1_INTERVENTION = """+++
schema_version = 1
record_type = "intervention"
id = "20261116T093000Z-ada-lovelace-1c2d3e4f"
contributor = "ada-lovelace"
occurred_at = 2026-11-16T09:30:00Z
written_at = 2026-11-16T11:45:10Z
work_block = "20261116T090000Z-ada-lovelace-0a1b2c3d"
claude_session = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
category = "agent-limitation"
decision = "modify"
interrupted = "tool_call"
+++

I rewrote the assertion.
"""


def test_a_version_1_work_block_record_reads_in_the_current_shape() -> None:
    parsed = records.parse_work_block_record(VERSION_1_WORK_BLOCK)

    assert parsed.problems == []
    assert parsed.record == records.WorkBlockRecord(
        schema_version=records.SCHEMA_VERSION,
        id="20261116T093000Z-ada-lovelace-0a1b2c3d",
        contributor_id=ADA,
        workstream="research",
        started_at=MORNING,
        ended_at=LATER,
        end_state="clean",
        machine=MACHINE,
        claude_session_ids=("0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5",),
        account_mode="dedicated",
        continues_work_block_id="20261116T080000Z-ada-lovelace-1a2b3c4d",
    )
    assert records.validate_record(parsed.record, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_a_version_1_work_block_fix_reads_in_the_current_shape() -> None:
    parsed = records.parse_work_block_fix(VERSION_1_WORK_BLOCK_FIX)

    assert parsed.problems == []
    assert parsed.record == good_fix()
    assert records.validate_record(parsed.record, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_a_version_1_deleted_work_block_reads_in_the_current_shape() -> None:
    parsed = records.parse_deleted_work_block(VERSION_1_DELETED_WORK_BLOCK)

    assert parsed.problems == []
    assert parsed.record == records.build_deleted_work_block(
        work_block_id=DELETED_BLOCK_ID,
        contributor_id=ADA,
        deleted_at=LATER,
        other_work_block_ids_that_lost_transcripts=[OTHER_BLOCK_ID],
    )
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []


def test_a_version_2_file_that_uses_a_version_1_name_is_reported() -> None:
    # Only a version 1 file is upgraded; a current file must use today's names.
    text = VERSION_1_JOURNAL_ENTRY.replace("schema_version = 1", "schema_version = 2")

    parsed = records.parse_note(text)

    assert sorted(problem.field for problem in parsed.problems) == ["contributor", "contributor_id", "work_block"]


def test_the_current_schema_version_is_3() -> None:
    # Version 3 added the end state `timed_out` (goodall-fs9.30); a version 2
    # goodall would refuse such a record as invalid rather than ask for an upgrade.
    assert records.SCHEMA_VERSION == 3


def test_a_version_2_work_block_record_reads_as_the_current_version() -> None:
    text = records.render_record(good_work_block()).replace('"schema_version": 3', '"schema_version": 2')

    parsed = records.parse_work_block_record(text)

    assert parsed.problems == []
    assert parsed.record == good_work_block()
    assert records.validate_record(parsed.record, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_a_version_2_note_reads_as_the_current_version() -> None:
    text = records.render_record(good_note()).replace("schema_version = 3", "schema_version = 2")

    parsed = records.parse_note(text)

    assert parsed.problems == []
    assert parsed.record == good_note()


def test_a_version_1_file_is_upgraded_through_every_version_to_the_current_one() -> None:
    upgraded = records.upgrade_to_current_schema({"schema_version": 1, "contributor": ADA})

    assert upgraded == {"schema_version": records.SCHEMA_VERSION, "contributor_id": ADA}


@pytest.mark.parametrize("schema_version", [0, 4])
def test_a_file_of_a_schema_version_goodall_does_not_know_is_reported(schema_version: int) -> None:
    text = records.render_record(good_fix()).replace(
        f'"schema_version": {records.SCHEMA_VERSION}', f'"schema_version": {schema_version}'
    )

    parsed = records.parse_work_block_fix(text)

    assert parsed.record is not None
    assert [problem.field for problem in records.validate_record(parsed.record)] == ["schema_version"]


# ---------------------------------------------------------------------------
# The examples in docs/capture/record-schemas.md are real, valid files
# ---------------------------------------------------------------------------

SCHEMA_DOCUMENT = Path(__file__).parent.parent.parent / "docs" / "capture" / "record-schemas.md"

# Each example in the schema document follows a marker comment naming its
# record type, and sits in a fenced block of three or more backticks.
EXAMPLE_PATTERN = re.compile(r"<!-- example: (\w+) -->\n(`{3,})\w*\n(.*?\n)\2\n", re.DOTALL)


def examples_in_schema_document() -> dict[str, str]:
    examples: dict[str, str] = {}
    for match in EXAMPLE_PATTERN.finditer(SCHEMA_DOCUMENT.read_text(encoding="utf-8")):
        examples[match.group(1)] = match.group(3)
    return examples


def test_the_schema_document_has_one_example_of_each_record_type() -> None:
    assert sorted(examples_in_schema_document()) == [
        "agent_briefing",
        "deleted_work_block",
        "intervention",
        "journal_entry",
        "mistake",
        "note",
        "teardown",
        "work_block",
        "work_block_fix",
    ]


def test_the_documented_teardown_example_parses_validates_and_is_what_goodall_would_write() -> None:
    example = examples_in_schema_document()["teardown"]
    parsed = records.parse_teardown(example)

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []
    assert records.render_record(parsed.record) == example


def test_the_documented_deleted_work_block_example_parses_validates_and_is_what_goodall_would_write() -> None:
    example = examples_in_schema_document()["deleted_work_block"]
    parsed = records.parse_deleted_work_block(example)

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []
    assert records.render_record(parsed.record) == example


def test_the_documented_work_block_fix_example_parses_and_validates() -> None:
    parsed = records.parse_work_block_fix(examples_in_schema_document()["work_block_fix"])

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_the_documented_work_block_example_parses_and_validates() -> None:
    parsed = records.parse_work_block_record(examples_in_schema_document()["work_block"])

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_the_documented_journal_entry_example_reads_as_a_note_and_validates() -> None:
    parsed = records.parse_note(examples_in_schema_document()["journal_entry"])

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []


def test_the_documented_intervention_example_reads_as_a_note_and_validates() -> None:
    parsed = records.parse_note(examples_in_schema_document()["intervention"])

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.upgraded_from == "intervention"
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []


def test_the_documented_examples_are_exactly_what_goodall_would_write() -> None:
    # So the documents show the real layout, not a hand-tidied version of it.
    examples = examples_in_schema_document()
    work_block = records.parse_work_block_record(examples["work_block"]).record
    work_block_fix = records.parse_work_block_fix(examples["work_block_fix"]).record
    assert work_block is not None and work_block_fix is not None

    assert records.render_record(work_block_fix) == examples["work_block_fix"]
    assert records.render_record(work_block) == examples["work_block"]


# ---------------------------------------------------------------------------
# Notes, and the journal entries and interventions written before them
# ---------------------------------------------------------------------------

WORK_BLOCK_ID = "20261116T090000Z-ada-lovelace-0a1b2c3d"


def good_note(**changes: object) -> records.Note:
    """A valid note, written at LATER about MORNING, with any fields replaced by `changes`."""
    note = records.build_note(
        contributor_id=ADA,
        occurred_at=MORNING,
        written_at=LATER,
        body="The agent tried to delete a failing assertion.\nI told it to fix the date parsing instead.",
        work_block_id=WORK_BLOCK_ID,
        suffix="1c2d3e4f",
    )
    return dataclasses.replace(note, **changes)  # type: ignore[arg-type]


def test_a_note_survives_render_and_parse() -> None:
    note = good_note()

    text = records.render_record(note)
    parsed = records.parse_note(text)

    assert parsed.problems == []
    assert parsed.record == note
    assert 'record_type = "note"' in text
    assert "occurred_at = 2026-11-16T09:30:00Z" in text
    assert "written_at = 2026-11-16T11:45:10Z" in text


def test_a_note_is_named_from_the_moment_it_is_about_and_kept_in_the_notes_folder() -> None:
    # A note written later about an earlier moment still sorts where that moment was.
    assert str(records.relative_path_for(good_note())) == "notes/20261116T093000Z-ada-lovelace-1c2d3e4f.md"


def test_a_note_about_the_moment_it_was_written_has_both_times_the_same_and_no_work_block() -> None:
    note = records.build_note(ADA, MORNING, MORNING, "Chose Postgres.", suffix="7f3a9c2e")

    text = records.render_record(note)

    assert "work_block_id" not in text
    assert records.parse_note(text).record == note
    assert records.validate_record(note, contributor_ids=ROSTER) == []


def test_a_note_about_a_moment_after_it_was_written_is_reported() -> None:
    problem = problem_with(good_note(occurred_at=LATER, written_at=MORNING), "occurred_at")

    assert "later than written_at" in problem.message


def test_a_note_with_an_empty_body_is_reported() -> None:
    assert "body is empty" in problem_with(good_note(body="  \n"), "body").message


def test_a_note_with_a_field_notes_do_not_have_is_reported_but_still_read() -> None:
    text = records.render_record(good_note()).replace("written_at", 'category = "infrastructure"\nwritten_at', 1)

    parsed = records.parse_note(text)

    assert parsed.record is not None
    assert only_problem(parsed.problems).field == "category"


def test_a_file_that_is_no_kind_of_note_is_reported() -> None:
    text = records.render_record(good_note()).replace('record_type = "note"', 'record_type = "work_block"')

    parsed = records.parse_note(text)

    record_type_problems = [problem for problem in parsed.problems if problem.field == "record_type"]
    assert "move the file to the right folder" in only_problem(record_type_problems).message


OLDER_JOURNAL_ENTRY = """+++
schema_version = 2
record_type = "journal_entry"
id = "20261116T093000Z-ada-lovelace-7f3a9c2e"
contributor_id = "ada-lovelace"
written_at = 2026-11-16T09:30:00Z
work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
+++

Chose Postgres over SQLite.
"""

OLDER_INTERVENTION = """+++
schema_version = 2
record_type = "intervention"
id = "20261116T093000Z-ada-lovelace-1c2d3e4f"
contributor_id = "ada-lovelace"
occurred_at = 2026-11-16T09:30:00Z
written_at = 2026-11-16T11:45:10Z
work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
claude_session_id = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
category = "agent-limitation"
decision = "modify"
interrupted = "tool_call"
question_outcome = "accepted"
+++

I rewrote the assertion.
"""


def test_a_journal_entry_reads_as_a_note_about_the_moment_it_was_written() -> None:
    parsed = records.parse_note(OLDER_JOURNAL_ENTRY)

    assert parsed.problems == []
    assert parsed.record == records.Note(
        schema_version=records.SCHEMA_VERSION,
        id="20261116T093000Z-ada-lovelace-7f3a9c2e",
        contributor_id=ADA,
        occurred_at=MORNING,
        written_at=MORNING,
        work_block_id=WORK_BLOCK_ID,
        body="Chose Postgres over SQLite.",
        upgraded_from="journal_entry",
    )
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []


def test_an_intervention_reads_as_a_note_about_when_it_happened_keeping_its_other_fields() -> None:
    parsed = records.parse_note(OLDER_INTERVENTION)

    assert parsed.problems == []
    assert parsed.record == records.Note(
        schema_version=records.SCHEMA_VERSION,
        id="20261116T093000Z-ada-lovelace-1c2d3e4f",
        contributor_id=ADA,
        occurred_at=MORNING,
        written_at=LATER,
        work_block_id=WORK_BLOCK_ID,
        body="I rewrote the assertion.",
        upgraded_from="intervention",
        kept_fields={
            "claude_session_id": "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5",
            "category": "agent-limitation",
            "decision": "modify",
            "interrupted": "tool_call",
            "question_outcome": "accepted",
        },
    )
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []


def test_an_intervention_with_only_its_required_fields_reads_as_a_note_keeping_those() -> None:
    text = OLDER_INTERVENTION
    for optional_line in [
        'claude_session_id = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"\n',
        'interrupted = "tool_call"\n',
        'question_outcome = "accepted"\n',
    ]:
        text = text.replace(optional_line, "")

    parsed = records.parse_note(text)

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.kept_fields == {"category": "agent-limitation", "decision": "modify"}


def test_a_version_1_journal_entry_reads_as_a_note() -> None:
    parsed = records.parse_note(VERSION_1_JOURNAL_ENTRY)

    assert parsed.problems == []
    assert parsed.record == records.parse_note(OLDER_JOURNAL_ENTRY).record


def test_a_version_1_intervention_reads_as_a_note() -> None:
    parsed = records.parse_note(VERSION_1_INTERVENTION)

    assert parsed.problems == []
    assert parsed.record is not None
    assert parsed.record.occurred_at == MORNING
    assert parsed.record.kept_fields == {
        "claude_session_id": "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5",
        "category": "agent-limitation",
        "decision": "modify",
        "interrupted": "tool_call",
    }


def test_a_kept_field_holding_an_email_address_is_refused_without_repeating_it() -> None:
    text = OLDER_INTERVENTION.replace('category = "agent-limitation"', 'category = "ask grace.hopper@example.com"')

    parsed = records.parse_note(text)

    assert parsed.record is not None
    message = problem_with(parsed.record, "category").message
    assert "email address" in message
    assert "grace.hopper" not in message


def test_a_note_read_from_an_older_file_is_never_written_out() -> None:
    # The older file stays as it was written (ADR 0028); goodall writes only new notes.
    upgraded = records.parse_note(OLDER_INTERVENTION).record
    assert upgraded is not None

    with pytest.raises(ValueError, match="never written"):
        records.render_record(upgraded)


def test_the_documented_note_example_parses_validates_and_is_what_goodall_would_write() -> None:
    example = examples_in_schema_document()["note"]
    parsed = records.parse_note(example)

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []
    assert records.render_record(parsed.record) == example


# ---------------------------------------------------------------------------
# Standard library only
# ---------------------------------------------------------------------------

# Run in a fresh interpreter, so modules this test process already loaded
# (pytest and its plugins) cannot hide or fake an import. It prints the
# top-level name of every module the import loaded that is neither part of
# the standard library nor goodall itself.
LIST_THIRD_PARTY_IMPORTS = """
import sys
loaded_before = set(sys.modules)
__import__(sys.argv[1])
for module_name in sorted(set(sys.modules) - loaded_before):
    top_level_name = module_name.split(".")[0]
    if top_level_name not in sys.stdlib_module_names and top_level_name != "goodall":
        print(top_level_name)
"""


def third_party_modules_loaded_by(module_name: str) -> set[str]:
    completed = subprocess.run(
        [sys.executable, "-c", LIST_THIRD_PARTY_IMPORTS, module_name],
        capture_output=True,
        text=True,
        check=True,
    )
    return set(completed.stdout.split())


def test_the_import_check_notices_a_third_party_package() -> None:
    # Proves the check below can fail: pytest is not in the standard library.
    assert "pytest" in third_party_modules_loaded_by("pytest")


def test_importing_records_loads_only_the_standard_library() -> None:
    assert third_party_modules_loaded_by("goodall.capture.records") == set()


def test_a_work_block_record_with_antigravity_conversations_reads_back_as_written() -> None:
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine,
        ended_at=datetime(2026, 11, 16, 10, 30, tzinfo=UTC),
        end_state="clean",
        antigravity_conversation_ids=["1e0d7dfc-3e57-4071-a268-b61dedefea2e"],
    )

    parsed = records.parse_work_block_record(records.render_record(record))

    assert parsed.problems == []
    assert parsed.record == record
    assert records.validate_record(record) == []


def test_an_antigravity_conversation_id_that_is_not_a_uuid_makes_the_record_invalid() -> None:
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine,
        antigravity_conversation_ids=["not-a-conversation"],
    )

    problems = records.validate_record(record)

    assert [problem.field for problem in problems] == ["antigravity_conversation_ids"]


def test_a_work_block_record_with_codex_threads_reads_back_as_written() -> None:
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine,
        ended_at=datetime(2026, 11, 16, 10, 30, tzinfo=UTC),
        end_state="clean",
        codex_thread_ids=["019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"],
    )

    rendered = records.render_record(record)
    parsed = records.parse_work_block_record(rendered)

    assert json.loads(rendered)["codex_thread_ids"] == ["019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"]
    assert parsed.problems == []
    assert parsed.record == record
    assert records.validate_record(record) == []


def test_a_work_block_record_with_no_codex_thread_is_written_without_the_field() -> None:
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine,
        ended_at=datetime(2026, 11, 16, 10, 30, tzinfo=UTC),
        end_state="clean",
    )

    rendered = records.render_record(record)

    assert "codex_thread_ids" not in json.loads(rendered)
    assert records.parse_work_block_record(rendered).record == record


def test_a_codex_thread_id_that_is_not_a_uuid_makes_the_record_invalid() -> None:
    machine = records.MachineFacts("eval-mac-01", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine,
        codex_thread_ids=["rollout-2026-11-16T09-35-00"],
    )

    problems = records.validate_record(record)

    assert [problem.field for problem in problems] == ["codex_thread_ids"]
    assert "Codex thread id" in problems[0].message


# ---------------------------------------------------------------------------
# Marked mistakes (ADR 0039)
# ---------------------------------------------------------------------------


def good_mistake(**changes: object) -> records.Mistake:
    """A valid marked mistake, marked at MORNING, with any fields replaced by `changes`."""
    mistake = records.build_mistake(
        contributor_id=ADA,
        marked_at=MORNING,
        text="The agent pushed straight to main.",
        work_block_id=WORK_BLOCK_ID,
        suffix="2d3e4f5a",
    )
    return dataclasses.replace(mistake, **changes)  # type: ignore[arg-type]


def test_a_new_mistake_starts_with_every_judgment_unknown_and_no_origin() -> None:
    mistake = good_mistake()

    assert mistake.id == "20261116T093000Z-ada-lovelace-2d3e4f5a"
    assert (mistake.impact, mistake.made_by, mistake.caught) == ("unknown", "unknown", "unknown")
    assert mistake.mistake_origin == ()
    assert mistake.postmortem_summary is None
    assert str(records.relative_path_for(mistake)) == "mistakes/20261116T093000Z-ada-lovelace-2d3e4f5a.md"


def test_a_traced_mistake_with_a_postmortem_survives_render_and_parse() -> None:
    mistake = good_mistake(
        impact="harm_beyond_the_project",
        made_by="hybrid",
        caught="downstream",
        mistake_origin=(
            records.MistakeOrigin("log_directory", "transcripts/a/b.jsonl", 41, 0, "tool_call"),
            records.MistakeOrigin("log_directory", "activitywatch/aw-watcher-window.json"),
        ),
        postmortem_summary="Why? An old instruction.\n\nWhy? Nothing carried it over.",
    )

    parsed = records.parse_mistake(records.render_record(mistake))

    assert parsed.problems == []
    assert parsed.record == mistake


def test_mistake_values_outside_their_lists_are_refused() -> None:
    mistake = good_mistake(impact="severe", made_by="robot", caught="later")

    fields = [problem.field for problem in records.validate_record(mistake, contributor_ids=ROSTER)]

    assert fields == ["impact", "made_by", "caught"]


def test_mistake_prose_may_hold_an_email_address_but_never_a_secret() -> None:
    with_email = good_mistake(text="I forwarded it to grace@example.org by mistake.")
    with_secret = good_mistake(postmortem_summary="The key sk-" + "b" * 30 + " was in the prompt.")

    assert records.validate_record(with_email, contributor_ids=ROSTER) == []
    problems = records.validate_record(with_secret, contributor_ids=ROSTER)
    assert [problem.field for problem in problems] == ["postmortem_summary"]
    assert "sk-" not in problems[0].message


def test_mistake_file_with_a_misspelled_origin_key_reports_it() -> None:
    text = records.render_record(
        good_mistake(mistake_origin=(records.MistakeOrigin("log_directory", "transcripts/a/b.jsonl", 3),))
    ).replace("position = 3", "postion = 3")

    parsed = records.parse_mistake(text)

    assert [problem.field for problem in parsed.problems] == ["mistake_origin[0].postion"]


def test_the_documented_mistake_example_parses_validates_and_is_what_goodall_would_write() -> None:
    example = examples_in_schema_document()["mistake"]
    parsed = records.parse_mistake(example)

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []
    assert records.render_record(parsed.record) == example


# ---------------------------------------------------------------------------
# Agent briefings
# ---------------------------------------------------------------------------

BRIEFING_TEXT = "# Agent briefing\n\nThe agent pushed straight to main.\r\nA line kept exactly.\n\n"
VERSION = "0123456789abcdef0123456789abcdef01234567"


def good_agent_briefing(**changes: object) -> records.AgentBriefing:
    """A valid agent briefing, written at LATER, with any fields replaced by `changes`."""
    briefing = records.build_agent_briefing(
        briefing_id=records.make_record_id(LATER, ADA, suffix="6b7c8d9e"),
        contributor_id=ADA,
        written_at=LATER,
        written_to="/Users/ada/Documents/briefing.md",
        work_block_ids=[WORK_BLOCK_ID],
        quoted_mistakes=[records.QuotedMistake("20261116T093000Z-ada-lovelace-2d3e4f5a", VERSION)],
        text=BRIEFING_TEXT,
    )
    return dataclasses.replace(briefing, **changes)  # type: ignore[arg-type]


def test_an_agent_briefing_is_kept_in_its_own_folder_and_named_by_when_it_was_written() -> None:
    briefing = good_agent_briefing()

    assert briefing.id == "20261116T114510Z-ada-lovelace-6b7c8d9e"
    assert str(records.relative_path_for(briefing)) == "agent-briefings/20261116T114510Z-ada-lovelace-6b7c8d9e.md"


def test_an_agent_briefing_survives_render_and_parse_with_its_text_exactly_as_given() -> None:
    briefing = good_agent_briefing()

    text = records.render_record(briefing)
    parsed = records.parse_agent_briefing(text)

    assert parsed.problems == []
    assert parsed.record == briefing
    assert text.endswith("+++\n\n" + BRIEFING_TEXT)


def test_an_agent_briefing_header_holds_one_quoted_mistake_table_for_each_mistake() -> None:
    second = records.QuotedMistake("20261117T100000Z-ada-lovelace-3e4f5a6b", "f" * 40)
    briefing = good_agent_briefing(quoted_mistakes=(good_agent_briefing().quoted_mistakes[0], second))

    header_text = records.render_record(briefing).split("+++\n")[1]
    header = tomllib.loads(header_text)

    assert header["record_type"] == "agent_briefing"
    assert header["written_to"] == "/Users/ada/Documents/briefing.md"
    assert header["work_block_ids"] == [WORK_BLOCK_ID]
    assert header["quoted_mistake"] == [
        {"mistake_id": "20261116T093000Z-ada-lovelace-2d3e4f5a", "version": VERSION},
        {"mistake_id": "20261117T100000Z-ada-lovelace-3e4f5a6b", "version": "f" * 40},
    ]


def test_an_agent_briefing_may_quote_an_email_address_but_never_a_secret() -> None:
    with_email = good_agent_briefing(text="I forwarded it to grace@example.org by mistake.\n")
    with_secret = good_agent_briefing(text="# Agent briefing\n\nThe key sk-" + "b" * 30 + " was in it.\n")

    assert records.validate_record(with_email, contributor_ids=ROSTER) == []
    problems = records.validate_record(with_secret, contributor_ids=ROSTER)
    assert [problem.field for problem in problems] == ["text"]
    assert "line 3" in problems[0].message
    assert "sk-" not in problems[0].message


def test_an_agent_briefing_refuses_a_relative_destination_a_bad_version_and_a_bad_mistake_id() -> None:
    briefing = good_agent_briefing(
        written_to="briefing.md",
        quoted_mistakes=(records.QuotedMistake("not-an-id", "abc123"),),
    )

    fields = [problem.field for problem in records.validate_record(briefing, contributor_ids=ROSTER)]

    assert fields == ["written_to", "quoted_mistake[0].mistake_id", "quoted_mistake[0].version"]


def test_an_agent_briefing_must_quote_at_least_one_mistake() -> None:
    briefing = good_agent_briefing(quoted_mistakes=())

    fields = [problem.field for problem in records.validate_record(briefing, contributor_ids=ROSTER)]

    assert fields == ["quoted_mistake"]


def test_the_documented_agent_briefing_example_parses_validates_and_is_what_goodall_would_write() -> None:
    example = examples_in_schema_document()["agent_briefing"]
    parsed = records.parse_agent_briefing(example)

    assert parsed.problems == []
    assert parsed.record is not None
    assert records.validate_record(parsed.record, contributor_ids=ROSTER) == []
    assert records.render_record(parsed.record) == example


# ---------------------------------------------------------------------------
# A work block's time limit (goodall-fs9.30)
# ---------------------------------------------------------------------------


def timed_out_work_block() -> records.WorkBlockRecord:
    """A work block with a two-hour limit, extended once, that goodall ended at its deadline."""
    extended_at = MORNING + timedelta(minutes=115)
    return good_work_block(
        ended_at=MORNING + timedelta(hours=4),
        end_state="timed_out",
        time_limit_minutes=120,
        time_limit_extended_at=(extended_at,),
    )


def test_a_timed_out_work_block_with_its_limit_and_extensions_is_written_and_read_back_unchanged() -> None:
    work_block = timed_out_work_block()

    text = records.render_record(work_block)
    parsed = records.parse_work_block_record(text)

    values = json.loads(text)
    assert values["end_state"] == "timed_out"
    assert values["time_limit_minutes"] == 120
    assert values["time_limit_extended_at"] == [(MORNING + timedelta(minutes=115)).strftime("%Y-%m-%dT%H:%M:%SZ")]
    assert parsed.problems == []
    assert parsed.record == work_block
    assert records.validate_record(work_block, contributor_ids=ROSTER, workstreams=WORKSTREAMS) == []


def test_a_work_block_without_a_time_limit_leaves_its_fields_out() -> None:
    values = json.loads(records.render_record(good_work_block()))

    assert "time_limit_minutes" not in values
    assert "time_limit_extended_at" not in values


def test_a_work_block_that_timed_out_without_a_time_limit_is_invalid() -> None:
    work_block = good_work_block(end_state="timed_out")

    assert "time_limit_minutes" in problem_with(work_block, "end_state").message


def test_a_time_limit_of_zero_minutes_is_invalid() -> None:
    work_block = good_work_block(time_limit_minutes=0)

    assert "whole number of minutes" in problem_with(work_block, "time_limit_minutes").message


def test_an_extension_without_a_time_limit_is_invalid() -> None:
    work_block = good_work_block(time_limit_extended_at=(LATER,))

    assert "time_limit_minutes" in problem_with(work_block, "time_limit_extended_at").message


def test_an_extension_before_the_work_block_started_is_invalid() -> None:
    work_block = good_work_block(time_limit_minutes=120, time_limit_extended_at=(MORNING - timedelta(minutes=1),))

    assert "before started_at" in problem_with(work_block, "time_limit_extended_at").message


@pytest.mark.parametrize("minutes", [1441, 5_000_000_000])
def test_a_time_limit_longer_than_a_day_is_invalid(minutes: int) -> None:
    # A huge value would overflow the deadline on the hook path; refused, the marker reads as damaged instead.
    work_block = good_work_block(time_limit_minutes=minutes)

    assert "from 1 to 1440" in problem_with(work_block, "time_limit_minutes").message

"""Outside-in tests for `goodall export scout`, driven through `cli.main`.

Each test builds a pretend eval inside tmp_path: local settings, a record
repo holding work block records, notes and an intervention written before
notes replaced interventions, and a
log directory whose `transcripts/` folder holds hand-written Claude Code
transcripts (synthetic: a real transcript holds a person's private prompts
and is never copied into a test). It then runs `goodall export scout` the way
a researcher would and opens the database with Inspect Scout itself, as an
analyst would, to check what can be found in it.

Most tests need the optional `scout` extra (inspect-ai and inspect-scout) and
skip cleanly when it is not installed. The test that the export explains how
to install the extra hides the packages instead, so it runs either way.
"""

import asyncio
import importlib.util
import io
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from telemetry_account_details import ACCOUNT_DETAILS, write_telemetry_with_account_details
from work_block_machine_facts import MACHINE_FACT_VALUES, give_work_blocks_machine_facts

from goodall.attribution.actor_labels import ACTOR_LABEL_RULES_VERSION
from goodall.attribution.human_actions import RULES_VERSION as HUMAN_ACTION_RULES_VERSION
from goodall.capture import records
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal
from goodall.export.scout_additions import EXPORT_RULES_VERSION

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["engineering", "research"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""

# Claude session ids, in the form Claude Code writes them.
WORKING_SESSION = "11111111-2222-4333-8444-555555555555"
REFUSED_ONLY_SESSION = "22222222-3333-4444-8555-666666666666"
SUPERSEDED_SESSION = "33333333-4444-4555-8666-777777777777"

PROJECT_FOLDER = "-work-example"
MACHINE = records.MachineFacts(
    hostname="example-mac", macos_version="26.1", goodall_version="0.0.1", claude_code_version="2.1.326"
)


def moment(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 11, 16, hour, minute, second, tzinfo=UTC)


def entry(session_id: str, **fields: Any) -> dict[str, Any]:
    """One transcript entry with the fields every Claude Code entry carries."""
    base: dict[str, Any] = {
        "sessionId": session_id,
        "isSidechain": False,
        "cwd": "/work/example",
        "version": "2.1.326",
        "gitBranch": "main",
        "userType": "external",
    }
    base.update(fields)
    return base


def assistant_message(message_id: str, content: list[dict[str, Any]], stop_reason: str) -> dict[str, Any]:
    return {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "model": "example-model",
        "content": content,
        "stop_reason": stop_reason,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


REJECTION_TEXT = (
    "The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, "
    "the new_string was NOT written to the file). STOP what you are doing and wait for the user to tell you how "
    "to proceed."
)


def working_session_entries() -> list[dict[str, Any]]:
    """A Claude session in which the person typed a prompt, approved one tool call and rejected another."""
    session = WORKING_SESSION
    return [
        entry(
            session,
            type="user",
            uuid="u-1",
            parentUuid=None,
            timestamp="2026-11-16T09:31:00.000Z",
            origin={"kind": "human"},
            permissionMode="default",
            message={"role": "user", "content": "Build the example."},
        ),
        entry(
            session,
            type="assistant",
            uuid="a-2",
            parentUuid="u-1",
            timestamp="2026-11-16T09:31:05.000Z",
            message=assistant_message(
                "msg_1",
                [
                    {"type": "text", "text": "Running the example build."},
                    {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "make example"}},
                ],
                "tool_use",
            ),
        ),
        entry(
            session,
            type="user",
            uuid="u-3",
            parentUuid="a-2",
            timestamp="2026-11-16T09:31:09.000Z",
            permissionDecision={"decision": "accept", "source": "user_temporary", "grantScope": "once"},
            toolUseResult={"stdout": "Example build finished.", "stderr": "", "interrupted": False},
            message={
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "Example build finished."}],
            },
        ),
        entry(
            session,
            type="assistant",
            uuid="a-4",
            parentUuid="u-3",
            timestamp="2026-11-16T09:32:00.000Z",
            message=assistant_message(
                "msg_2",
                [{"type": "tool_use", "id": "toolu_2", "name": "Bash", "input": {"command": "rm -f example"}}],
                "tool_use",
            ),
        ),
        entry(
            session,
            type="user",
            uuid="u-5",
            parentUuid="a-4",
            timestamp="2026-11-16T09:32:04.000Z",
            toolUseResult="User rejected tool use",
            message={
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "toolu_2", "content": REJECTION_TEXT, "is_error": True}
                ],
            },
        ),
        entry(
            session,
            type="assistant",
            uuid="a-6",
            parentUuid="u-5",
            timestamp="2026-11-16T09:32:10.000Z",
            message=assistant_message("msg_3", [{"type": "text", "text": "Stopped as asked."}], "end_turn"),
        ),
    ]


def refused_only_session_entries() -> list[dict[str, Any]]:
    """A Claude session whose only prompt the prompt gate refused, which Scout's importer skips."""
    session = REFUSED_ONLY_SESSION
    return [
        {
            "type": "queue-operation",
            "operation": "enqueue",
            "timestamp": "2026-11-16T08:00:00.000Z",
            "sessionId": session,
            "content": "Start the example task.",
        },
        entry(
            session,
            type="system",
            uuid="s-2",
            parentUuid=None,
            timestamp="2026-11-16T08:00:00.200Z",
            subtype="informational",
            level="warning",
            content="UserPromptSubmit operation blocked by hook: [goodall]: No work block is active. Start one first.",
        ),
    ]


def write_jsonl(path: Path, entries: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for one_entry in entries:
        lines.append(json.dumps(one_entry) + "\n")
    path.write_text("".join(lines))


def write_record(record_repo: Path, record: records.Record) -> None:
    path = record_repo / records.relative_path_for(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(records.render_record(record))


@dataclass
class PretendEval:
    """The folders of a pretend eval, and the ids of the records written into it."""

    record_repo: Path
    log_directory: Path
    research_block: str
    engineering_block: str
    note_from_an_intervention: str
    note_outside_work_blocks: str

    @property
    def default_database(self) -> Path:
        return self.log_directory / "exports" / "scout"


@pytest.fixture
def pretend_eval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> PretendEval:
    home_folder = tmp_path / "home"
    config_directory = home_folder / "goodall-config"
    record_repo = home_folder / "evals" / "goodall-pilot-records"
    log_directory = tmp_path / "EvalLogs" / "goodall-pilot"
    for folder in [config_directory, record_repo, log_directory]:
        folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        'record_repo = "~/evals/goodall-pilot-records"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    (record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)

    research_block = records.build_work_block_record(
        "ada-lovelace",
        "research",
        started_at=moment(9, 30),
        machine=MACHINE,
        ended_at=moment(10, 30),
        end_state="clean",
        claude_session_ids=[WORKING_SESSION],
        suffix="0000000a",
    )
    engineering_block = records.build_work_block_record(
        "ada-lovelace",
        "engineering",
        started_at=moment(14, 0),
        machine=MACHINE,
        ended_at=moment(15, 0),
        end_state="clean",
        suffix="0000000b",
    )
    write_record(record_repo, research_block)
    write_record(record_repo, engineering_block)
    write_record(
        record_repo,
        records.build_note(
            "ada-lovelace",
            moment(10, 0),
            moment(10, 0),
            "Chose the example design; I decided.",
            research_block.id,
            "0000000c",
        ),
    )
    write_record(
        record_repo,
        records.build_note(
            "ada-lovelace",
            moment(14, 30),
            moment(14, 30),
            "Wrote the example release notes myself.",
            engineering_block.id,
            "0000000d",
        ),
    )
    # Written by `goodall intervene` before notes replaced interventions (ADR 0029).
    note_from_an_intervention = "20261116T093230Z-ada-lovelace-0000000e"
    (record_repo / "interventions").mkdir()
    (record_repo / "interventions" / f"{note_from_an_intervention}.md").write_text(
        "+++\n"
        "schema_version = 2\n"
        'record_type = "intervention"\n'
        f'id = "{note_from_an_intervention}"\n'
        'contributor_id = "ada-lovelace"\n'
        "occurred_at = 2026-11-16T09:32:30Z\n"
        "written_at = 2026-11-16T09:40:00Z\n"
        f'work_block_id = "{research_block.id}"\n'
        f'claude_session_id = "{WORKING_SESSION}"\n'
        'category = "agent-limitation"\n'
        'decision = "modify"\n'
        "+++\n\n"
        "It tried to delete the example; I told it to keep it.\n"
    )
    note_outside_work_blocks = records.build_note(
        "ada-lovelace",
        occurred_at=moment(18, 0),
        written_at=moment(18, 5),
        body="Fixed the example build machine by hand.",
        suffix="0000000f",
    )
    write_record(record_repo, note_outside_work_blocks)

    transcripts = log_directory / "transcripts" / PROJECT_FOLDER
    write_jsonl(transcripts / f"{WORKING_SESSION}.jsonl", working_session_entries())
    write_jsonl(transcripts / f"{REFUSED_ONLY_SESSION}.jsonl", refused_only_session_entries())
    # An earlier copy kept aside by transcript sync. Importing it would add a
    # session that never happened, so the export must not look here.
    superseded_entries = []
    for one_entry in working_session_entries():
        one_entry["sessionId"] = SUPERSEDED_SESSION
        superseded_entries.append(one_entry)
    superseded = log_directory / "superseded-transcripts" / "20261116T120000Z" / PROJECT_FOLDER
    write_jsonl(superseded / f"{SUPERSEDED_SESSION}.jsonl", superseded_entries)

    return PretendEval(
        record_repo=record_repo,
        log_directory=log_directory,
        research_block=research_block.id,
        engineering_block=engineering_block.id,
        note_from_an_intervention=note_from_an_intervention,
        note_outside_work_blocks=note_outside_work_blocks.id,
    )


@dataclass
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str


def run_goodall(arguments: list[str]) -> GoodallRun:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error, standard_input=io.StringIO())
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner())
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def read_transcripts(database: Path, condition: Any = None) -> dict[str, Any]:
    """Open the database with Scout and return every transcript matching `condition`, by id."""
    from inspect_scout import TranscriptContent, transcripts_from

    async def read_all() -> dict[str, Any]:
        transcripts = transcripts_from(str(database))
        if condition is not None:
            transcripts = transcripts.where(condition)
        found: dict[str, Any] = {}
        async with transcripts.reader() as reader:
            async for info in reader.index():
                found[info.transcript_id] = await reader.read(info, TranscriptContent(messages="all", events="all"))
        return found

    return asyncio.run(read_all())


def events_of_type(transcript: Any, event_type: str) -> list[Any]:
    matching = []
    for event in transcript.events:
        if event.event == event_type:
            matching.append(event)
    return matching


def work_block_transcript_id(work_block_id: str) -> str:
    return f"goodall-work-block-{work_block_id}"


needs_scout = pytest.mark.skipif(
    importlib.util.find_spec("inspect_scout") is None,
    reason="needs the optional scout extra: uv sync --extra scout",
)


@needs_scout
def test_export_makes_a_database_scout_can_filter_by_work_block(pretend_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    from inspect_scout import columns

    in_research_block = read_transcripts(
        pretend_eval.default_database, columns.goodall_work_block_id == pretend_eval.research_block
    )
    assert sorted(in_research_block) == sorted([WORKING_SESSION, work_block_transcript_id(pretend_eval.research_block)])
    in_engineering_block = read_transcripts(
        pretend_eval.default_database, columns.goodall_work_block_id == pretend_eval.engineering_block
    )
    assert sorted(in_engineering_block) == [work_block_transcript_id(pretend_eval.engineering_block)]


@needs_scout
def test_export_can_be_filtered_by_actor_label_and_by_notes(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])
    from inspect_scout import columns

    with_human_entries = read_transcripts(pretend_eval.default_database, columns.goodall_human_entries > 0)
    assert list(with_human_entries) == [WORKING_SESSION]
    working = with_human_entries[WORKING_SESSION]
    assert working.metadata["goodall_ai_entries"] == 3
    assert working.metadata["goodall_actor_label_rules_version"] == ACTOR_LABEL_RULES_VERSION
    assert working.metadata["goodall_human_action_rules_version"] == HUMAN_ACTION_RULES_VERSION

    with_two_notes = read_transcripts(pretend_eval.default_database, columns.goodall_notes == 2)
    assert list(with_two_notes) == [work_block_transcript_id(pretend_eval.research_block)]
    with_notes = read_transcripts(pretend_eval.default_database, columns.goodall_notes > 0)
    assert sorted(with_notes) == sorted(
        [
            work_block_transcript_id(pretend_eval.research_block),
            work_block_transcript_id(pretend_eval.engineering_block),
            "goodall-outside-work-blocks",
        ]
    )


@needs_scout
def test_approvals_and_rejections_become_approval_events_with_the_tool_call(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    working = read_transcripts(pretend_eval.default_database)[WORKING_SESSION]
    approvals = events_of_type(working, "approval")
    decisions = []
    for approval in approvals:
        decisions.append((approval.decision, approval.call.id, approval.call.function, approval.call.arguments))
    assert decisions == [
        ("approve", "toolu_1", "Bash", {"command": "make example"}),
        ("reject", "toolu_2", "Bash", {"command": "rm -f example"}),
    ]
    for approval in approvals:
        assert approval.approver == "human"
        assert approval.metadata["goodall_actor_label"] == "human"
    # Each approval sits just before the tool call it decided, in the same span.
    for approval in approvals:
        position = working.events.index(approval)
        following = working.events[position + 1]
        assert following.event == "tool"
        assert following.id == approval.call.id
        assert approval.span_id == following.span_id


@needs_scout
def test_notes_become_info_events_at_their_moment_not_approvals(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    transcripts = read_transcripts(pretend_eval.default_database)
    research = transcripts[work_block_transcript_id(pretend_eval.research_block)]
    assert events_of_type(research, "approval") == []
    sources = []
    for info in events_of_type(research, "info"):
        sources.append(info.source)
    # In time order: the block started at 09:30, the intervention read as a
    # note happened at 09:32 and the other note is about 10:00.
    assert sources == ["goodall.work_block", "goodall.note", "goodall.note"]
    assert research.metadata["goodall_workstream"] == "research"
    from_an_intervention = events_of_type(research, "info")[1]
    assert from_an_intervention.data["id"] == pretend_eval.note_from_an_intervention
    assert from_an_intervention.data["kept_fields"]["category"] == "agent-limitation"
    assert from_an_intervention.data["kept_fields"]["decision"] == "modify"
    assert from_an_intervention.metadata["goodall_upgraded_from"] == "intervention"
    assert from_an_intervention.metadata["goodall_actor_label"] == "human"

    # A note is tied to a moment, not to an agent session (ADR 0029).
    working = transcripts[WORKING_SESSION]
    for info in events_of_type(working, "info"):
        assert info.source != "goodall.note"


@needs_scout
def test_prompts_refused_by_the_prompt_gate_are_carried_from_goodalls_side(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    transcripts = read_transcripts(pretend_eval.default_database)
    # Scout's importer skips a session whose only prompt was refused.
    assert REFUSED_ONLY_SESSION not in transcripts
    outside = transcripts["goodall-outside-work-blocks"]
    refused = []
    for info in events_of_type(outside, "info"):
        if info.source == "goodall.human_action" and info.data["kind"] == "blocked_prompt":
            refused.append(info.data)
    assert len(refused) == 1
    assert refused[0]["session_id"] == REFUSED_ONLY_SESSION
    assert refused[0]["text"] == "Start the example task."


@needs_scout
def test_superseded_transcripts_are_never_imported(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    transcripts = read_transcripts(pretend_eval.default_database)
    source_ids = set()
    for transcript in transcripts.values():
        source_ids.add(transcript.source_id)
    assert SUPERSEDED_SESSION not in source_ids


@needs_scout
def test_exporting_again_replaces_the_database_with_the_same_result(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])
    first = read_transcripts(pretend_eval.default_database)

    second_run = run_goodall(["export", "scout"])

    assert second_run.exit_code == exit_codes.SUCCESS, second_run.standard_error
    second = read_transcripts(pretend_eval.default_database)
    assert sorted(second) == sorted(first)
    first_uuids = []
    for event in first[WORKING_SESSION].events:
        if event.event in ("approval", "info"):
            first_uuids.append(event.uuid)
    second_uuids = []
    for event in second[WORKING_SESSION].events:
        if event.event in ("approval", "info"):
            second_uuids.append(event.uuid)
    assert first_uuids == second_uuids


@needs_scout
def test_export_json_has_a_stable_shape(pretend_eval: PretendEval, tmp_path: Path) -> None:
    database = tmp_path / "analysis" / "scout-db"

    run = run_goodall(["export", "scout", "--output", str(database), "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = json.loads(run.standard_output)
    assert sorted(document) == [
        "analysis_layers",
        "analysis_layers_skipped",
        "database",
        "events_added",
        "evidence",
        "exported",
        "failures",
        "records",
        "redaction",
        "rules_versions",
        "transcripts",
        "versions",
        "warnings",
    ]
    assert document["exported"] is True
    assert document["database"] == str(database)
    assert document["transcripts"] == {"claude_code": 1, "work_blocks": 2, "outside_work_blocks": 1}
    assert document["records"] == {"work_blocks": 2, "notes": 4}
    assert document["events_added"]["approval"] == 2
    assert document["rules_versions"] == {
        "actor_labels": ACTOR_LABEL_RULES_VERSION,
        "human_actions": HUMAN_ACTION_RULES_VERSION,
        "export": EXPORT_RULES_VERSION,
    }
    assert document["analysis_layers"] == []
    assert document["analysis_layers_skipped"] == []
    assert document["redaction"] is None
    assert document["warnings"] == []
    assert document["failures"] == []
    assert sorted(read_transcripts(database)) == sorted(
        [
            WORKING_SESSION,
            work_block_transcript_id(pretend_eval.research_block),
            work_block_transcript_id(pretend_eval.engineering_block),
            "goodall-outside-work-blocks",
        ]
    )


@needs_scout
def test_export_says_where_the_database_is_and_how_to_open_it(pretend_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS
    assert str(pretend_eval.default_database) in run.standard_output
    assert f"scout view -T {pretend_eval.default_database}" in run.standard_output


@needs_scout
def test_export_refuses_to_replace_a_folder_it_did_not_make(pretend_eval: PretendEval, tmp_path: Path) -> None:
    someone_elses = tmp_path / "notes"
    someone_elses.mkdir()
    (someone_elses / "keep-me.txt").write_text("Not goodall's.\n")

    run = run_goodall(["export", "scout", "--output", str(someone_elses), "--json"])

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    assert document["exported"] is False
    assert document["failures"][0]["kind"] == "export_folder_not_goodalls"
    assert sorted(path.name for path in someone_elses.iterdir()) == ["keep-me.txt"]


def test_export_refuses_to_write_inside_the_raw_transcripts(pretend_eval: PretendEval) -> None:
    inside = pretend_eval.log_directory / "transcripts" / "scout"

    run = run_goodall(["export", "scout", "--output", str(inside), "--json"])

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    assert document["failures"][0]["kind"] == "export_folder_inside_raw_records"
    assert not inside.exists()


@pytest.mark.parametrize(
    "folder_inside_log_directory",
    [
        "claude-config",
        "superseded-claude-config",
        "codex",
        "superseded-codex",
        "gemini",
        "activitywatch",
        "goodall-started-session-copies",
        "timeline",
        "a-folder-goodall-adds-later",
    ],
)
def test_export_refuses_every_folder_of_the_log_directory_but_exports(
    pretend_eval: PretendEval, folder_inside_log_directory: str
) -> None:
    inside = pretend_eval.log_directory / folder_inside_log_directory / "scout"

    run = run_goodall(["export", "scout", "--output", str(inside), "--json"])

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    assert document["failures"][0]["kind"] == "export_folder_inside_raw_records"
    assert folder_inside_log_directory in document["failures"][0]["what_happened"]
    assert not inside.exists()


def test_export_refuses_the_log_directory_itself(pretend_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout", "--output", str(pretend_eval.log_directory), "--json"])

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    assert document["failures"][0]["kind"] == "export_folder_inside_raw_records"


def test_export_without_the_scout_extra_says_how_to_install_it(
    pretend_eval: PretendEval, monkeypatch: pytest.MonkeyPatch
) -> None:
    # None in sys.modules makes `import inspect_scout` fail as if the package
    # were not installed, whether or not it is.
    monkeypatch.setitem(sys.modules, "inspect_scout", None)
    monkeypatch.setitem(sys.modules, "inspect_ai", None)
    monkeypatch.delitem(sys.modules, "goodall.export.scout_database", raising=False)

    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    assert document["exported"] is False
    failure = document["failures"][0]
    assert failure["kind"] == "scout_extra_missing"
    assert "uv sync --extra scout" in failure["commands_to_try"]
    assert not pretend_eval.default_database.exists()


@needs_scout
def test_scouts_own_validator_accepts_the_exported_database(pretend_eval: PretendEval) -> None:
    run_goodall(["export", "scout"])

    # Scout's command-line tool, run as a person would, beside this Python.
    scout = Path(sys.executable).parent / "scout"
    completed = subprocess.run(
        [str(scout), "db", "validate", str(pretend_eval.default_database)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
    assert "Schema validation passed." in completed.stdout


@needs_scout
def test_a_notes_prose_appears_nowhere_in_the_export(pretend_eval: PretendEval) -> None:
    # ADR 0031: a note's prose may hold an email address, and until the
    # redaction policy exists no export carries a note's prose. The event
    # keeps when the note was written, its moment and its work block, so an
    # analyst still sees that a note was written and when.
    prose = "Asked grace.hopper@example.com about the unusual zebra pricing."
    note = records.build_note(
        "ada-lovelace", moment(10, 10), moment(10, 12), prose, pretend_eval.research_block, "00000010"
    )
    write_record(pretend_eval.record_repo, note)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = ""
    for transcript in read_transcripts(pretend_eval.default_database).values():
        everything += transcript.model_dump_json()
    for written in pretend_eval.default_database.rglob("*"):
        if written.is_file():
            everything += written.read_bytes().decode("utf-8", errors="replace")
    for piece in ["grace.hopper", "example.com", "zebra", "Chose the example design"]:
        assert piece not in everything
    research = read_transcripts(pretend_eval.default_database)[work_block_transcript_id(pretend_eval.research_block)]
    [event] = [info for info in events_of_type(research, "info") if info.data.get("id") == note.id]
    assert event.source == "goodall.note"
    assert event.timestamp == moment(10, 10)
    assert "body" not in event.data
    assert event.data["work_block_id"] == pretend_eval.research_block
    assert event.data["occurred_at"] == "2026-11-16T10:10:00Z"
    assert event.data["written_at"] == "2026-11-16T10:12:00Z"
    assert event.metadata["goodall_note_prose"] == "left_out"


@needs_scout
def test_a_session_goodall_started_leaves_no_trace_in_the_export_or_the_timeline(pretend_eval: PretendEval) -> None:
    # goodall-2zn, ADRs 0031 and 0038: a session goodall starts is sent the
    # person's notes, so its prompt holds a note's prose. Its copy is kept in
    # goodall-started-session-copies/, apart from transcripts/, and no
    # export and no timeline reads that folder.
    prose = "Asked grace.hopper@example.com about the unusual zebra pricing."
    goodall_started_session = "44444444-5555-4666-8777-888888888888"
    copy = (
        pretend_eval.log_directory
        / "goodall-started-session-copies"
        / "transcripts"
        / PROJECT_FOLDER
        / f"{goodall_started_session}.jsonl"
    )
    write_jsonl(
        copy,
        [
            entry(
                goodall_started_session,
                type="user",
                uuid="g-1",
                parentUuid=None,
                timestamp="2026-11-16T10:05:00.000Z",
                message={"role": "user", "content": f"Summarize this work block. A note says: {prose}"},
            ),
            entry(
                goodall_started_session,
                type="assistant",
                uuid="g-2",
                parentUuid="g-1",
                timestamp="2026-11-16T10:05:30.000Z",
                message=assistant_message("msg-g", [{"type": "text", "text": f"The note: {prose}"}], "end_turn"),
            ),
        ],
    )

    export_run = run_goodall(["export", "scout"])
    timeline_run = run_goodall(["timeline", pretend_eval.research_block, "--all", "--pointers", "--rebuild", "--json"])

    assert export_run.exit_code == exit_codes.SUCCESS, export_run.standard_error
    assert timeline_run.exit_code == exit_codes.SUCCESS, timeline_run.standard_error
    everything = everything_in(pretend_eval.default_database)
    for transcript in read_transcripts(pretend_eval.default_database).values():
        everything += transcript.model_dump_json()
    everything += everything_in(pretend_eval.log_directory / "timeline")
    everything += timeline_run.standard_output + export_run.standard_output
    for piece in ["grace.hopper", "example.com", "zebra", goodall_started_session, "goodall-started-session-copies"]:
        assert piece not in everything
    assert WORKING_SESSION in timeline_run.standard_output


@needs_scout
def test_telemetrys_account_details_appear_nowhere_in_the_export(pretend_eval: PretendEval) -> None:
    # goodall-wa0b: Claude Code's telemetry carries the person's email
    # address and account and organization ids on every record. The raw
    # files keep them (invariant 2); no export may carry them.
    telemetry_directory = write_telemetry_with_account_details(
        pretend_eval.log_directory, pretend_eval.research_block, WORKING_SESSION
    )
    telemetry_before = everything_in(telemetry_directory)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = everything_in(pretend_eval.default_database)
    for transcript in read_transcripts(pretend_eval.default_database).values():
        everything += transcript.model_dump_json()
    for value in ACCOUNT_DETAILS:
        assert value not in everything
        assert value not in run.standard_output + run.standard_error
    assert everything_in(telemetry_directory) == telemetry_before


@needs_scout
def test_a_work_blocks_machine_facts_appear_nowhere_in_the_export_redacted_or_not(pretend_eval: PretendEval) -> None:
    # goodall-5rj.5: the owner decided on 2026-11-17 that a work block's
    # hostname never leaves before release. The record repo keeps it; no
    # export may carry it, nor the record's other machine facts.
    assert give_work_blocks_machine_facts(pretend_eval.record_repo) == 2

    plain = run_goodall(["export", "scout"])
    redacted = run_goodall(["export", "scout", "--redact"])

    assert plain.exit_code == exit_codes.SUCCESS, plain.standard_error
    assert redacted.exit_code == exit_codes.SUCCESS, redacted.standard_error
    everything = ""
    for database in (pretend_eval.default_database, pretend_eval.log_directory / "exports" / "scout-redacted"):
        transcripts = read_transcripts(database)
        # Each work block was read: it is a transcript of its own.
        assert work_block_transcript_id(pretend_eval.research_block) in transcripts
        everything += everything_in(database)
        for transcript in transcripts.values():
            everything += transcript.model_dump_json()
    for run in (plain, redacted):
        everything += run.standard_output + run.standard_error
    for value in MACHINE_FACT_VALUES:
        assert value not in everything


def everything_in(folder: Path) -> str:
    """Every file under `folder`, as one text."""
    texts = []
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            texts.append(path.read_bytes().decode("utf-8", errors="replace"))
    return "\n".join(texts)


# A second project folder Claude Code kept the working session under too,
# as it sometimes does when a session's working folder moves. It sorts after
# PROJECT_FOLDER, so PROJECT_FOLDER's copy is the first by path.
MOVED_PROJECT_FOLDER = "-work-example-moved"


def write_session_in_two_project_folders(
    log_directory: Path, first_entries: list[dict[str, Any]], second_entries: list[dict[str, Any]]
) -> tuple[Path, Path]:
    """Keep the working session under two project folders; return the files, first by path first.

    The second file is made the newer, as the copy Claude Code went on
    writing would be, so that an export choosing by time would choose it.
    """
    transcripts = log_directory / "transcripts"
    first = transcripts / PROJECT_FOLDER / f"{WORKING_SESSION}.jsonl"
    second = transcripts / MOVED_PROJECT_FOLDER / f"{WORKING_SESSION}.jsonl"
    write_jsonl(first, first_entries)
    write_jsonl(second, second_entries)
    os.utime(first, (1_800_000_000, 1_800_000_000))
    os.utime(second, (1_800_000_100, 1_800_000_100))
    return first, second


def claude_code_transcripts(database: Path) -> dict[str, Any]:
    from inspect_scout import columns

    return read_transcripts(database, columns.goodall_transcript_kind == "claude_code")


@needs_scout
def test_a_session_kept_whole_in_two_project_folders_is_exported_once_from_the_first_by_path(
    pretend_eval: PretendEval,
) -> None:
    first, second = write_session_in_two_project_folders(
        pretend_eval.log_directory, working_session_entries(), working_session_entries()
    )
    raw_before = {first: first.read_bytes(), second: second.read_bytes()}

    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = json.loads(run.standard_output)
    assert document["transcripts"]["claude_code"] == 1
    assert document["events_added"]["approval"] == 2
    transcripts = claude_code_transcripts(pretend_eval.default_database)
    assert list(transcripts) == [WORKING_SESSION]
    working = transcripts[WORKING_SESSION]
    assert working.source_uri.startswith(f"file://{first}")
    assert len(events_of_type(working, "approval")) == 2
    assert working.metadata["goodall_human_actions"] == 3
    assert working.metadata["goodall_ai_entries"] == 3
    # The export is derived: the raw copies it read are left as they were.
    assert {first: first.read_bytes(), second: second.read_bytes()} == raw_before


@needs_scout
def test_a_partial_copy_of_a_session_gives_only_the_entries_the_first_file_lacks(
    pretend_eval: PretendEval,
) -> None:
    # The first file by path stops after the approved tool call; the moved
    # copy holds the whole session, so only its last three entries are new.
    first, second = write_session_in_two_project_folders(
        pretend_eval.log_directory, working_session_entries()[:3], working_session_entries()
    )
    raw_before = {first: first.read_bytes(), second: second.read_bytes()}

    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = json.loads(run.standard_output)
    copy_id = f"{WORKING_SESSION}-in-{MOVED_PROJECT_FOLDER}"
    transcripts = claude_code_transcripts(pretend_eval.default_database)
    assert sorted(transcripts) == sorted([WORKING_SESSION, copy_id])
    assert document["transcripts"]["claude_code"] == 2
    assert transcripts[WORKING_SESSION].source_uri.startswith(f"file://{first}")
    assert transcripts[copy_id].source_uri.startswith(f"file://{second}")

    # Every entry is in the export once: the first file's three, and the
    # copy's other three, which hold the rejected tool call.
    message_ids = []
    for transcript in transcripts.values():
        for message in transcript.messages:
            message_ids.append(message.text)
    assert sorted(message_ids) == sorted(set(message_ids))
    decisions = []
    for transcript_id in [WORKING_SESSION, copy_id]:
        for approval in events_of_type(transcripts[transcript_id], "approval"):
            decisions.append((transcript_id, approval.decision, approval.call.id))
    assert decisions == [(WORKING_SESSION, "approve", "toolu_1"), (copy_id, "reject", "toolu_2")]
    assert document["events_added"]["approval"] == 2

    # goodall's metadata describes the whole session, counted once.
    for transcript in transcripts.values():
        assert transcript.metadata["goodall_claude_session_id"] == WORKING_SESSION
        assert transcript.metadata["goodall_human_actions"] == 3
        assert transcript.metadata["goodall_ai_entries"] == 3
        assert transcript.metadata["goodall_human_entries"] == 3
    assert {first: first.read_bytes(), second: second.read_bytes()} == raw_before


@needs_scout
def test_the_folder_scouts_importer_reads_is_never_beside_the_export(
    pretend_eval: PretendEval, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A copy of a transcript with lines left out holds transcript text.
    # Written in the folder the person chose for the export (the database is
    # built in a folder beside it, then renamed), it would be left there by a
    # process killed before it could delete it, ready to be shared with it.
    from goodall.export import scout_database

    write_session_in_two_project_folders(
        pretend_eval.log_directory, working_session_entries()[:3], working_session_entries()
    )
    folders_read: list[Path] = []
    scouts_importer = scout_database.claude_code  # type: ignore[attr-defined]

    def recording_importer(path: str) -> Any:
        folders_read.append(Path(path))
        return scouts_importer(path=path)

    monkeypatch.setattr(scout_database, "claude_code", recording_importer)

    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert len(folders_read) == 1
    folder_holding_the_export = pretend_eval.default_database.parent.resolve()
    assert not folders_read[0].resolve().is_relative_to(folder_holding_the_export)
    assert not folders_read[0].exists()


# ---------------------------------------------------------------------------
# Analysis layers carried by the export (goodall-acp.10.6)
# ---------------------------------------------------------------------------

# The metadata a factual layer's database holds about itself, as `goodall
# analyze` writes it (docs/analysis/analysis-layers.md). Written by hand here,
# because a test of export/ may not lean on analysis/ (AGENTS.md invariant 8).
FACTUAL_LAYER_METADATA = {
    "layer": "document_fidelity",
    "kind": "factual",
    "rules_version": "3",
    "built_at": "2026-11-16T12:00:00.000000Z",
    "goodall_version": "0.0.1",
    "timeline_schema_version": "5",
    "timeline_rules_version": "9",
    "actor_label_rules_version": "2",
    "human_action_rules_version": "4",
    "activitywatch_rules_version": "1",
}


def write_layer_database(
    database_file: Path, metadata: dict[str, str], addressed_paths: list[str], unaddressed_rows: int
) -> None:
    """Write a layer database: its metadata, one table of rows with event addresses, and one table without."""
    import sqlite3

    database_file.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_file)
    try:
        with connection:
            connection.execute("CREATE TABLE metadata (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, value TEXT)")
            for key, value in metadata.items():
                connection.execute("INSERT INTO metadata (key, value) VALUES (?, ?)", (key, value))
            connection.execute(
                "CREATE TABLE delegated_edits (id INTEGER PRIMARY KEY, kept_in TEXT NOT NULL, path TEXT NOT NULL, "
                "position INTEGER NOT NULL, content_block INTEGER, kind TEXT NOT NULL, prompt_path TEXT)"
            )
            for position, path in enumerate(addressed_paths):
                connection.execute(
                    "INSERT INTO delegated_edits (kept_in, path, position, content_block, kind, prompt_path) "
                    "VALUES ('log_directory', ?, ?, 0, 'tool_call', ?)",
                    (path, position, path),
                )
            connection.execute("CREATE TABLE sufficiency (id INTEGER PRIMARY KEY, name TEXT, value INTEGER)")
            for row_number in range(unaddressed_rows):
                connection.execute("INSERT INTO sufficiency (name, value) VALUES (?, 1)", (f"count_{row_number}",))
    finally:
        connection.close()


def working_session_raw_path() -> str:
    return f"transcripts/{PROJECT_FOLDER}/{WORKING_SESSION}.jsonl"


def add_layers(log_directory: Path) -> None:
    """A built factual layer with two rows in the working session, and a judgmental layer's run beside it."""
    analyses = log_directory / "analyses"
    write_layer_database(
        analyses / "document_fidelity" / "document_fidelity.sqlite3",
        FACTUAL_LAYER_METADATA,
        [working_session_raw_path(), working_session_raw_path(), "transcripts/-elsewhere/gone.jsonl"],
        unaddressed_rows=2,
    )
    judgmental_metadata = dict(FACTUAL_LAYER_METADATA)
    judgmental_metadata.update(
        {"layer": "prompt_judgments", "kind": "judgmental", "document_fidelity_rules_version": "3"}
    )
    write_layer_database(
        analyses / "prompt_judgments" / "20261116T104000.000000Z" / "prompt_judgments.sqlite3",
        judgmental_metadata,
        [working_session_raw_path()],
        unaddressed_rows=0,
    )


@needs_scout
def test_export_stamps_the_factual_layers_it_carries_and_counts_their_rows_per_transcript(
    pretend_eval: PretendEval,
) -> None:
    add_layers(pretend_eval.log_directory)

    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    marker = json.loads((pretend_eval.default_database / "goodall-export.json").read_text())
    assert marker["analysis_layers"] == [
        {
            "layer": "document_fidelity",
            "kind": "factual",
            "rules_version": "3",
            "built_at": "2026-11-16T12:00:00.000000Z",
            "versions": {
                "goodall_version": "0.0.1",
                "timeline_schema_version": "5",
                "timeline_rules_version": "9",
                "actor_label_rules_version": "2",
                "human_action_rules_version": "4",
                "activitywatch_rules_version": "1",
            },
        }
    ]
    document = json.loads(run.standard_output)
    assert [layer["layer"] for layer in document["analysis_layers"]] == ["document_fidelity"]
    assert document["analysis_layers_skipped"] == [{"layer": "prompt_judgments", "reason": "judgmental"}]

    transcripts = read_transcripts(pretend_eval.default_database)
    assert transcripts[WORKING_SESSION].metadata["document_fidelity_delegated_edits_count"] == 2
    assert "document_fidelity_sufficiency_count" not in transcripts[WORKING_SESSION].metadata
    assert not any(key.startswith("prompt_judgments") for key in transcripts[WORKING_SESSION].metadata)


@needs_scout
def test_redacted_export_still_carries_the_layer_stamp_and_counts(pretend_eval: PretendEval) -> None:
    add_layers(pretend_eval.log_directory)

    run = run_goodall(["export", "scout", "--redact", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    redacted = pretend_eval.log_directory / "exports" / "scout-redacted"
    marker = json.loads((redacted / "goodall-export.json").read_text())
    assert [layer["layer"] for layer in marker["analysis_layers"]] == ["document_fidelity"]
    transcripts = read_transcripts(redacted)
    assert transcripts[WORKING_SESSION].metadata["document_fidelity_delegated_edits_count"] == 2


@needs_scout
def test_export_without_built_layers_stamps_none_and_adds_no_counts(pretend_eval: PretendEval) -> None:
    run = run_goodall(["export", "scout", "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    marker = json.loads((pretend_eval.default_database / "goodall-export.json").read_text())
    assert marker["analysis_layers"] == []
    transcripts = read_transcripts(pretend_eval.default_database)
    assert not any(key.startswith("document_fidelity") for key in transcripts[WORKING_SESSION].metadata)


@needs_scout
def test_export_text_names_the_layers_carried_and_the_ones_left_out(pretend_eval: PretendEval) -> None:
    add_layers(pretend_eval.log_directory)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert "document_fidelity" in run.standard_output
    assert "prompt_judgments" in run.standard_output
    assert "judgmental" in run.standard_output


@needs_scout
def test_no_part_of_an_agent_briefing_record_reaches_the_scout_export(pretend_eval: PretendEval) -> None:
    # ADR 0039 keeps a marked mistake's prose out of every export until
    # redaction admits it, and a briefing quotes it word for word; its
    # written_to is a full local path, which may hold the account's name.
    written_at = moment(10, 10)
    briefing_id = records.make_record_id(written_at, "ada-lovelace")
    mistake_id = "20261116T094000Z-ada-lovelace-2d3e4f5a"
    version = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    briefing = records.build_agent_briefing(
        briefing_id,
        "ada-lovelace",
        written_at,
        "/Users/synthetic-account-name/Documents/agent-briefing.md",
        [pretend_eval.research_block],
        [records.QuotedMistake(mistake_id, version)],
        "# SYNTHETIC-BRIEFING\n\nSYNTHETIC-MISTAKE-PROSE ada.synthetic@example.org deleted the wrong folder.\n",
    )
    write_record(pretend_eval.record_repo, briefing)

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    everything = run.standard_output + run.standard_error
    for transcript in read_transcripts(pretend_eval.default_database).values():
        everything += transcript.model_dump_json()
    for written in pretend_eval.default_database.rglob("*"):
        if written.is_file():
            everything += written.read_bytes().decode("utf-8", errors="replace")
    for private_value in [
        "SYNTHETIC-BRIEFING",
        "SYNTHETIC-MISTAKE-PROSE",
        "ada.synthetic@example.org",
        "synthetic-account-name",
        "agent-briefing.md",
        briefing_id,
        mistake_id,
        version,
    ]:
        assert private_value not in everything


@needs_scout
def test_a_transcript_line_nested_too_deep_to_read_does_not_stop_the_export(pretend_eval: PretendEval) -> None:
    # Python's JSON reader raises RecursionError, not a JSONDecodeError, on a line nested this deep,
    # and inspect_scout 0.6.2's claude_code importer stops on it (goodall-atkb), so goodall leaves
    # the line out of the folder the importer reads (goodall-94m5).
    # Python 3.14 reads deeper than 3.12 does, so the line is as deep as
    # tests/attribution/nested_too_deep.py's, which says why (goodall-dhq7).
    transcript = pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER / f"{WORKING_SESSION}.jsonl"
    raw_before = transcript.read_bytes()
    with transcript.open("a") as transcript_file:
        transcript_file.write("[" * 1_000_000 + "]" * 1_000_000 + "\n")
    raw_with_the_line = transcript.read_bytes()

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert WORKING_SESSION in read_transcripts(pretend_eval.default_database)
    assert raw_with_the_line.startswith(raw_before)
    assert transcript.read_bytes() == raw_with_the_line


@needs_scout
def test_a_transcript_line_that_is_not_an_object_does_not_stop_the_export(pretend_eval: PretendEval) -> None:
    # inspect_scout 0.6.2's claude_code importer raises AttributeError on a line like this one among a
    # transcript's first ten (goodall-atkb), so goodall leaves it out of what the importer reads.
    transcript = pretend_eval.log_directory / "transcripts" / PROJECT_FOLDER / f"{WORKING_SESSION}.jsonl"
    raw_lines = transcript.read_bytes().splitlines(keepends=True)
    transcript.write_bytes(raw_lines[0] + b"[1]\n" + b"".join(raw_lines[1:]))
    raw_with_the_line = transcript.read_bytes()

    run = run_goodall(["export", "scout"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert WORKING_SESSION in read_transcripts(pretend_eval.default_database)
    assert transcript.read_bytes() == raw_with_the_line

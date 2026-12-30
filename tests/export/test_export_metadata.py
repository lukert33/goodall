"""Tests of `goodall export metadata`: a shareable copy of a timeline that holds no text anyone wrote.

They drive goodall the way a person would, through `cli.main`, on two kinds
of timeline:

- a preview, built straight from Claude Code's projects folder, here the
  synthetic history in tests/claude_code_history.py (with HOME and
  CLAUDE_CONFIG_DIR pointed inside `tmp_path`, so the real home folder is
  never in reach), and the real runner, because which repository a session
  worked in is asked of real git;
- an eval's timeline, after `goodall start` and `goodall stop` with the
  fake runner.

Every word in every transcript is made up. The export must hold none of it,
nor any path, project folder name, session id or work block id, and must
never say "anonymous" (docs/export/metadata-export.md).
"""

import io
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath

import pytest
from telemetry_account_details import ACCOUNT_DETAILS, write_telemetry_with_account_details
from work_block_machine_facts import MACHINE_FACT_VALUES, give_work_blocks_machine_facts

from antigravity_history import (
    CONVERSATION,
    MADE_UP_CONTENT,
    OTHER_CONVERSATION,
    write_antigravity_conversation,
)
from claude_code_history import SyntheticHistory, encoded_project_folder_name, set_up_goodall, write_synthetic_history
from goodall.attribution.timeline import VERSIONS
from goodall.capture import records
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.runner import RealRunner
from goodall.core.terminal import Terminal
from goodall.export import notes_and_mistakes
from goodall.export.metadata_export import (
    METADATA_EXPORT_RULES_VERSION,
    MetadataExportRequest,
    run_export_metadata,
    session_transcript_of,
)
from goodall.export.redaction import Redactor

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
SINCE = "2026-11-28"

# Made-up texts the synthetic history holds in prompts, replies, tool inputs and tool output.
TEXTS_IN_THE_HISTORY = (
    "Please add a greeting function to the example module.",
    "I added the greeting function.",
    "Write a long example essay.",
    "config.yml",
    "Survey the example folder.",
    "./example.txt",
    "An example message from another session.",
    "example-skill",
    "example-peer",
)

# Words an export never says (docs/export/metadata-export.md).
WORDS_NEVER_SAID = ("anonymous", "you worked")


@dataclass(frozen=True)
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str


def run_goodall(arguments: list[str], runner: FakeRunner | RealRunner, now: datetime = NOW) -> GoodallRun:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def everything_written_in(folder: Path) -> str:
    """Every file under `folder`, as one text."""
    texts = []
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            texts.append(path.read_bytes().decode("utf-8", errors="replace"))
    return "\n".join(texts)


def exported_timeline(folder: Path) -> dict[str, object]:
    document: dict[str, object] = json.loads((folder / "timeline.json").read_text())
    return document


def entries_of(document: dict[str, object]) -> list[dict[str, object]]:
    entries = document["entries"]
    assert isinstance(entries, list)
    return entries


# ---------------------------------------------------------------------------
# A preview, from Claude Code's projects folder


@pytest.fixture
def history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticHistory:
    written = write_synthetic_history(tmp_path / "home")
    monkeypatch.setenv("HOME", str(written.home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(written.claude_config_folder))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    return written


def private_values_of(history: SyntheticHistory) -> list[str]:
    """Everything in the history that is not a time or a word from a fixed list, and must not be exported."""
    values = [*TEXTS_IN_THE_HISTORY, str(history.home), "example-app", "example-library", "notes"]
    for session in history.sessions.values():
        values.append(session.id)
        values.append(encoded_project_folder_name(session.cwd))
    return values


def test_a_preview_export_holds_only_the_repository_asked_for_and_no_text_anyone_wrote(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"
    repository = history.sessions["main_checkout"].cwd

    run = run_goodall(
        ["export", "metadata", "--since", SINCE, "--repo", str(repository), "--output", str(output)], RealRunner()
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert sorted(path.name for path in output.iterdir()) == ["README.md", "goodall-export.json", "timeline.json"]
    written = everything_written_in(output)
    for value in private_values_of(history):
        assert value not in written
    for words in WORDS_NEVER_SAID:
        assert words not in written.lower()
        assert words not in (run.standard_output + run.standard_error).lower()
    for text in TEXTS_IN_THE_HISTORY:
        assert text not in run.standard_output + run.standard_error

    document = exported_timeline(output)
    assert document["made_from"] == "preview"
    # The main checkout and its three worktrees, the removed one included, are one repository.
    assert document["projects"] == [{"id": "project-1"}]
    sessions = document["sessions"]
    assert isinstance(sessions, list)
    assert [session["id"] for session in sessions] == ["session-1", "session-2", "session-3", "session-4"]
    for session in sessions:
        assert session["project"] == "project-1"
    assert document["work_blocks"] == []
    entries = entries_of(document)
    assert entries
    for entry in entries:
        assert entry["project"] == "project-1"
        assert entry["source"] == "claude"
        assert entry["work_block"] is None


def test_a_preview_export_numbers_projects_and_sessions_by_first_activity_and_keeps_only_listed_values(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"

    run = run_goodall(["export", "metadata", "--since", SINCE, "--output", str(output)], RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    # example-app first (30 November), example-library on 2 December; the
    # folder that is not a repository is in no project.
    assert document["projects"] == [{"id": "project-1"}, {"id": "project-2"}]
    sessions = document["sessions"]
    assert isinstance(sessions, list)
    projects_of_sessions = [session["project"] for session in sessions]
    assert projects_of_sessions.count("project-2") == 1
    assert projects_of_sessions.count(None) == 1
    first_seen: list[object] = []
    for entry in entries_of(document):
        if entry["session"] not in first_seen:
            first_seen.append(entry["session"])
    assert first_seen == [session["id"] for session in sessions]

    expected_keys = {
        "started_at",
        "duration_seconds",
        "actor",
        "kind",
        "category",
        "tool",
        "application",
        "outcome",
        "in_subagent",
        "source",
        "source_application",
        "session",
        "project",
        "work_block",
    }
    subagent_entries = 0
    for entry in entries_of(document):
        assert set(entry) == expected_keys
        started_at = entry["started_at"]
        assert isinstance(started_at, str)
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z", started_at)
        if entry["in_subagent"]:
            subagent_entries += 1
    assert subagent_entries > 0


def test_a_preview_export_says_every_rule_version_and_what_it_holds(history: SyntheticHistory, tmp_path: Path) -> None:
    output = tmp_path / "shared"

    run = run_goodall(["export", "metadata", "--since", SINCE, "--output", str(output), "--json"], RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    rule_versions = document["rule_versions"]
    assert isinstance(rule_versions, dict)
    for name, version in VERSIONS.items():
        assert rule_versions[name] == version
    assert rule_versions["metadata_export_rules_version"] == METADATA_EXPORT_RULES_VERSION
    assert isinstance(document["goodall_version"], str)
    readme = " ".join((output / "README.md").read_text().split())
    assert "no text you or your agents wrote" in readme.lower()
    assert "working habits" in readme

    reported = json.loads(run.standard_output)
    assert set(reported) == {
        "exported",
        "folder",
        "made_from",
        "counts",
        "rule_versions",
        "evidence",
        "term_list",
        "warnings",
        "failures",
    }
    assert reported["exported"] is True
    # No words leave this export, so they passed no term list.
    assert reported["term_list"] is None
    assert reported["folder"] == str(output)
    assert reported["counts"]["entries"] == len(entries_of(document))


def test_a_preview_export_needs_a_folder_to_write_in(history: SyntheticHistory) -> None:
    run = run_goodall(["export", "metadata", "--since", SINCE], RealRunner())

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert "--output" in run.standard_error


def test_a_since_that_is_not_a_date_is_a_usage_error(history: SyntheticHistory, tmp_path: Path) -> None:
    run = run_goodall(["export", "metadata", "--since", "last week", "--output", str(tmp_path / "x")], RealRunner())

    assert run.exit_code == exit_codes.USAGE_ERROR


def test_a_since_after_the_until_exports_nothing_and_is_a_usage_error(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "export"
    run = run_goodall(
        ["export", "metadata", "--since", "2026-12-05", "--until", "2026-12-01", "--output", str(output)],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert "--since 2026-12-05 is after --until 2026-12-01" in " ".join(run.standard_error.split())
    assert not output.exists()


def test_an_export_replaces_its_own_folder_and_refuses_one_goodall_did_not_make(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"
    arguments = ["export", "metadata", "--since", SINCE, "--output", str(output)]
    assert run_goodall(arguments, RealRunner()).exit_code == exit_codes.SUCCESS
    assert run_goodall(arguments, RealRunner()).exit_code == exit_codes.SUCCESS

    someone_elses = tmp_path / "someone-elses"
    someone_elses.mkdir()
    (someone_elses / "thesis.txt").write_text("not goodall's")
    refused = run_goodall(["export", "metadata", "--since", SINCE, "--output", str(someone_elses)], RealRunner())

    assert refused.exit_code == exit_codes.ERROR
    assert (someone_elses / "thesis.txt").read_text() == "not goodall's"
    assert sorted(path.name for path in someone_elses.iterdir()) == ["thesis.txt"]


def test_a_preview_export_is_never_written_inside_claude_codes_projects_folder(history: SyntheticHistory) -> None:
    inside = history.projects_folder / "shared"

    run = run_goodall(["export", "metadata", "--since", SINCE, "--output", str(inside)], RealRunner())

    assert run.exit_code == exit_codes.ERROR
    assert not inside.exists()


def test_a_repository_with_no_session_since_the_date_exports_nothing_and_says_so(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    output = tmp_path / "shared"
    repository = history.sessions["main_checkout"].cwd

    run = run_goodall(
        ["export", "metadata", "--since", "2026-12-07", "--repo", str(repository), "--output", str(output)],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.ERROR
    assert not output.exists()
    assert "--since" in run.standard_error
    for words in WORDS_NEVER_SAID:
        assert words not in (run.standard_output + run.standard_error).lower()


# ---------------------------------------------------------------------------
# An eval's timeline

BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)
PROMPT_TEXT = "SYNTHETIC-PROMPT find me a short domain name"
REPLY_TEXT = "SYNTHETIC-REPLY here are three names"
SESSION_ID = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"


def git(working_directory: Path, *arguments: str) -> None:
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    subprocess.run(["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True)


@dataclass(frozen=True)
class EvalAccount:
    record_repo: Path
    log_directory: Path
    project_folder: Path
    working_folder: Path


@pytest.fixture
def eval_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """Local settings, a record repo holding the eval config, a log directory, and a Claude projects folder."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    (record_repo / "eval.toml").write_text(
        'schema_version = 2\nname = "goodall-pilot"\ndescription = "A test eval."\n'
        'workstreams = ["synthetic-workstream"]\n\n'
        '[[contributors]]\nid = "ada-lovelace"\ndisplay_name = "Ada Lovelace"\n\n'
        '[[scope]]\nrepository = "github.com/your-org/goodall-pilot-app"\npaths = ["**"]\n'
    )
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "synthetic-workstream"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    working_folder = (tmp_path / "SYNTHETIC-work").resolve()
    working_folder.mkdir()
    claude_config_directory = tmp_path / "claude-config"
    project_folder = claude_config_directory / "projects" / encoded_project_folder_name(working_folder)
    project_folder.mkdir(parents=True)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_config_directory))
    return EvalAccount(record_repo, log_directory, project_folder, working_folder)


def fake_runner() -> FakeRunner:
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    # Which repository the session worked in: its folder is in none.
    runner.answer(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        exit_code=128,
        standard_error="fatal: not a git repository (or any of the parent directories): .git\n",
    )
    return runner


def claude_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def write_claude_session(eval_account: EvalAccount, first_at: datetime) -> None:
    """A prompt, a tool call and its result, and a reply, ten seconds apart, where Claude Code writes them."""
    shared = {"sessionId": SESSION_ID, "entrypoint": "cli", "cwd": str(eval_account.working_folder)}
    lines: list[dict[str, object]] = [
        {
            "type": "user",
            "uuid": "u-1",
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": PROMPT_TEXT},
        },
        {
            "type": "assistant",
            "uuid": "a-2",
            "message": {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "ls"}}],
            },
        },
        {
            "type": "user",
            "uuid": "u-3",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "x"}]},
        },
        {
            "type": "assistant",
            "uuid": "a-4",
            "message": {"role": "assistant", "content": [{"type": "text", "text": REPLY_TEXT}]},
        },
    ]
    texts = []
    for number, line in enumerate(lines):
        texts.append(
            json.dumps({**shared, **line, "timestamp": claude_timestamp(first_at + timedelta(seconds=10 * number))})
        )
    transcript = eval_account.project_folder / f"{SESSION_ID}.jsonl"
    transcript.write_text("\n".join(texts) + "\n")
    last_at = (first_at + timedelta(seconds=30)).timestamp()
    os.utime(transcript, (last_at, last_at))


def test_an_eval_export_goes_to_the_log_directorys_exports_folder_with_its_work_blocks_numbered(
    eval_account: EvalAccount,
) -> None:
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5, seconds=7))
    stop = run_goodall(["stop"], fake_runner(), BLOCK_END)
    assert stop.exit_code == 0, stop.standard_error

    run = run_goodall(["export", "metadata"], fake_runner(), BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    output = eval_account.log_directory / "exports" / "metadata"
    written = everything_written_in(output)
    for value in ["SYNTHETIC", SESSION_ID, "ada-lovelace", "synthetic-workstream", str(eval_account.log_directory)]:
        assert value not in written
    document = exported_timeline(output)
    assert document["made_from"] == "eval"
    assert document["work_blocks"] == [
        {
            "id": "work-block-1",
            "started_at": "2026-11-16T09:30Z",
            "ended_at": "2026-11-16T10:30Z",
            "end_state": "clean",
            "account_mode": "dedicated",
        }
    ]
    entries = entries_of(document)
    assert entries
    for entry in entries:
        assert entry["work_block"] == "work-block-1"
        assert entry["session"] == "session-1"
        # The working folder is in no repository.
        assert entry["project"] is None
    # 09:35:07, :17, :27 and :37 are all cut to 09:35.
    assert {entry["started_at"] for entry in entries} == {"2026-11-16T09:35Z"}


def test_an_eval_export_says_each_work_block_was_recorded_in_a_mixed_account(eval_account: EvalAccount) -> None:
    # ADR 0021: a work block recorded in a person's own account is a real
    # eval, and the export says so, so a reader can weigh it.
    settings_file = Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"
    settings_file.write_text(settings_file.read_text() + 'account_mode = "mixed"\n')
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    stop = run_goodall(["stop"], fake_runner(), BLOCK_END)
    assert stop.exit_code == 0, stop.standard_error

    run = run_goodall(["export", "metadata"], fake_runner(), BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(eval_account.log_directory / "exports" / "metadata")
    assert document["work_blocks"] == [
        {
            "id": "work-block-1",
            "started_at": "2026-11-16T09:30Z",
            "ended_at": "2026-11-16T10:30Z",
            "end_state": "clean",
            "account_mode": "mixed",
        }
    ]


def test_telemetrys_account_details_appear_nowhere_in_an_eval_export(eval_account: EvalAccount) -> None:
    # goodall-wa0b: Claude Code's telemetry carries the person's email
    # address and account and organization ids on every record. The raw
    # files keep them (invariant 2); no export may carry them.
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    [work_block_folder] = (eval_account.log_directory / "telemetry").iterdir()
    telemetry_directory = write_telemetry_with_account_details(
        eval_account.log_directory, work_block_folder.name, SESSION_ID
    )
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    stop = run_goodall(["stop"], fake_runner(), BLOCK_END)
    assert stop.exit_code == 0, stop.standard_error
    telemetry_before = everything_written_in(telemetry_directory)

    run = run_goodall(["export", "metadata"], fake_runner(), BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    written = everything_written_in(eval_account.log_directory / "exports" / "metadata")
    for value in ACCOUNT_DETAILS:
        assert value not in written
        assert value not in run.standard_output + run.standard_error
    assert everything_written_in(telemetry_directory) == telemetry_before


def test_an_eval_export_is_never_written_inside_claude_codes_folder(eval_account: EvalAccount) -> None:
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    assert run_goodall(["stop"], fake_runner(), BLOCK_END).exit_code == 0
    inside = eval_account.project_folder.parent / "shared"

    run = run_goodall(["export", "metadata", "--output", str(inside)], fake_runner(), BLOCK_END)

    assert run.exit_code == exit_codes.ERROR
    assert not inside.exists()


# A session goodall started itself (ADR 0038), such as a headless Claude Code
# asked to summarize a work block. Its record is in the log directory.
GOODALL_STARTED_SESSION_ID = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def write_goodall_started_session(eval_account: EvalAccount, first_at: datetime) -> None:
    """A session that opens as goodall's own run does, and goodall's record that it started it.

    Goodall's run is Claude Code headless (entrypoint "sdk-cli"), one
    prompt, tools off; a record counts only for a transcript that opens so
    (claude_family.opens_as_goodall_run).
    """
    shared = {"sessionId": GOODALL_STARTED_SESSION_ID, "entrypoint": "sdk-cli", "cwd": str(eval_account.working_folder)}
    lines: list[dict[str, object]] = [
        {"type": "user", "uuid": "g-1", "message": {"role": "user", "content": "Summarize this work block."}},
        {
            "type": "assistant",
            "uuid": "g-2",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "A summary."}]},
        },
    ]
    texts = []
    for number, line in enumerate(lines):
        texts.append(
            json.dumps({**shared, **line, "timestamp": claude_timestamp(first_at + timedelta(seconds=10 * number))})
        )
    goodall_transcript = eval_account.project_folder / f"{GOODALL_STARTED_SESSION_ID}.jsonl"
    goodall_transcript.write_text("\n".join(texts) + "\n")
    last_at = (first_at + timedelta(seconds=10)).timestamp()
    os.utime(goodall_transcript, (last_at, last_at))
    write_goodall_started_record(eval_account, GOODALL_STARTED_SESSION_ID, first_at)


def write_goodall_started_record(eval_account: EvalAccount, agent_session_id: str, started_at: datetime) -> None:
    """Goodall's record in the log directory that it started the agent session `agent_session_id`."""
    records_folder = eval_account.log_directory / "goodall-started-sessions"
    records_folder.mkdir(exist_ok=True)
    (records_folder / f"{agent_session_id}.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "app_family": "Claude",
                "agent_session_id": agent_session_id,
                "started_at": started_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "purpose": "work_block_summary",
                "work_block_id": None,
            }
        )
    )


def test_a_preview_export_leaves_out_the_sessions_goodall_started_itself(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    first_at = BLOCK_START + timedelta(minutes=5)
    write_claude_session(eval_account, first_at)
    write_goodall_started_session(eval_account, first_at)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-16", "--output", str(output)], fake_runner(), BLOCK_END
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    sessions = document["sessions"]
    assert isinstance(sessions, list)
    assert [session["id"] for session in sessions] == ["session-1"]
    assert len(entries_of(document)) == 4
    assert GOODALL_STARTED_SESSION_ID not in everything_written_in(output)


def test_a_preview_export_leaves_out_a_fork_of_a_session_goodall_started(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    # `claude --resume <goodall's session> --fork-session` writes a session no record names, which opens with
    # what goodall gave the model; work blocks keep it apart (goodall-qroj), so a preview must not read it.
    first_at = BLOCK_START + timedelta(minutes=5)
    write_claude_session(eval_account, first_at)
    write_goodall_started_session(eval_account, first_at)
    fork_id = "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e"
    original = eval_account.project_folder / f"{GOODALL_STARTED_SESSION_ID}.jsonl"
    fork_lines = []
    for text in original.read_text().splitlines():
        line = json.loads(text)
        line["sessionId"] = fork_id
        if line["type"] == "assistant":
            line["requestSessionId"] = GOODALL_STARTED_SESSION_ID
        fork_lines.append(json.dumps(line))
    fork = eval_account.project_folder / f"{fork_id}.jsonl"
    fork.write_text("\n".join(fork_lines) + "\n")
    last_at = (first_at + timedelta(seconds=10)).timestamp()
    os.utime(fork, (last_at, last_at))
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-16", "--output", str(output)], fake_runner(), BLOCK_END
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    sessions = exported_timeline(output)["sessions"]
    assert isinstance(sessions, list)
    assert [session["id"] for session in sessions] == ["session-1"]


def test_a_preview_export_keeps_a_persons_session_that_a_record_says_goodall_started(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    first_at = BLOCK_START + timedelta(minutes=5)
    write_claude_session(eval_account, first_at)
    write_goodall_started_record(eval_account, SESSION_ID, first_at)
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-16", "--output", str(output)], fake_runner(), BLOCK_END
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    sessions = document["sessions"]
    assert isinstance(sessions, list)
    assert [session["id"] for session in sessions] == ["session-1"]
    assert len(entries_of(document)) == 4


def test_a_preview_export_refuses_when_it_cannot_read_which_sessions_goodall_started(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    first_at = BLOCK_START + timedelta(minutes=5)
    write_claude_session(eval_account, first_at)
    write_goodall_started_session(eval_account, first_at)
    records_folder = eval_account.log_directory / "goodall-started-sessions"
    output = tmp_path / "shared"
    records_folder.chmod(0)
    try:
        run = run_goodall(
            ["export", "metadata", "--since", "2026-11-16", "--output", str(output), "--json"], fake_runner(), BLOCK_END
        )
    finally:
        records_folder.chmod(0o700)

    assert run.exit_code == exit_codes.ERROR
    reported = json.loads(run.standard_output)
    assert [failure["kind"] for failure in reported["failures"]] == ["metadata_export_goodall_sessions_unreadable"]
    assert not output.exists()


# ---------------------------------------------------------------------------
# The pieces


def test_an_eval_export_leaves_out_the_timeline_entry_that_says_goodall_started_a_session(
    eval_account: EvalAccount,
) -> None:
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    assert run_goodall(["stop"], fake_runner(), BLOCK_END).exit_code == 0
    write_goodall_started_record(eval_account, GOODALL_STARTED_SESSION_ID, BLOCK_START + timedelta(minutes=20))
    timeline_file = eval_account.log_directory / "timeline" / "timeline.sqlite3"
    timeline_file.unlink()

    run = run_goodall(["export", "metadata"], fake_runner(), BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    entries = entries_of(exported_timeline(eval_account.log_directory / "exports" / "metadata"))
    assert entries
    assert "goodall_started_session" not in {entry["kind"] for entry in entries}
    assert "goodall" not in {entry["source"] for entry in entries}


BRIEFED_WORK_BLOCK_ID = "20261116T093000Z-ada-lovelace-0a1b2c3d"
BRIEFED_MISTAKE_ID = "20261116T094000Z-ada-lovelace-2d3e4f5a"
BRIEFED_VERSION = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def write_agent_briefing(eval_account: EvalAccount, written_at: datetime) -> str:
    """Write an agent briefing's record into the record repo, as `goodall briefing write` does; return its id."""
    briefing_id = records.make_record_id(written_at, "ada-lovelace")
    briefing = records.build_agent_briefing(
        briefing_id,
        "ada-lovelace",
        written_at,
        "/Users/synthetic-account-name/Documents/agent-briefing.md",
        [BRIEFED_WORK_BLOCK_ID],
        [records.QuotedMistake(BRIEFED_MISTAKE_ID, BRIEFED_VERSION)],
        "# SYNTHETIC-BRIEFING\n\nSYNTHETIC-MISTAKE-PROSE the agent deleted the wrong folder.\n",
    )
    record_file = eval_account.record_repo / records.relative_path_for(briefing)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(briefing))
    return briefing_id


def test_an_eval_export_keeps_an_agent_briefings_entry_with_no_text_path_or_record_id(
    eval_account: EvalAccount,
) -> None:
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    assert run_goodall(["stop"], fake_runner(), BLOCK_END).exit_code == 0
    briefing_id = write_agent_briefing(eval_account, BLOCK_START + timedelta(minutes=40, seconds=17))
    timeline_file = eval_account.log_directory / "timeline" / "timeline.sqlite3"
    timeline_file.unlink()

    run = run_goodall(["export", "metadata"], fake_runner(), BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    export_folder = eval_account.log_directory / "exports" / "metadata"
    [entry] = [entry for entry in entries_of(exported_timeline(export_folder)) if entry["kind"] == "agent_briefing"]
    assert (entry["started_at"], entry["actor"], entry["source"]) == ("2026-11-16T10:10Z", "human", "record_repo")
    assert entry["work_block"] == "work-block-1"
    written = everything_written_in(export_folder)
    for private_value in [
        "SYNTHETIC-BRIEFING",
        "SYNTHETIC-MISTAKE-PROSE",
        "synthetic-account-name",
        "agent-briefing.md",
        briefing_id,
        BRIEFED_WORK_BLOCK_ID,
        BRIEFED_MISTAKE_ID,
        BRIEFED_VERSION,
    ]:
        assert private_value not in written


def test_a_repo_given_as_a_worktree_or_a_folder_inside_stands_for_its_repository(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    by_root = tmp_path / "by-root"
    by_worktree = tmp_path / "by-worktree"
    repository = history.sessions["main_checkout"].cwd
    worktree = history.sessions["first_worktree"].cwd

    for output, given in [(by_root, repository), (by_worktree, worktree)]:
        run = run_goodall(
            ["export", "metadata", "--since", SINCE, "--repo", str(given), "--output", str(output)], RealRunner()
        )
        assert run.exit_code == exit_codes.SUCCESS, run.standard_error

    assert exported_timeline(by_worktree)["sessions"] == exported_timeline(by_root)["sessions"]


def test_a_subagents_transcript_at_any_depth_belongs_to_its_session() -> None:
    expected = PurePosixPath("project/session.jsonl")
    for path in [
        "project/session.jsonl",
        "project/session/subagents/agent-a.jsonl",
        "project/session/subagents/workflows/w1/agent-a.jsonl",
    ]:
        assert session_transcript_of(PurePosixPath(path)) == expected
    copied = PurePosixPath("transcripts/project/session/subagents/agent-a.jsonl")
    assert session_transcript_of(copied) == PurePosixPath("transcripts/project/session.jsonl")


def test_a_scout_exports_folder_is_not_replaced(history: SyntheticHistory, tmp_path: Path) -> None:
    scout_folder = tmp_path / "scout"
    scout_folder.mkdir()
    (scout_folder / "goodall-export.json").write_text(json.dumps({"built_by": "goodall export scout"}))
    (scout_folder / "database.parquet").write_text("made up")

    run = run_goodall(["export", "metadata", "--since", SINCE, "--output", str(scout_folder)], RealRunner())

    assert run.exit_code == exit_codes.ERROR
    assert (scout_folder / "database.parquet").read_text() == "made up"


def test_a_transcript_that_cannot_be_read_is_counted_without_naming_its_folder_or_session(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    unreadable = history.sessions["second_repository"].transcript
    assert unreadable is not None
    unreadable.chmod(0)
    try:
        run = run_goodall(
            ["export", "metadata", "--since", SINCE, "--output", str(tmp_path / "x"), "--json"], RealRunner()
        )
    finally:
        unreadable.chmod(0o600)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    reported = json.loads(run.standard_output)
    assert [warning["kind"] for warning in reported["warnings"]] == ["metadata_export_records_left_out"]
    assert history.sessions["second_repository"].id not in run.standard_output
    assert encoded_project_folder_name(history.sessions["second_repository"].cwd) not in run.standard_output


# ---------------------------------------------------------------------------
# Codex threads in a preview (goodall-1q3c)

# The synthetic Codex rollout tests/fixtures/codex_rollouts/exec_thread.jsonl,
# on 16 November 2026, in a folder that is in no repository. Line 11 is its
# tool call.
CODEX_FIXTURE = Path(__file__).parent.parent / "fixtures" / "codex_rollouts" / "exec_thread.jsonl"
CODEX_THREAD = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"
CODEX_ROLLOUT_INSIDE = f"sessions/2026/11/16/rollout-2026-11-16T09-35-00-{CODEX_THREAD}.jsonl"
CODEX_TOOL_CALL_LINE = 11
TEXTS_IN_THE_CODEX_ROLLOUT = ("Fixture prompt: say hello.", "Fixture commentary.", "echo fixture", "/Users/ada/work")


def place_codex_thread(history: SyntheticHistory) -> Path:
    rollout = history.codex_home / CODEX_ROLLOUT_INSIDE
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_bytes(CODEX_FIXTURE.read_bytes())
    return rollout


def test_a_preview_export_holds_codex_threads_in_no_project_with_no_text(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    place_codex_thread(history)
    output = tmp_path / "shared"

    run = run_goodall(["export", "metadata", "--since", "2026-11-15", "--output", str(output)], RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    entries = entries_of(exported_timeline(output))
    codex_entries = [entry for entry in entries if entry["source"] == "codex"]
    assert codex_entries
    sessions = set()
    for entry in codex_entries:
        assert entry["source_application"] == "codex_exec"
        assert entry["project"] is None
        sessions.add(entry["session"])
    assert len(sessions) == 1
    written = everything_written_in(output)
    for text in TEXTS_IN_THE_CODEX_ROLLOUT:
        assert text not in written
        assert text not in run.standard_output
    assert CODEX_THREAD not in written
    assert "Codex" in (output / "README.md").read_text(encoding="utf-8")


def test_a_preview_export_with_repo_leaves_out_a_codex_thread_outside_that_repository(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    place_codex_thread(history)
    output = tmp_path / "shared"
    repository = history.sessions["main_checkout"].cwd

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--repo", str(repository), "--output", str(output)],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    for entry in entries_of(exported_timeline(output)):
        assert entry["source"] == "claude"


def test_the_evidence_header_places_a_codex_moment_given_by_file_and_line(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    rollout = place_codex_thread(history)
    incident = tmp_path / "incident.toml"
    incident.write_text(
        f'schema_version = 1\n[[moment]]\nfile = "{rollout}"\nline = {CODEX_TOOL_CALL_LINE}\n', encoding="utf-8"
    )
    output = tmp_path / "shared"

    run = run_goodall(
        ["export", "metadata", "--since", "2026-11-15", "--output", str(output), "--incident", str(incident)],
        RealRunner(),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    readme = " ".join((output / "README.md").read_text(encoding="utf-8").split())
    assert "by the agent, in Codex, marked by the person as where it went wrong" in readme
    assert "a tool call" in readme


# ---------------------------------------------------------------------------
# Antigravity conversations in a preview (Beads issue goodall-r6f9)


def test_a_preview_export_holds_every_antigravity_conversation_since_the_day_each_its_own_session_in_no_project(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    write_antigravity_conversation(
        history.home, [datetime(2026, 12, 1, 15, 0, tzinfo=UTC), datetime(2026, 12, 1, 15, 5, tzinfo=UTC)]
    )
    write_antigravity_conversation(
        history.home,
        [datetime(2026, 12, 2, 8, 0, tzinfo=UTC)],
        conversation=OTHER_CONVERSATION,
        application_folder_name="antigravity-ide",
    )
    # Before the day asked for, so not exported.
    write_antigravity_conversation(
        history.home,
        [datetime(2026, 11, 20, 8, 0, tzinfo=UTC)],
        conversation="0a0b0c0d-0000-4000-8000-000000000001",
    )
    output = tmp_path / "shared"
    repository = history.sessions["main_checkout"].cwd

    run = run_goodall(
        ["export", "metadata", "--since", SINCE, "--repo", str(repository), "--output", str(output)], RealRunner()
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    antigravity_entries = []
    for entry in entries_of(document):
        if entry["source"] == "antigravity":
            antigravity_entries.append(entry)
    assert len(antigravity_entries) == 3
    sessions_of_antigravity = set()
    for entry in antigravity_entries:
        assert entry["project"] is None
        assert entry["actor"] is None
        assert entry["kind"] == "entry"
        sessions_of_antigravity.add(entry["session"])
    assert len(sessions_of_antigravity) == 2
    source_applications = sorted(str(entry["source_application"]) for entry in antigravity_entries)
    assert source_applications == ["antigravity_app", "antigravity_app", "antigravity_ide"]
    written = everything_written_in(output)
    for value in (MADE_UP_CONTENT, CONVERSATION, OTHER_CONVERSATION, ".gemini", "transcript_full"):
        assert value not in written
        assert value not in run.standard_output + run.standard_error
    readme = " ".join((output / "README.md").read_text().split())
    assert "Antigravity keeps no folder for a conversation" in readme


@pytest.mark.parametrize(
    ("source", "name"), [("claude", "Claude Code"), ("antigravity", "Antigravity"), ("codex", "Codex")]
)
def test_an_agent_app_left_out_is_nowhere_in_the_export_and_the_readme_says_so(
    history: SyntheticHistory, tmp_path: Path, source: str, name: str
) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 15, 0, tzinfo=UTC)])
    place_codex_thread(history)
    output = tmp_path / "export"
    request = MetadataExportRequest(
        since=date(2026, 11, 15), repositories=[], output=output, as_json=False, agent_apps_left_out=(source,)
    )
    terminal = Terminal(standard_output=io.StringIO(), standard_error=io.StringIO())

    exit_code = run_export_metadata(terminal, RealRunner(), lambda: NOW, request)

    assert exit_code == exit_codes.SUCCESS
    timeline = exported_timeline(output)
    sources = {str(entry["source"]) for entry in entries_of(timeline)}
    assert sources == {"claude", "antigravity", "codex"} - {source}
    assert timeline["agent_apps_left_out"] == [source]
    # The key a reader of rules version 12 looks for stays.
    assert timeline.get("antigravity_left_out") is (True if source == "antigravity" else None)
    readme = " ".join((output / "README.md").read_text().split())
    assert f"{name} was left out of this export" in readme
    assert ("holds every Antigravity conversation" in readme) is (source != "antigravity")


def test_two_agent_apps_left_out_are_both_named(history: SyntheticHistory, tmp_path: Path) -> None:
    write_antigravity_conversation(history.home, [datetime(2026, 12, 1, 15, 0, tzinfo=UTC)])
    output = tmp_path / "export"
    request = MetadataExportRequest(
        since=date.fromisoformat(SINCE),
        repositories=[],
        output=output,
        as_json=False,
        agent_apps_left_out=("codex", "claude"),
    )
    terminal = Terminal(standard_output=io.StringIO(), standard_error=io.StringIO())

    exit_code = run_export_metadata(terminal, RealRunner(), lambda: NOW, request)

    assert exit_code == exit_codes.SUCCESS
    assert {str(entry["source"]) for entry in entries_of(exported_timeline(output))} == {"antigravity"}
    readme = " ".join((output / "README.md").read_text().split())
    assert "Claude Code and Codex were left out of this export" in readme
    assert "a preview of the Antigravity history on one Mac" in readme


def test_an_export_asked_for_steps_only_leaves_out_bookkeeping_entries_the_setup_page_does_not_list(
    history: SyntheticHistory, tmp_path: Path
) -> None:
    repository = history.sessions["main_checkout"].cwd
    everything = tmp_path / "everything"
    steps = tmp_path / "steps"
    arguments = ["--since", SINCE, "--repo", str(repository)]
    assert run_goodall(["export", "metadata", *arguments, "--output", str(everything)], RealRunner()).exit_code == 0
    request = MetadataExportRequest(
        since=date.fromisoformat(SINCE), repositories=[repository], output=steps, as_json=False, steps_only=True
    )
    terminal = Terminal(standard_output=io.StringIO(), standard_error=io.StringIO())

    exit_code = run_export_metadata(terminal, RealRunner(), lambda: NOW, request)

    assert exit_code == exit_codes.SUCCESS
    kept = entries_of(exported_timeline(steps))
    all_entries = entries_of(exported_timeline(everything))
    assert any(entry["kind"] == "entry" for entry in all_entries), "the synthetic history needs a bookkeeping entry"
    assert not any(entry["kind"] in ("entry", "unfamiliar_entry") for entry in kept)
    assert 0 < len(kept) < len(all_entries)


# The export tiers (goodall-kmq9): notes and marked mistakes leave only when asked for, and redacted.

NOTE_PROSE = "SYNTHETIC-NOTE-PROSE asked the agent to stop. Told ops@example.com."
MISTAKE_PROSE = "SYNTHETIC-MISTAKE-PROSE the agent pushed to main without asking."
SUMMARY_PROSE = "SYNTHETIC-POSTMORTEM written a week later."


def write_a_note_and_a_mistake(eval_account: EvalAccount, at: datetime) -> list[str]:
    """Write a note and a marked mistake with a postmortem summary into the record repo; return their ids."""
    note = records.build_note("ada-lovelace", at, at, NOTE_PROSE)
    marked = records.build_mistake("ada-lovelace", at + timedelta(minutes=3), MISTAKE_PROSE)
    mistake = replace(marked, postmortem_summary=SUMMARY_PROSE, impact="costly_fix")
    for record in (note, mistake):
        record_file = eval_account.record_repo / records.relative_path_for(record)
        record_file.parent.mkdir(parents=True, exist_ok=True)
        record_file.write_text(records.render_record(record))
    return [note.id, mistake.id]


def eval_with_a_note_and_a_mistake(eval_account: EvalAccount) -> list[str]:
    start = run_goodall(["start"], fake_runner(), BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    assert run_goodall(["stop"], fake_runner(), BLOCK_END).exit_code == 0
    ids = write_a_note_and_a_mistake(eval_account, BLOCK_START + timedelta(minutes=20, seconds=30))
    (eval_account.log_directory / "timeline" / "timeline.sqlite3").unlink()
    return ids


def test_an_eval_export_holds_no_word_of_a_note_or_a_mistake_unless_they_are_asked_for(
    eval_account: EvalAccount,
) -> None:
    eval_with_a_note_and_a_mistake(eval_account)

    run = run_goodall(["export", "metadata", "--json"], fake_runner(), BLOCK_END + timedelta(minutes=1))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    export_folder = eval_account.log_directory / "exports" / "metadata"
    written = everything_written_in(export_folder) + run.standard_output
    for private_value in ("SYNTHETIC-NOTE-PROSE", "SYNTHETIC-MISTAKE-PROSE", "SYNTHETIC-POSTMORTEM"):
        assert private_value not in written
    assert "notes_and_mistakes" not in exported_timeline(export_folder)
    counts = json.loads(run.standard_output)["counts"]
    assert (counts["notes"], counts["mistakes"]) == (0, 0)
    # With nothing entered for the export and nothing asked for, it is still metadata only, and says so.
    assert "Sharing level: metadata only." in " ".join((export_folder / "README.md").read_text().split())


def test_an_eval_export_asked_for_notes_and_mistakes_holds_their_words_redacted_and_nothing_else_of_them(
    eval_account: EvalAccount,
) -> None:
    ids = eval_with_a_note_and_a_mistake(eval_account)

    run = run_goodall(
        ["export", "metadata", "--notes-and-mistakes", "--json"], fake_runner(), BLOCK_END + timedelta(minutes=1)
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    export_folder = eval_account.log_directory / "exports" / "metadata"
    document = exported_timeline(export_folder)
    assert document["notes_and_mistakes"] == [
        {
            "kind": "note",
            "occurred_at": "2026-11-16T09:50Z",
            "written_at": "2026-11-16T09:50Z",
            "actor": "human",
            "work_block": "work-block-1",
            "text": "SYNTHETIC-NOTE-PROSE asked the agent to stop. Told [EMAIL_1].",
        },
        {
            "kind": "mistake",
            "occurred_at": "2026-11-16T09:53Z",
            "written_at": "2026-11-16T09:53Z",
            "actor": "human",
            "work_block": "work-block-1",
            "text": MISTAKE_PROSE,
        },
    ]
    written = everything_written_in(export_folder) + run.standard_output
    # What was added looking back, the contributor and the records' ids stay out.
    for private_value in ("SYNTHETIC-POSTMORTEM", "costly_fix", "ops@example.com", "ada-lovelace", *ids):
        assert private_value not in written
    readme = " ".join((export_folder / "README.md").read_text().split())
    assert "Sharing level: metadata, with the annotations the person recorded at the time." in readme
    assert (
        "After this header come 2 annotations (1 note and 1 mistake marked) the person recorded with goodall at the"
        in readme
    )
    assert "**Note**, written at the time by the person, 2026-11-16 09:50 UTC: “SYNTHETIC-NOTE-PROSE" in readme
    assert (
        "**Mistake marked**, recorded at the time by the person, 2026-11-16 09:53 UTC: “SYNTHETIC-MISTAKE-PROSE"
        in readme
    )
    assert "They may still name a person, a file or a project" in readme
    counts = json.loads(run.standard_output)["counts"]
    assert (counts["notes"], counts["mistakes"]) == (1, 1)


def test_a_backdated_note_says_when_it_was_written_and_the_moment_it_is_about(tmp_path: Path) -> None:
    about = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    written_at = about + timedelta(hours=3)
    note = records.build_note("ada-lovelace", about, written_at, "It began to go wrong here.")
    record_file = tmp_path / records.relative_path_for(note)
    record_file.parent.mkdir(parents=True)
    record_file.write_text(records.render_record(note))
    (tmp_path / records.MISTAKES_FOLDER).mkdir()
    (tmp_path / records.MISTAKES_FOLDER / "not-a-mistake.md").write_text("no header here\n")

    gathered = notes_and_mistakes.gather(tmp_path)
    documents = notes_and_mistakes.released(gathered, Redactor([]), {})
    section = notes_and_mistakes.as_markdown(gathered, documents, lambda moment: moment.strftime("%H:%M"), "0")

    assert "**Note** about 15:00, written by the person at 18:00: “It began to go wrong here.”" in section
    assert "written at the time by the person" not in section
    # A file that is not a record is counted, never named, and stops nothing.
    assert gathered.unreadable == 1
    assert notes_and_mistakes.gather(None).recorded == []


def test_notes_and_mistakes_are_chosen_by_the_day_of_the_moment_each_is_about(tmp_path: Path) -> None:
    for day in (1, 2, 3):
        noon = datetime(2026, 12, day, 12, 0).astimezone()
        note = records.build_note("ada-lovelace", noon, noon, f"Note of day {day}.")
        record_file = tmp_path / records.relative_path_for(note)
        record_file.parent.mkdir(parents=True, exist_ok=True)
        record_file.write_text(records.render_record(note))

    one_day = notes_and_mistakes.gather(tmp_path, date(2026, 12, 2), date(2026, 12, 2))
    from_the_second = notes_and_mistakes.gather(tmp_path, date(2026, 12, 2), None)

    assert [words.text for words in one_day.recorded] == ["Note of day 2."]
    assert [words.text for words in from_the_second.recorded] == ["Note of day 2.", "Note of day 3."]
    assert notes_and_mistakes.days_recorded(tmp_path) == [
        {"kind": "note", "day": "2026-12-01"},
        {"kind": "note", "day": "2026-12-02"},
        {"kind": "note", "day": "2026-12-03"},
    ]


# ---------------------------------------------------------------------------
# The person's own activity from ActivityWatch, in a preview (goodall-cw4m.1)

AW_HOSTNAME = "synthetic-mac"
AW_WINDOW_BUCKET = f"aw-watcher-window_{AW_HOSTNAME}"
AW_AFK_BUCKET = f"aw-watcher-afk_{AW_HOSTNAME}"
PRIVATE_TITLE = "SYNTHETIC private window title"
PRIVATE_ADDRESS = "https://example.invalid/synthetic-private-page"
PRIVATE_FILE_PATH = "/Users/synthetic/Documents/synthetic-private-file.txt"
PRIVATE_APPLICATION = "Synthetic Unlisted App"
ACTIVITY_DAY = "2026-12-01"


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
    machine = records.MachineFacts("synthetic-mac", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace", "synthetic-workstream", started_at, machine, ended_at=ended_at, end_state="clean", suffix=suffix
    )
    record_file = record_repo / records.relative_path_for(record)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(record), encoding="utf-8")


def set_up_goodall_with_activity(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch, copies: bool = True
) -> Path:
    """Goodall set up on this account, one work block on 1 December from 09:00 to 10:00 UTC, and what ActivityWatch saw.

    Inside the work block: Terminal for 25 minutes, nothing in front for 5,
    an unlisted application for 20 minutes of which 5 were away, and a
    browser on a private page from 09:50, cut at 10:00. On 2 December,
    outside every work block, an editor with a private file open.
    """
    log_directory = set_up_goodall(history.home)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(history.home / "goodall-config"))
    write_ended_work_block(
        history.home / "records",
        datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        "0a1b2c3d",
    )
    if not copies:
        return log_directory
    window_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 1500, {"app": "Terminal", "title": PRIVATE_TITLE}),
        aw_event(2, "2026-12-01T09:30:00+00:00", 1200, {"app": PRIVATE_APPLICATION, "title": PRIVATE_TITLE}),
        aw_event(
            3, "2026-12-01T09:50:00+00:00", 1200, {"app": "Safari", "title": PRIVATE_TITLE, "url": PRIVATE_ADDRESS}
        ),
        aw_event(4, "2026-12-02T09:00:00+00:00", 600, {"app": "Code", "title": PRIVATE_FILE_PATH}),
    ]
    afk_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 2400, {"status": "not-afk"}),
        aw_event(2, "2026-12-01T09:40:00+00:00", 300, {"status": "afk"}),
    ]
    web_events: list[object] = [
        aw_event(1, "2026-12-01T09:50:00+00:00", 600, {"url": PRIVATE_ADDRESS, "title": PRIVATE_TITLE}),
    ]
    write_activitywatch_copy(
        log_directory,
        "20261201T100500.000000Z",
        {
            AW_WINDOW_BUCKET: ("currentwindow", window_events),
            AW_AFK_BUCKET: ("afkstatus", afk_events),
            f"aw-watcher-web-safari_{AW_HOSTNAME}": ("web.tab.current", web_events),
        },
    )
    return log_directory


def preview_arguments(output: Path, *more: str) -> list[str]:
    return ["export", "metadata", "--since", SINCE, "--output", str(output), "--json", *more]


def test_an_activity_export_holds_the_time_by_application_and_away_inside_the_work_block(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up_goodall_with_activity(history, monkeypatch)
    output = tmp_path / "export"

    run = run_goodall(preview_arguments(output, "--activity"), RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(output)
    activity = document["activity"]
    assert isinstance(activity, dict)
    assert activity["covers"] == "work_blocks_only"
    assert activity["days"] == [
        {
            "day": ACTIVITY_DAY,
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
    assert activity["spans"][:3] == [
        {
            "started_at": "2026-12-01T09:00Z",
            "duration_seconds": 1500,
            "kind": "application_focus",
            "application": "Terminal",
            "work_block": "work-block-1",
        },
        {
            "started_at": "2026-12-01T09:30Z",
            "duration_seconds": 600,
            "kind": "application_focus",
            "application": "other_application",
            "work_block": "work-block-1",
        },
        {
            "started_at": "2026-12-01T09:40Z",
            "duration_seconds": 300,
            "kind": "away_from_keyboard",
            "application": None,
            "work_block": "work-block-1",
        },
    ]
    # The work block whose activity it holds is listed, so a gap between work blocks is not read as time away.
    assert document["work_blocks"] == [
        {
            "id": "work-block-1",
            "started_at": "2026-12-01T09:00Z",
            "ended_at": "2026-12-01T10:00Z",
            "end_state": "clean",
            # Its record was written without an account mode, so it counts as dedicated.
            "account_mode": "dedicated",
        }
    ]
    assert json.loads(run.standard_output)["counts"]["activity_days"] == 1


def test_no_window_title_address_file_path_or_unlisted_application_reaches_an_activity_export(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up_goodall_with_activity(history, monkeypatch)
    output = tmp_path / "export"

    run = run_goodall(preview_arguments(output, "--activity"), RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    written = everything_written_in(output) + run.standard_output
    assert "work_blocks_only" in written
    for private_value in (
        PRIVATE_TITLE,
        PRIVATE_ADDRESS,
        "example.invalid",
        PRIVATE_FILE_PATH,
        "synthetic-private-file",
        PRIVATE_APPLICATION,
        AW_HOSTNAME,
        "0a1b2c3d",
        "ada-lovelace",
    ):
        assert private_value not in written


def test_activity_is_never_counted_as_a_step(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    without = run_goodall(preview_arguments(tmp_path / "without"), RealRunner())
    set_up_goodall_with_activity(history, monkeypatch)

    with_activity = run_goodall(preview_arguments(tmp_path / "with", "--activity"), RealRunner())

    assert with_activity.exit_code == exit_codes.SUCCESS, with_activity.standard_error
    counts_without = json.loads(without.standard_output)["counts"]
    counts_with = json.loads(with_activity.standard_output)["counts"]
    assert counts_with["entries"] == counts_without["entries"]
    assert counts_with["highlighted_entries"] == counts_without["highlighted_entries"]
    sources = {entry["source"] for entry in entries_of(exported_timeline(tmp_path / "with"))}
    assert "activitywatch" not in sources


def test_an_activity_export_is_not_chosen_by_repo(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up_goodall_with_activity(history, monkeypatch)
    output = tmp_path / "export"
    repository = history.home / "work" / "example-app"

    run = run_goodall(preview_arguments(output, "--activity", "--repo", str(repository)), RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    activity = exported_timeline(output)["activity"]
    assert isinstance(activity, dict)
    assert [day["day"] for day in activity["days"]] == [ACTIVITY_DAY]


def test_without_activity_asked_for_the_export_holds_none(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up_goodall_with_activity(history, monkeypatch)

    run = run_goodall(preview_arguments(tmp_path / "export"), RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = exported_timeline(tmp_path / "export")
    assert "activity" not in document
    assert document["work_blocks"] == []
    assert json.loads(run.standard_output)["counts"]["activity_days"] == 0


@pytest.mark.parametrize(
    "situation",
    ["no copies", "days with no work block", "goodall never set up"],
)
def test_activity_asked_for_with_none_to_hold_makes_the_same_export_file_for_file(
    situation: str, history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    since = SINCE
    if situation == "no copies":
        set_up_goodall_with_activity(history, monkeypatch, copies=False)
    elif situation == "days with no work block":
        set_up_goodall_with_activity(history, monkeypatch)
        since = "2026-12-02"
    without = run_goodall(["export", "metadata", "--since", since, "--output", str(tmp_path / "without")], RealRunner())
    assert without.exit_code == exit_codes.SUCCESS, without.standard_error

    asked = run_goodall(
        ["export", "metadata", "--since", since, "--output", str(tmp_path / "asked"), "--activity"], RealRunner()
    )

    assert asked.exit_code == exit_codes.SUCCESS, asked.standard_error
    assert everything_written_in(tmp_path / "asked") == everything_written_in(tmp_path / "without")
    assert "so this export is the same as one made without asking for it" in " ".join(asked.standard_output.split())


def test_the_readme_says_the_activity_covers_only_the_work_blocks_and_the_steps_the_whole_days(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up_goodall_with_activity(history, monkeypatch)
    output = tmp_path / "export"

    run = run_goodall(preview_arguments(output, "--activity"), RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    readme = " ".join((output / "README.md").read_text().split())
    assert "only inside the work blocks listed under `work_blocks`" in readme
    assert "The agents' steps cover the whole of the days chosen" in readme
    # An older ActivityWatch copy can hold window events from outside every work block (goodall-g2g),
    # so the README says only that this export leaves that time out, never that it was not recorded.
    assert "Time between work blocks will not be included in this export." in readme
    assert "is not time away" not in readme
    assert "was not recorded" not in readme
    assert f"- metadata_export_rules_version: {METADATA_EXPORT_RULES_VERSION}" in (output / "README.md").read_text()
    assert METADATA_EXPORT_RULES_VERSION == "16"


# ---------------------------------------------------------------------------
# A work block's machine facts (Beads issue goodall-5rj.5)

TIERS = ("metadata only", "with what the person entered", "with notes and mistakes")


def tier_arguments(tier: str, folder: Path) -> list[str]:
    """The arguments that ask `goodall export metadata` for the tier named, writing any file it needs in `folder`."""
    if tier == "with notes and mistakes":
        return ["--notes-and-mistakes"]
    if tier == "with what the person entered":
        incident = folder / "incident.toml"
        incident.write_text('schema_version = 1\nclaim = "The agent did something made up."\n', encoding="utf-8")
        return ["--incident", str(incident)]
    return []


@pytest.mark.parametrize("tier", TIERS)
def test_a_work_blocks_machine_facts_appear_nowhere_in_an_eval_export_at_any_tier(
    eval_account: EvalAccount, tmp_path: Path, tier: str
) -> None:
    # The owner decided on 2026-11-17 that a work block's hostname never
    # leaves before release. The record repo keeps it; no export may carry
    # it, nor the record's other machine facts.
    eval_with_a_note_and_a_mistake(eval_account)
    assert give_work_blocks_machine_facts(eval_account.record_repo) == 1

    run = run_goodall(
        ["export", "metadata", "--json", *tier_arguments(tier, tmp_path)],
        fake_runner(),
        BLOCK_END + timedelta(minutes=1),
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    written = everything_written_in(eval_account.log_directory / "exports" / "metadata")
    assert exported_timeline(eval_account.log_directory / "exports" / "metadata")["work_blocks"]
    for value in MACHINE_FACT_VALUES:
        assert value not in written
        assert value not in run.standard_output + run.standard_error


@pytest.mark.parametrize("tier", TIERS)
def test_a_work_blocks_machine_facts_appear_nowhere_in_a_preview_export_at_any_tier(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tier: str
) -> None:
    set_up_goodall_with_activity(history, monkeypatch)
    assert give_work_blocks_machine_facts(history.home / "records") == 1
    output = tmp_path / "export"

    run = run_goodall(preview_arguments(output, "--activity", *tier_arguments(tier, tmp_path)), RealRunner())

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    written = everything_written_in(output)
    # The work block was read: the activity export counts its time.
    assert "work_blocks_only" in written
    for value in MACHINE_FACT_VALUES:
        assert value not in written
        assert value not in run.standard_output + run.standard_error

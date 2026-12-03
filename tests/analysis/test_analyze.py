"""Outside-in tests for `goodall analyze`: the machinery every analysis layer runs on (ADR 0026).

Each test registers fake layers by replacing
`goodall.analysis.analysis_layers.LAYERS`, the one place layers are listed, so these
tests do not depend on a real layer's rules. A fake
factual layer counts the timeline's entries by kind; a fake judgmental
layer stands in for one whose values come from a model.

Each test runs goodall the way a person would, in this process, with a
captured terminal, the fake runner and a clock the test sets. A real work
block is started and stopped first, so the log directory holds a copied
transcript and a current timeline, and the record repo holds a work block's
record. Every record here is synthetic.
"""

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.analysis import analysis_layers
from goodall.analysis.analysis_layers.layer import (
    FACTUAL,
    JUDGMENTAL,
    AnalysisLayer,
    Dependency,
    LayerInputs,
    open_database,
)
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, PretendProgram
from goodall.core.terminal import Terminal

PROJECT_FOLDER_NAME = "-Users-ada-work"
CLAUDE_SESSION = "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5"
WORKSTREAM = "synthetic-workstream"

BLOCK_START = datetime(2026, 11, 16, 9, 30, tzinfo=UTC)
BLOCK_END = BLOCK_START + timedelta(hours=1)
FIRST_RUN_AT = BLOCK_END + timedelta(minutes=5)
SECOND_RUN_AT = BLOCK_END + timedelta(minutes=10)

EVAL_CONFIG_TEXT = f"""\
schema_version = 2
name = "goodall-pilot"
description = "A test eval."
workstreams = ["{WORKSTREAM}"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""


@dataclass(frozen=True)
class EvalAccount:
    """The folders these tests touch, all inside tmp_path."""

    record_repo: Path
    log_directory: Path
    claude_config_directory: Path

    @property
    def timeline_file(self) -> Path:
        return self.log_directory / "timeline" / "timeline.sqlite3"

    @property
    def analyses_folder(self) -> Path:
        return self.log_directory / "analyses"


def git(working_directory: Path, *arguments: str) -> None:
    """Run git for the test's own setup, free of any GIT_ variable the test run inherited."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    subprocess.run(["git", *arguments], cwd=working_directory, env=environment, capture_output=True, check=True)


@pytest.fixture
def eval_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """Local settings, a record repo holding the eval config, a log directory, and an empty Claude projects folder."""
    config_directory = tmp_path / "goodall-config"
    config_directory.mkdir()
    record_repo = tmp_path / "records"
    record_repo.mkdir()
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    (record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
    log_directory = tmp_path / "logs"
    log_directory.mkdir()
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        f'main_workstream = "{WORKSTREAM}"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    claude_config_directory = tmp_path / "claude-config"
    (claude_config_directory / "projects").mkdir(parents=True)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_config_directory))
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    return EvalAccount(record_repo, log_directory, claude_config_directory)


@dataclass(frozen=True)
class GoodallRun:
    """What one run of a goodall command did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str

    @property
    def everything_printed(self) -> str:
        return self.standard_output + "\n" + self.standard_error

    def json_document(self) -> dict[str, object]:
        document: dict[str, object] = json.loads(self.standard_output)
        return document


def run_goodall(arguments: list[str], now: datetime) -> GoodallRun:
    """Run a goodall command in this process at the moment `now`, with a captured terminal and the fake runner."""
    runner = FakeRunner()
    runner.answer(["claude", "--version"], standard_output="2.1.274 (Claude Code)\n")
    # goodall start's telemetry receiver, which these tests do not look at.
    runner.answer_background(
        [sys.executable, "-I", "-m", "goodall.capture.telemetry_receiver"],
        lambda: PretendProgram(ready_line='{"port": 4318}'),
    )
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def claude_timestamp(moment: datetime) -> str:
    """A moment as the Claude family writes it: UTC to the millisecond, ending in Z."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def write_claude_session(eval_account: EvalAccount, first_at: datetime) -> None:
    """Write a two-line synthetic Claude session, a prompt and a reply, where the Claude family would."""
    shared = {"sessionId": CLAUDE_SESSION, "entrypoint": "claude-desktop", "version": "2.1.274"}
    lines = [
        {
            **shared,
            "type": "user",
            "uuid": "u-1",
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": "SYNTHETIC-PROMPT"},
            "timestamp": claude_timestamp(first_at),
        },
        {
            **shared,
            "type": "assistant",
            "uuid": "a-2",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "SYNTHETIC-REPLY"}]},
            "timestamp": claude_timestamp(first_at + timedelta(seconds=10)),
        },
    ]
    transcript = eval_account.claude_config_directory / "projects" / PROJECT_FOLDER_NAME / f"{CLAUDE_SESSION}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
    last_written_at = (first_at + timedelta(seconds=10)).timestamp()
    os.utime(transcript, (last_written_at, last_written_at))


def run_a_work_block(eval_account: EvalAccount) -> None:
    """Start a work block, hold a short Claude session in it, and stop it, which builds the timeline."""
    start = run_goodall(["start"], BLOCK_START)
    assert start.exit_code == 0, start.standard_error
    write_claude_session(eval_account, BLOCK_START + timedelta(minutes=5))
    stop = run_goodall(["stop"], BLOCK_END)
    assert stop.exit_code == 0, stop.standard_error
    assert eval_account.timeline_file.is_file()


def fingerprint(folder: Path, leave_out: Path | None = None) -> dict[str, str]:
    """Every file under `folder`, by its path inside it, with a hash of its bytes; `leave_out` is skipped."""
    fingerprints = {}
    for path in sorted(folder.rglob("*")):
        if leave_out is not None and path.is_relative_to(leave_out):
            continue
        if path.is_file():
            fingerprints[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprints


def read_metadata(database_file: Path) -> dict[str, str]:
    connection = sqlite3.connect(database_file)
    try:
        return dict(connection.execute("SELECT key, value FROM metadata"))
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Fake layers


def count_entries_by_kind(inputs: LayerInputs) -> dict[str, int]:
    """A fake factual layer: how many timeline entries there are of each kind."""
    connection = open_database(inputs)
    try:
        with connection:
            connection.execute(
                "CREATE TABLE kind_counts (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, entry_count INTEGER NOT NULL)"
            )
            connection.execute(
                "INSERT INTO kind_counts (kind, entry_count) "
                "SELECT kind, count(*) FROM timeline.entries GROUP BY kind ORDER BY kind"
            )
        kind_count = connection.execute("SELECT count(*) FROM kind_counts").fetchone()[0]
    finally:
        connection.close()
    return {"kinds": kind_count}


def judge_prompts(inputs: LayerInputs) -> dict[str, int]:
    """A fake judgmental layer that reads the factual one beneath it, attached under its name."""
    connection = open_database(inputs)
    try:
        with connection:
            connection.execute("CREATE TABLE judgments (id INTEGER PRIMARY KEY, kind TEXT NOT NULL)")
            connection.execute("INSERT INTO judgments (kind) SELECT kind FROM entry_kinds.kind_counts")
        judgment_count = connection.execute("SELECT count(*) FROM judgments").fetchone()[0]
    finally:
        connection.close()
    return {"judgments": judgment_count}


def fail_to_build(inputs: LayerInputs) -> dict[str, int]:
    """A fake layer whose build goes wrong halfway, after writing part of its database."""
    connection = open_database(inputs)
    try:
        with connection:
            connection.execute("CREATE TABLE half_built (id INTEGER PRIMARY KEY)")
    finally:
        connection.close()
    raise RuntimeError("SYNTHETIC-ERROR-MESSAGE")


def write_to_the_timeline(inputs: LayerInputs) -> dict[str, int]:
    """A fake layer that breaks the rule and tries to change the timeline it reads."""
    connection = open_database(inputs)
    try:
        with connection:
            connection.execute("DELETE FROM timeline.entries")
    finally:
        connection.close()
    return {}


ENTRY_KINDS = AnalysisLayer(
    name="entry_kinds", kind=FACTUAL, rules_version="1", dependencies=(), build=count_entries_by_kind
)
PROMPT_JUDGMENTS = AnalysisLayer(
    name="prompt_judgments",
    kind=JUDGMENTAL,
    rules_version="1",
    dependencies=(Dependency(layer="entry_kinds", rules_version="1"),),
    build=judge_prompts,
)


def register(monkeypatch: pytest.MonkeyPatch, *layers: AnalysisLayer) -> None:
    """Make these the layers goodall knows, for this test only."""
    monkeypatch.setattr(analysis_layers, "LAYERS", tuple(layers))


def replace_build(layer: AnalysisLayer, build: Callable[[LayerInputs], dict[str, int]]) -> AnalysisLayer:
    return AnalysisLayer(layer.name, layer.kind, layer.rules_version, layer.dependencies, build)


# ---------------------------------------------------------------------------
# A factual layer


def test_a_factual_layer_is_built_in_its_own_folder_and_leaves_raw_records_record_repo_and_timeline_unchanged(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS)
    log_directory_before = fingerprint(eval_account.log_directory)
    record_repo_before = fingerprint(eval_account.record_repo)

    analyze = run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    layer_folder = eval_account.analyses_folder / "entry_kinds"
    assert [path.name for path in eval_account.analyses_folder.iterdir()] == ["entry_kinds"]
    assert [path.name for path in layer_folder.iterdir()] == ["entry_kinds.sqlite3"]
    connection = sqlite3.connect(layer_folder / "entry_kinds.sqlite3")
    kinds = dict(connection.execute("SELECT kind, entry_count FROM kind_counts"))
    connection.close()
    assert kinds == {"message_text": 1, "typed_prompt": 1}
    assert fingerprint(eval_account.log_directory, leave_out=eval_account.analyses_folder) == log_directory_before
    assert fingerprint(eval_account.record_repo) == record_repo_before
    assert "entry_kinds" in analyze.standard_output


def describe_kinds(counts: dict[str, int]) -> list[str]:
    """A fake headline: one sentence built from the counts."""
    return [f"SYNTHETIC-HEADLINE {counts['kinds']} kinds."]


def test_a_layers_headline_is_built_from_its_counts_and_shown_after_them_but_not_in_json(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    with_headline = AnalysisLayer("entry_kinds", FACTUAL, "1", (), count_entries_by_kind, headline=describe_kinds)
    register(monkeypatch, with_headline)

    analyze = run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)
    as_json = run_goodall(["analyze", "entry_kinds", "--json"], SECOND_RUN_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    printed = analyze.standard_output
    assert "SYNTHETIC-HEADLINE 2 kinds." in printed
    assert printed.index("kinds  ") < printed.index("SYNTHETIC-HEADLINE")
    assert "SYNTHETIC-HEADLINE" not in as_json.standard_output


def test_a_layer_database_and_its_folders_are_readable_only_by_this_macos_user_account(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS)

    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    layer_folder = eval_account.analyses_folder / "entry_kinds"
    assert eval_account.analyses_folder.stat().st_mode & 0o777 == 0o700
    assert layer_folder.stat().st_mode & 0o777 == 0o700
    assert (layer_folder / "entry_kinds.sqlite3").stat().st_mode & 0o777 == 0o600


def test_a_layer_database_metadata_names_the_layer_and_every_version_it_was_built_from(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS, PROMPT_JUDGMENTS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    analyze = run_goodall(["analyze", "prompt_judgments", "--json"], SECOND_RUN_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    output = analyze.json_document()["output"]
    assert isinstance(output, str)
    metadata = read_metadata(Path(output))
    timeline_metadata = read_metadata(eval_account.timeline_file)
    assert metadata["layer"] == "prompt_judgments"
    assert metadata["kind"] == "judgmental"
    assert metadata["rules_version"] == "1"
    assert metadata["built_at"] == "2026-11-16T10:40:00.000000Z"
    assert metadata["timeline_schema_version"] == timeline_metadata["schema_version"]
    assert metadata["timeline_rules_version"] == timeline_metadata["timeline_rules_version"]
    assert metadata["entry_kinds_rules_version"] == "1"


def test_goodall_analyze_json_has_a_stable_shape(eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS)

    analyze = run_goodall(["analyze", "entry_kinds", "--json"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    assert analyze.json_document() == {
        "layer": "entry_kinds",
        "kind": "factual",
        "rules_version": "1",
        "output": str(eval_account.analyses_folder / "entry_kinds" / "entry_kinds.sqlite3"),
        "built_at": "2026-11-16T10:35:00.000000Z",
        "counts": {"kinds": 2},
        "warnings": [],
        "failures": [],
    }


def test_a_factual_layer_is_rebuilt_from_scratch_on_every_run(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    analyze = run_goodall(["analyze", "entry_kinds"], SECOND_RUN_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    database_file = eval_account.analyses_folder / "entry_kinds" / "entry_kinds.sqlite3"
    assert [path.name for path in database_file.parent.iterdir()] == ["entry_kinds.sqlite3"]
    assert read_metadata(database_file)["built_at"] == "2026-11-16T10:40:00.000000Z"


def test_a_failed_factual_build_keeps_the_previous_database(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)
    layer_folder = eval_account.analyses_folder / "entry_kinds"
    before = fingerprint(layer_folder)
    register(monkeypatch, replace_build(ENTRY_KINDS, fail_to_build))

    analyze = run_goodall(["analyze", "entry_kinds"], SECOND_RUN_AT)

    assert analyze.exit_code == exit_codes.ERROR
    assert fingerprint(layer_folder) == before
    assert "RuntimeError" in analyze.everything_printed
    assert "SYNTHETIC-ERROR-MESSAGE" not in analyze.everything_printed
    assert "Traceback" not in analyze.everything_printed


def test_a_layer_cannot_change_the_timeline_it_reads(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, replace_build(ENTRY_KINDS, write_to_the_timeline))
    timeline_before = fingerprint(eval_account.timeline_file.parent)

    analyze = run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.ERROR
    assert fingerprint(eval_account.timeline_file.parent) == timeline_before
    assert not (eval_account.analyses_folder / "entry_kinds" / "entry_kinds.sqlite3").exists()


def test_a_missing_timeline_is_built_before_the_layer_runs(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    eval_account.timeline_file.unlink()
    register(monkeypatch, ENTRY_KINDS)

    analyze = run_goodall(["analyze", "entry_kinds", "--json"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.everything_printed
    assert eval_account.timeline_file.is_file()
    assert analyze.json_document()["counts"] == {"kinds": 2}


# ---------------------------------------------------------------------------
# A judgmental layer


def test_a_judgmental_layer_keeps_every_run_in_a_folder_named_for_its_time(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS, PROMPT_JUDGMENTS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    first = run_goodall(["analyze", "prompt_judgments"], FIRST_RUN_AT)
    second = run_goodall(["analyze", "prompt_judgments", "--json"], SECOND_RUN_AT)

    assert first.exit_code == exit_codes.SUCCESS, first.everything_printed
    assert second.exit_code == exit_codes.SUCCESS, second.everything_printed
    layer_folder = eval_account.analyses_folder / "prompt_judgments"
    run_folders = sorted(path.name for path in layer_folder.iterdir())
    assert run_folders == ["20261116T103500.000000Z", "20261116T104000.000000Z"]
    for run_folder in run_folders:
        assert [path.name for path in (layer_folder / run_folder).iterdir()] == ["prompt_judgments.sqlite3"]
    assert second.json_document()["output"] == str(
        layer_folder / "20261116T104000.000000Z" / "prompt_judgments.sqlite3"
    )
    assert second.json_document()["counts"] == {"judgments": 2}


def test_a_failed_judgmental_run_adds_nothing_and_keeps_the_earlier_runs(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS, PROMPT_JUDGMENTS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)
    run_goodall(["analyze", "prompt_judgments"], FIRST_RUN_AT)
    layer_folder = eval_account.analyses_folder / "prompt_judgments"
    before = fingerprint(layer_folder)
    register(monkeypatch, ENTRY_KINDS, replace_build(PROMPT_JUDGMENTS, fail_to_build))

    analyze = run_goodall(["analyze", "prompt_judgments"], SECOND_RUN_AT)

    assert analyze.exit_code == exit_codes.ERROR
    assert fingerprint(layer_folder) == before
    assert [path.name for path in layer_folder.iterdir()] == ["20261116T103500.000000Z"]


# ---------------------------------------------------------------------------
# Refusals


def test_a_dependency_written_against_another_rules_version_is_refused(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    newer_entry_kinds = AnalysisLayer("entry_kinds", FACTUAL, "2", (), count_entries_by_kind)
    register(monkeypatch, newer_entry_kinds, PROMPT_JUDGMENTS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)

    analyze = run_goodall(["analyze", "prompt_judgments", "--json"], SECOND_RUN_AT)

    assert analyze.exit_code == exit_codes.ERROR
    failures = analyze.json_document()["failures"]
    assert isinstance(failures, list)
    assert failures[0]["kind"] == "analysis_layer_dependency_version_differs"
    assert "entry_kinds" in failures[0]["what_happened"]
    assert not (eval_account.analyses_folder / "prompt_judgments").exists()


def test_a_dependency_not_built_yet_is_refused_with_the_command_that_builds_it(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS, PROMPT_JUDGMENTS)

    analyze = run_goodall(["analyze", "prompt_judgments"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.ERROR
    assert "goodall analyze entry_kinds" in analyze.everything_printed
    assert not (eval_account.analyses_folder / "prompt_judgments").exists()


def test_a_dependency_built_by_older_rules_is_refused_until_it_is_built_again(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, ENTRY_KINDS, PROMPT_JUDGMENTS)
    run_goodall(["analyze", "entry_kinds"], FIRST_RUN_AT)
    upgraded_entry_kinds = AnalysisLayer("entry_kinds", FACTUAL, "2", (), count_entries_by_kind)
    upgraded_prompt_judgments = AnalysisLayer(
        "prompt_judgments", JUDGMENTAL, "2", (Dependency("entry_kinds", "2"),), judge_prompts
    )
    register(monkeypatch, upgraded_entry_kinds, upgraded_prompt_judgments)

    refused = run_goodall(["analyze", "prompt_judgments"], SECOND_RUN_AT)
    run_goodall(["analyze", "entry_kinds"], SECOND_RUN_AT)
    accepted = run_goodall(["analyze", "prompt_judgments"], SECOND_RUN_AT)

    assert refused.exit_code == exit_codes.ERROR
    assert "goodall analyze entry_kinds" in refused.everything_printed
    assert accepted.exit_code == exit_codes.SUCCESS, accepted.everything_printed


def test_an_unknown_layer_name_is_a_usage_error_that_lists_the_known_names(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(monkeypatch, ENTRY_KINDS, PROMPT_JUDGMENTS)

    analyze = run_goodall(["analyze", "no_such_layer"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.USAGE_ERROR
    assert "entry_kinds" in analyze.everything_printed
    assert "prompt_judgments" in analyze.everything_printed
    assert not eval_account.analyses_folder.exists()


def test_with_no_layer_registered_an_unknown_name_says_there_are_none_yet(eval_account: EvalAccount) -> None:
    analyze = run_goodall(["analyze", "no_such_layer", "--json"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.USAGE_ERROR
    document = analyze.json_document()
    assert document["layer"] is None
    failures = document["failures"]
    assert isinstance(failures, list)
    assert failures[0]["kind"] == "analysis_layer_unknown"


def test_an_invalid_registry_is_refused_before_anything_runs(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_a_work_block(eval_account)
    register(monkeypatch, AnalysisLayer("entry-kinds", FACTUAL, "1", (), count_entries_by_kind))

    analyze = run_goodall(["analyze", "entry-kinds"], FIRST_RUN_AT)

    assert analyze.exit_code == exit_codes.ERROR
    assert "entry-kinds" in analyze.everything_printed
    assert not eval_account.analyses_folder.exists()

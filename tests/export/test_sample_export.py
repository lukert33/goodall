"""Tests for the sample export generator, docs/export/sample_export.py (goodall-l0f).

The generator writes a made-up eval in a temporary folder and runs goodall's
own exports of it: the plain Scout export, the redacted one and the metadata
export. These tests run it the way a person would, as a script in a fresh
interpreter, into tmp_path, and check what each export promises in
docs/export/: that it finished, that it carries the current rules versions,
and that the redacted and metadata exports hold none of the made-up text
they are meant to keep out.

The script is run once for the whole module, because each run imports
Inspect three times and takes a while. Its HOME, CLAUDE_CONFIG_DIR,
CODEX_HOME and GOODALL_CONFIG_DIR are pointed at an empty folder the
script must leave untouched, so a script that forgot to point them into its
own temporary folder would be caught writing there. Nothing depends on the
bytes of the output: `built_at` and the Inspect versions in
goodall-export.json change on every run.

These tests need the optional `scout` extra and skip cleanly without it.
"""

import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from test_export_scout import needs_scout, read_transcripts

from goodall.attribution.actor_labels import ACTOR_LABEL_RULES_VERSION
from goodall.attribution.human_actions import RULES_VERSION as HUMAN_ACTION_RULES_VERSION
from goodall.core.runner import Command, CommandResult, RealRunner
from goodall.export.metadata_export import METADATA_EXPORT_RULES_VERSION
from goodall.export.redaction import REDACTION_POLICY_VERSION
from goodall.export.scout_additions import EXPORT_RULES_VERSION

# This file sits in tests/export/, so the repository root is three levels up.
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
GENERATOR = REPOSITORY_ROOT / "docs" / "export" / "sample_export.py"


def load_generator() -> ModuleType:
    """The generator as a module, for its made-up markers and record ids."""
    spec = importlib.util.spec_from_file_location("sample_export", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the script's dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def repository_status() -> str:
    """What git sees changed in the checkout, untracked files included."""
    result = RealRunner().run(Command(["git", "status", "--porcelain"], working_directory=REPOSITORY_ROOT))
    assert result.succeeded, result.standard_error
    return result.standard_output


def files_under(folder: Path) -> list[Path]:
    found = []
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            found.append(path)
    return found


@dataclass
class SampleRun:
    result: CommandResult
    output_folder: Path
    outer_home: Path
    outer_temporary_folder: Path
    status_before: str
    status_after: str


@pytest.fixture(scope="module")
def sample_run(tmp_path_factory: pytest.TempPathFactory) -> SampleRun:
    if importlib.util.find_spec("inspect_scout") is None:
        pytest.skip("needs the optional scout extra: uv sync --extra scout")
    folder = tmp_path_factory.mktemp("sample")
    outer_home = folder / "outer-home"
    outer_temporary_folder = folder / "outer-temporary"
    outer_home.mkdir()
    outer_temporary_folder.mkdir()
    output_folder = folder / "sample-export"
    status_before = repository_status()
    result = RealRunner().run(
        Command(
            [sys.executable, str(GENERATOR), str(output_folder)],
            extra_environment={
                "HOME": str(outer_home),
                "CLAUDE_CONFIG_DIR": str(outer_home / ".claude"),
                "CODEX_HOME": str(outer_home / ".codex"),
                "GOODALL_CONFIG_DIR": str(outer_home / "goodall-config"),
                "TMPDIR": str(outer_temporary_folder),
            },
            working_directory=REPOSITORY_ROOT,
            timeout_seconds=600,
        )
    )
    return SampleRun(result, output_folder, outer_home, outer_temporary_folder, status_before, repository_status())


def everything_in_database(database: Path) -> str:
    """All the text an analyst can read from a Scout database, and all the bytes of its files, as one text."""
    everything = ""
    for transcript in read_transcripts(database).values():
        everything += transcript.model_dump_json()
    for written in files_under(database):
        everything += written.read_bytes().decode("utf-8", errors="replace")
    return everything


def everything_in_folder(folder: Path) -> str:
    everything = ""
    for written in files_under(folder):
        everything += written.read_bytes().decode("utf-8", errors="replace")
    return everything


def stamp(folder: Path) -> dict[str, Any]:
    stamp_document: dict[str, Any] = json.loads((folder / "goodall-export.json").read_text())
    return stamp_document


@needs_scout
def test_the_generator_exits_0_and_writes_the_three_finished_exports(sample_run: SampleRun) -> None:
    result = sample_run.result
    assert result.succeeded, result.standard_output + result.standard_error
    output = sample_run.output_folder
    assert stamp(output / "scout")["built_by"] == "goodall export scout"
    assert stamp(output / "scout")["redaction_policy_version"] is None
    assert stamp(output / "scout-redacted")["redaction_policy_version"] == REDACTION_POLICY_VERSION
    assert stamp(output / "metadata")["built_by"] == "goodall export metadata"
    assert (output / "metadata" / "timeline.json").is_file()
    assert (output / "metadata" / "README.md").is_file()
    assert read_transcripts(output / "scout"), "the plain Scout export holds no transcript"
    assert read_transcripts(output / "scout-redacted"), "the redacted Scout export holds no transcript"


@needs_scout
def test_the_made_up_eval_it_exported_is_beside_the_exports_and_says_it_is_made_up(sample_run: SampleRun) -> None:
    made_up_eval = sample_run.output_folder / "made-up-eval"
    assert "made-up" in (made_up_eval / "record-repo" / "eval.toml").read_text()
    assert files_under(made_up_eval / "log-directory" / "transcripts")


@needs_scout
def test_every_scout_transcript_carries_the_current_rules_versions(sample_run: SampleRun) -> None:
    for database in ["scout", "scout-redacted"]:
        transcripts = read_transcripts(sample_run.output_folder / database)
        assert transcripts, f"{database} holds no transcript"
        for transcript_id, transcript in transcripts.items():
            versions = (
                transcript.metadata["goodall_actor_label_rules_version"],
                transcript.metadata["goodall_human_action_rules_version"],
                transcript.metadata["goodall_export_rules_version"],
            )
            expected = (ACTOR_LABEL_RULES_VERSION, HUMAN_ACTION_RULES_VERSION, EXPORT_RULES_VERSION)
            assert versions == expected, f"{database} {transcript_id}"


@needs_scout
def test_the_metadata_export_carries_the_current_rules_version(sample_run: SampleRun) -> None:
    timeline = json.loads((sample_run.output_folder / "metadata" / "timeline.json").read_text())
    assert timeline["rule_versions"]["metadata_export_rules_version"] == METADATA_EXPORT_RULES_VERSION


@needs_scout
def test_the_plain_export_holds_what_redaction_replaces_so_the_test_below_means_something(
    sample_run: SampleRun,
) -> None:
    generator = load_generator()
    everything = everything_in_database(sample_run.output_folder / "scout")
    for marker in generator.REDACTION_MARKERS:
        assert marker in everything, marker


@needs_scout
def test_the_redacted_export_holds_nothing_redaction_replaces_and_no_notes_prose(sample_run: SampleRun) -> None:
    generator = load_generator()
    everything = everything_in_database(sample_run.output_folder / "scout-redacted")
    for marker in [*generator.REDACTION_MARKERS, generator.NOTE_MARKER]:
        assert marker not in everything, marker


@needs_scout
def test_the_metadata_export_holds_no_text_anyone_wrote_and_no_raw_ids_or_paths(sample_run: SampleRun) -> None:
    generator = load_generator()
    everything = everything_in_folder(sample_run.output_folder / "metadata")
    for marker in generator.TEXT_MARKERS + generator.REDACTION_MARKERS + generator.RAW_IDS_AND_PATHS:
        assert marker not in everything, marker


@needs_scout
def test_the_generator_writes_nothing_outside_the_output_folder(sample_run: SampleRun) -> None:
    assert sample_run.result.succeeded, "a run that failed proves nothing about where it writes"
    assert files_under(sample_run.outer_home) == []
    assert files_under(sample_run.outer_temporary_folder) == [], "the temporary eval was not deleted"
    assert sample_run.status_after == sample_run.status_before

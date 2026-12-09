"""Unit tests for goodall.capture.work_block_deletion's reading of `analyses/`, and how delete_command words it.

`goodall delete` finds analysis layers by walking the log directory, because
capture may not import goodall.analysis (AGENTS.md invariant 8). These tests
build the folders a factual layer, a judgmental layer and an interrupted
build leave, in tmp_path, and check how each is sorted. The outside-in tests
are in test_delete_work_block.py, and, for the runs of the model-written
work block summary, in tests/analysis/test_model_written_summary.py.
"""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from goodall.capture import delete_command, records, work_block_deletion
from goodall.core.derived_folders import ANALYSES_FOLDER_NAME

WORK_BLOCK_ID = "20261116T093000Z-ada-lovelace-1a2b3c4d"
OTHER_WORK_BLOCK_ID = "20261116T140000Z-ada-lovelace-5e6f7a8b"


def write_file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"synthetic\n")
    return path


def write_run(run_folder: Path, layer_name: str, work_block_id: str | None) -> Path:
    """Write a judgmental run as goodall.analysis.analyze_command lays one out: a database with a `metadata` table.

    `work_block_id` is the key a run about one work block carries in its
    metadata; None writes a run about no one work block.
    """
    run_folder.mkdir(parents=True)
    write_file(run_folder / "summary.md")
    metadata = {"layer": layer_name, "kind": "judgmental"}
    if work_block_id is not None:
        metadata["work_block_id"] = work_block_id
    connection = sqlite3.connect(run_folder / f"{layer_name}.sqlite3")
    try:
        with connection:
            connection.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            connection.executemany("INSERT INTO metadata (key, value) VALUES (?, ?)", list(metadata.items()))
    finally:
        connection.close()
    return run_folder


def test_a_log_directory_without_analyses_has_no_analysis_layer_files(tmp_path: Path) -> None:
    found = work_block_deletion.find_analysis_layer_files(tmp_path, WORK_BLOCK_ID)

    assert found == work_block_deletion.AnalysisLayerFiles()


def test_a_factual_layer_database_and_what_an_interrupted_build_left_are_found_and_other_files_are_not(
    tmp_path: Path,
) -> None:
    layer_folder = tmp_path / ANALYSES_FOLDER_NAME / "document_fidelity"
    database = write_file(layer_folder / "document_fidelity.sqlite3")
    temporary = write_file(layer_folder / ".document_fidelity.sqlite3.1a2b3c4d.goodall-tmp")
    journal = write_file(layer_folder / ".document_fidelity.sqlite3.1a2b3c4d.goodall-tmp-journal")
    write_file(layer_folder / ".DS_Store")
    write_file(layer_folder / "notes.txt")
    write_file(tmp_path / ANALYSES_FOLDER_NAME / "stray.sqlite3")

    found = work_block_deletion.find_analysis_layer_files(tmp_path, WORK_BLOCK_ID)

    assert sorted(found.places) == sorted([database, temporary, journal])
    assert found.layer_names == ["document_fidelity"]
    assert found.judgmental_runs == {}
    assert found.problems == []


def test_judgmental_runs_about_no_one_work_block_are_counted_to_leave_in_place_and_never_listed_to_delete(
    tmp_path: Path,
) -> None:
    layer_folder = tmp_path / ANALYSES_FOLDER_NAME / "prompt_judgments"
    write_run(layer_folder / "20261116T103500.000000Z", "prompt_judgments", None)
    write_run(layer_folder / "20261116T104000.000000Z", "prompt_judgments", None)
    # A run that was interrupted is a folder whose name starts with a dot.
    write_run(layer_folder / ".20261116T104500.000000Z.1a2b3c4d.goodall-tmp", "prompt_judgments", None)

    found = work_block_deletion.find_analysis_layer_files(tmp_path, WORK_BLOCK_ID)

    assert found.places == []
    assert found.layer_names == []
    assert found.judgmental_runs == {"prompt_judgments": 3}
    assert found.judgmental_runs_to_delete == []
    assert found.problems == []


def test_judgmental_runs_about_the_deleted_work_block_are_listed_to_delete_whole_interrupted_ones_too(
    tmp_path: Path,
) -> None:
    layer_folder = tmp_path / ANALYSES_FOLDER_NAME / "work_block_summary"
    about_it = write_run(layer_folder / "20261116T110000.000000Z", "work_block_summary", WORK_BLOCK_ID)
    interrupted = write_run(
        layer_folder / ".20261116T110500.000000Z.1a2b3c4d.goodall-tmp", "work_block_summary", WORK_BLOCK_ID
    )
    write_run(layer_folder / "20261116T150000.000000Z", "work_block_summary", OTHER_WORK_BLOCK_ID)

    found = work_block_deletion.find_analysis_layer_files(tmp_path, WORK_BLOCK_ID)

    assert found.judgmental_runs_to_delete == [interrupted, about_it]
    assert found.judgmental_runs == {"work_block_summary": 1}
    assert found.places == []
    assert found.problems == []


def test_a_run_whose_database_cannot_be_read_is_a_problem_since_it_may_be_about_the_work_block(
    tmp_path: Path,
) -> None:
    run_folder = tmp_path / ANALYSES_FOLDER_NAME / "work_block_summary" / "20261116T110000.000000Z"
    write_file(run_folder / "work_block_summary.sqlite3")

    found = work_block_deletion.find_analysis_layer_files(tmp_path, WORK_BLOCK_ID)

    assert found.judgmental_runs_to_delete == []
    [problem] = found.problems
    assert str(run_folder) in problem


def test_a_run_folder_without_a_database_is_left_in_place_without_a_problem(tmp_path: Path) -> None:
    # What a run interrupted before its database was made leaves: an empty folder.
    run_folder = tmp_path / ANALYSES_FOLDER_NAME / "work_block_summary" / ".20261116T110000.000000Z.1a2b.goodall-tmp"
    run_folder.mkdir(parents=True)

    found = work_block_deletion.find_analysis_layer_files(tmp_path, WORK_BLOCK_ID)

    assert found.judgmental_runs_to_delete == []
    assert found.judgmental_runs == {"work_block_summary": 1}
    assert found.problems == []


def test_a_layer_folder_that_is_a_link_is_not_followed(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    write_file(elsewhere / "document_fidelity.sqlite3")
    analyses = tmp_path / "logs" / ANALYSES_FOLDER_NAME
    analyses.mkdir(parents=True)
    (analyses / "document_fidelity").symlink_to(elsewhere, target_is_directory=True)

    found = work_block_deletion.find_analysis_layer_files(tmp_path / "logs", WORK_BLOCK_ID)

    assert found == work_block_deletion.AnalysisLayerFiles()


def test_the_runs_left_in_place_are_counted_and_named_with_a_next_step() -> None:
    failure = work_block_deletion.judgmental_runs_left_failure({"prompt_judgments": 2, "block_summaries": 1})

    assert failure.kind == "judgmental_analysis_runs_left"
    assert "3 run(s)" in failure.what_happened
    assert "(block_summaries, prompt_judgments)" in failure.what_happened
    assert "about no one work block" in failure.why


def a_plan(layer_names: list[str], file_count: int) -> work_block_deletion.DeletionPlan:
    machine = records.MachineFacts("synthetic-mac", None, "0.0.0", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine,
        ended_at=datetime(2026, 11, 16, 10, 30, tzinfo=UTC),
        end_state="stopped",
    )
    plan = work_block_deletion.DeletionPlan(work_block_deletion.WorkBlockToDelete(record, None, None))
    plan.analysis_layer_names = layer_names
    plan.kinds.append(work_block_deletion.KindToDelete(work_block_deletion.ANALYSIS_LAYERS, [], file_count))
    return plan


def test_the_words_for_several_analysis_layers_give_the_command_for_each() -> None:
    plan = a_plan(["document_fidelity", "entry_kinds"], 2)

    words = delete_command.describe_kind(plan, plan.kinds[0])

    assert words == "2 files; build them again with goodall analyze document_fidelity, goodall analyze entry_kinds"


def test_the_words_for_one_analysis_layer_give_its_command() -> None:
    plan = a_plan(["document_fidelity"], 1)

    words = delete_command.describe_kind(plan, plan.kinds[0])

    assert words == "1 file; build it again with goodall analyze document_fidelity"

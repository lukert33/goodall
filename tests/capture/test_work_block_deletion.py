"""Unit tests for goodall.capture.work_block_deletion's reading of `analyses/`, and how delete_command words it.

`goodall delete` finds analysis layers by walking the log directory, because
capture may not import goodall.analysis (AGENTS.md invariant 8). These tests
build the folders a factual layer, a judgmental layer and an interrupted
build leave, in tmp_path, and check how each is sorted. The outside-in tests
are in test_delete_work_block.py.
"""

from datetime import UTC, datetime
from pathlib import Path

from goodall.capture import delete_command, records, work_block_deletion
from goodall.core.derived_folders import ANALYSES_FOLDER_NAME


def write_file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"synthetic\n")
    return path


def test_a_log_directory_without_analyses_has_no_analysis_layer_files(tmp_path: Path) -> None:
    found = work_block_deletion.find_analysis_layer_files(tmp_path)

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

    found = work_block_deletion.find_analysis_layer_files(tmp_path)

    assert sorted(found.places) == sorted([database, temporary, journal])
    assert found.layer_names == ["document_fidelity"]
    assert found.judgmental_runs == {}
    assert found.problems == []


def test_judgmental_runs_are_counted_to_leave_in_place_and_never_listed_to_delete(tmp_path: Path) -> None:
    layer_folder = tmp_path / ANALYSES_FOLDER_NAME / "prompt_judgments"
    write_file(layer_folder / "20261116T103500.000000Z" / "prompt_judgments.sqlite3")
    write_file(layer_folder / "20261116T104000.000000Z" / "prompt_judgments.sqlite3")
    # A run that was interrupted is a folder whose name starts with a dot.
    write_file(layer_folder / ".20261116T104500.000000Z.1a2b3c4d.goodall-tmp" / "prompt_judgments.sqlite3")

    found = work_block_deletion.find_analysis_layer_files(tmp_path)

    assert found.places == []
    assert found.layer_names == []
    assert found.judgmental_runs == {"prompt_judgments": 3}


def test_a_layer_folder_that_is_a_link_is_not_followed(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    write_file(elsewhere / "document_fidelity.sqlite3")
    analyses = tmp_path / "logs" / ANALYSES_FOLDER_NAME
    analyses.mkdir(parents=True)
    (analyses / "document_fidelity").symlink_to(elsewhere, target_is_directory=True)

    found = work_block_deletion.find_analysis_layer_files(tmp_path / "logs")

    assert found == work_block_deletion.AnalysisLayerFiles()


def test_the_runs_left_in_place_are_counted_and_named_with_a_next_step() -> None:
    failure = work_block_deletion.judgmental_runs_left_failure({"prompt_judgments": 2, "block_summaries": 1})

    assert failure.kind == "judgmental_analysis_runs_left"
    assert "3 run(s)" in failure.what_happened
    assert "(block_summaries, prompt_judgments)" in failure.what_happened
    assert "A later version of goodall will delete" in failure.what_to_do_next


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

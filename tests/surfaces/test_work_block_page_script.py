"""Tests of the work block page's own script: which work block shows first, which rows, and the sentences.

The page's script has a portable part, src/goodall/surfaces/work_block_page.js,
with no page code in it. As tests/surfaces/test_mistake_form_script.py does
for the mistake form, these tests run its functions with `osascript -l
JavaScript`, handing them the document goodall writes into the page, built
by goodall's own code from a made-up account.

They are skipped where there is no osascript, which includes the Linux
runners CI uses; CI's Mac job runs them.
"""

import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from goodall.attribution import timeline, work_block_summary
from goodall.surfaces import pages, work_block_page
from work_block_account import Account, make_account, write_work_block

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the work block page's script is run with osascript, which only macOS has",
)

FIRST_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
SECOND_AT = datetime(2026, 12, 7, 14, 0, 0, tzinfo=UTC)
SECOND_SESSION_ID = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"

# Runs in osascript after the portable part: `ask` names the function to call.
DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  var data = input.document;
  if (input.ask === "starting") {
    return JSON.stringify(startingWorkBlockId(data));
  }
  if (input.ask === "label") {
    var block = workBlockWithId(data, input.work_block_id);
    return workBlockLabel(block, function (iso) { return "at " + iso; });
  }
  var chosen = workBlockWithId(data, input.work_block_id);
  if (input.ask === "kinds") {
    var kinds = [];
    var rows = rowsToShow(chosen, input.show_tool_runs);
    for (var index = 0; index < rows.length; index++) { kinds.push(rows[index].kind); }
    return JSON.stringify(kinds);
  }
  if (input.ask === "held") { return whatItHeld(chosen); }
  if (input.ask === "left_out") { return whatWasLeftOut(chosen); }
  if (input.ask === "empty") { return emptyWorkBlockWords(chosen); }
  return "unknown question";
}
"""


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("work-block-page-script") / "driver.js"
    script.write_text(pages.packaged_text("work_block_page.js") + "\n" + DRIVER)
    return script


@pytest.fixture(scope="module")
def made_up_document(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """The page's document for two work blocks of a made-up account, the second with a note and a mistake."""
    tmp_path = tmp_path_factory.mktemp("work-block-page-account")
    with pytest.MonkeyPatch.context() as monkeypatch:
        account: Account = make_account(tmp_path, monkeypatch)
        write_work_block(account, FIRST_AT)
        write_work_block(account, SECOND_AT, session_id=SECOND_SESSION_ID, with_note=True, with_mistake=True)
        build = timeline.build_timeline(account.log_directory, account.record_repo, SECOND_AT)
        assert build.built
        summaries = work_block_summary.summarize_work_blocks(
            account.log_directory, account.record_repo, build.timeline_file
        )
    document = work_block_page.page_document(summaries, summaries[1].id, "code", [])
    # Through JSON as the page reads it, so only plain values are left.
    plain: dict[str, Any] = json.loads(json.dumps(document))
    return plain


def ask(driver_script: Path, document: dict[str, Any], question: str, **more: object) -> str:
    driver_input = json.dumps({"document": document, "ask": question, **more})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    # osascript ends what `run` returns with one line break of its own.
    return completed.stdout[:-1] if completed.stdout.endswith("\n") else completed.stdout


def test_the_work_block_goodall_chose_is_shown_first(driver_script: Path, made_up_document: dict[str, Any]) -> None:
    chosen_id = made_up_document["work_blocks"][1]["id"]

    assert json.loads(ask(driver_script, made_up_document, "starting")) == chosen_id


def test_a_chosen_id_the_page_does_not_hold_falls_back_to_the_newest(
    driver_script: Path, made_up_document: dict[str, Any]
) -> None:
    document = dict(made_up_document, selected_work_block_id="20200101T000000Z-nobody-00000000")

    assert json.loads(ask(driver_script, document, "starting")) == made_up_document["work_blocks"][0]["id"]


def test_a_page_with_no_work_blocks_starts_with_none(driver_script: Path, made_up_document: dict[str, Any]) -> None:
    document = dict(made_up_document, work_blocks=[], selected_work_block_id=None)

    assert json.loads(ask(driver_script, document, "starting")) is None


def test_the_picker_label_gives_the_moment_how_long_it_ran_and_the_workstream(
    driver_script: Path, made_up_document: dict[str, Any]
) -> None:
    block = made_up_document["work_blocks"][0]

    label = ask(driver_script, made_up_document, "label", work_block_id=block["id"])

    assert label == f"at {block['started_at']}, 30 min, research"


def test_tool_runs_can_be_hidden_and_nothing_else_is(driver_script: Path, made_up_document: dict[str, Any]) -> None:
    block_id = made_up_document["work_blocks"][0]["id"]

    with_tools = json.loads(ask(driver_script, made_up_document, "kinds", work_block_id=block_id, show_tool_runs=True))
    without_tools = json.loads(
        ask(driver_script, made_up_document, "kinds", work_block_id=block_id, show_tool_runs=False)
    )

    assert with_tools == ["prompt", "tool_run", "reply", "note", "mistake"]
    assert without_tools == ["prompt", "reply", "note", "mistake"]


def test_what_a_work_block_held_is_one_sentence_with_the_right_plurals(
    driver_script: Path, made_up_document: dict[str, Any]
) -> None:
    block_id = made_up_document["work_blocks"][0]["id"]

    assert ask(driver_script, made_up_document, "held", work_block_id=block_id) == (
        "1 prompt, 1 reply, 2 tool calls, 1 note and 1 marked mistake."
    )


def test_what_the_rows_leave_out_is_said_and_empty_when_nothing_is_left_out(
    driver_script: Path, made_up_document: dict[str, Any]
) -> None:
    block_id = made_up_document["work_blocks"][0]["id"]
    nothing_left_out = json.loads(json.dumps(made_up_document))
    for block in nothing_left_out["work_blocks"]:
        block["left_out"] = {"reasoning": 0}

    assert ask(driver_script, made_up_document, "left_out", work_block_id=block_id) == (
        "Not shown: 1 of the agent's reasoning."
    )
    assert ask(driver_script, nothing_left_out, "left_out", work_block_id=block_id) == ""


def test_a_work_block_with_no_rows_says_so(driver_script: Path, made_up_document: dict[str, Any]) -> None:
    emptied = json.loads(json.dumps(made_up_document))
    emptied["work_blocks"][0]["rows"] = []

    assert "found nothing to show" in ask(
        driver_script, emptied, "empty", work_block_id=emptied["work_blocks"][0]["id"]
    )
    assert ask(driver_script, made_up_document, "empty", work_block_id=made_up_document["work_blocks"][1]["id"]) == ""


def test_copies_of_another_sessions_records_are_said_as_not_shown(
    driver_script: Path, made_up_document: dict[str, Any]
) -> None:
    block_id = made_up_document["work_blocks"][0]["id"]
    with_copies = json.loads(json.dumps(made_up_document))
    with_copies["work_blocks"][0]["left_out"] = {"reasoning": 0, "records copied from another session": 7}

    assert ask(driver_script, with_copies, "left_out", work_block_id=block_id) == (
        "Not shown: 7 records copied from another session."
    )

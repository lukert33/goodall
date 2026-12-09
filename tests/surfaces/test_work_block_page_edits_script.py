"""Tests of the work block page's retrospective script: what a person changed, and the file it becomes.

The script's portable part is src/goodall/surfaces/work_block_page_edits.js (after
page_toml.js and page_secrets.js). As tests/surfaces/test_mistake_form_script.py does,
these tests run its functions with `osascript -l JavaScript` and hand the file it
writes to goodall's own reader (goodall.surfaces.retrospective), so the page and goodall
cannot drift apart unnoticed. Skipped where there is no osascript; CI's Mac job runs them.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from goodall.capture import records
from goodall.core.terminal import Failure
from goodall.surfaces import pages, retrospective, summary_request

CODE = "0123456789abcdef"

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the page's script is run with osascript, which only macOS has",
)

DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  if (input.ask === "changed") {
    return JSON.stringify(changedFields(input.mistake, input.draft));
  }
  if (input.ask === "file") {
    return editFileText(input.edit, input.code, input.schema_version);
  }
  if (input.ask === "problems") {
    return JSON.stringify(problemsInWords(input.words, input.maximum));
  }
  if (input.ask === "choices") {
    return JSON.stringify(originChoices(input.block, function (iso) { return iso; }));
  }
  return "unknown question";
}
"""

ADDRESS = {
    "kept_in": "log_directory",
    "path": "transcripts/p/s.jsonl",
    "position": 3,
    "content_block": 0,
    "kind": "typed_prompt",
}
MISTAKE: dict[str, Any] = {
    "id": "20261207T094200Z-ada-lovelace-abcd1234",
    "text": "The agent changed dates.",
    "impact": "unknown",
    "made_by": "unknown",
    "caught": "unknown",
    "postmortem_summary": None,
    "mistake_origin": [],
}


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("edits-script") / "driver.js"
    text = ""
    for name in ["page_toml.js", "page_secrets.js", "work_block_page_edits.js"]:
        text += pages.packaged_text(name) + "\n"
    script.write_text(text + DRIVER)
    return script


def ask(driver_script: Path, question: str, **more: object) -> str:
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), json.dumps({"ask": question, **more})],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout[:-1] if completed.stdout.endswith("\n") else completed.stdout


def draft_like(mistake: dict[str, Any], **changed: Any) -> dict[str, Any]:
    draft = {key: mistake[key] for key in ["text", "impact", "made_by", "caught"]}
    draft["postmortem_summary"] = mistake["postmortem_summary"] or ""
    draft["mistake_origin"] = list(mistake["mistake_origin"])
    draft.update(changed)
    return draft


def read_back(tmp_path: Path, text: str) -> retrospective.PageEdit | summary_request.SummaryAsked | Failure | None:
    saved = tmp_path / "goodall-mistake-edit.toml"
    saved.write_text(text)
    return retrospective.read_edit_file(saved, CODE)


def test_only_what_the_person_changed_is_sent(driver_script: Path) -> None:
    draft = draft_like(MISTAKE, impact="costly_fix", postmortem_summary="Why it happened.")

    changes = json.loads(ask(driver_script, "changed", mistake=MISTAKE, draft=draft))

    assert changes == {"impact": "costly_fix", "postmortem_summary": "Why it happened."}


def test_nothing_changed_sends_nothing(driver_script: Path) -> None:
    assert json.loads(ask(driver_script, "changed", mistake=MISTAKE, draft=draft_like(MISTAKE))) == {}


def test_a_change_goodall_reads_back_exactly(driver_script: Path, tmp_path: Path) -> None:
    changes = {
        "text": 'The agent "changed" dates\nwithout asking.',
        "impact": "harm_beyond_the_project",
        "made_by": "hybrid",
        "caught": "downstream",
        "postmortem_summary": "Why.",
        "mistake_origin": [ADDRESS],
    }
    edit = {"action": "change", "mistake_id": MISTAKE["id"], "changes": changes}

    text = ask(driver_script, "file", edit=edit, code=CODE, schema_version=1)
    reading = read_back(tmp_path, text)

    assert isinstance(reading, retrospective.PageEdit)
    assert reading.action == "change"
    assert reading.mistake_id == MISTAKE["id"]
    assert reading.changes.text == changes["text"]
    assert (reading.changes.impact, reading.changes.made_by, reading.changes.caught) == (
        "harm_beyond_the_project",
        "hybrid",
        "downstream",
    )
    assert reading.changes.mistake_origin == (
        records.MistakeOrigin("log_directory", "transcripts/p/s.jsonl", 3, 0, "typed_prompt"),
    )


def test_untracing_is_an_empty_origin_goodall_reads_as_untraced(driver_script: Path, tmp_path: Path) -> None:
    edit = {"action": "change", "mistake_id": MISTAKE["id"], "changes": {"mistake_origin": []}}

    reading = read_back(tmp_path, ask(driver_script, "file", edit=edit, code=CODE, schema_version=1))

    assert isinstance(reading, retrospective.PageEdit)
    assert reading.changes.untraced is True
    assert reading.changes.mistake_origin is None


def test_a_mark_and_a_restore_goodall_reads_back(driver_script: Path, tmp_path: Path) -> None:
    mark = read_back(
        tmp_path, ask(driver_script, "file", edit={"action": "mark", "text": "It broke."}, code=CODE, schema_version=1)
    )
    restore_edit = {"action": "restore", "mistake_id": MISTAKE["id"], "version": "a" * 40}
    restore = read_back(tmp_path, ask(driver_script, "file", edit=restore_edit, code=CODE, schema_version=1))

    assert isinstance(mark, retrospective.PageEdit) and mark.text == "It broke."
    assert isinstance(restore, retrospective.PageEdit) and restore.version == "a" * 40


def test_a_request_for_a_model_written_summary_goodall_reads_back(driver_script: Path, tmp_path: Path) -> None:
    work_block_id = "20261207T093000Z-ada-lovelace-7f3a9c2e"
    turn_on = {"action": "summarize", "work_block_id": work_block_id, "remote_model": "sonnet"}
    just_ask = {"action": "summarize", "work_block_id": work_block_id}

    first = read_back(tmp_path, ask(driver_script, "file", edit=turn_on, code=CODE, schema_version=1))
    second = read_back(tmp_path, ask(driver_script, "file", edit=just_ask, code=CODE, schema_version=1))

    assert first == summary_request.SummaryAsked(work_block_id, "sonnet")
    assert second == summary_request.SummaryAsked(work_block_id, None)


def test_the_page_finds_the_problems_goodall_would(driver_script: Path) -> None:
    long_words = "x" * 6000
    problems = json.loads(
        ask(driver_script, "problems", words={"text": "  ", "postmortem_summary": long_words}, maximum=5000)
    )
    secret = json.loads(ask(driver_script, "problems", words={"text": "key sk-ant-api03-" + "x" * 40}, maximum=5000))

    assert set(problems) == {"text", "postmortem_summary"}
    assert set(secret) == {"text"}


def test_only_entries_with_an_event_address_can_be_an_origin(driver_script: Path) -> None:
    block = {
        "rows": [
            {"at": "t1", "actor": "human", "what": "Asked the agent", "text": "Add it.", "address": ADDRESS},
            {"at": "t2", "actor": "ai", "what": "Used Bash", "text": None, "address": None},
        ]
    }

    choices = json.loads(ask(driver_script, "choices", block=block))

    assert [choice["address"] for choice in choices] == [ADDRESS]
    assert "Asked the agent" in choices[0]["label"]

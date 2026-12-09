"""Tests of the note form's own script: what the form would save, read back by goodall.

The form's script has a portable part, src/goodall/surfaces/note_form_note.js (with
page_toml.js before it), with no page code in it. These tests run those
functions with the JavaScript every Mac comes with, `osascript -l
JavaScript` (JavaScriptCore, the engine inside Safari), as
tests/surfaces/test_setup_page_script.py does for the setup page: a small driver
below starts from the document goodall writes into the form, makes the
changes a person would make, and returns the note file the form would save,
or the problems it would show. The note file goes back through goodall's
own reader, and the problems are compared with goodall's own checks, so the
form and goodall cannot drift apart unnoticed.

They are skipped where there is no osascript, which includes the Linux
runners CI uses; CI's Mac job runs them.
"""

import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from goodall.capture import records
from goodall.surfaces import note_form
from goodall.surfaces.note_form import SavedNote

CODE = "0123456789abcdef"
OPENED_AT = datetime(2026, 12, 1, 14, 5, 37, tzinfo=UTC)

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the note form's script is run with osascript, which only macOS has",
)

# Runs in osascript after the portable part. Each change is one thing a
# person does on the form, as the form's own handlers do it.
DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  var state = startingNote(input.starting);
  for (var index = 0; index < input.changes.length; index++) {
    var change = input.changes[index];
    if (change[0] === "text") state.text = change[1];
    if (change[0] === "earlier") moveEarlier(state, change[1]);
    if (change[0] === "back") backToOpening(state);
    if (change[0] === "field") setMomentFromField(state, change[1]);
    if (change[0] === "field_of_opening") setMomentFromField(state, localFieldValue(state.openedAt));
  }
  if (input.ask === "file") {
    return noteFileText(state, input.starting.one_time_code, input.starting.note_file_schema_version);
  }
  return JSON.stringify(problemsIn(state, input.starting.maximum_text_characters));
}
"""


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("note-form-script") / "driver.js"
    script.write_text(note_form.portable_script_text() + "\n" + DRIVER)
    return script


def starting_document() -> dict[str, Any]:
    return json.loads(json.dumps(note_form.form_document(CODE, OPENED_AT)))  # type: ignore[no-any-return]


def run_form_script(driver_script: Path, changes: list[list[Any]], ask: str) -> str:
    driver_input = json.dumps({"starting": starting_document(), "changes": changes, "ask": ask})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    # osascript ends what `run` returns with one line break of its own.
    return completed.stdout[:-1] if completed.stdout.endswith("\n") else completed.stdout


def saved_note(driver_script: Path, tmp_path: Path, changes: list[list[Any]]) -> SavedNote:
    """What goodall reads from the file the form would save after `changes`."""
    note_file = tmp_path / "goodall-note.toml"
    note_file.write_text(run_form_script(driver_script, changes, "file"))
    reading = note_form.read_note_file(note_file, CODE)
    assert isinstance(reading, SavedNote), reading
    return reading


def problems(driver_script: Path, changes: list[list[Any]]) -> dict[str, str]:
    return json.loads(run_form_script(driver_script, changes, "problems"))  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    "text",
    [
        "The agent proposed Postgres; I agreed.",
        'Several lines,\nwith "quotes", a back\\slash and a tab\there.\n\nAnd a blank line.',
        'Three quotes """ in a row, and one at the end"',
        "Ends with a backslash \\",
        "Accents and more: café, naïve, 東京, 🐒",
        "\n  Starts and ends with space  \n",
    ],
)
def test_goodall_reads_back_exactly_the_text_the_form_saves(driver_script: Path, tmp_path: Path, text: str) -> None:
    reading = saved_note(driver_script, tmp_path, [["text", text]])

    assert reading.text == text
    assert reading.occurred_at == OPENED_AT


def test_the_moment_starts_when_the_form_opened_and_moves_back_by_the_minutes_chosen(
    driver_script: Path, tmp_path: Path
) -> None:
    reading = saved_note(driver_script, tmp_path, [["text", "A note."], ["earlier", 5], ["earlier", 1]])

    assert reading.occurred_at == OPENED_AT - timedelta(minutes=6)


def test_back_to_opening_and_the_opening_minute_typed_in_both_give_the_exact_moment(
    driver_script: Path, tmp_path: Path
) -> None:
    moved_back = saved_note(driver_script, tmp_path, [["text", "A note."], ["earlier", 15], ["back"]])
    typed = saved_note(driver_script, tmp_path, [["text", "A note."], ["earlier", 15], ["field_of_opening"]])

    assert moved_back.occurred_at == OPENED_AT
    assert typed.occurred_at == OPENED_AT


def test_a_moment_typed_in_is_read_in_this_macs_local_time(driver_script: Path, tmp_path: Path) -> None:
    local_moment = (OPENED_AT - timedelta(hours=2)).astimezone()
    typed = local_moment.strftime("%Y-%m-%dT%H:%M")

    reading = saved_note(driver_script, tmp_path, [["text", "A note."], ["field", typed]])

    assert reading.occurred_at == local_moment.replace(second=0).astimezone(UTC)


def test_a_moment_later_than_the_form_opened_cannot_be_saved(driver_script: Path) -> None:
    later = (OPENED_AT + timedelta(minutes=2)).astimezone().strftime("%Y-%m-%dT%H:%M")

    found = problems(driver_script, [["text", "A note."], ["field", later]])

    assert set(found) == {"moment"}
    assert "later than when you opened this form" in found["moment"]


def test_an_unreadable_moment_and_an_empty_note_cannot_be_saved(driver_script: Path) -> None:
    found = problems(driver_script, [["text", "  \n "], ["field", "not a time"]])

    assert set(found) == {"text", "moment"}


def test_a_fresh_form_has_only_its_empty_note_to_fix(driver_script: Path) -> None:
    assert set(problems(driver_script, [])) == {"text"}


@pytest.mark.parametrize(
    "text",
    [
        "I emailed ada@example.org about it.",
        "Contact: grace.hopper@navy.mil",
        "The key was sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789",
        "token ghp_abcdefghijklmnopqrstuvwxyz0123456789AB",
        "github_pat_11ABCDEFG0123456789_abcdefghijklmnop",
        "AKIAABCDEFGHIJKLMNOP was in the log",
        "xoxb-1234567890-abcdef",
        "AIza" + "S" * 35,
        "ops_" + "A" * 60,
        "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 20,
        "-----BEGIN RSA PRIVATE KEY-----",
        "No address here, only an @ sign and a.dotted.name",
        "sk-short",
        "the user@localhost account",
        "A plain note about Postgres.",
    ],
)
def test_the_form_refuses_exactly_what_goodall_refuses_in_a_note(driver_script: Path, text: str) -> None:
    # Since ADR 0031 both keep an email address in a note's prose, and both
    # refuse what looks like a secret.
    note = records.build_note("ada-lovelace", OPENED_AT, OPENED_AT, text)
    goodall_refuses = bool(records.validate_record(note))

    found = problems(driver_script, [["text", text]])

    assert ("text" in found) == goodall_refuses, found


def test_the_form_saves_an_email_address_in_a_note_as_written(driver_script: Path, tmp_path: Path) -> None:
    text = "I emailed ada@example.org about it."

    assert problems(driver_script, [["text", text]]) == {}
    assert saved_note(driver_script, tmp_path, [["text", text]]).text == text

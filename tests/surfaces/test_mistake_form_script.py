"""Tests of the mistake form's own script: what the form would save, read back by goodall.

The form's script has a portable part, src/goodall/surfaces/mistake_form_mistake.js
(with page_toml.js and page_secrets.js before it), with no page code in
it. As tests/surfaces/test_note_form_script.py does for the note form,
these tests run those functions with `osascript -l JavaScript`: a small
driver below starts from the document goodall writes into the form, types
the person's words, and returns the file the form would save, or the
problems it would show. The file goes back through goodall's own reader,
and the problems are compared with goodall's own checks, so the form and
goodall cannot drift apart unnoticed.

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

from goodall.capture import records
from goodall.capture.mistake_command import check_mistake_text
from goodall.core.terminal import Failure
from goodall.surfaces import mistake_form

CODE = "0123456789abcdef"
OPENED_AT = datetime(2026, 12, 1, 14, 5, 37, tzinfo=UTC)

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the mistake form's script is run with osascript, which only macOS has",
)

# Runs in osascript after the portable part.
DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  var state = startingMistake(input.starting);
  state.text = input.text;
  if (input.ask === "file") {
    return mistakeFileText(state, input.starting.one_time_code, input.starting.mistake_file_schema_version);
  }
  if (input.ask === "opened_at") {
    return state.openedAt.toISOString();
  }
  return JSON.stringify(problemsIn(state, input.starting.maximum_text_characters));
}
"""


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("mistake-form-script") / "driver.js"
    script.write_text(mistake_form.portable_script_text() + "\n" + DRIVER)
    return script


def run_form_script(driver_script: Path, text: str, ask: str) -> str:
    starting = json.loads(json.dumps(mistake_form.form_document(CODE, OPENED_AT)))
    driver_input = json.dumps({"starting": starting, "text": text, "ask": ask})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    # osascript ends what `run` returns with one line break of its own.
    return completed.stdout[:-1] if completed.stdout.endswith("\n") else completed.stdout


def problems(driver_script: Path, text: str) -> dict[str, Any]:
    return json.loads(run_form_script(driver_script, text, "problems"))  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    "text",
    [
        "The agent pushed to main without asking.",
        'Several lines,\nwith "quotes", a back\\slash and a tab\there.\n\nAnd a blank line.',
        'Three quotes """ in a row, and one at the end"',
        "Accents and more: café, naïve, 東京, 🐒",
    ],
)
def test_goodall_reads_back_exactly_the_words_the_form_saves(driver_script: Path, tmp_path: Path, text: str) -> None:
    mistake_file = tmp_path / "goodall-mistake.toml"
    mistake_file.write_text(run_form_script(driver_script, text, "file"))

    assert mistake_form.read_mistake_file(mistake_file, CODE) == text


def test_the_form_starts_at_the_moment_goodall_marks_the_mistake(driver_script: Path) -> None:
    assert run_form_script(driver_script, "", "opened_at") == "2026-12-01T14:05:37.000Z"


@pytest.mark.parametrize(
    "text",
    [
        "I emailed ada@example.org the wrong draft.",
        "The key was sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789",
        "token ghp_abcdefghijklmnopqrstuvwxyz0123456789AB",
        "AKIAABCDEFGHIJKLMNOP was in the log",
        "-----BEGIN RSA PRIVATE KEY-----",
        "sk-short",
        "  \n ",
        "The agent deleted a failing test.",
    ],
)
def test_the_form_refuses_exactly_what_goodall_refuses_in_a_marked_mistake(driver_script: Path, text: str) -> None:
    # A marked mistake's prose may hold an email address, as a note's may
    # (ADR 0031), and both refuse what looks like a secret.
    goodall_refuses = isinstance(check_mistake_text(text), Failure)
    if not goodall_refuses:
        mistake = records.build_mistake("ada-lovelace", OPENED_AT, text)
        goodall_refuses = bool(records.validate_record(mistake))

    found = problems(driver_script, text)

    assert ("text" in found) == goodall_refuses, found


def test_a_fresh_form_has_only_its_empty_text_to_fix(driver_script: Path) -> None:
    assert set(problems(driver_script, "")) == {"text"}

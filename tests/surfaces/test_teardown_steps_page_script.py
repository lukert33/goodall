"""Tests of the teardown steps page's own script: the file it would save, read back by goodall.

As tests/surfaces/test_note_form_script.py does for the note form, these run
the page's portable part (page_toml.js, then teardown_steps_page.js) with the
JavaScript every Mac comes with, `osascript -l JavaScript`, and hand the
file it makes to goodall's own reader. Skipped where there is no osascript,
which includes the Linux runners CI uses; CI's Mac job runs them.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from goodall.capture import records
from goodall.surfaces import teardown_steps_page
from goodall.surfaces.teardown_steps_page import PageStep

CODE = "0123456789abcdef"
STEPS = [
    PageStep("final_export", "Make a final export.", built=False),
    PageStep("revoke_secrets", "Revoke keys.", built=True),
    PageStep("close_paid_accounts", "Close paid accounts.", built=True),
]

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the page's script is run with osascript, which only macOS has",
)

DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  if (input.ask === "file") {
    return stepsFileText(input.steps, input.choices, input.code, 1);
  }
  return JSON.stringify(stepsWithoutAChoice(input.steps, input.choices));
}
"""


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("teardown-steps-script") / "driver.js"
    script.write_text(teardown_steps_page.portable_script_text() + "\n" + DRIVER)
    return script


def run_script(driver_script: Path, choices: dict[str, str], ask: str) -> str:
    steps: list[dict[str, Any]] = []
    for step in STEPS:
        steps.append({"id": step.id, "what": step.what, "built": step.built})
    driver_input = json.dumps({"steps": steps, "choices": choices, "code": CODE, "ask": ask})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout[:-1] if completed.stdout.endswith("\n") else completed.stdout


def test_goodall_reads_back_the_choices_the_page_saves(driver_script: Path, tmp_path: Path) -> None:
    saved = tmp_path / "goodall-teardown-steps.toml"
    saved.write_text(
        run_script(driver_script, {"revoke_secrets": "confirmed", "close_paid_accounts": "skipped"}, "file")
    )

    reading = teardown_steps_page.read_file(saved, CODE, STEPS)

    assert reading is not None
    assert reading.failures == []
    assert reading.outcomes == [
        records.AccountStep("final_export", "not_built"),
        records.AccountStep("revoke_secrets", "confirmed"),
        records.AccountStep("close_paid_accounts", "skipped"),
    ]


def test_the_page_names_each_step_that_has_no_choice_yet(driver_script: Path) -> None:
    missing = json.loads(run_script(driver_script, {"revoke_secrets": "confirmed"}, "problems"))

    assert missing == ["close_paid_accounts"]


def test_goodall_refuses_a_file_that_leaves_a_step_out(tmp_path: Path) -> None:
    saved = tmp_path / "goodall-teardown-steps.toml"
    saved.write_text(
        f'schema_version = 1\none_time_code = "{CODE}"\n\n[[steps]]\nstep = "revoke_secrets"\noutcome = "confirmed"\n'
    )

    reading = teardown_steps_page.read_file(saved, CODE, STEPS)

    assert reading is not None
    [failure] = reading.failures
    assert "close_paid_accounts" in failure.what_happened

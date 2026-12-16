"""Tests of the insights approval page's own script: what would go, its sentence, and the file it would save.

As tests/surfaces/test_teardown_steps_page_script.py does, these run the
page's portable part (page_toml.js, then insights_approval_page.js) with the
JavaScript every Mac comes with, `osascript -l JavaScript`, and hand the
file it makes to goodall's own reader. Skipped where there is no osascript,
which includes the Linux runners CI uses; CI's Mac job runs them.
"""

import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from goodall.surfaces import insights_approval_page
from goodall.surfaces.insights_approval_page import AppChoice, ApprovalRequest, ProjectChoice

CODE = "0123456789abcdef"
APPS = [
    {"source": "claude", "name": "Claude Code", "arranged_in_folders": True},
    {"source": "codex", "name": "Codex", "arranged_in_folders": True},
    {"source": "antigravity", "name": "Antigravity", "arranged_in_folders": False},
]
FOLDERS = ["~/code/a", "~/code/b", "~/notes/c"]

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the page's script is run with osascript, which only macOS has",
)

DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  if (input.ask === "sentence") {
    return requestSentence(input.names, input.first, input.last);
  }
  if (input.ask === "file") {
    return answerFileText(input.outcome, input.sources, input.folders, input.code, 1);
  }
  if (input.ask === "going") {
    var going = appsThatWillGo(input.apps, input.appTicks, input.projectTicks);
    var sources = [];
    for (var index = 0; index < going.length; index++) { sources.push(going[index].source); }
    return JSON.stringify(sources);
  }
  return leftOutWords(input.apps[2]);
}
"""


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("insights-approval-script") / "driver.js"
    script.write_text(insights_approval_page.portable_script_text() + "\n" + DRIVER)
    return script


def run_script(driver_script: Path, **driver_input: Any) -> str:
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), json.dumps(driver_input)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout[:-1] if completed.stdout.endswith("\n") else completed.stdout


@pytest.mark.parametrize(
    ("first", "last", "names"),
    [
        (date(2026, 12, 1), date(2026, 12, 14), ["Claude Code", "Codex", "Antigravity"]),
        (date(2026, 12, 1), date(2026, 12, 1), ["Claude Code"]),
        (date(2026, 12, 28), date(2027, 1, 3), ["Claude Code", "Codex"]),
    ],
)
def test_the_sentence_the_script_writes_is_the_one_python_writes(
    driver_script: Path, first: date, last: date, names: list[str]
) -> None:
    written = run_script(driver_script, ask="sentence", names=names, first=first.isoformat(), last=last.isoformat())

    assert written == insights_approval_page.request_sentence(names, first, last)


def test_the_sentence_reads_as_the_owner_approved_it_for_each_kind_of_range() -> None:
    one_day = insights_approval_page.request_sentence(["Codex"], date(2026, 12, 1), date(2026, 12, 1))
    across_years = insights_approval_page.request_sentence(["Codex"], date(2026, 12, 28), date(2027, 1, 3))

    assert "sessions on December 1. Do you agree" in one_day
    assert "sessions from December 28, 2026 to January 3, 2027. Do you agree" in across_years


def test_unticking_a_project_leaves_out_the_app_with_no_folders(driver_script: Path) -> None:
    going = run_script(
        driver_script, ask="going", apps=APPS, appTicks=[True, True, True], projectTicks=[True, False, True]
    )

    assert json.loads(going) == ["claude", "codex"]


def test_with_every_project_ticked_an_unticked_app_stays_out_and_the_rest_go(driver_script: Path) -> None:
    going = run_script(
        driver_script, ask="going", apps=APPS, appTicks=[False, True, True], projectTicks=[True, True, True]
    )

    assert json.loads(going) == ["codex", "antigravity"]


def test_with_no_project_ticked_nothing_goes(driver_script: Path) -> None:
    going = run_script(
        driver_script, ask="going", apps=APPS, appTicks=[True, True, True], projectTicks=[False, False, False]
    )

    assert json.loads(going) == []


def test_the_left_out_line_is_the_one_the_owner_approved(driver_script: Path) -> None:
    words = run_script(driver_script, ask="left_out", apps=APPS)

    assert words == "Left out, because Antigravity does not record which project a conversation belongs to."


def request_for_the_file() -> ApprovalRequest:
    apps = []
    for app in APPS:
        apps.append(AppChoice(app["source"], app["name"], 1, app["arranged_in_folders"]))  # type: ignore[arg-type]
    projects = []
    for folder in FOLDERS:
        projects.append(ProjectChoice(folder, 1))
    return ApprovalRequest(date(2026, 12, 1), date(2026, 12, 14), None, apps, projects)


def test_goodall_reads_back_the_approval_the_page_saves(driver_script: Path, tmp_path: Path) -> None:
    saved = tmp_path / "goodall-insights-approval.toml"
    saved.write_text(
        run_script(
            driver_script, ask="file", outcome="approved", sources=["claude", "codex"], folders=FOLDERS, code=CODE
        )
    )

    answer = insights_approval_page.read_file(saved, CODE, request_for_the_file())

    assert answer == insights_approval_page.ApprovalAnswer("approved", ("claude", "codex"), tuple(FOLDERS))


def test_goodall_reads_back_the_cancellation_the_page_saves(driver_script: Path, tmp_path: Path) -> None:
    saved = tmp_path / "goodall-insights-approval.toml"
    saved.write_text(run_script(driver_script, ask="file", outcome="cancelled", sources=[], folders=[], code=CODE))

    answer = insights_approval_page.read_file(saved, CODE, request_for_the_file())

    assert answer == insights_approval_page.ApprovalAnswer("cancelled", (), ())


def test_a_folder_with_quotes_and_backslashes_survives_the_round_trip(driver_script: Path, tmp_path: Path) -> None:
    odd_folder = '~/code/"odd" \\ name'
    saved = tmp_path / "goodall-insights-approval.toml"
    saved.write_text(
        run_script(driver_script, ask="file", outcome="approved", sources=["claude"], folders=[odd_folder], code=CODE)
    )
    request = request_for_the_file()
    request = ApprovalRequest(
        request.first_day, request.last_day, None, request.apps[:1], [ProjectChoice(odd_folder, 1)]
    )

    answer = insights_approval_page.read_file(saved, CODE, request)

    assert answer == insights_approval_page.ApprovalAnswer("approved", ("claude",), (odd_folder,))

"""Tests of the setup page's history path script: what it would save, read back by goodall (goodall-nbvm).

Like tests/surfaces/test_setup_page_script.py, they run the page's portable
part (setup_page_answers.js) with `osascript -l JavaScript`, make the
changes a person would make, and hand the text the page would save to
goodall's own reader (goodall.surfaces.history_share), so the page and
goodall cannot drift apart unnoticed. Skipped where there is no osascript.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from goodall.surfaces import history_share, setup_page
from goodall.surfaces.history_share import HistoryAnswers

CODE = "0123456789abcdef"

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the setup page's script is run with osascript, which only macOS has",
)

DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  var state = startingState(input.starting);
  var history = state.history;
  for (var index = 0; index < input.changes.length; index++) {
    var place = input.changes[index][0];
    var value = input.changes[index][1];
    if (place.indexOf("folder.") === 0) {
      history.folders[Number(place.split(".")[1])].ticked = value;
    } else {
      history[place] = value;
    }
  }
  if (input.ask === "answers") {
    return historyAnswersFileText(history, input.starting.one_time_code);
  }
  return JSON.stringify({ path: state.path, problems: historyProblemsIn(history) });
}
"""

GROUPS = [
    {"folder": "/Users/example/code/garden-planner", "found": "12 sessions", "first_day": "2026-11-23"},
    {"folder": "/Users/example/code/tide-tables", "found": "4 sessions", "first_day": "2026-12-01"},
    {"folder": None, "found": "3 sessions", "first_day": "2026-11-30"},
]


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("history-script") / "driver.js"
    script.write_text(setup_page.portable_script_text() + "\n" + DRIVER)
    return script


def starting_document(settings_run: bool = False, with_history: bool = True) -> dict[str, Any]:
    document = setup_page.page_document(setup_page.starting_answers_from_this_account(), CODE, "Setting up")
    document = dict(json.loads(json.dumps(document)))
    document["settings_run"] = settings_run
    document["history"] = {"groups": GROUPS, "unplaced_group_name": "unplaced"} if with_history else None
    return document


def ask(driver_script: Path, changes: list[list[Any]], what: str, **kwargs: bool) -> str:
    driver_input = json.dumps({"starting": starting_document(**kwargs), "changes": changes, "ask": what})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.rstrip("\n")


FILLED_IN: list[list[Any]] = [
    ["statement", "The agent deleted the staging database."],
    ["lost", "Three days of test orders"],
    ["can_be_undone", "no"],
    ["recovered", "partly"],
]


def test_onboard_starts_on_the_first_screen_and_settings_does_not(driver_script: Path) -> None:
    onboard = json.loads(ask(driver_script, [], "problems"))
    settings = json.loads(ask(driver_script, [], "problems", settings_run=True))
    without_history = json.loads(ask(driver_script, [], "problems", with_history=False))

    assert onboard["path"] == "choose"
    assert settings["path"] == "new"
    assert without_history["path"] == "new"


def test_the_page_starts_with_every_folder_ticked_but_the_unplaced_group_and_asks_for_a_statement(
    driver_script: Path,
) -> None:
    problems = json.loads(ask(driver_script, [], "problems"))["problems"]

    assert list(problems) == ["history.statement"]
    assert json.loads(ask(driver_script, FILLED_IN, "problems"))["problems"] == {}


def test_what_the_page_saves_is_history_answers_goodall_reads(driver_script: Path, tmp_path: Path) -> None:
    text = ask(driver_script, [*FILLED_IN, ["discovered_on", "2026-12-03"], ["folder.1", False]], "answers")
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(text)

    reading = history_share.read_history_file(answers_file, CODE)

    assert isinstance(reading, HistoryAnswers), reading
    assert str(reading.since) == "2026-11-23"
    assert reading.repositories == ["/Users/example/code/garden-planner"]
    assert reading.include_unplaced is False
    assert reading.statement == "The agent deleted the staging database."
    assert (reading.can_be_undone, reading.recovered) == ("no", "partly")


def test_leaving_a_folder_out_and_keeping_the_unplaced_sessions_is_a_problem_the_page_names(
    driver_script: Path,
) -> None:
    changes = [*FILLED_IN, ["folder.2", True], ["folder.0", False]]

    problems = json.loads(ask(driver_script, changes, "problems"))["problems"]

    assert "history.folders" in problems


def test_no_folder_a_key_or_a_bad_day_is_a_problem_the_page_names(driver_script: Path) -> None:
    changes = [
        *FILLED_IN,
        ["folder.0", False],
        ["folder.1", False],
        ["since", "last week"],
        ["environment", "sk-ant-api03-" + "a" * 40],
    ]

    problems = json.loads(ask(driver_script, changes, "problems"))["problems"]

    assert set(problems) == {"history.folders", "history.since", "history.environment"}

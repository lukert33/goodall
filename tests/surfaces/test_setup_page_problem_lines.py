"""The setup page shows a field's problem only after the person has left that field.

A fresh page used to open with nine red lines and "9 answers need
attention first" before anything was typed, which reads as nine mistakes
(goodall-ayy.27). A field's problem now shows once the person has left
that field or pressed Finish setup. The Finish block keeps its full list,
and a problem line keeps its height, so a field below it does not jump
when the line clears.

Like test_setup_page_accessibility.py, which supplies the stand-in
`document` and the page's scripts, these run the page's own script with
osascript and are skipped where there is none.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_setup_page_accessibility import (
    DOCUMENT_STAND_IN,
    page_scripts,
    scenarios,
)

from goodall.surfaces import setup_page

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="the setup page's script is run with osascript, which only macOS has",
)

# Runs after the page's scripts. Draws the fresh page with every step open
# in turn, then reports the text of the problem line of `new_eval.name`
# after each of the steps the person can take.
DRIVER = """
function problemText(html, place) {
  var marker = 'data-problem="' + place + '">';
  var start = html.indexOf(marker);
  if (start === -1) return null;
  var from = start + marker.length;
  return html.slice(from, html.indexOf("</div>", from));
}

function run(argv) {
  var scenario = JSON.parse(argv[0]);
  starting = scenario.starting;
  state = startingState(starting);
  openItem = "eval";
  render();
  var report = {};
  report.fresh = problemText(appElement.innerHTML, "new_eval.name");
  report.fresh_finish = finishBlock();
  markLeft("new_eval.name");
  render();
  report.after_leaving = problemText(appElement.innerHTML, "new_eval.name");
  report.other_field_after_leaving = problemText(appElement.innerHTML, "new_eval.description");
  state.new_eval.name = "goodall-pilot";
  finishPressedWithProblems();
  render();
  report.description_after_finish = problemText(appElement.innerHTML, "new_eval.description");
  return JSON.stringify(report);
}
"""


def run_driver(tmp_path: Path) -> dict[str, str | None]:
    fresh = scenarios()[0]
    page_parts = page_scripts(tmp_path, setup_page.StartingAnswers())
    starting_answers_text = json.dumps(json.dumps(fresh["starting"]))
    stand_in = DOCUMENT_STAND_IN.replace("STARTING_ANSWERS_TEXT", starting_answers_text)
    script = tmp_path / "problem_lines.js"
    script.write_text(stand_in + "\n" + "\n".join(page_parts) + "\n" + DRIVER)
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(script), json.dumps(fresh)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    report: dict[str, str | None] = json.loads(completed.stdout)
    return report


def test_a_fresh_page_shows_no_problem_before_anything_is_typed(tmp_path: Path) -> None:
    report = run_driver(tmp_path)

    assert report["fresh"] == ""


def test_a_problem_shows_once_the_person_has_left_that_field_and_only_that_field(tmp_path: Path) -> None:
    report = run_driver(tmp_path)

    assert "short name" in str(report["after_leaving"])
    assert report["other_field_after_leaving"] == ""


def test_pressing_finish_setup_shows_every_problem(tmp_path: Path) -> None:
    report = run_driver(tmp_path)

    assert "sentence" in str(report["description_after_finish"])


def test_the_finish_block_keeps_its_list_before_anything_is_typed(tmp_path: Path) -> None:
    report = run_driver(tmp_path)

    assert "need attention first" in str(report["fresh_finish"])


def test_the_setup_page_keeps_a_problem_lines_height_when_it_is_empty() -> None:
    page = (Path(setup_page.__file__).parent / "setup_page.html").read_text()
    style = page.split("<style>")[1].split("</style>")[0]

    assert ".problem:empty { display: none; }" not in style
    assert "min-height" in style.split(".problem {")[1].split("}")[0]


def test_the_shared_style_leaves_a_problem_line_without_reserved_height() -> None:
    """The note form shares page_style.css and showed a permanent blank line."""
    style = (Path(setup_page.__file__).parent / "page_style.css").read_text()

    assert "min-height" not in style.split(".problem {")[1].split("}")[0]


def test_a_blocked_finish_button_is_styled_like_a_disabled_one() -> None:
    """The button carries aria-disabled, not disabled, so a click still shows the problems."""
    style = (Path(setup_page.__file__).parent / "page_style.css").read_text()

    assert 'button.finish-button[aria-disabled="true"]' in style
    disabled_rule = "opacity: .45; cursor: not-allowed;"
    selectors = 'button.finish-button:disabled, button.finish-button[aria-disabled="true"]'
    assert selectors + " { " + disabled_rule + " }" in style

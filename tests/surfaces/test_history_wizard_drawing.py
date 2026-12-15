"""Tests of what the history wizard draws and does when pressed: the owner's comments on the design canvas.

The whole page's script runs with `osascript`, with a stand-in for the
document that keeps what the page draws, as
tests/surfaces/test_setup_page_accessibility.py does. Here the changes are
a person's presses, given as JavaScript run in the page. Skipped where
there is no osascript.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from test_history_share_script import FOUND
from test_setup_page_accessibility import DOCUMENT_STAND_IN, document_for, page_scripts

from goodall.attribution import activity_summary
from goodall.surfaces import setup_page

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the page's script is run with osascript, which only macOS has",
)

STILL_READING = {"reading": True}
PICK_SHARE_HISTORY = "pickStartingPath('history');"
MARK = "toggleHistoryHighlight(found(), state.history, found().days[1].steps[{place}].address);"
ON_THE_LIST = "state.path = 'history'; state.history.screen = 'moment'; "


def drawn_after(tmp_path: Path, history: dict[str, Any], presses: str) -> str:
    """The page's markup after `presses`, which is JavaScript run in the page."""
    starting = document_for(setup_page.StartingAnswers(), "Setting up")
    starting["history"] = history
    stand_in = DOCUMENT_STAND_IN.replace("STARTING_ANSWERS_TEXT", json.dumps(json.dumps(starting)))
    # Nothing beside the page can be loaded here, so a script the page asks for never arrives by itself.
    stand_in += "\nvar window = { scrollTo: function () {} }; function setTimeout() {} function clearTimeout() {}\n"
    stand_in += "document.head = { appendChild: function () {} };\n"
    stand_in += "document.createElement = function () { return { remove: function () {} }; };\n"
    parts = page_scripts(tmp_path, setup_page.StartingAnswers())
    driver = "function run() { " + presses + " render(); return appElement.innerHTML; }"
    script = tmp_path / "press.js"
    script.write_text(stand_in + "\n" + "\n".join(parts) + "\n" + driver)
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(script)], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def share_history_card(html: str) -> str:
    found = re.search(r'<button class="plain path-choice first.*?</button>', html, re.DOTALL)
    assert found is not None
    return found.group(0)


# Start, while the history is read


def test_share_history_can_be_chosen_while_the_history_is_still_being_read(tmp_path: Path) -> None:
    card = share_history_card(drawn_after(tmp_path, STILL_READING, ""))

    assert "disabled" not in card
    assert "<progress" in card


def test_choosing_share_history_early_shows_it_chosen_and_loading(tmp_path: Path) -> None:
    card = share_history_card(drawn_after(tmp_path, STILL_READING, PICK_SHARE_HISTORY))

    assert "waiting" in card
    assert 'aria-busy="true"' in card
    assert "Opens as soon as your history is read" in card


def test_the_share_path_opens_by_itself_once_the_history_chosen_early_has_been_read(tmp_path: Path) -> None:
    html = drawn_after(tmp_path, STILL_READING, PICK_SHARE_HISTORY + f"historyArrived({json.dumps(FOUND)});")

    assert "What happened, and when" in html


def test_the_first_screen_stays_when_the_history_arrives_and_nothing_was_chosen(tmp_path: Path) -> None:
    html = drawn_after(tmp_path, STILL_READING, f"historyArrived({json.dumps(FOUND)});")

    assert "What would you like to do?" in html
    assert "<progress" not in html


def test_a_reading_that_failed_has_the_error_line_and_share_history_cannot_be_chosen(tmp_path: Path) -> None:
    html = drawn_after(
        tmp_path, STILL_READING, PICK_SHARE_HISTORY + "heardFromGoodall({stage: 'failed', done: 0, total: 0});"
    )

    card = share_history_card(html)
    assert "disabled" in card
    assert "waiting" not in card
    assert '<p class="error-line" role="alert"' in html
    assert "could not read" in html


# Highlights


def test_each_highlight_has_its_own_look_in_the_list_and_the_tray(tmp_path: Path) -> None:
    html = drawn_after(tmp_path, FOUND, ON_THE_LIST + MARK.format(place=0) + MARK.format(place=5))

    assert len(re.findall(r'<li class="step-row marked[^"]* highlight-look-1', html)) == 1
    assert len(re.findall(r'<li class="step-row marked[^"]* highlight-look-2', html)) == 1
    assert len(re.findall(r'<li class="highlight-item[^"]* highlight-look-1', html)) == 1
    assert len(re.findall(r'<li class="highlight-item[^"]* highlight-look-2', html)) == 1
    assert "Context for highlight 1 starts here" in html
    assert "Context for highlight 2 starts here" in html


def test_only_the_highlight_made_last_is_open_in_the_tray_and_another_can_be_opened(tmp_path: Path) -> None:
    two = (
        ON_THE_LIST
        + "state.history.open_highlight = 1;"
        + MARK.format(place=0)
        + MARK.format(place=5)
        + "openHighlightOf(found().days[1].steps[5].address);"
    )

    after_the_second = drawn_after(tmp_path, FOUND, two)
    first_opened = drawn_after(tmp_path, FOUND, two + "state.history.open_highlight = 1;")

    assert 'data-highlight-note="2"' in after_the_second
    assert 'data-highlight-note="1"' not in after_the_second
    assert 'data-highlight-note="1"' in first_opened
    assert 'data-highlight-note="2"' not in first_opened


def test_a_closed_highlight_says_when_its_note_needs_attention(tmp_path: Path) -> None:
    html = drawn_after(
        tmp_path,
        FOUND,
        ON_THE_LIST
        + MARK.format(place=0)
        + MARK.format(place=5)
        + "state.history.highlights[0].note = 'x'.repeat(1001); state.history.open_highlight = 2;",
    )

    assert "A note can hold at most" in html


# On this Mac


def test_every_agent_app_with_work_has_a_box_and_one_left_out_hides_its_folders(tmp_path: Path) -> None:
    on_this_mac = "state.path = 'history'; state.history.screen = 'found'; "

    all_in = drawn_after(tmp_path, FOUND, on_this_mac)
    without_claude = drawn_after(
        tmp_path, FOUND, on_this_mac + "state.history.agent_apps_left_out['Claude Code'] = true;"
    )

    for name in activity_summary.TOOL_NAMES.values():
        assert f"Include {name}" in all_in
    assert all_in.count("data-history-folder=") == 3
    assert without_claude.count("data-history-folder=") == 1
    assert "Include Claude Code" in without_claude
    assert "Left out" in without_claude


# Export format, Review


def test_the_format_screen_no_longer_lists_what_stays_on_this_mac(tmp_path: Path) -> None:
    html = drawn_after(tmp_path, FOUND, "state.path = 'history'; state.history.screen = 'leaves';")

    assert "Stays on this Mac" not in html


MAKE_THE_EXPORT = (
    "state.history.statement = 'It deleted the files.'; finishPresses = 1; historyProgress = {stage: '%s'};"
)


def make_button_after(tmp_path: Path, stage: str) -> str:
    """The markup of Review's last block, which the page draws on its own."""
    presses = MAKE_THE_EXPORT % stage + " appElement.innerHTML = historyFinishBlock(); render = function () {};"
    html = drawn_after(tmp_path, FOUND, presses)
    found = re.search(r'<button class="finish-button" data-action="finish".*?</button>', html)
    assert found is not None
    return found.group(0)


def test_make_the_export_cannot_be_pressed_again_while_the_export_is_being_made(tmp_path: Path) -> None:
    assert " disabled" in make_button_after(tmp_path, "making")


def test_make_the_export_can_be_pressed_again_when_the_export_could_not_be_made(tmp_path: Path) -> None:
    assert " disabled" not in make_button_after(tmp_path, "not_made")


# The one list of agent apps


def test_the_pages_list_the_agent_apps_goodall_reads_once(tmp_path: Path) -> None:
    html = drawn_after(tmp_path, FOUND, "appElement.innerHTML = agentAppNames().join('|'); render = function () {};")

    assert sorted(html.strip().split("|")) == sorted(activity_summary.TOOL_NAMES.values())


def test_each_agent_app_is_saved_by_the_name_goodalls_records_have_for_it(tmp_path: Path) -> None:
    presses = "appElement.innerHTML = JSON.stringify(AGENT_APPS); render = function () {};"

    on_the_pages = {app["source"]: app["name"] for app in json.loads(drawn_after(tmp_path, FOUND, presses))}

    assert on_the_pages == activity_summary.TOOL_NAMES

"""Tests of ActivityWatch on the export wizard's screens (goodall-cw4m.2).

The whole page's script runs with `osascript`, as
tests/surfaces/test_history_wizard_drawing.py does. The owner's rule is that
every mention of ActivityWatch depends on goodall holding activity from
inside a work block on the days chosen; with none, no screen says a word
about it. Skipped where there is no osascript.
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

from goodall.surfaces import setup_page

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the page's script is run with osascript, which only macOS has",
)

# What history_for_page writes under `activity`, made up: 5 h 10 min at the keyboard on 3 December (2 h 25 min in
# Terminal, 1 h 20 min in Safari, 40 min in Mail, 45 min in applications goodall has no name for) and 15 minutes
# away, and 15 minutes in Terminal on 2 December.
ACTIVITY: dict[str, Any] = {
    "days": [
        {"day": "2026-12-02", "applications": {"Terminal": 900}, "away_seconds": 0},
        {
            "day": "2026-12-03",
            "applications": {"Terminal": 8700, "Safari": 4800, "Mail": 2400, "other_application": 2700},
            "away_seconds": 900,
        },
    ],
    "spans": [
        {"day": "2026-12-03", "from": 36000, "to": 38000, "kind": "application_focus"},
        {"day": "2026-12-03", "from": 38000, "to": 38900, "kind": "away_from_keyboard"},
    ],
}
WITH_ACTIVITY = {**FOUND, "activity": ACTIVITY}
WITHOUT_ACTIVITY = {**FOUND, "activity": None}
ON_THE_LIST = "state.path = 'history'; "


def page_after(tmp_path: Path, history: dict[str, Any], presses: str, ask: str = "appElement.innerHTML") -> str:
    """The page after `presses` (JavaScript run in the page) and a render, then what `ask` evaluates to."""
    starting = document_for(setup_page.StartingAnswers(), "Setting up")
    starting["history"] = history
    stand_in = DOCUMENT_STAND_IN.replace("STARTING_ANSWERS_TEXT", json.dumps(json.dumps(starting)))
    stand_in += "\nvar window = { scrollTo: function () {} }; function setTimeout() {} function clearTimeout() {}\n"
    stand_in += "document.head = { appendChild: function () {} };\n"
    stand_in += "document.createElement = function () { return { remove: function () {} }; };\n"
    parts = page_scripts(tmp_path, setup_page.StartingAnswers())
    driver = "function run() { " + presses + " render(); return " + ask + "; }"
    script = tmp_path / "press.js"
    script.write_text(stand_in + "\n" + "\n".join(parts) + "\n" + driver)
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(script)], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def on_screen(screen: str, more: str = "") -> str:
    return ON_THE_LIST + f"state.history.screen = '{screen}'; " + more


LEAVE_OUT = "state.history.activity_left_out = true; "
ANSWERS_FILE = "historyAnswersFileText(found(), state.history, 'abc')"


# On this Mac


def test_the_card_names_the_time_at_the_keyboard_the_applications_and_the_time_in_each(tmp_path: Path) -> None:
    html = page_after(tmp_path, WITH_ACTIVITY, on_screen("found"))

    assert "<strong>5 h 10 min</strong> at the keyboard" in html
    assert "Include ActivityWatch" in html
    assert "3 applications and others" in html
    assert "<li><span>Terminal</span><span>2 h 25 min</span></li>" in html
    assert "<li><span>Safari</span><span>1 h 20 min</span></li>" in html
    assert "<li><span>Mail</span><span>40 min</span></li>" in html
    assert "<li><span>Other applications</span><span>45 min</span></li>" in html
    assert "Window titles and web addresses stay on this Mac" in html


def test_an_application_goodall_has_no_name_for_is_never_named_on_the_page(tmp_path: Path) -> None:
    html = page_after(tmp_path, WITH_ACTIVITY, on_screen("found"))

    assert "other_application" not in html


def test_the_card_is_ticked_to_begin_with_and_unticking_it_says_left_out_like_an_agent_apps_card(
    tmp_path: Path,
) -> None:
    ticked = page_after(tmp_path, WITH_ACTIVITY, on_screen("found"))
    left_out = page_after(tmp_path, WITH_ACTIVITY, on_screen("found", LEAVE_OUT))

    assert re.search(r'<input type="checkbox" id="found-aw"[^>]* checked>', ticked)
    assert re.search(r'<input type="checkbox" id="found-aw"(?![^>]* checked)[^>]*>', left_out)
    assert '<span class="count">Left out</span>' in left_out.split("ActivityWatch")[1]
    assert "at the keyboard" not in left_out
    assert "<li><span>Terminal</span>" not in left_out


def test_the_card_follows_the_days_chosen(tmp_path: Path) -> None:
    both_days = page_after(
        tmp_path, WITH_ACTIVITY, on_screen("found", "setHistorySince(state.history, '2026-12-02'); ")
    )
    no_days = page_after(tmp_path, WITH_ACTIVITY, on_screen("found", "setHistorySince(state.history, '2026-12-08'); "))

    assert "<strong>5 h 25 min</strong> at the keyboard" in both_days
    assert "ActivityWatch" not in no_days


# Mark areas of special concern


def test_a_lane_under_the_agents_lanes_and_a_chip_show_the_activity_and_the_chip_hides_it(tmp_path: Path) -> None:
    shown = page_after(tmp_path, WITH_ACTIVITY, on_screen("moment"))
    hidden = page_after(
        tmp_path, WITH_ACTIVITY, on_screen("moment", "state.history.hidden_applications['ActivityWatch'] = true; ")
    )

    assert 'data-application="ActivityWatch" aria-pressed="true"' in shown
    assert "Your own activity during your work blocks</strong> 5 h 10 min" in shown
    assert re.search(r'<rect class="app-activity" x="[0-9.]+" y="35" width="[0-9.]+" height="8">', shown)
    assert 'class="app-activity away"' in shown
    assert 'data-application="ActivityWatch" aria-pressed="false"' in hidden
    assert 'y="35"' not in hidden


def test_activity_is_not_a_step_it_is_not_found_by_search_and_does_not_change_the_count(tmp_path: Path) -> None:
    searched = page_after(tmp_path, WITH_ACTIVITY, on_screen("moment", "state.history.search = 'Terminal'; "))
    without = page_after(tmp_path, WITHOUT_ACTIVITY, on_screen("moment", "state.history.search = 'Terminal'; "))
    counted = page_after(tmp_path, WITH_ACTIVITY, "", "String(historyStepCounts(found(), state.history).total)")
    counted_without = page_after(
        tmp_path, WITHOUT_ACTIVITY, "", "String(historyStepCounts(found(), state.history).total)"
    )

    assert counted == counted_without
    assert (
        searched.split('id="history-search-says"')[1].split("</span>")[0]
        == (without.split('id="history-search-says"')[1].split("</span>")[0])
    )
    assert "ActivityWatch" not in searched.split('id="history-search-says"')[1].split("</span>")[0]


# Choose export format


def test_the_formats_table_has_a_row_for_the_activity_that_every_format_includes_and_leaving_it_out_removes_it(
    tmp_path: Path,
) -> None:
    row = (
        "Your own activity from ActivityWatch during your work blocks: "
        "which application was in front, and when you were away."
    )
    shown = page_after(tmp_path, WITH_ACTIVITY, on_screen("leaves"))
    left_out = page_after(tmp_path, WITH_ACTIVITY, on_screen("leaves", LEAVE_OUT))
    without = page_after(tmp_path, WITHOUT_ACTIVITY, on_screen("leaves"))

    assert row in shown
    assert "ActivityWatch" not in left_out
    assert "ActivityWatch" not in without
    marks = shown.split(row)[1].split("</tr>")[0]
    assert marks.count('class="yes') >= 1
    assert 'class="no' not in marks


# Review


def test_review_says_what_goes_and_what_stays_of_the_activity(tmp_path: Path) -> None:
    html = page_after(tmp_path, WITH_ACTIVITY, on_screen("review"))

    goes, stays = html.split("Excluded from the export")
    activity_line = "Your own activity from ActivityWatch during your work blocks: "
    assert activity_line + "5 hours and 10 minutes in 3 applications and others" in goes
    assert "Window titles and web addresses from ActivityWatch" in stays


def test_review_with_the_activity_left_out_names_it_among_what_was_left_out_and_not_as_going(tmp_path: Path) -> None:
    html = page_after(tmp_path, WITH_ACTIVITY, on_screen("review", LEAVE_OUT))

    goes, stays = html.split("Excluded from the export")
    assert "ActivityWatch" not in goes
    assert "Left out:" in stays and "ActivityWatch" in stays


# No data at all


@pytest.mark.parametrize("screen", ["happened", "found", "moment", "leaves", "review"])
def test_with_no_activity_no_screen_mentions_activitywatch_or_says_none_was_found(tmp_path: Path, screen: str) -> None:
    for history in (WITHOUT_ACTIVITY, {key: value for key, value in FOUND.items()}):
        html = page_after(tmp_path, history, on_screen(screen))

        assert "ActivityWatch" not in html
        assert "your own activity" not in html.lower()
        assert "Your own activity" not in html


# The answers file


def test_the_answers_file_says_whether_the_activity_goes_only_when_there_is_some(tmp_path: Path) -> None:
    ticked = page_after(tmp_path, WITH_ACTIVITY, "", ANSWERS_FILE)
    left_out = page_after(tmp_path, WITH_ACTIVITY, LEAVE_OUT, ANSWERS_FILE)
    none_in_the_days = page_after(
        tmp_path, WITH_ACTIVITY, "setHistorySince(state.history, '2026-12-08'); ", ANSWERS_FILE
    )
    without = page_after(tmp_path, WITHOUT_ACTIVITY, "", ANSWERS_FILE)

    assert "[activity]\ninclude = true" in ticked
    assert "[activity]\ninclude = false" in left_out
    assert "[activity]" not in none_in_the_days
    assert "[activity]" not in without


def test_the_sentence_under_the_list_writes_the_time_out_while_the_card_keeps_the_short_form(tmp_path: Path) -> None:
    """The sentence says "5 hours and 10 minutes"; the card's label above it says "5 h 10 min" (goodall-naov)."""
    html = page_after(tmp_path, WITH_ACTIVITY, on_screen("found"))

    assert "5 hours and 10 minutes of your own activity during your work blocks go in the export." in html
    assert "<strong>5 h 10 min</strong> at the keyboard" in html

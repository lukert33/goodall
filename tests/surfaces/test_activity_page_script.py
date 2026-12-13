"""Tests of the activity page's own script: what it shows for the days, applications and workstreams chosen.

The page's script has a portable part, src/goodall/surfaces/activity_page.js,
with no page code in it. As tests/surfaces/test_work_block_page_script.py
does, these tests run its functions with `osascript -l JavaScript`, handing
them the document goodall writes into the page, built by goodall's own code
from the made-up account (docs/outreach/demo_activity.py).

They are skipped where there is no osascript, which includes the Linux
runners CI uses; CI's Mac job runs them.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from activity_account import ONE_TIME_CODE, make_account, page_document, run_activity
from goodall.surfaces import activity_export, pages

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the activity page's script is run with osascript, which only macOS has",
)

# Runs in osascript after the portable part: `ask` names the function to call.
DRIVER = """
function run(argv) {
  var input = JSON.parse(argv[0]);
  var data = input.document;
  var state = startingState(data);
  for (var key in input.state) { state[key] = input.state[key]; }
  if (input.ask === "days") { return JSON.stringify(daysWithActivity(data)); }
  if (input.ask === "applications") { return JSON.stringify(applicationTotals(data, state)); }
  if (input.ask === "tools") { return JSON.stringify(toolTotals(data, state)); }
  if (input.ask === "headline") { return JSON.stringify(headline(data, state)); }
  if (input.ask === "work_blocks") { return JSON.stringify(workBlocksShown(data, state)); }
  if (input.ask === "plan") { return JSON.stringify(exportPlan(data, state)); }
  if (input.ask === "request") { return exportRequestToml(data, state); }
  if (input.ask === "round_trip") {
    return JSON.stringify(viewFromHash(data, hashFromState(state, input.screen, input.open)));
  }
  if (input.ask === "view") { return JSON.stringify(viewFromHash(data, input.hash)); }
  if (input.ask === "summary_command") { return JSON.stringify(data.work_blocks.map(summaryCommandFor)); }
  if (input.ask === "words") {
    return JSON.stringify([durationWords(0), durationWords(20), durationWords(720), durationWords(6000),
      dayForPeople("2026-12-05"), rangeForPeople("2026-12-05", "2026-12-07")]);
  }
  return "unknown question";
}
"""


def ask(document: dict[str, Any], question: str, state: dict[str, Any] | None = None, **more: Any) -> Any:
    script = pages.packaged_text("page_toml.js") + "\n" + pages.packaged_text("activity_page.js") + "\n" + DRIVER
    argument = json.dumps({"document": document, "ask": question, "state": state or {}, **more})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script, argument], capture_output=True, text=True, check=True
    )
    answer = completed.stdout.strip()
    if question == "request":
        return answer + "\n"
    return json.loads(answer)


@pytest.fixture
def dedicated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    make_account(tmp_path, monkeypatch)
    return page_document(run_activity().page_texts[0])


@pytest.fixture
def mixed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    make_account(tmp_path, monkeypatch, account_mode="mixed")
    return page_document(run_activity().page_texts[0])


def test_empty_days_get_no_row_and_are_counted_as_quiet_days_before_the_next(dedicated: dict[str, Any]) -> None:
    days = ask(dedicated, "days")

    assert [(day["day"], day["workBlocks"], day["quietDaysBefore"]) for day in days] == [
        ("2026-12-05", 2, 0),
        ("2026-12-07", 2, 1),
        ("2026-12-11", 1, 3),
    ]


def test_time_by_application_follows_the_days_chosen_and_leaves_out_what_is_unticked(dedicated: dict[str, Any]) -> None:
    everything = ask(dedicated, "applications")
    one_day = ask(dedicated, "applications", {"since": "2026-12-11", "until": "2026-12-11"})
    without_claude = ask(dedicated, "applications", {"applicationsOff": ["Claude"]})

    assert everything["rows"][0]["application"] == "Claude"
    assert everything["idleSeconds"] == 5 * 900
    assert one_day["idleSeconds"] == 900
    assert one_day["seconds"] == 150 * 60 - 900
    claude = without_claude["rows"][0]
    # Still listed, so it can be ticked again, and counted toward no total.
    assert (claude["application"], claude["on"]) == ("Claude", False)
    assert without_claude["seconds"] == everything["seconds"] - claude["seconds"]


def test_a_workstream_left_out_takes_its_work_blocks_and_their_agent_steps_with_it(dedicated: dict[str, Any]) -> None:
    everything = ask(dedicated, "headline")
    planning_only = ask(dedicated, "headline", {"workstreamsOff": ["writing"]})

    assert (everything["workBlocks"], everything["mistakes"], everything["notes"]) == (5, 1, 3)
    assert planning_only["workBlocks"] == 3
    assert planning_only["insideSessions"] == 3
    assert planning_only["personSteps"] < everything["personSteps"]
    blocks = ask(dedicated, "work_blocks", {"workstreamsOff": ["writing"]})
    assert {block["workstream"] for block in blocks} == {"planning"}
    assert [block["day"] for block in blocks] == sorted(block["day"] for block in blocks)


def test_in_mixed_account_mode_a_tool_shows_what_was_in_work_blocks_beside_everything_else(
    mixed: dict[str, Any],
) -> None:
    tools = {tool["tool"]: tool for tool in ask(mixed, "tools")}

    assert tools["Claude Code"]["inside"]["sessions"] == 5
    assert tools["Claude Code"]["outside"]["sessions"] == 4
    assert tools["Claude Code"]["outside"]["uncountedSessions"] == 4
    assert tools["Claude Code"]["inside"]["personSteps"] == 10
    assert tools["Antigravity"]["inside"]["sessions"] == 0
    assert tools["Antigravity"]["outside"]["sessions"] == 1
    projects = {project["project"]: project for project in tools["Claude Code"]["projects"]}
    assert projects["garden-planner"]["inside"]["sessions"] == 3
    assert projects["household-budget"]["outside"]["sessions"] == 2
    numbers = ask(mixed, "headline")
    assert (numbers["insideSessions"], numbers["outsideSessions"]) == (7, 6)


def test_the_export_plan_says_only_what_each_export_can_follow(dedicated: dict[str, Any]) -> None:
    narrowed = {"since": "2026-12-05", "until": "2026-12-07", "applicationsOff": ["Preview"]}

    whole = ask(dedicated, "plan")
    days = ask(dedicated, "plan", {**narrowed, "onlyChosenDays": True})
    not_asked = ask(dedicated, "plan", narrowed)
    redacted = ask(dedicated, "plan", {**narrowed, "onlyChosenDays": True, "sharingLevel": "redacted"})

    assert (whole["daysCanBeHonored"], whole["onlyChosenDays"], whole["command"]) == (
        False,
        False,
        "goodall export metadata",
    )
    assert days["onlyChosenDays"] is True
    assert days["command"] == "goodall export metadata --since 2026-12-05 --until 2026-12-07"
    assert days["applicationsLeftOut"] == 1
    assert (not_asked["daysCanBeHonored"], not_asked["onlyChosenDays"]) == (True, False)
    # The redacted record cannot be narrowed, whatever was ticked before it was chosen.
    assert (redacted["daysCanBeHonored"], redacted["onlyChosenDays"]) == (False, False)
    assert redacted["command"] == "goodall export scout --redact"


def test_the_file_the_page_saves_is_one_goodall_reads(dedicated: dict[str, Any], tmp_path: Path) -> None:
    saved_file = tmp_path / activity_export.EXPORT_FILE_NAME
    state = {"since": "2026-12-05", "until": "2026-12-07", "onlyChosenDays": True}

    saved_file.write_text(ask(dedicated, "request", state))
    asked = activity_export.read_export_file(saved_file, ONE_TIME_CODE)

    assert isinstance(asked, activity_export.ExportAsked)
    assert (asked.sharing_level, asked.only_chosen_days) == ("metadata", True)
    assert (str(asked.since), str(asked.until)) == ("2026-12-05", "2026-12-07")

    saved_file.write_text(ask(dedicated, "request"))
    assert activity_export.read_export_file(saved_file, ONE_TIME_CODE) == activity_export.ExportAsked(
        "metadata", False, None, None
    )


def test_the_pages_address_remembers_the_view_and_ignores_what_it_cannot_use(dedicated: dict[str, Any]) -> None:
    state = {"since": "2026-12-07", "until": "2026-12-11", "applicationsOff": ["Notes", "Safari"]}

    view = ask(dedicated, "round_trip", state, screen="export", open=["app:Claude", "tool:Claude Code"])
    careless = ask(dedicated, "view", hash="#screen=nowhere&since=1999-01-01&until=garbage&level=secret")

    assert view["screen"] == "export"
    assert view["open"] == ["app:Claude", "tool:Claude Code"]
    assert (view["state"]["since"], view["state"]["until"]) == ("2026-12-07", "2026-12-11")
    assert view["state"]["applicationsOff"] == ["Notes", "Safari"]
    assert careless["screen"] == "activity"
    assert (careless["state"]["since"], careless["state"]["until"]) == ("2026-12-05", "2026-12-11")
    assert careless["state"]["sharingLevel"] == "metadata"


def test_lengths_of_time_and_days_are_said_as_a_person_says_them(dedicated: dict[str, Any]) -> None:
    assert ask(dedicated, "words") == [
        "0m",
        "under a minute",
        "12m",
        "1h 40m",
        "Sat, Dec 5",
        "Sat, Dec 5 to Mon, Dec 7",
    ]


def test_each_work_block_names_the_goodall_summary_command_that_opens_its_page(dedicated: dict[str, Any]) -> None:
    commands = ask(dedicated, "summary_command")

    ids = [block["id"] for block in dedicated["work_blocks"]]
    assert commands == [f"goodall summary {block_id}" for block_id in ids]
    assert len(commands) == 5


def test_days_before_the_first_work_block_are_left_off_the_days_list(mixed: dict[str, Any]) -> None:
    earlier_session = dict(mixed["agent_sessions"][0], day="2026-11-20")
    document = dict(mixed, agent_sessions=[*mixed["agent_sessions"], earlier_session])

    days = ask(document, "days")

    assert days[0]["day"] == "2026-12-05"
    assert [day["day"] for day in days if day["workBlocks"] == 0] == ["2026-12-06", "2026-12-08", "2026-12-09"]


def test_a_day_with_sessions_but_no_work_block_is_marked_as_outside_work_blocks(mixed: dict[str, Any]) -> None:
    days = ask(mixed, "days")

    assert {day["day"]: day["inWorkBlocks"] for day in days} == {
        "2026-12-05": True,
        "2026-12-06": False,
        "2026-12-07": True,
        "2026-12-08": False,
        "2026-12-09": False,
        "2026-12-11": True,
    }

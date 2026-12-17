"""Behavior tests for the menu bar icon's menu: what it shows after each thing that happens.

The helper (`menu-bar-icon/`) is split in two (ADR 0025).
`MenuModel.swift` decides everything the icon and its menu show, and uses
no AppKit; `main.swift` only draws what the model says and runs goodall.
These tests exercise the model.

Swift's own test frameworks come with Xcode, and goodall builds with only
Apple's Command Line Tools, so the model is tested from pytest instead. A
small driver program, `tests/surfaces/menu_bar_icon_driver/main.swift`, is compiled
together with `MenuModel.swift` into tmp_path. Each test hands it a list of
events as JSON (goodall answered, a menu item was chosen, a command
finished, the menu was opened), and it prints the menu as it would be drawn
after each event. The tests are skipped where there is no Swift compiler,
which includes the Linux runners CI uses; CI's Mac job runs them.

What these tests cannot see is AppKit itself: how an open menu redraws, and
what the binoculars look like. tests/surfaces/test_menu_bar_icon_helper.py keeps
source checks for those, and docs/surfaces/menu-bar-icon.md says what to check by
hand.
"""

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from goodall.command_line import cli
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal

REPOSITORY_ROOT = Path(__file__).parent.parent.parent
MODEL_SOURCE = REPOSITORY_ROOT / "menu-bar-icon" / "MenuModel.swift"
DRIVER_SOURCE = Path(__file__).parent / "menu_bar_icon_driver" / "main.swift"

# The log file's path as the menu shows it when GOODALL_MENU_BAR_LOG is not set.
LOG_PATH_FOR_PEOPLE = "~/Library/Logs/goodall/menu-bar-icon.log"

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("swiftc") is None,
    reason="the menu bar icon's model is Swift, and compiling it needs macOS with the Swift compiler",
)


@pytest.fixture(scope="module")
def driver(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Compile the driver and the model once for this file, and return the program's path."""
    program = tmp_path_factory.mktemp("menu-bar-icon-driver") / "menu-model-driver"
    subprocess.run(
        ["swiftc", "-target", "arm64-apple-macos13.0", str(MODEL_SOURCE), str(DRIVER_SOURCE), "-o", str(program)],
        check=True,
        capture_output=True,
        text=True,
    )
    return program


def run_driver(driver: Path, events: list[dict[str, Any]], goodall_is_known: bool = True) -> list[dict[str, Any]]:
    """Hand the events to the driver and return the menu it would draw after each one."""
    driver_input = {"goodall_is_known": goodall_is_known, "log_path_for_people": LOG_PATH_FOR_PEOPLE, "events": events}
    completed = subprocess.run(
        [str(driver)], input=json.dumps(driver_input), capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    renderings: list[dict[str, Any]] = json.loads(completed.stdout)
    assert len(renderings) == len(events)
    return renderings


def icon_state_output(
    state: str,
    status_line: str,
    record_work_block: bool,
    pause: bool,
    stop_recording: bool,
    add_note: bool = True,
    mark_mistake: bool = True,
    work_blocks: bool = True,
    keep_recording: bool | None = None,
    time_limit: dict[str, Any] | None = None,
) -> str:
    """What `goodall icon-state --json` prints, for an account whose eval has two workstreams."""
    document = {
        "schema_version": 1,
        "state": state,
        "status_line": status_line,
        "account_mode": "dedicated",
        "work_block": None,
        "paused_work_block": None,
        "workstreams": [{"name": "research", "main": True}, {"name": "go-to-market", "main": False}],
        "enabled": {
            "record_work_block": record_work_block,
            "pause": pause,
            "stop_recording": stop_recording,
            "add_note": add_note,
            "mark_mistake": mark_mistake,
            "work_blocks": work_blocks,
        },
        "setup": {"usable": True, "reason": None},
        "watch_folder": "/Volumes/EvalLogs/goodall-pilot/work-blocks",
        "ask_notification_permission": True,
    }
    if keep_recording is not None:
        document["enabled"]["keep_recording"] = keep_recording  # type: ignore[index]
        document["time_limit"] = time_limit
    if state == "recording":
        document["work_block"] = {
            "id": "20261116T093000Z-ada-lovelace-1a2b3c4d",
            "workstream": "research",
            "started_at": "2026-11-16T09:30:00Z",
        }
    return json.dumps(document, indent=2)


NOT_RECORDING = icon_state_output("not_recording", "Not recording", True, False, False)
RECORDING = icon_state_output("recording", "Recording research since 09:30", False, True, True)
PAUSED = icon_state_output("paused", "Paused on research since 10:15", True, False, True)


def answered(output: str) -> dict[str, Any]:
    """The event: goodall answered `icon-state --json` with this output."""
    return {"event": "state_answered", "output": output}


def chosen(*titles: str) -> dict[str, Any]:
    """The event: the person chose the menu item with these titles, outermost first."""
    return {"event": "item_chosen", "titles": list(titles)}


def finished(exit_code: int, arguments: list[str] | None = None) -> dict[str, Any]:
    """The event: a menu command ended with this exit code.

    `arguments` say which, when two run at once (Settings… and another);
    left out, it is the one the menu is waiting for, else the only one.
    """
    event: dict[str, Any] = {"event": "command_finished", "exit_code": exit_code}
    if arguments is not None:
        event["arguments"] = arguments
    return event


def menu_opened() -> dict[str, Any]:
    """The event: the person opened the menu."""
    return {"event": "menu_opened"}


def row_titles(rendering: dict[str, Any]) -> list[str]:
    titles = []
    for row in rendering["rows"]:
        titles.append(row["title"])
    return titles


def row(rendering: dict[str, Any], title: str) -> dict[str, Any]:
    candidate: dict[str, Any]
    for candidate in rendering["rows"]:
        if candidate["title"] == title:
            return candidate
    raise AssertionError(f"no row titled {title!r} in {row_titles(rendering)}")


def enabled_titles(rendering: dict[str, Any]) -> list[str]:
    titles = []
    for candidate in rendering["rows"]:
        if candidate["enabled"]:
            titles.append(candidate["title"])
    return titles


def test_the_not_recording_menu_offers_every_workstream_with_the_main_one_first_and_unmarked(driver: Path) -> None:
    # The owner's decision of 2026-11-27: no "(main)" beside the main
    # workstream. It is listed first, as goodall orders it, but a mark would
    # invite people to change which one is main, which matters little.
    [rendering] = run_driver(driver, [answered(NOT_RECORDING)])

    assert rendering["look"] == "not_recording"
    assert rendering["failure_mark"] is False
    assert rendering["tool_tip"] == "Not recording"
    assert row_titles(rendering) == [
        "Not recording",
        "",
        "Record work block",
        "Pause",
        "Stop recording",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "",
        "Settings…",
        "Quit goodall",
    ]
    assert enabled_titles(rendering) == [
        "Record work block",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]
    workstream_rows = row(rendering, "Record work block")["submenu"]
    assert workstream_rows == [
        {
            "title": "research",
            "enabled": True,
            "separator": False,
            "arguments": ["start", "--workstream", "research"],
            "submenu": None,
        },
        {
            "title": "go-to-market",
            "enabled": True,
            "separator": False,
            "arguments": ["start", "--workstream", "go-to-market"],
            "submenu": None,
        },
    ]


def test_each_look_follows_goodalls_state_and_the_tool_tip_is_the_status_line(driver: Path) -> None:
    renderings = run_driver(driver, [answered(RECORDING), answered(PAUSED), answered(NOT_RECORDING)])

    looks = []
    tool_tips = []
    for rendering in renderings:
        looks.append(rendering["look"])
        tool_tips.append(rendering["tool_tip"])
    assert looks == ["recording", "paused", "not_recording"]
    assert tool_tips == ["Recording research since 09:30", "Paused on research since 10:15", "Not recording"]


def test_the_items_enabled_are_exactly_the_ones_goodall_enables(driver: Path) -> None:
    recording, paused = run_driver(driver, [answered(RECORDING), answered(PAUSED)])

    assert enabled_titles(recording) == [
        "Pause",
        "Stop recording",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]
    assert enabled_titles(paused) == [
        "Record work block",
        "Stop recording",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]


def test_each_menu_item_runs_its_one_goodall_command(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(RECORDING)])

    assert row(rendering, "Pause")["arguments"] == ["pause"]
    assert row(rendering, "Stop recording")["arguments"] == ["stop"]
    assert row(rendering, "Settings…")["arguments"] == ["settings"]
    assert row(rendering, "Add note…")["arguments"] == ["annotate", "--page"]
    assert row(rendering, "Mark mistake…")["arguments"] == ["mistake", "mark", "--page"]
    assert row(rendering, "Activity…")["arguments"] == ["activity"]


@pytest.mark.parametrize(
    ("starting_state", "titles", "busy_line"),
    [
        (NOT_RECORDING, ["Record work block", "go-to-market"], "Preparing to record…"),
        (RECORDING, ["Pause"], "Pausing…"),
        (RECORDING, ["Stop recording"], "Stopping…"),
        (RECORDING, ["Quit goodall"], "Stopping…"),
    ],
)
def test_while_a_command_runs_the_menu_says_what_it_is_doing_and_offers_nothing(
    driver: Path, starting_state: str, titles: list[str], busy_line: str
) -> None:
    # The owner's copy note of 2026-11-27: not "Working…", because in goodall
    # "work" means a work block. Every item is gray, Quit goodall included,
    # so a second click cannot start a second command.
    _, running = run_driver(driver, [answered(starting_state), chosen(*titles)])

    assert running["rows"][0]["title"] == busy_line
    assert enabled_titles(running) == []
    assert running["running_arguments"] is not None


def test_the_menu_keeps_its_busy_line_until_goodall_says_what_the_command_changed(driver: Path) -> None:
    # Found by clicking on 2026-11-27: after Stop recording, an open menu
    # flashed "Recording research since ..." before settling on "Not
    # recording", because it drew the answer goodall gave before the command.
    renderings = run_driver(
        driver, [answered(RECORDING), chosen("Stop recording"), finished(0), answered(NOT_RECORDING)]
    )
    _, running, finished_but_not_answered, settled = renderings

    assert running["rows"][0]["title"] == "Stopping…"
    assert finished_but_not_answered["rows"][0]["title"] == "Stopping…"
    assert enabled_titles(finished_but_not_answered) == []
    assert settled["rows"][0]["title"] == "Not recording"
    assert settled["running_arguments"] is None
    assert enabled_titles(settled) == [
        "Record work block",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]


def test_an_answer_that_arrives_while_a_command_runs_does_not_end_the_busy_line(driver: Path) -> None:
    # The folder watch can ask goodall again while a command is still running.
    renderings = run_driver(driver, [answered(RECORDING), chosen("Pause"), answered(RECORDING)])

    assert renderings[-1]["rows"][0]["title"] == "Pausing…"
    assert enabled_titles(renderings[-1]) == []


def test_a_failed_command_adds_two_gray_lines_and_a_mark_that_clears_when_the_menu_opens(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [answered(NOT_RECORDING), chosen("Settings…"), finished(1), answered(NOT_RECORDING), menu_opened()],
    )
    _, _, failed, settled, opened = renderings

    assert failed["failure_mark"] is True
    assert settled["failure_mark"] is True
    assert row_titles(settled)[:3] == [
        "Not recording",
        '"Settings…" did not work.',
        f"Details are in {LOG_PATH_FOR_PEOPLE}",
    ]
    assert row(settled, '"Settings…" did not work.')["enabled"] is False
    assert opened["failure_mark"] is False
    assert row_titles(opened)[:3] == row_titles(settled)[:3]


def test_a_failed_workstream_names_the_record_work_block_item(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [answered(NOT_RECORDING), chosen("Record work block", "go-to-market"), finished(1), answered(NOT_RECORDING)],
    )

    assert row_titles(renderings[-1])[1] == '"Record work block" did not work.'


def test_a_command_that_works_clears_an_earlier_failure(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(NOT_RECORDING),
            chosen("Settings…"),
            finished(1),
            answered(NOT_RECORDING),
            chosen("Record work block", "research"),
            finished(0),
            answered(RECORDING),
        ],
    )

    assert row_titles(renderings[-1])[:2] == ["Recording research since 09:30", ""]
    assert renderings[-1]["failure_mark"] is False


def test_quit_while_recording_stops_first(driver: Path) -> None:
    _, quitting = run_driver(driver, [answered(RECORDING), chosen("Quit goodall")])

    assert quitting["quit"] == "stop_then_leave"
    assert quitting["running_arguments"] == ["stop"]


def test_quit_while_paused_stops_first(driver: Path) -> None:
    # Paused is not recording, but the paused work block is still open to
    # continue; Stop recording, which Quit goodall does, finishes it.
    _, quitting = run_driver(driver, [answered(PAUSED), chosen("Quit goodall")])

    assert quitting["quit"] == "stop_then_leave"


def test_quit_when_nothing_is_recording_leaves_at_once(driver: Path) -> None:
    _, quitting = run_driver(driver, [answered(NOT_RECORDING), chosen("Quit goodall")])

    assert quitting["quit"] == "leave_now"
    assert quitting["running_arguments"] is None


def test_an_unreadable_answer_says_goodall_did_not_answer_and_offers_only_settings_and_quit(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered("Traceback (most recent call last):\n")])

    assert row_titles(rendering)[:2] == ["goodall did not answer.", "Run goodall status in Terminal to see why."]
    assert rendering["look"] == "not_recording"
    assert enabled_titles(rendering) == ["Settings…", "Quit goodall"]


def test_a_helper_not_told_where_goodall_is_offers_only_quit(driver: Path) -> None:
    [rendering] = run_driver(driver, [menu_opened()], goodall_is_known=False)

    # The first next step works in a dedicated account, which has no shell profile
    # and where the person is not meant to need Terminal; Terminal comes second.
    assert row_titles(rendering)[:3] == [
        "This icon was not told where goodall is.",
        "Choose Quit goodall, then sign out and in again.",
        "If that does not help, run goodall start in Terminal.",
    ]
    assert enabled_titles(rendering) == ["Quit goodall"]


def test_the_menu_draws_goodalls_real_answer_when_setup_is_not_usable(driver: Path) -> None:
    # The real `goodall icon-state --json`, not a hand-written document, so a
    # change to the document that the Swift cannot read fails here. With no
    # local settings (the test's isolated config folder is empty), setup is
    # not usable and goodall says why.
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    cli.main(["icon-state", "--json"], terminal=terminal, runner=FakeRunner(real_programs=[]))
    document = json.loads(standard_output.getvalue())
    assert document["setup"]["usable"] is False

    [rendering] = run_driver(driver, [answered(standard_output.getvalue())])

    assert row_titles(rendering)[:2] == [document["status_line"], document["setup"]["reason"]]
    assert enabled_titles(rendering) == ["Settings…", "Quit goodall"]


def test_the_icon_asks_for_notification_permission_once_when_goodall_first_says_to(driver: Path) -> None:
    # macOS asks the person once, and a dismissed question counts as no for
    # good (spike of 2026-11-27), so the icon asks only once goodall says
    # setup is done, and only once per run: macOS ignores a repeat, and the
    # menu should not keep calling on it every minute.
    renderings = run_driver(driver, [answered(NOT_RECORDING), answered(RECORDING), menu_opened(), answered(PAUSED)])

    asks = []
    for rendering in renderings:
        asks.append(rendering["ask_notification_permission"])
    assert asks == [True, False, False, False]


def test_the_icon_does_not_ask_for_notification_permission_before_goodall_is_set_up(driver: Path) -> None:
    # The real document, from an account with no local settings.
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    cli.main(["icon-state", "--json"], terminal=terminal, runner=FakeRunner(real_programs=[]))

    renderings = run_driver(
        driver, [answered(standard_output.getvalue()), answered("not JSON"), answered(NOT_RECORDING)]
    )

    asks = []
    for rendering in renderings:
        asks.append(rendering["ask_notification_permission"])
    assert asks == [False, False, True]


def test_no_menu_text_says_eval(driver: Path) -> None:
    # The menu never says "eval" (ADR 0021). Every state and failure line is
    # drawn once here and every title checked, submenus included.
    renderings = run_driver(
        driver,
        [
            answered(NOT_RECORDING),
            answered(RECORDING),
            answered(PAUSED),
            chosen("Settings…"),
            finished(1),
            answered(NOT_RECORDING),
            answered("not JSON"),
        ],
    )
    rows_to_check = []
    for rendering in renderings:
        rows_to_check.extend(rendering["rows"])
    titles = []
    while rows_to_check:
        current = rows_to_check.pop()
        titles.append(current["title"])
        if current["submenu"]:
            rows_to_check.extend(current["submenu"])
    for title in titles:
        assert "eval" not in title.lower()


# Settings… opens the setup page, and `goodall settings` then waits up to
# an hour for the person to press Save settings. Until 2026-11-27 the menu
# waited with it, gray, so the person could not stop recording from the
# icon while the page was open. Now Settings… starts its command without
# holding the menu; only Settings… itself stays gray until that command
# ends, so a second click cannot open a second page or pile up a second
# waiting command.

SETTINGS_WAITING_LINE = "Settings… is open in your browser."


def test_settings_opens_its_page_without_holding_the_menu(driver: Path) -> None:
    _, waiting = run_driver(driver, [answered(RECORDING), chosen("Settings…")])

    assert row_titles(waiting)[:2] == ["Recording research since 09:30", SETTINGS_WAITING_LINE]
    assert enabled_titles(waiting) == [
        "Pause",
        "Stop recording",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Quit goodall",
    ]
    assert waiting["running_arguments"] is None
    assert waiting["waiting_arguments"] == [["settings"]]


def test_stop_recording_can_be_chosen_while_the_settings_page_waits(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(RECORDING),
            chosen("Settings…"),
            chosen("Stop recording"),
            finished(0, ["stop"]),
            answered(NOT_RECORDING),
        ],
    )
    stopping, stopped = renderings[2], renderings[4]

    assert stopping["rows"][0]["title"] == "Stopping…"
    assert stopping["running_arguments"] == ["stop"]
    assert stopping["waiting_arguments"] == [["settings"]]
    assert row_titles(stopped)[:2] == ["Not recording", SETTINGS_WAITING_LINE]
    assert enabled_titles(stopped) == [
        "Record work block",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Quit goodall",
    ]


def test_a_second_click_on_settings_is_refused_until_its_page_is_done(driver: Path) -> None:
    renderings = run_driver(
        driver, [answered(NOT_RECORDING), chosen("Settings…"), finished(0, ["settings"]), answered(NOT_RECORDING)]
    )
    waiting, done = renderings[1], renderings[3]

    assert row(waiting, "Settings…")["enabled"] is False
    assert row(done, "Settings…")["enabled"] is True
    assert SETTINGS_WAITING_LINE not in row_titles(done)
    assert done["waiting_arguments"] == []


def test_a_settings_run_that_fails_while_another_command_runs_names_settings(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(RECORDING),
            chosen("Settings…"),
            chosen("Pause"),
            finished(1, ["settings"]),
            finished(0, ["pause"]),
            answered(PAUSED),
        ],
    )

    assert row_titles(renderings[-1])[:3] == [
        "Paused on research since 10:15",
        '"Settings…" did not work.',
        f"Details are in {LOG_PATH_FOR_PEOPLE}",
    ]
    assert renderings[-1]["failure_mark"] is True


# Add note… opens the note form, and `goodall annotate --page` then waits,
# up to an hour, for the person to press Save note (ADR 0030). Like
# Settings…, it does not hold the menu: only Add note… itself is gray,
# under a line saying a note form is open, until its command ends. goodall
# enables it whenever it is set up here, recording or not, because a note
# may be about a moment outside any work block (ADR 0029).

NOTE_FORM_WAITING_LINE = "A note form is open in your browser."


@pytest.mark.parametrize("state", [NOT_RECORDING, RECORDING, PAUSED])
def test_add_note_is_offered_whether_or_not_goodall_is_recording(driver: Path, state: str) -> None:
    [rendering] = run_driver(driver, [answered(state)])

    assert row(rendering, "Add note…")["enabled"] is True
    titles = row_titles(rendering)
    assert titles.index("Add note…") == titles.index("Stop recording") + 1
    assert titles.index("Add note…") < titles.index("Settings…")


def test_add_note_follows_what_goodall_enables(driver: Path) -> None:
    not_offered = icon_state_output("not_recording", "Not recording", True, False, False, add_note=False)

    [rendering] = run_driver(driver, [answered(not_offered)])

    assert row(rendering, "Add note…")["enabled"] is False


def test_add_note_is_not_offered_when_goodall_is_not_set_up_or_did_not_answer(driver: Path) -> None:
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    cli.main(["icon-state", "--json"], terminal=terminal, runner=FakeRunner(real_programs=[]))

    not_set_up, no_answer = run_driver(driver, [answered(standard_output.getvalue()), answered("not JSON")])

    assert row(not_set_up, "Add note…")["enabled"] is False
    assert row(no_answer, "Add note…")["enabled"] is False


def test_add_note_opens_its_form_without_holding_the_menu(driver: Path) -> None:
    _, waiting = run_driver(driver, [answered(RECORDING), chosen("Add note…")])

    assert row_titles(waiting)[:2] == ["Recording research since 09:30", NOTE_FORM_WAITING_LINE]
    assert enabled_titles(waiting) == [
        "Pause",
        "Stop recording",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]
    assert waiting["running_arguments"] is None
    assert waiting["waiting_arguments"] == [["annotate", "--page"]]


def test_add_note_comes_back_when_its_command_ends(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [answered(NOT_RECORDING), chosen("Add note…"), finished(0, ["annotate", "--page"]), answered(NOT_RECORDING)],
    )
    done = renderings[-1]

    assert row(done, "Add note…")["enabled"] is True
    assert NOTE_FORM_WAITING_LINE not in row_titles(done)
    assert done["waiting_arguments"] == []
    assert done["failure_mark"] is False


def test_a_note_form_and_the_settings_page_can_both_be_open(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(RECORDING),
            chosen("Settings…"),
            chosen("Add note…"),
            chosen("Stop recording"),
            finished(0, ["stop"]),
            answered(NOT_RECORDING),
            finished(0, ["settings"]),
        ],
    )
    both, stopped, settings_done = renderings[2], renderings[5], renderings[6]

    assert row_titles(both)[:3] == ["Recording research since 09:30", SETTINGS_WAITING_LINE, NOTE_FORM_WAITING_LINE]
    assert both["waiting_arguments"] == [["settings"], ["annotate", "--page"]]
    assert enabled_titles(stopped) == ["Record work block", "Add note…", "Mark mistake…", "Activity…", "Quit goodall"]
    assert row_titles(settings_done)[:2] == ["Not recording", NOTE_FORM_WAITING_LINE]
    assert enabled_titles(settings_done) == [
        "Record work block",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]


def test_a_note_form_whose_wait_ran_out_names_add_note(driver: Path) -> None:
    # The wait runs out after an hour with nothing written: the command
    # exits 1, so the menu says Add note… did not work and the log says why.
    renderings = run_driver(
        driver,
        [answered(NOT_RECORDING), chosen("Add note…"), finished(1, ["annotate", "--page"]), answered(NOT_RECORDING)],
    )

    assert row_titles(renderings[-1])[:3] == [
        "Not recording",
        '"Add note…" did not work.',
        f"Details are in {LOG_PATH_FOR_PEOPLE}",
    ]
    assert row(renderings[-1], "Add note…")["enabled"] is True


# Mark mistake… opens the mistake form, and `goodall mistake mark --page`
# then waits, up to an hour, for the person to press Save mistake (ADR 0030,
# ADR 0039). It works as Add note… does: it does not hold the menu, only
# Mark mistake… itself is gray under a line saying a mistake form is open,
# and goodall enables it whenever it is set up here, recording or not,
# because a mistake may be marked outside a work block too.

MISTAKE_FORM_WAITING_LINE = "A mistake form is open in your browser."


@pytest.mark.parametrize("state", [NOT_RECORDING, RECORDING, PAUSED])
def test_mark_mistake_is_offered_whether_or_not_goodall_is_recording(driver: Path, state: str) -> None:
    [rendering] = run_driver(driver, [answered(state)])

    assert row(rendering, "Mark mistake…")["enabled"] is True
    titles = row_titles(rendering)
    assert titles.index("Mark mistake…") == titles.index("Add note…") + 1
    assert titles.index("Mark mistake…") < titles.index("Settings…")


def test_mark_mistake_follows_what_goodall_enables(driver: Path) -> None:
    not_offered = icon_state_output("not_recording", "Not recording", True, False, False, mark_mistake=False)

    [rendering] = run_driver(driver, [answered(not_offered)])

    assert row(rendering, "Mark mistake…")["enabled"] is False
    assert row(rendering, "Add note…")["enabled"] is True


def test_mark_mistake_is_not_offered_when_goodall_is_not_set_up_or_did_not_answer(driver: Path) -> None:
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    cli.main(["icon-state", "--json"], terminal=terminal, runner=FakeRunner(real_programs=[]))

    not_set_up, no_answer = run_driver(driver, [answered(standard_output.getvalue()), answered("not JSON")])

    assert row(not_set_up, "Mark mistake…")["enabled"] is False
    assert row(no_answer, "Mark mistake…")["enabled"] is False


def test_mark_mistake_opens_its_form_without_holding_the_menu(driver: Path) -> None:
    opening, waiting = run_driver(driver, [answered(RECORDING), chosen("Mark mistake…")])

    assert row(opening, "Mark mistake…")["arguments"] == ["mistake", "mark", "--page"]
    assert row_titles(waiting)[:2] == ["Recording research since 09:30", MISTAKE_FORM_WAITING_LINE]
    assert enabled_titles(waiting) == [
        "Pause",
        "Stop recording",
        "Add note…",
        "Mark mistake…",
        "Activity…",
        "Settings…",
        "Quit goodall",
    ]
    assert waiting["running_arguments"] is None
    assert waiting["waiting_arguments"] == [["mistake", "mark", "--page"]]


def test_mark_mistake_can_be_chosen_again_while_its_form_waits_and_each_command_ends_on_its_own(
    driver: Path,
) -> None:
    # The person closed the first form without saving (goodall-8ulb). The second choice opens a
    # new form; the first command ends by itself, and the menu shows one line for the forms.
    renderings = run_driver(
        driver,
        [
            answered(NOT_RECORDING),
            chosen("Mark mistake…"),
            chosen("Mark mistake…"),
            finished(0, ["mistake", "mark", "--page"]),
            finished(0, ["mistake", "mark", "--page"]),
        ],
    )
    first, again, one_ended, both_ended = renderings[1], renderings[2], renderings[3], renderings[4]

    assert row(first, "Mark mistake…")["enabled"] is True
    assert again["waiting_arguments"] == [["mistake", "mark", "--page"]] * 2
    assert row_titles(again).count(MISTAKE_FORM_WAITING_LINE) == 1
    assert one_ended["waiting_arguments"] == [["mistake", "mark", "--page"]]
    assert MISTAKE_FORM_WAITING_LINE in row_titles(one_ended)
    assert both_ended["waiting_arguments"] == []
    assert MISTAKE_FORM_WAITING_LINE not in row_titles(both_ended)


def test_a_note_form_and_a_mistake_form_can_both_be_open(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(RECORDING),
            chosen("Add note…"),
            chosen("Mark mistake…"),
            finished(0, ["mistake", "mark", "--page"]),
            answered(RECORDING),
        ],
    )
    both, mistake_done = renderings[2], renderings[4]

    assert row_titles(both)[:3] == ["Recording research since 09:30", NOTE_FORM_WAITING_LINE, MISTAKE_FORM_WAITING_LINE]
    assert row_titles(mistake_done)[:2] == ["Recording research since 09:30", NOTE_FORM_WAITING_LINE]
    assert row(mistake_done, "Mark mistake…")["enabled"] is True
    assert row(mistake_done, "Add note…")["enabled"] is True


def test_a_mistake_form_whose_command_failed_names_mark_mistake(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(NOT_RECORDING),
            chosen("Mark mistake…"),
            finished(1, ["mistake", "mark", "--page"]),
            answered(NOT_RECORDING),
        ],
    )

    assert row_titles(renderings[-1])[:3] == [
        "Not recording",
        '"Mark mistake…" did not work.',
        f"Details are in {LOG_PATH_FOR_PEOPLE}",
    ]
    assert row(renderings[-1], "Mark mistake…")["enabled"] is True


# Activity… opens goodall's activity page (`goodall activity`). The command
# stays open while the page can save an edit of a marked mistake, so it is run
# as Settings… is: the menu stays usable and only the item itself is gray,
# under a line saying the page is open. Like Mark
# mistake… it is offered whenever goodall is set up here.

WORK_BLOCKS_WAITING_LINE = "Your activity page is open in your browser."


@pytest.mark.parametrize("state", [NOT_RECORDING, RECORDING, PAUSED])
def test_work_blocks_is_offered_whether_or_not_goodall_is_recording_and_runs_goodall_activity(
    driver: Path, state: str
) -> None:
    [rendering] = run_driver(driver, [answered(state)])

    assert row(rendering, "Activity…")["enabled"] is True
    assert row(rendering, "Activity…")["arguments"] == ["activity"]
    titles = row_titles(rendering)
    assert titles.index("Activity…") == titles.index("Mark mistake…") + 1
    assert titles.index("Activity…") < titles.index("Settings…")


def test_work_blocks_follows_what_goodall_enables(driver: Path) -> None:
    not_offered = icon_state_output("not_recording", "Not recording", True, False, False, work_blocks=False)

    [rendering] = run_driver(driver, [answered(not_offered)])

    assert row(rendering, "Activity…")["enabled"] is False
    assert row(rendering, "Mark mistake…")["enabled"] is True


def test_work_blocks_is_not_offered_when_goodall_is_not_set_up_or_did_not_answer(driver: Path) -> None:
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    cli.main(["icon-state", "--json"], terminal=terminal, runner=FakeRunner(real_programs=[]))

    not_set_up, no_answer = run_driver(driver, [answered(standard_output.getvalue()), answered("not JSON")])

    assert row(not_set_up, "Activity…")["enabled"] is False
    assert row(no_answer, "Activity…")["enabled"] is False


def test_work_blocks_does_not_hold_the_menu_while_goodall_builds_the_page_and_is_offered_again_after(
    driver: Path,
) -> None:
    opening, waiting, done = run_driver(driver, [answered(RECORDING), chosen("Activity…"), finished(0, ["activity"])])

    assert row_titles(waiting)[:2] == ["Recording research since 09:30", WORK_BLOCKS_WAITING_LINE]
    assert "Activity…" not in enabled_titles(waiting)
    assert "Stop recording" in enabled_titles(waiting)
    assert waiting["running_arguments"] is None
    assert waiting["waiting_arguments"] == [["activity"]]
    assert row(done, "Activity…")["enabled"] is True
    assert row_titles(done)[0] == "Recording research since 09:30"


def test_a_work_blocks_command_that_failed_names_work_blocks(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [answered(NOT_RECORDING), chosen("Activity…"), finished(1, ["activity"]), answered(NOT_RECORDING)],
    )

    assert row_titles(renderings[-1])[:3] == [
        "Not recording",
        '"Activity…" did not work.',
        f"Details are in {LOG_PATH_FOR_PEOPLE}",
    ]
    assert row(renderings[-1], "Activity…")["enabled"] is True


def keep_recording_chosen() -> dict[str, Any]:
    """The event: the person chose Keep recording on the time limit warning notification."""
    return {"event": "keep_recording_chosen"}


def test_the_poll_checks_the_time_limit_only_while_setup_is_usable(driver: Path) -> None:
    # goodall check-time-limit fails every minute when the eval cannot be read
    # here (goodall.capture.time_limit_check), so the helper runs it only
    # when the last answer said setup is usable (goodall-cbdy).
    standard_output = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=io.StringIO())
    cli.main(["icon-state", "--json"], terminal=terminal, runner=FakeRunner(real_programs=[]))

    renderings = run_driver(
        driver, [{"event": "menu_opened"}, answered(RECORDING), answered(standard_output.getvalue())]
    )

    checks = []
    for rendering in renderings:
        checks.append(rendering["check_time_limit"])
    assert checks == [False, True, False]


def test_choosing_keep_recording_runs_goodall_keep_recording_and_names_it_when_it_fails(driver: Path) -> None:
    renderings = run_driver(
        driver, [answered(RECORDING), keep_recording_chosen(), finished(1, ["keep-recording", "--json"])]
    )

    assert renderings[1]["running_arguments"] == ["keep-recording", "--json"]
    assert renderings[2]["failure_mark"] is True
    assert '"Keep recording" did not work.' in row_titles(renderings[2])


WITH_LIMIT_FAR_OFF = icon_state_output(
    "recording",
    "Recording research since 09:30",
    False,
    True,
    True,
    keep_recording=True,
    time_limit={"stops_at": "2026-11-16T10:30:00Z", "near": False, "keep_for_label": "For another 1 h, until 11:30"},
)
WITH_LIMIT_NEAR = icon_state_output(
    "recording",
    "Recording research since 09:30. Stops at 10:30.",
    False,
    True,
    True,
    keep_recording=True,
    time_limit={"stops_at": "2026-11-16T10:30:00Z", "near": True, "keep_for_label": "For another 1 h, until 11:30"},
)


def test_keep_recording_is_a_submenu_only_while_goodall_enables_it(driver: Path) -> None:
    without_limit, far_off, near = run_driver(
        driver, [answered(RECORDING), answered(WITH_LIMIT_FAR_OFF), answered(WITH_LIMIT_NEAR)]
    )

    assert "Keep recording" not in row_titles(without_limit)
    for rendering in (far_off, near):
        keep = row(rendering, "Keep recording")
        assert keep["enabled"] is True
        assert keep["arguments"] is None
        assert [item["title"] for item in keep["submenu"]] == ["For another 1 h, until 11:30", "Until I stop"]
        assert keep["submenu"][0]["arguments"] == ["keep-recording", "--json"]
        assert keep["submenu"][1]["arguments"] == ["keep-recording", "--until-stopped", "--json"]
        assert all(item["enabled"] for item in keep["submenu"])


def test_the_icon_shows_a_time_limit_mark_only_inside_the_warning_window_and_apart_from_the_failure_mark(
    driver: Path,
) -> None:
    far_off, near, _, failed_near = run_driver(
        driver,
        [answered(WITH_LIMIT_FAR_OFF), answered(WITH_LIMIT_NEAR), chosen("Pause"), finished(1)],
    )

    assert far_off["time_limit_mark"] is False
    assert near["time_limit_mark"] is True
    assert near["failure_mark"] is False
    assert failed_near["time_limit_mark"] is True
    assert failed_near["failure_mark"] is True


def test_the_menu_status_line_names_the_stop_time_inside_the_window(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(WITH_LIMIT_NEAR)])

    assert row_titles(rendering)[0] == "Recording research since 09:30. Stops at 10:30."


def test_choosing_keep_recording_for_another_period_holds_the_menu_and_a_failure_names_the_submenu(
    driver: Path,
) -> None:
    renderings = run_driver(
        driver,
        [
            answered(WITH_LIMIT_NEAR),
            chosen("Keep recording", "For another 1 h, until 11:30"),
            finished(1, ["keep-recording", "--json"]),
        ],
    )

    assert renderings[1]["running_arguments"] == ["keep-recording", "--json"]
    assert row_titles(renderings[1])[0] == "Keeping recording…"
    assert '"Keep recording" did not work.' in row_titles(renderings[2])


def test_choosing_until_i_stop_runs_keep_recording_until_stopped_and_a_failure_names_the_submenu(
    driver: Path,
) -> None:
    renderings = run_driver(
        driver,
        [
            answered(WITH_LIMIT_NEAR),
            chosen("Keep recording", "Until I stop"),
            finished(1, ["keep-recording", "--until-stopped", "--json"]),
        ],
    )

    assert renderings[1]["running_arguments"] == ["keep-recording", "--until-stopped", "--json"]
    assert row_titles(renderings[1])[0] == "Keeping recording…"
    assert '"Keep recording" did not work.' in row_titles(renderings[2])
    assert renderings[2]["failure_mark"] is True
    assert '"Keep recording" did not work.' in row_titles(renderings[2])


def test_keep_recording_leaves_the_menu_when_the_work_block_is_paused_or_stopped(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(PAUSED)])

    assert "Keep recording" not in row_titles(rendering)


# ---------------------------------------------------------------------------
# The hooks-off file (goodall-wpiq)
# ---------------------------------------------------------------------------


HOOKS_OFF_LINE = "Goodall's hooks are turned off. To turn them back on, delete ~/.config/goodall/hooks-off."


def with_hooks_off(output: str) -> str:
    """The same answer from goodall, while the hooks-off file exists."""
    document = json.loads(output)
    document["hooks_off"] = True
    document["hooks_off_line"] = HOOKS_OFF_LINE
    return json.dumps(document)


def test_the_menu_shows_goodalls_hooks_off_line_under_the_status_line(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(with_hooks_off(RECORDING))])

    assert row_titles(rendering)[:3] == ["Recording research since 09:30", HOOKS_OFF_LINE, ""]
    assert row(rendering, HOOKS_OFF_LINE)["enabled"] is False
    # The rest of the menu works as before: the line only tells.
    assert "Stop recording" in enabled_titles(rendering)


def test_the_menu_has_no_hooks_off_line_when_goodall_gives_none(driver: Path) -> None:
    # An older goodall's answer has no `hooks_off_line` key at all.
    [rendering] = run_driver(driver, [answered(RECORDING)])

    assert row_titles(rendering)[:2] == ["Recording research since 09:30", ""]


# ---------------------------------------------------------------------------
# The update item (goodall-oxkk.6)
# ---------------------------------------------------------------------------


def with_update(output: str, install: str = "home_folder", enabled: bool = True) -> str:
    """`output` with goodall saying that version 0.2.0 is out, as `goodall icon-state --json` words it."""
    document = json.loads(output)
    label = "Update goodall to 0.2.0" if install == "home_folder" else "Update available…"
    document["update"] = {"newest_version": "0.2.0", "install": install, "label": label}
    document["enabled"]["update"] = enabled
    return json.dumps(document)


def test_there_is_no_update_item_while_goodall_says_no_newer_version_exists(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(NOT_RECORDING)])

    assert "Update goodall to 0.2.0" not in row_titles(rendering)
    assert "Update available…" not in row_titles(rendering)


def test_the_update_item_sits_between_settings_and_quit_with_no_separator_of_its_own(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(with_update(NOT_RECORDING))])

    titles = row_titles(rendering)
    assert titles[-3:] == ["Settings…", "Update goodall to 0.2.0", "Quit goodall"]
    assert titles.count("") == 2
    assert row(rendering, "Update goodall to 0.2.0")["enabled"] is True
    assert row(rendering, "Update goodall to 0.2.0")["arguments"] == ["update"]


def test_the_every_account_item_opens_a_page_and_stays_enabled_while_recording(driver: Path) -> None:
    [rendering] = run_driver(driver, [answered(with_update(RECORDING, install="every_account"))])

    item = row(rendering, "Update available…")
    assert item["enabled"] is True
    assert item["arguments"] == ["update", "--page"]


def test_the_home_folder_item_is_gray_while_recording_and_works_while_paused(driver: Path) -> None:
    [recording, paused] = run_driver(
        driver,
        [
            answered(with_update(RECORDING, enabled=False)),
            answered(with_update(PAUSED, enabled=True)),
        ],
    )

    assert row(recording, "Update goodall to 0.2.0")["enabled"] is False
    assert row(paused, "Update goodall to 0.2.0")["enabled"] is True


def test_choosing_the_update_item_says_updating_and_grays_every_item(driver: Path) -> None:
    [_, chosen_rendering] = run_driver(
        driver, [answered(with_update(NOT_RECORDING)), chosen("Update goodall to 0.2.0")]
    )

    assert row_titles(chosen_rendering)[0] == "Updating goodall…"
    assert enabled_titles(chosen_rendering) == []


def test_an_update_that_worked_leaves_no_message_and_the_item_goes_when_goodall_no_longer_offers_it(
    driver: Path,
) -> None:
    renderings = run_driver(
        driver,
        [
            answered(with_update(NOT_RECORDING)),
            chosen("Update goodall to 0.2.0"),
            finished(0),
            answered(NOT_RECORDING),
        ],
    )

    after = renderings[-1]
    assert after["failure_mark"] is False
    assert "Update goodall to 0.2.0" not in row_titles(after)
    assert row_titles(after)[0] == "Not recording"
    assert row_titles(after)[1] == ""


def test_an_update_that_did_not_work_shows_the_failure_lines_and_keeps_the_item(driver: Path) -> None:
    renderings = run_driver(
        driver,
        [
            answered(with_update(NOT_RECORDING)),
            chosen("Update goodall to 0.2.0"),
            finished(1),
            answered(with_update(NOT_RECORDING)),
        ],
    )

    after = renderings[-1]
    assert after["failure_mark"] is True
    assert row_titles(after)[:3] == [
        "Not recording",
        '"Update goodall to 0.2.0" did not work.',
        f"Details are in {LOG_PATH_FOR_PEOPLE}",
    ]
    assert row(after, "Update goodall to 0.2.0")["enabled"] is True


def test_choosing_the_every_account_item_says_it_is_opening_the_page(driver: Path) -> None:
    [_, chosen_rendering] = run_driver(
        driver, [answered(with_update(NOT_RECORDING, install="every_account")), chosen("Update available…")]
    )

    assert row_titles(chosen_rendering)[0] == "Opening the update page…"

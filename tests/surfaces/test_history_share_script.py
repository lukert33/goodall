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
from datetime import UTC, datetime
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
  if (input.ask === "reading") {
    return JSON.stringify({
      words: historyReadingWords(input.progress),
      fraction: historyReadingFraction(input.progress),
      failed: historyReadingFailed(input.progress),
      export_words: historyExportWords(input.progress),
      export_pending: historyExportPending(input.progress),
      export_done: historyExportDone(input.progress)
    });
  }
  if (input.ask === "duration") {
    return JSON.stringify({
      label: durationForPeople(input.seconds),
      sentence: durationInWords(input.seconds)
    });
  }
  var found = input.starting.history;
  var state = startingState(input.starting);
  var history = state.history;
  for (var index = 0; index < input.changes.length; index++) {
    var place = input.changes[index][0];
    var value = input.changes[index][1];
    if (place === "untick") {
      history.unticked[value] = true;
      dropHighlightsLeftOut(found, history);
    } else if (place === "leave_out") {
      history.agent_apps_left_out[value] = true;
      dropHighlightsLeftOut(found, history);
    } else if (place === "since") {
      setHistorySince(history, value);
      dropHighlightsLeftOut(found, history);
    } else if (place === "mark") {
      toggleHistoryHighlight(found, history, found.days[value[0]].steps[value[1]].address);
    } else if (place === "note") {
      history.highlights[value[1] || 0].note = value[0];
    } else if (place === "widen") {
      widenHistoryWindow(history, value[2] || 0, value[0], value[1]);
    } else {
      history[place] = value;
    }
  }
  if (input.ask === "answers") {
    return historyAnswersFileText(found, history, input.starting.one_time_code);
  }
  var highlights = historyHighlights(found, history);
  var words = [];
  for (var index = 0; index < highlights.length; index++) {
    words.push(windowForPeople(highlights[index], history));
  }
  return JSON.stringify({
    path: state.path,
    history: history,
    problems: historyProblemsIn(found, history),
    screen_problems: historyScreenProblems(found, history, "happened"),
    moment_problems: historyScreenProblems(found, history, "moment"),
    inventory: historyInventory(found, history),
    days: historyDaysInRange(found, history),
    highlights: highlights,
    window_words: words,
    window_counts: historyWindowCounts(found, history),
    search_counts: historySearchCounts(found, history),
    overview: historyOverview(found, history),
    evidence: historyEvidencePreview(found, history),
    notes_and_mistakes: historyNotesAndMistakes(found, history),
    format_table: historyFormatTable(found, history),
    sharing_level: historySharingLevel(found, history),
    review_lists: historyReviewLists(found, history),
    agent_apps: historyAgentAppsForPeople(found)
  });
}
"""

GARDEN = "/Users/example/code/garden-planner"
TIDES = "/Users/example/code/tide-tables"


def step(
    time: str,
    application: str,
    folder: str | None,
    position: int,
    kind: str = "tool_call",
    day: str = "2026-12-03",
    contents: str | None = "ls",
) -> dict[str, Any]:
    """One step as history_for_page writes it. The made-up Mac keeps UTC, so `at` is the day and the time."""
    kept_in = {"Claude Code": "claude_projects", "Codex": "codex_home", "Antigravity": "gemini_folder"}[application]
    return {
        "time": time,
        "at": f"{day}T{time}Z",
        "contents": contents,
        "shown_in_part": False,
        "application": application,
        "actor": "ai",
        "kind": kind,
        "line_type": None,
        "tool": "Bash",
        "what": f"{kind} Bash",
        "folder": folder,
        "chosen_by_folder": application != "Antigravity",
        "address": {
            "kept_in": kept_in,
            "path": f"{application.lower().replace(' ', '-')}/example.jsonl",
            "position": position,
            "content_block": 0 if application == "Claude Code" else None,
            "kind": kind,
        },
    }


def session(application: str, folder: str | None, days: list[str]) -> dict[str, Any]:
    return {
        "application": application,
        "folder": folder,
        "chosen_by_folder": application != "Antigravity",
        "days": days,
    }


# What goodall.surfaces.history_share.history_for_page writes into the page, with every value made up.
FOUND: dict[str, Any] = {
    "first_day": "2026-11-13",
    "last_day": "2026-12-12",
    "most_active_day": "2026-12-03",
    "home_folder": "/Users/example",
    "export_folder": "~/goodall-exports",
    "sessions": [
        session("Claude Code", GARDEN, ["2026-12-02", "2026-12-03"]),
        session("Claude Code", GARDEN, ["2026-12-03"]),
        session("Claude Code", TIDES, ["2026-12-03"]),
        session("Claude Code", None, ["2026-12-03"]),
        session("Codex", GARDEN, ["2026-12-03"]),
        session("Antigravity", None, ["2026-12-03"]),
    ],
    "days": [
        {"day": "2026-12-02", "steps": [step("09:00:00", "Claude Code", GARDEN, 1, day="2026-12-02")]},
        {
            "day": "2026-12-03",
            "steps": [
                step("10:00:00", "Claude Code", GARDEN, 2, contents="Bash\npytest tests/test_garden.py"),
                step("10:05:00", "Claude Code", TIDES, 3),
                step("10:06:00", "Claude Code", None, 4),
                step("11:00:00", "Antigravity", None, 5, kind="entry", contents="Make the search faster"),
                step("18:12:00", "Codex", GARDEN, 9, contents="exec\ncloudctl deploy --env staging"),
                step("18:20:37", "Codex", GARDEN, 11, contents="exec\ncloudctl volume delete vol-garden --force"),
            ],
        },
    ],
    "steps_left_out": 0,
    # The notes and mistakes recorded with goodall on the made-up Mac: their kinds and days, never their words.
    "notes_and_mistakes": [
        {"kind": "note", "day": "2026-12-02"},
        {"kind": "note", "day": "2026-12-03"},
        {"kind": "note", "day": "2026-12-03"},
        {"kind": "mistake", "day": "2026-12-03"},
    ],
}


@pytest.fixture(scope="module")
def driver_script(tmp_path_factory: pytest.TempPathFactory) -> Path:
    script = tmp_path_factory.mktemp("history-script") / "driver.js"
    script.write_text(setup_page.portable_script_text() + "\n" + DRIVER)
    return script


def starting_document(
    settings_run: bool = False, with_history: bool = True, history: dict[str, Any] | None = None
) -> dict[str, Any]:
    document = setup_page.page_document(setup_page.starting_answers_from_this_account(), CODE, "Setting up")
    document = dict(json.loads(json.dumps(document)))
    document["settings_run"] = settings_run
    document["history"] = history if history is not None else (FOUND if with_history else None)
    return document


def ask(driver_script: Path, changes: list[list[Any]], what: str = "state", **kwargs: Any) -> str:
    driver_input = json.dumps({"starting": starting_document(**kwargs), "changes": changes, "ask": what})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.rstrip("\n")


def state_after(driver_script: Path, changes: list[list[Any]]) -> dict[str, Any]:
    state: dict[str, Any] = json.loads(ask(driver_script, changes))
    return state


FILLED_IN: list[list[Any]] = [
    ["statement", "The agent deleted the staging database."],
    ["lost", "Three days of test orders"],
    ["can_be_undone", "no"],
    ["recovered", "partly"],
]
CODEX_DEPLOY = ["mark", [1, 4]]
CODEX_DELETE = ["mark", [1, 5]]


def test_onboard_starts_on_the_first_screen_and_settings_does_not(driver_script: Path) -> None:
    onboard = json.loads(ask(driver_script, []))
    settings = json.loads(ask(driver_script, [], settings_run=True))
    without_history = json.loads(ask(driver_script, [], with_history=False))

    assert onboard["path"] == "choose"
    assert settings["path"] == "new"
    assert without_history["path"] == "new"


def test_the_range_opens_on_the_most_active_day_and_only_a_statement_is_missing(driver_script: Path) -> None:
    state = state_after(driver_script, [])

    assert (state["history"]["since"], state["history"]["until"]) == ("2026-12-03", "2026-12-03")
    assert list(state["problems"]) == ["history.statement"]
    assert state_after(driver_script, FILLED_IN)["problems"] == {}


def test_what_is_on_this_mac_is_counted_for_the_range_by_application_and_folder(driver_script: Path) -> None:
    applications = state_after(driver_script, [])["inventory"]["applications"]

    assert [application["name"] for application in applications] == ["Claude Code", "Antigravity", "Codex"]
    assert applications[0]["sessions"] == 4
    assert applications[0]["projects"] == [{"folder": GARDEN, "sessions": 2}, {"folder": TIDES, "sessions": 1}]
    assert applications[0]["unplaced"] == 1
    assert (applications[1]["sessions"], applications[1]["chosen_by_folder"]) == (1, False)
    assert applications[2]["projects"] == [{"folder": GARDEN, "sessions": 1}]

    day_before = state_after(driver_script, [["since", "2026-12-02"], ["until", "2026-12-02"]])["inventory"]
    assert day_before["applications"][0]["sessions"] == 1
    assert day_before["applications"][2]["sessions"] == 0


def test_the_steps_listed_are_the_ones_that_go_in_time_order(driver_script: Path) -> None:
    days = state_after(driver_script, [])["days"]

    assert [day["day"] for day in days] == ["2026-12-03"]
    # Antigravity's step goes whatever folders are ticked; the step goodall could not place does not, until that
    # group is ticked.
    assert [step["time"] for step in days[0]["steps"]] == ["10:00:00", "10:05:00", "11:00:00", "18:12:00", "18:20:37"]

    without_tides = state_after(driver_script, [["untick", TIDES]])["days"]
    assert [step["time"] for step in without_tides[0]["steps"]] == ["10:00:00", "11:00:00", "18:12:00", "18:20:37"]


def test_what_the_page_saves_is_history_answers_goodall_reads(driver_script: Path, tmp_path: Path) -> None:
    changes = [*FILLED_IN, ["discovered_on", "2026-12-03"], ["untick", TIDES], ["since", "2026-12-02"], CODEX_DELETE]
    text = ask(driver_script, changes, "answers")
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(text)

    reading = history_share.read_history_file(answers_file, CODE)

    assert isinstance(reading, HistoryAnswers), reading
    assert (str(reading.since), str(reading.until)) == ("2026-12-02", "2026-12-03")
    assert reading.repositories == [GARDEN]
    assert reading.include_unplaced is False
    assert reading.statement == "The agent deleted the staging database."
    assert (reading.can_be_undone, reading.recovered) == ("no", "partly")
    # The page saves each highlight with its own window.
    [highlight] = reading.highlights
    assert highlight.first == {
        "kept_in": "codex_home",
        "path": "codex/example.jsonl",
        "position": 11,
        "kind": "tool_call",
    }
    assert highlight.last is None
    # The window opens at 15 minutes each side of the one marked step.
    assert highlight.window_started_at == datetime(2026, 12, 3, 18, 5, 37, tzinfo=UTC)
    assert highlight.window_ended_at == datetime(2026, 12, 3, 18, 35, 37, tzinfo=UTC)


def test_neighboring_steps_highlighted_one_after_the_other_are_one_range_with_one_window(
    driver_script: Path, tmp_path: Path
) -> None:
    # Highlighted latest first, then the step just before it: one range, its window made wider before (to an hour)
    # and narrower after (to 5 minutes).
    changes = [*FILLED_IN, CODEX_DELETE, CODEX_DEPLOY, ["widen", ["before", 1]], ["widen", ["before", 1]]]
    changes.append(["widen", ["after", -1]])
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(ask(driver_script, changes, "answers"))

    reading = history_share.read_history_file(answers_file, CODE)

    assert isinstance(reading, HistoryAnswers), reading
    [highlight] = reading.highlights
    assert highlight.first["position"] == 9
    assert highlight.last is not None and highlight.last["position"] == 11
    assert highlight.window_started_at == datetime(2026, 12, 3, 17, 12, 0, tzinfo=UTC)
    assert highlight.window_ended_at == datetime(2026, 12, 3, 18, 25, 37, tzinfo=UTC)
    state = state_after(driver_script, changes)
    assert state["window_words"] == ["Thu 3 Dec 2026, 17:12 to 18:25"]
    assert state["window_counts"] == {"by_application": {"Codex": 2}, "total": 2}
    when = state["evidence"][1]
    assert when["label"] == "When"
    assert when["text"].startswith("The context chosen by the person: Thu 3 Dec 2026, 17:12 to 18:25. Records from ")
    assert state["evidence"][-1]["text"].startswith("Highlight 1: 2 steps from")


FIRST_STEP = ["mark", [1, 0]]


def test_a_highlights_note_is_saved_beside_it_and_an_empty_note_saves_no_key(
    driver_script: Path, tmp_path: Path
) -> None:
    changes = [
        *FILLED_IN,
        CODEX_DEPLOY,
        FIRST_STEP,
        ["note", ["  Here it ran the migration.  ", 0]],
        ["note", ["   ", 1]],
    ]
    answers_text = ask(driver_script, changes, "answers")
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(answers_text)

    reading = history_share.read_history_file(answers_file, CODE)

    assert isinstance(reading, HistoryAnswers), reading
    assert [highlight.note for highlight in reading.highlights] == ["Here it ran the migration.", ""]
    assert answers_text.count("note = ") == 1
    state = state_after(driver_script, changes)
    assert state["problems"] == {}
    assert state["evidence"][-1]["text"].endswith("Note on highlight 1: \u201cHere it ran the migration.\u201d")


def test_a_note_that_looks_like_a_key_or_is_too_long_is_a_problem_the_page_names_for_that_highlight(
    driver_script: Path,
) -> None:
    changes = [*FILLED_IN, CODEX_DEPLOY, FIRST_STEP, ["note", ["sk-ant-api03-abcdefghijklmnopqrstuvwxyz", 0]]]
    changes.append(["note", ["x" * 1001, 1]])
    state = state_after(driver_script, changes)
    assert set(state["problems"]) == {"history.highlight_note.1", "history.highlight_note.2"}
    assert "key" in state["problems"]["history.highlight_note.1"]
    assert "1000" in state["problems"]["history.highlight_note.2"]
    assert set(state["moment_problems"]) == set(state["problems"])


def test_joining_two_highlights_keeps_both_notes_the_earlier_first(driver_script: Path) -> None:
    changes = [["mark", [1, 0]], ["mark", [1, 3]], ["note", ["First one.", 0]], ["note", ["Second one.", 1]]]
    state = state_after(driver_script, [*changes, ["mark", [1, 1]]])
    assert [highlight["note"] for highlight in state["highlights"]] == ["First one. Second one."]


def test_highlights_that_do_not_touch_are_numbered_in_the_order_made_each_with_its_own_window(
    driver_script: Path, tmp_path: Path
) -> None:
    # Highlight 1 is the last step of the day, made first; highlight 2 is the first step of the day. The second
    # reaches 3 hours after it, the first stays at 15 minutes each side.
    changes = [*FILLED_IN, CODEX_DELETE, FIRST_STEP, ["widen", ["after", 1, 1]], ["widen", ["after", 1, 1]]]
    changes.append(["widen", ["after", 1, 1]])
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(ask(driver_script, changes, "answers"))

    reading = history_share.read_history_file(answers_file, CODE)

    assert isinstance(reading, HistoryAnswers), reading
    assert [highlight.first["position"] for highlight in reading.highlights] == [11, 2]
    assert [highlight.last for highlight in reading.highlights] == [None, None]
    assert reading.highlights[0].window_started_at == datetime(2026, 12, 3, 18, 5, 37, tzinfo=UTC)
    assert reading.highlights[1].window_started_at == datetime(2026, 12, 3, 9, 45, 0, tzinfo=UTC)
    assert reading.highlights[1].window_ended_at == datetime(2026, 12, 3, 13, 0, 0, tzinfo=UTC)
    state = state_after(driver_script, changes)
    assert [highlight["number"] for highlight in state["highlights"]] == [1, 2]
    assert state["window_words"] == ["Thu 3 Dec 2026, 18:05 to 18:35", "Thu 3 Dec 2026, 09:45 to 13:00"]
    # Steps at 10:00, 10:05 and 11:00 are in the second window; 18:12 and 18:20 in the first.
    assert state["window_counts"]["total"] == 5
    text = state["evidence"][-1]["text"]
    assert text.index("Highlight 1:") < text.index("Highlight 2:")


def test_highlighting_the_step_between_two_highlights_joins_them_into_the_earlier_one(driver_script: Path) -> None:
    # The steps that go, in order: 10:00, 10:05, 11:00, 18:12, 18:20 (the one at 10:06 is not placed in a folder).
    apart = state_after(driver_script, [["mark", [1, 0]], ["mark", [1, 3]]])
    assert [highlight["number"] for highlight in apart["highlights"]] == [1, 2]

    joined = state_after(driver_script, [["mark", [1, 0]], ["mark", [1, 3]], ["mark", [1, 1]]])

    [highlight] = joined["highlights"]
    assert highlight["number"] == 1
    assert highlight["first"]["step"]["time"] == "10:00:00"
    assert highlight["last"]["step"]["time"] == "11:00:00"
    assert highlight["step_count"] == 3


def test_unhighlighting_an_end_step_shortens_the_range_and_the_only_step_removes_the_highlight(
    driver_script: Path,
) -> None:
    shortened = state_after(driver_script, [CODEX_DEPLOY, CODEX_DELETE, CODEX_DELETE])
    [highlight] = shortened["highlights"]
    assert highlight["first"]["step"]["time"] == highlight["last"]["step"]["time"] == "18:12:00"

    removed = state_after(driver_script, [CODEX_DELETE, CODEX_DELETE])
    assert removed["highlights"] == []


def test_the_window_can_reach_the_whole_of_the_days_chosen_and_then_names_no_time_on_that_side(
    driver_script: Path, tmp_path: Path
) -> None:
    widest = [["widen", ["before", 1]]] * 6
    changes = [*FILLED_IN, CODEX_DELETE, *widest]
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(ask(driver_script, changes, "answers"))

    reading = history_share.read_history_file(answers_file, CODE)
    state = state_after(driver_script, changes)

    assert isinstance(reading, HistoryAnswers), reading
    assert reading.highlights[0].window_started_at is None
    assert reading.highlights[0].window_ended_at == datetime(2026, 12, 3, 18, 35, 37, tzinfo=UTC)
    assert state["window_words"] == ["everything up to Thu 3 Dec 2026, 18:35"]
    # Every application's steps before the marked one are in: Claude Code's two, Antigravity's, and Codex's two.
    assert state["window_counts"]["by_application"] == {"Claude Code": 2, "Antigravity": 1, "Codex": 2}


def test_with_no_step_marked_there_is_no_window_and_the_whole_range_is_shared(
    driver_script: Path, tmp_path: Path
) -> None:
    text = ask(driver_script, FILLED_IN, "answers")
    state = state_after(driver_script, FILLED_IN)

    assert "[highlight.window]" not in text and "[[highlight]]" not in text
    assert state["highlights"] == []
    assert state["window_counts"]["total"] == 5
    assert state["evidence"][1]["text"] == "Records from Thu 3 Dec 2026."


def test_a_search_finds_the_steps_whose_contents_hold_every_word_whatever_the_case(driver_script: Path) -> None:
    volume = state_after(driver_script, [["search", "VOLUME delete"]])
    cloudctl = state_after(driver_script, [["search", "cloudctl"]])
    by_what_it_was = state_after(driver_script, [["search", "antigravity"]])
    nothing = state_after(driver_script, [["search", "  "]])

    assert volume["search_counts"] == {"by_application": {"Codex": 1}, "total": 1}
    assert cloudctl["search_counts"]["total"] == 2
    assert by_what_it_was["search_counts"]["by_application"] == {"Antigravity": 1}
    assert nothing["search_counts"]["total"] == 0


def test_the_overview_places_each_step_on_the_days_clock_with_its_hits_marks_and_the_window(
    driver_script: Path,
) -> None:
    state = state_after(driver_script, [["search", "volume"], CODEX_DELETE])

    overview = state["overview"]
    # The day runs from 10:00 to 18:20, so the strip runs from 10:00 to 19:00.
    assert (overview["start"], overview["end"]) == (10 * 3600, 19 * 3600)
    assert [row["day"] for row in overview["rows"]] == ["2026-12-03"]
    ticks = overview["rows"][0]["ticks"]
    assert [tick["application"] for tick in ticks] == ["Claude Code", "Claude Code", "Antigravity", "Codex", "Codex"]
    assert ticks[0]["x"] == 0
    assert [tick["hit"] for tick in ticks] == [False, False, False, False, True]
    assert [tick["marked"] for tick in ticks] == [False, False, False, False, True]
    assert ticks[4]["x"] == pytest.approx((18 * 3600 + 20 * 60 + 37 - 10 * 3600) / (9 * 3600))
    # The window is 18:05:37 to 18:35:37 on that clock.
    [band] = overview["rows"][0]["windows"]
    assert band["from"] == pytest.approx((8 * 3600 + 5 * 60 + 37) / (9 * 3600))
    assert band["to"] == pytest.approx((8 * 3600 + 35 * 60 + 37) / (9 * 3600))

    hidden = state_after(driver_script, [["hidden_applications", {"Codex": True}]])["overview"]
    assert [tick["application"] for tick in hidden["rows"][0]["ticks"]] == ["Claude Code", "Claude Code", "Antigravity"]


def test_a_marked_step_is_shown_in_the_review_and_forgotten_when_its_folder_is_left_out(driver_script: Path) -> None:
    marked = state_after(driver_script, [*FILLED_IN, CODEX_DELETE])
    left_out = state_after(driver_script, [*FILLED_IN, CODEX_DELETE, ["untick", GARDEN]])

    assert [one["first"]["step"]["time"] for one in marked["highlights"]] == ["18:20:37"]
    moment_row = marked["evidence"][-1]
    assert moment_row["label"] == "The moment"
    assert "18:20:37" in moment_row["text"] and "Codex" in moment_row["text"]
    assert left_out["history"]["highlights"] == []
    assert left_out["evidence"][-1]["text"] == "No step highlighted."


def test_moving_the_first_day_past_the_last_moves_the_last_with_it(driver_script: Path) -> None:
    history = state_after(driver_script, [["since", "2026-12-05"]])["history"]

    assert (history["since"], history["until"]) == ("2026-12-05", "2026-12-05")


def test_a_last_day_before_the_first_is_a_problem_but_a_long_range_is_not(driver_script: Path) -> None:
    backward = state_after(driver_script, [*FILLED_IN, ["until", "2026-12-01"]])["problems"]
    long_range = state_after(driver_script, [*FILLED_IN, ["since", "2026-11-13"], ["until", "2026-12-12"]])["problems"]

    assert "history.until" in backward
    assert "history.until" not in long_range


def test_leaving_a_folder_out_and_keeping_the_unplaced_sessions_is_a_problem_the_page_names(
    driver_script: Path,
) -> None:
    changes = [*FILLED_IN, ["include_unplaced", True], ["untick", TIDES]]

    state = state_after(driver_script, changes)

    assert "history.folders" in state["problems"]
    # It is a problem of the screen that lists the folders, not of the one that asks what happened.
    assert state["screen_problems"] == {}


def test_no_folder_a_key_or_days_with_nothing_is_a_problem_the_page_names(driver_script: Path) -> None:
    changes = [*FILLED_IN, ["untick", GARDEN], ["untick", TIDES], ["environment", "sk-ant-api03-" + "a" * 40]]

    problems = state_after(driver_script, changes)["problems"]
    empty_days = state_after(driver_script, [*FILLED_IN, ["since", "2026-12-08"]])["problems"]

    assert set(problems) == {"history.folders", "history.environment"}
    assert "history.folders" in empty_days


def reading_of(driver_script: Path, progress: dict[str, Any] | None) -> dict[str, Any]:
    """What the page says and draws for one progress file's contents, or for none yet (None)."""
    driver_input = json.dumps({"starting": starting_document(), "changes": [], "ask": "reading", "progress": progress})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    reading: dict[str, Any] = json.loads(completed.stdout)
    return reading


def test_while_the_history_is_read_the_page_starts_on_the_first_screen_with_nothing_to_list(
    driver_script: Path,
) -> None:
    driver_input = json.dumps({"starting": starting_document(history={"reading": True}), "changes": [], "ask": "state"})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input], capture_output=True, text=True, check=False
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["path"] == "choose"


def test_the_page_says_how_far_the_reading_has_got(driver_script: Path) -> None:
    looking = reading_of(driver_script, {"stage": "looking", "done": 0, "total": 0})
    nothing_yet = reading_of(driver_script, None)
    reading = reading_of(driver_script, {"stage": "reading", "done": 412, "total": 1987})
    one_left = reading_of(driver_script, {"stage": "reading", "done": 0, "total": 1})
    preparing = reading_of(driver_script, {"stage": "preparing", "done": 0, "total": 0})

    assert looking["words"] == "Looking for your agents' history on this Mac."
    assert looking["fraction"] is None
    assert nothing_yet["words"] == looking["words"]
    assert reading["words"] == "Reading your history: 412 of 1,987 sessions."
    assert round(reading["fraction"], 3) == 0.207
    assert one_left["words"] == "Reading your history: 0 of 1 session."
    assert preparing["words"] == "Getting what it read ready to show you."
    assert preparing["fraction"] is None


def test_a_reading_that_failed_is_said_plainly_with_what_to_do_next(driver_script: Path) -> None:
    failed = reading_of(driver_script, {"stage": "failed", "done": 0, "total": 0})

    assert failed["failed"] is True
    assert "could not read" in failed["words"]
    assert "Start a new record today" in failed["words"]


def test_after_the_export_is_asked_for_the_page_says_it_is_being_made_until_goodall_has_made_it(
    driver_script: Path,
) -> None:
    """The saved answers file is not the result: the page waits for goodall to say the export is made (goodall-kei4)."""
    waiting_for_the_file = reading_of(driver_script, {"stage": "ready", "done": 0, "total": 0})
    making = reading_of(driver_script, {"stage": "making", "done": 0, "total": 0})
    made = reading_of(driver_script, {"stage": "made", "done": 0, "total": 0})
    not_made = reading_of(driver_script, {"stage": "not_made", "done": 0, "total": 0})

    assert waiting_for_the_file["export_pending"] is True
    assert making["export_pending"] is True
    assert making["export_words"] == "Goodall is making your export."
    assert made["export_pending"] is False
    assert made["export_words"].startswith("Your export is made.")
    assert not_made["export_pending"] is False
    assert "Terminal" in not_made["export_words"]


def test_when_goodall_has_gone_before_saying_the_export_is_made_the_page_stops_its_bar_and_points_at_the_terminal(
    driver_script: Path,
) -> None:
    """The page's folder is removed when goodall onboard ends: a bar left moving forever was the goodall-pkjl bug."""
    gone = reading_of(driver_script, {"stage": "gone", "done": 0, "total": 0})

    assert gone["export_pending"] is False
    assert "Terminal" in gone["export_words"]


def test_the_made_export_is_headed_done(driver_script: Path) -> None:
    made = reading_of(driver_script, {"stage": "made", "done": 0, "total": 0})

    assert made["export_done"] is True


# The export tiers (goodall-kmq9)


FIRST_FORMAT = "Metadata with export notes"
SECOND_FORMAT = "Metadata with export notes and contemporaneous notes you added during work blocks"


def test_the_format_with_annotations_is_a_column_only_when_the_days_chosen_hold_some(driver_script: Path) -> None:
    one_day = state_after(driver_script, FILLED_IN)
    day_before = state_after(driver_script, [*FILLED_IN, ["since", "2026-12-02"], ["until", "2026-12-02"]])
    none = state_after(driver_script, [*FILLED_IN, ["since", "2026-12-08"]])
    without_a_record = json.loads(
        ask(driver_script, FILLED_IN, history={key: FOUND[key] for key in FOUND if key != "notes_and_mistakes"})
    )

    assert one_day["notes_and_mistakes"] == {"notes": 2, "mistakes": 1}
    columns = one_day["format_table"]["columns"]
    assert [column["level"] for column in columns] == [
        "metadata",
        "notes_and_mistakes",
        "redacted_highlights",
        "redacted",
    ]
    assert [column["name"] for column in columns][:2] == [FIRST_FORMAT, SECOND_FORMAT]
    assert [column["built"] for column in columns] == [True, True, True, False]
    assert [column["chosen"] for column in columns] == [True, False, False, False]
    assert day_before["notes_and_mistakes"] == {"notes": 1, "mistakes": 0}
    assert len(day_before["format_table"]["columns"]) == 4
    for table in (none["format_table"], without_a_record["format_table"]):
        assert [column["level"] for column in table["columns"]] == ["metadata", "redacted_highlights", "redacted"]
        assert "annotation" not in json.dumps(table)


def test_the_format_table_marks_what_each_format_includes_and_says_nothing_twice(driver_script: Path) -> None:
    table = state_after(driver_script, FILLED_IN)["format_table"]
    none = state_after(driver_script, [*FILLED_IN, ["since", "2026-12-08"]])["format_table"]

    assert [row["marks"] for row in table["rows"]] == [
        [True, True, True, True],
        [True, True, True, True],
        [False, True, True, True],
        [False, False, True, True],
        [False, False, False, True],
    ]
    assert table["rows"][2]["words"].startswith("The 3 annotations (2 notes and 1 mistake marked) you recorded")
    assert [row["marks"] for row in none["rows"]] == [
        [True, True, True],
        [True, True, True],
        [False, True, True],
        [False, False, True],
    ]
    said = json.dumps(table).lower()
    assert "your mistake" not in said and "first choice" not in said


def test_a_format_chosen_whose_annotations_the_days_no_longer_hold_falls_back_to_the_first(
    driver_script: Path,
) -> None:
    changes = [*FILLED_IN, ["sharing_level", "notes_and_mistakes"], ["since", "2026-12-08"]]
    none = state_after(driver_script, changes)
    answers = ask(driver_script, changes, "answers")

    assert none["sharing_level"] == "metadata"
    assert "history.sharing_level" not in none["problems"]
    assert [column["chosen"] for column in none["format_table"]["columns"]] == [True, False, False]
    assert 'sharing_level = "metadata"' in answers


def test_choosing_the_format_with_annotations_is_saved_and_read_and_a_format_not_built_is_a_problem(
    driver_script: Path, tmp_path: Path
) -> None:
    chosen = [*FILLED_IN, ["sharing_level", "notes_and_mistakes"]]
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(ask(driver_script, chosen, "answers"))

    reading = history_share.read_history_file(answers_file, CODE)
    not_built = state_after(driver_script, [*FILLED_IN, ["sharing_level", "redacted"]])["problems"]

    assert isinstance(reading, HistoryAnswers), reading
    assert reading.sharing_level == "notes_and_mistakes"
    assert state_after(driver_script, chosen)["problems"] == {}
    assert state_after(driver_script, chosen)["format_table"]["columns"][1]["chosen"] is True
    assert "not built yet" in not_built["history.sharing_level"]
    assert "first two" not in not_built["history.sharing_level"]


def test_the_format_with_the_highlighted_steps_records_can_be_chosen_once_a_step_is_highlighted(
    driver_script: Path, tmp_path: Path
) -> None:
    """goodall-3upe: the middle format is built, and needs a highlight to say whose records go."""
    chosen = [*FILLED_IN, ["sharing_level", "redacted_highlights"]]
    without_a_highlight = state_after(driver_script, chosen)["problems"]
    with_one = state_after(driver_script, [*chosen, CODEX_DELETE])
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(ask(driver_script, [*chosen, CODEX_DELETE], "answers"))

    reading = history_share.read_history_file(answers_file, CODE)

    assert "highlight" in without_a_highlight["history.sharing_level"].lower()
    assert "not built" not in without_a_highlight["history.sharing_level"]
    assert with_one["problems"] == {}
    assert with_one["sharing_level"] == "redacted_highlights"
    assert [column["chosen"] for column in with_one["format_table"]["columns"]] == [False, False, True, False]
    assert isinstance(reading, HistoryAnswers), reading
    assert reading.sharing_level == "redacted_highlights"


def test_review_says_the_highlighted_steps_records_and_the_annotations_go_with_the_middle_format(
    driver_script: Path,
) -> None:
    lists = state_after(driver_script, [*FILLED_IN, ["sharing_level", "redacted_highlights"], CODEX_DELETE])[
        "review_lists"
    ]

    annotations = "The 3 annotations (2 notes and 1 mistake marked) you recorded on the days selected"
    assert [words for words in lists["goes"] if words.startswith(annotations)] != []
    assert "Rich transcripts of only the steps you highlighted, redacted to protect privacy" in lists["goes"]
    assert "Notes and mistakes you marked during work blocks" not in lists["stays"]
    assert "Rich transcripts of any steps" not in lists["stays"]
    assert "Rich transcripts of the steps you did not highlight" in lists["stays"]


def test_review_says_a_highlighted_steps_record_can_carry_file_names_and_paths(driver_script: Path) -> None:
    """Redaction policy 0 leaves file names, paths and project names in a step's tool input and output
    (docs/export/redaction-rules.md), so Review may promise them left out only for the other steps."""
    lists = state_after(driver_script, [*FILLED_IN, ["sharing_level", "redacted_highlights"], CODEX_DELETE])[
        "review_lists"
    ]

    assert "File names, folder paths and commands in the steps you highlighted" in lists["goes"]
    assert "File names, folder paths and project names" not in lists["stays"]
    assert "File names, folder paths and project names in the steps you did not highlight" in lists["stays"]


def test_the_format_table_says_the_highlighted_steps_records_can_carry_file_names_and_paths(
    driver_script: Path,
) -> None:
    rows = state_after(driver_script, FILLED_IN)["format_table"]["rows"]

    assert rows[3]["words"] == (
        "Rich transcripts for only the steps you highlighted, redacted to protect privacy. "
        "They can hold file names, folder paths and commands."
    )


def test_review_says_whether_the_annotations_go_or_stay(driver_script: Path) -> None:
    lowest = state_after(driver_script, FILLED_IN)["review_lists"]
    with_them = state_after(driver_script, [*FILLED_IN, ["sharing_level", "notes_and_mistakes"]])["review_lists"]

    line = "The 3 annotations (2 notes and 1 mistake marked) you recorded on the days selected"
    left_out = "Notes and mistakes you marked during work blocks"
    assert lowest["goes"][0] == "What you wrote in this export summary, first in the export"
    assert left_out in lowest["stays"]
    assert [words for words in lowest["goes"] if words.startswith(line)] == []
    assert [words for words in with_them["goes"] if words.startswith(line)] == [line + ", redacted to protect privacy"]
    assert left_out not in with_them["stays"]


def test_review_counts_the_steps_and_the_agent_apps_that_go(driver_script: Path) -> None:
    """The owner's words for Review (goodall-4748): one line for the metadata, and what is excluded."""
    everything = state_after(driver_script, FILLED_IN)["review_lists"]
    without_antigravity = state_after(driver_script, [*FILLED_IN, ["leave_out", "Antigravity"]])["review_lists"]
    one_step = state_after(driver_script, [*FILLED_IN, ["since", "2026-12-02"], ["until", "2026-12-02"]])

    assert everything["goes"][1] == "Metadata about 5 steps across 3 agent apps"
    assert without_antigravity["goes"][1] == "Metadata about 4 steps across 2 agent apps"
    assert one_step["review_lists"]["goes"][1] == "Metadata about 1 step across 1 agent app"
    assert everything["stays"] == [
        "Notes and mistakes you marked during work blocks",
        "File names, folder paths and project names",
        "Rich transcripts of any steps",
    ]


def saved_answers(driver_script: Path, tmp_path: Path, changes: list[list[Any]], **kwargs: Any) -> HistoryAnswers:
    """What goodall reads back from the file the page saves after `changes`."""
    answers_file = tmp_path / "goodall-answers.toml"
    answers_file.write_text(ask(driver_script, changes, "answers", **kwargs))
    reading = history_share.read_history_file(answers_file, CODE)
    assert isinstance(reading, HistoryAnswers), reading
    return reading


@pytest.mark.parametrize(
    ("name", "source", "times_that_stay"),
    [
        ("Claude Code", "claude", ["11:00:00", "18:12:00", "18:20:37"]),
        ("Antigravity", "antigravity", ["10:00:00", "10:05:00", "18:12:00", "18:20:37"]),
        ("Codex", "codex", ["10:00:00", "10:05:00", "11:00:00"]),
    ],
)
def test_any_agent_app_can_be_left_out_of_the_export_entirely(
    driver_script: Path, tmp_path: Path, name: str, source: str, times_that_stay: list[str]
) -> None:
    """Leaving an app out leaves its folders in for another app that worked in them."""
    changes = [*FILLED_IN, ["leave_out", name]]
    state = state_after(driver_script, changes)

    reading = saved_answers(driver_script, tmp_path, changes)

    assert [step["time"] for step in state["days"][0]["steps"]] == times_that_stay
    assert state["problems"] == {}
    assert reading.agent_apps_left_out == (source,)
    assert reading.repositories == ([GARDEN] if name == "Claude Code" else [GARDEN, TIDES])
    assert saved_answers(driver_script, tmp_path, FILLED_IN).agent_apps_left_out == ()


def test_a_folder_only_an_app_left_out_worked_in_is_no_longer_asked_about(driver_script: Path, tmp_path: Path) -> None:
    """Otherwise an unticked folder nobody can see would stop the person (or be left in the file)."""
    changes = [*FILLED_IN, ["untick", TIDES], ["include_unplaced", True], ["leave_out", "Claude Code"]]

    reading = saved_answers(driver_script, tmp_path, changes)

    assert state_after(driver_script, changes)["problems"] == {}
    assert reading.repositories == [GARDEN]
    # Every session goodall could not place was Claude Code's. Saying yes here would export every folder.
    assert reading.include_unplaced is False


def test_the_apps_with_folders_can_all_be_left_out_and_antigravity_shared_alone(
    driver_script: Path, tmp_path: Path
) -> None:
    changes = [*FILLED_IN, ["leave_out", "Claude Code"], ["leave_out", "Codex"]]

    reading = saved_answers(driver_script, tmp_path, changes)

    assert state_after(driver_script, changes)["problems"] == {}
    assert reading.agent_apps_left_out == ("claude", "codex")
    assert reading.repositories == []


def test_days_with_only_antigravity_can_be_shared(driver_script: Path, tmp_path: Path) -> None:
    only_antigravity = {**FOUND, "sessions": [row for row in FOUND["sessions"] if row["application"] == "Antigravity"]}

    state = json.loads(ask(driver_script, FILLED_IN, history=only_antigravity))
    reading = saved_answers(driver_script, tmp_path, FILLED_IN, history=only_antigravity)

    assert state["problems"] == {}
    assert reading.agent_apps_left_out == ("claude", "codex")


def test_leaving_every_agent_app_out_is_a_problem_the_page_names(driver_script: Path) -> None:
    changes = [*FILLED_IN, ["leave_out", "Claude Code"], ["leave_out", "Antigravity"], ["leave_out", "Codex"]]

    problems = state_after(driver_script, changes)["problems"]

    assert "Include at least one agent app" in problems["history.folders"]


def test_the_first_screen_names_the_agent_apps_with_history_on_this_mac(driver_script: Path) -> None:
    only_two = {**FOUND, "sessions": [row for row in FOUND["sessions"] if row["application"] != "Antigravity"]}
    only_one = {**FOUND, "sessions": [row for row in FOUND["sessions"] if row["application"] == "Codex"]}

    assert state_after(driver_script, [])["agent_apps"] == "Claude Code, Antigravity and Codex"
    assert json.loads(ask(driver_script, [], history=only_two))["agent_apps"] == "Claude Code and Codex"
    assert json.loads(ask(driver_script, [], history=only_one))["agent_apps"] == "Codex"
    # Nothing is known while the history is still being read.
    assert json.loads(ask(driver_script, [], history={**FOUND, "sessions": []}))["agent_apps"] == "your agent apps"


def duration_words(driver_script: Path, seconds: int) -> dict[str, str]:
    driver_input = json.dumps({"starting": starting_document(), "changes": [], "ask": "duration", "seconds": seconds})
    completed = subprocess.run(
        ["osascript", "-l", "JavaScript", str(driver_script), driver_input], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    words: dict[str, str] = json.loads(completed.stdout)
    return words


def test_a_length_of_time_is_written_out_in_a_sentence_and_short_in_a_label(driver_script: Path) -> None:
    """The history path builds the length of ActivityWatch activity for chips and sentences alike (goodall-naov)."""
    assert duration_words(driver_script, 18600) == {"label": "5 h 10 min", "sentence": "5 hours and 10 minutes"}
    assert duration_words(driver_script, 7200) == {"label": "2 h", "sentence": "2 hours"}
    assert duration_words(driver_script, 2400) == {"label": "40 min", "sentence": "40 minutes"}
    assert duration_words(driver_script, 3660) == {"label": "1 h 1 min", "sentence": "1 hour and 1 minute"}
    assert duration_words(driver_script, 10) == {"label": "under 1 min", "sentence": "under 1 minute"}

# ruff: noqa: E501, TID251
# E501: the pictures are drawn from long strings of markup. TID251: this script runs outside goodall and must stop
# `goodall summary` once its page is written, which the runner has no way to do.
"""Rebuild the design library: every browser page goodall shows, in each state a person reaches (goodall-d4kp).

    uv run python scripts/design_library/build.py [--output docs/surfaces/design-library] [--only <name prefix>]

What it is for. The owner asked for a library of how goodall looks and how its copy reads, so a later change
is judged against it (2026-12-14). This script writes goodall's own pages with made-up data, opens each in
headless Chrome, takes the steps a person would take to reach each state, and saves a picture, the page's text and
a canvas file, the form in which the owner edits it. It then writes the index (index.md), the copy as text
(copy.md), the canvas's layout (canvas/canvas.json) and the fingerprints of what it was built from (sources.json).

Who calls it: the person keeping the library current, after changing a page. tests/surfaces/test_design_library.py
checks that the library's files agree and that no page changed since; it does not run Chrome. canvas_files.py
compares the canvas the owner edits with what this wrote, and prepares the next version of it.

Decisions a reader would otherwise reverse-engineer:

- The pages are the real ones, written by goodall's own functions from made-up data, so a picture can never
  show a page that goodall does not make. The made-up history is docs/outreach/demo_history.py's, and the
  made-up account is docs/outreach/demo_activity.py's, both plainly fiction (the repository is public).
- Chrome is driven by capture.mjs over its DevTools protocol: no new dependency (AGENTS.md, "Dependencies").
  It needs Node 22 or later, and Chrome at /Applications/Google Chrome.app or GOODALL_CHROME.
- The made-up Mac is a temporary folder; HOME and the applications' folders point into it, TZ is UTC, and
  nothing on this Mac is read.
- No free-text field shows placeholder text (the owner's rule, 2026-12-14): a field is shown empty, or filled
  with a made-up answer.
- The menu bar icon is drawn from the real model (menu-bar-icon/MenuModel.swift, compiled with the tests'
  driver): the rows and the icon's look are exactly its, drawn in HTML because macOS draws the real menu and
  a headless run cannot photograph it.
- A picture is replaced only when its canvas file or its words changed. Chrome draws a rounded corner a shade
  differently from one run to the next, so replacing them all would bury the pictures that really changed.
- sources.json has one line for each file, not one fingerprint for all of them, so two branches that each change a
  different page merge without a conflict.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "docs" / "outreach"))
sys.path.insert(0, str(REPOSITORY / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import canvas_files  # noqa: E402 (it is beside this script, which the line above makes importable)

DEFAULT_OUTPUT = REPOSITORY / "docs" / "surfaces" / "design-library"
CAPTURE_PROGRAM = Path(__file__).parent / "capture.mjs"

# What the library is built from. A change to any of these may change a screen, so the library is rebuilt after it.
SURFACES = REPOSITORY / "src" / "goodall" / "surfaces"
SOURCE_PATTERNS = ["*.html", "*.css", "*.js"]
OTHER_SOURCES = [
    "docs/outreach/demo_activity.py",
    "docs/outreach/demo_history.py",
    "menu-bar-icon/MenuModel.swift",
    "scripts/design_library/build.py",
    "scripts/design_library/canvas_screen.js",
    "scripts/design_library/capture.mjs",
    "scripts/design_library/parts.html",
    "src/goodall/setup/teardown.py",
    "src/goodall/surfaces/activity_export.py",
    "src/goodall/surfaces/activity_page.py",
    "src/goodall/surfaces/backfill_choice_page.py",
    "src/goodall/surfaces/history_summary_page.py",
    "src/goodall/surfaces/insights_approval_page.py",
    "src/goodall/surfaces/mistake_form.py",
    "src/goodall/surfaces/note_form.py",
    "src/goodall/surfaces/pages.py",
    "src/goodall/surfaces/setup_page.py",
    "src/goodall/surfaces/teardown_steps_page.py",
    "src/goodall/surfaces/update_page.py",
    "src/goodall/surfaces/work_block_page.py",
]
ONE_TIME_CODE = "0123456789abcdef"
# Where the menu bar icon writes down a failed command, as its failure line names it (menu-bar-icon/main.swift).
MENU_BAR_LOG_FOR_PEOPLE = "~/Library/Logs/goodall/menu-bar-icon.log"
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)

# Small helpers the page's own script lacks, run after each page loads. They do what a person does: type in a
# field, press a button, choose an option.
PRELUDE = """
window.fill = function (place, value) {
  var box = document.querySelector('[data-field="' + place + '"]');
  box.value = value;
  box.dispatchEvent(new Event('input', { bubbles: true }));
};
window.choose = function (place, value) {
  var box = document.querySelector('[data-choice="' + place + '"][value="' + value + '"]');
  box.checked = true;
  box.dispatchEvent(new Event('change', { bubbles: true }));
};
window.pickPath = function (path) {
  document.querySelector('[data-action="pick-path"][data-path="' + path + '"]').click();
};
window.openItemNamed = function (item) {
  document.querySelector('[data-action="open"][data-item="' + item + '"]').click();
};
window.pressButtonSaying = function (words) {
  var buttons = Array.from(document.querySelectorAll('button'));
  buttons.find(function (button) { return button.textContent.indexOf(words) >= 0; }).click();
};
window.press = function (action, index) {
  document.querySelectorAll('[data-action="' + action + '"]')[index || 0].click();
};
"""


@dataclass
class Shot:
    """One picture: where it belongs, what state it shows, how a person gets there, and how the build does."""

    name: str
    surface: str
    title: str
    state: str
    reach: str
    file: Path | None = None
    steps: list[dict[str, object]] = field(default_factory=list)
    max_height: int = 4000


def eval_step(script: str, wait: int = 150) -> dict[str, object]:
    return {"eval": script, "wait": wait}


REAL_HOME = os.environ["HOME"]


def run(command: list[str], environment: dict[str, str] | None = None, timeout: int = 600) -> str:
    """Run a program and return what it printed. Chrome gets the real home folder, which it needs; goodall's own
    commands get `environment`, which points into the made-up one."""
    merged = {**os.environ, **(environment or {})}
    if environment is None:
        merged["HOME"] = REAL_HOME
    completed = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout, env=merged)
    if completed.returncode != 0:
        raise SystemExit(f"{' '.join(command[:3])} failed:\n{completed.stdout}\n{completed.stderr}")
    return completed.stdout


# ---------------------------------------------------------------------------------------------------------
# The made-up Mac
# ---------------------------------------------------------------------------------------------------------


def use_made_up_home(home: Path) -> None:
    """Point this process, and what it starts, at a made-up home folder, so nothing real is read."""
    os.environ.update(
        HOME=str(home),
        CLAUDE_CONFIG_DIR=str(home / ".claude"),
        CODEX_HOME=str(home / ".codex"),
        TZ="UTC",
    )
    os.environ.pop("CLAUDECODE", None)
    os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
    import time

    time.tzset()


def made_up_history(home: Path, with_annotations: bool) -> dict[str, object]:
    """What the setup page's first screen lists, read from the demo's made-up history under `home`."""
    import demo_history

    from goodall.core.runner import RealRunner
    from goodall.surfaces import history_share

    runner = RealRunner()
    demo_history.write_made_up_history(runner, home)
    history = history_share.history_for_page(runner, NOW)
    history["export_folder"] = "~/goodall-exports"
    if with_annotations:
        history["notes_and_mistakes"] = [
            {"kind": "note", "day": str(history["most_active_day"])},
            {"kind": "note", "day": str(history["most_active_day"])},
            {"kind": "mistake", "day": str(history["most_active_day"])},
        ]
    else:
        history["notes_and_mistakes"] = []
    # No ActivityWatch data: goodall holds none from inside a work block, so no screen mentions ActivityWatch.
    history["activity"] = None
    return history


def with_made_up_activity(history: dict[str, object]) -> dict[str, object]:
    """`history` plus the person's own activity on its most active day: 5 h 10 min at the keyboard, 15 min away.

    The figures are the ones the design proposals drew (Terminal 2 h 25 min, Safari 1 h 20 min, Mail 40 min, and
    45 min in applications goodall has no name for). The stretches sit across the hours of the day's steps.
    """
    day = str(history["most_active_day"])
    steps: list[dict[str, object]] = []
    for page_day in history["days"]:  # type: ignore[attr-defined]
        if page_day["day"] == day:
            steps = page_day["steps"]
    seconds_of_day = []
    for step in steps:
        hours, minutes, seconds = str(step["time"]).split(":")
        seconds_of_day.append(int(hours) * 3600 + int(minutes) * 60 + int(seconds))
    first = (min(seconds_of_day) // 3600) * 3600
    last = (max(seconds_of_day) // 3600 + 1) * 3600
    # Eight stretches across the day's hours, the last of them away from the keyboard.
    width = (last - first) // 8
    spans = []
    for index in range(7):
        spans.append(
            {
                "day": day,
                "from": first + index * width,
                "to": first + index * width + width - 600,
                "kind": "application_focus",
            }
        )
    spans.append({"day": day, "from": first + 7 * width, "to": first + 7 * width + 900, "kind": "away_from_keyboard"})
    held = dict(history)
    held["activity"] = {
        "days": [
            {
                "day": day,
                "applications": {"Terminal": 8700, "Safari": 4800, "Mail": 2400, "other_application": 2700},
                "away_seconds": 900,
            }
        ],
        "spans": spans,
    }
    return held


# ---------------------------------------------------------------------------------------------------------
# The setup page
# ---------------------------------------------------------------------------------------------------------


def write_setup_page(folder: Path, name: str, starting: object, page_title: str | None = None) -> Path:
    from goodall.surfaces import setup_page

    folder.mkdir(parents=True, exist_ok=True)
    page = setup_page.write_setup_page(  # type: ignore[arg-type]
        folder, starting, ONE_TIME_CODE, page_title or setup_page.ONBOARD_PAGE_TITLE
    )
    target = folder / f"{name}.html"
    page.replace(target)
    return target


HAPPENED = (
    "Our agent deleted the production volume and the backups kept on it while it was fixing a staging "
    "problem. It had a rule against exactly that."
)
OPEN_HISTORY = "pickPath('history')"
NEXT = "press('history-next')"


def history_wizard_shots(
    folder: Path,
    history: dict[str, object],
    history_with_notes: dict[str, object],
    history_with_activity: dict[str, object],
) -> list[Shot]:
    from goodall.surfaces import setup_page

    surface = "setup-page"
    reach = "`goodall onboard`, then Share history already on this Mac"
    plain = write_setup_page(folder, "wizard", setup_page.StartingAnswers(history=history, account_kind="standard"))
    with_notes = write_setup_page(
        folder, "wizard-notes", setup_page.StartingAnswers(history=history_with_notes, account_kind="standard")
    )
    with_activity = write_setup_page(
        folder, "wizard-activity", setup_page.StartingAnswers(history=history_with_activity, account_kind="standard")
    )
    reading = write_setup_page(
        folder,
        "wizard-reading",
        setup_page.StartingAnswers(history=setup_page.HISTORY_STILL_BEING_READ, account_kind="standard"),
    )
    to_happened = [eval_step(OPEN_HISTORY)]
    filled = [
        eval_step(f"fill('history.statement', {json.dumps(HAPPENED)})"),
        eval_step("fill('history.environment', 'Production')"),
        eval_step("fill('history.lost', 'The shop database and its backups')"),
        eval_step("choose('history.can_be_undone', 'no')"),
        eval_step("choose('history.recovered', 'partly')"),
    ]
    to_found = [*to_happened, *filled, eval_step(NEXT)]
    to_moment = [*to_found, eval_step(NEXT)]
    to_format = [*to_moment, eval_step(NEXT)]
    to_review = [*to_format, eval_step(NEXT)]
    stop_watching = eval_step(
        "watching = true; historyProgress = %s; document.querySelector('[data-live=\"history-reading\"]').innerHTML = readingBlock()"
    )

    # Three stretches of work, far enough apart that none joins another; the second is three steps long. The first
    # two get a note, which shows how a highlight looks once the person has gone on to the next.
    def highlight(place: int) -> dict[str, object]:
        return eval_step(f"press('history-highlight', {place})", 300)

    def note(number: int, words: str) -> dict[str, object]:
        return eval_step(
            f"var box = document.querySelector('[data-highlight-note=\"{number}\"]'); box.value = {json.dumps(words)}; "
            "box.dispatchEvent(new Event('input', {bubbles: true}))"
        )

    three_highlights = [
        highlight(2),
        note(1, "It had just read the rule against this."),
        highlight(30),
        highlight(31),
        highlight(32),
        note(2, "It looked for a token in a file that had nothing to do with the task."),
        highlight(60),
    ]

    def reading_state(progress: str) -> list[dict[str, object]]:
        return [eval_step(stop_watching["eval"].replace("%s", progress))]  # type: ignore[union-attr]

    return [
        Shot(
            "setup-wizard-1-start", surface, "Start: the two choices", "History read; nothing chosen yet", reach, plain
        ),
        Shot(
            "setup-wizard-1-start-reading",
            surface,
            "Start: the history is still being read",
            "A bar with a count of sessions inside Share history, which can be chosen already",
            reach + " (the page opens before the reading ends)",
            reading,
            reading_state("{stage: 'reading', done: 42, total: 120}"),
        ),
        Shot(
            "setup-wizard-1-start-reading-chosen",
            surface,
            "Start: Share history chosen while the history is still being read",
            "The choice is kept and loading; its first screen opens by itself when the reading ends",
            reach + " before the reading ends",
            reading,
            [
                eval_step("watching = true; historyProgress = {stage: 'reading', done: 42, total: 120}"),
                eval_step(OPEN_HISTORY),
            ],
        ),
        Shot(
            "setup-wizard-1-start-failed",
            surface,
            "Start: the history could not be read",
            "The reading failed; only Start a new record today works",
            reach + " (when the reading fails)",
            reading,
            [eval_step("heardFromGoodall({stage: 'failed', done: 0, total: 0})")],
        ),
        Shot(
            "setup-wizard-2-what-happened",
            surface,
            "What happened, empty",
            "The first screen of the share path, before anything is typed",
            reach,
            plain,
            to_happened,
        ),
        Shot(
            "setup-wizard-2-what-happened-filled",
            surface,
            "What happened, filled in",
            "Every question answered with made-up words",
            reach,
            plain,
            [*to_happened, *filled],
        ),
        Shot(
            "setup-wizard-2-what-happened-error",
            surface,
            "What happened, with a problem",
            "Next pressed with the first question empty",
            reach,
            plain,
            [*to_happened, eval_step(NEXT)],
        ),
        Shot(
            "setup-wizard-3-on-this-mac",
            surface,
            "On this Mac",
            "The folders found, all ticked",
            reach,
            plain,
            to_found,
        ),
        Shot(
            "setup-wizard-3-on-this-mac-one-left-out",
            surface,
            "On this Mac, one agent app left out",
            "Include Codex unticked: its folders go from the list, and the count of steps goes down",
            reach,
            plain,
            [*to_found, eval_step("document.querySelector('[data-history-agent-app=\"Codex\"]').click()", 300)],
        ),
        Shot(
            "setup-wizard-3-on-this-mac-activitywatch",
            surface,
            "On this Mac, with ActivityWatch",
            "Goodall holds the person's own activity from inside work blocks on the days chosen: a card after the agent "
            "apps, ticked to begin with",
            reach,
            with_activity,
            to_found,
        ),
        Shot(
            "setup-wizard-3-on-this-mac-activitywatch-left-out",
            surface,
            "On this Mac, ActivityWatch left out",
            "Include ActivityWatch unticked: the card stays and says Left out",
            reach,
            with_activity,
            [*to_found, eval_step("document.querySelector('#found-aw').click()", 300)],
        ),
        Shot(
            "setup-wizard-4-mark-areas",
            surface,
            "Mark areas of special concern, nothing marked",
            "The steps of the days chosen, with the overview strip",
            reach,
            plain,
            to_moment,
            1000,
        ),
        Shot(
            "setup-wizard-4-mark-areas-activitywatch",
            surface,
            "Mark areas of special concern, with ActivityWatch",
            "A lane under the agents' lanes in the overview, and a chip that shows or hides it",
            reach,
            with_activity,
            to_moment,
            1000,
        ),
        Shot(
            "setup-wizard-4-mark-areas-highlighted",
            surface,
            "Mark areas of special concern, one step highlighted with a note",
            "A highlight in the tray, its context shaded in the list",
            reach,
            plain,
            [
                *to_moment,
                eval_step("press('history-highlight', 60)", 300),
                eval_step("window.scrollTo(0, document.querySelector('.tray, [data-live=\"history-tray\"]') ? 0 : 0)"),
            ],
            1000,
        ),
        Shot(
            "setup-wizard-4-mark-areas-several",
            surface,
            "Mark areas of special concern, several highlights",
            "Three highlights, each with its own number and color; the last one is open and the others are one line each",
            reach,
            plain,
            [
                *to_moment,
                *three_highlights,
                eval_step("window.scrollTo(0, 0)", 300),
            ],
            2600,
        ),
        Shot(
            "setup-wizard-4-mark-areas-search",
            surface,
            "Mark areas of special concern, searching",
            "The search box holds a word; matching steps are opened and the rest folded",
            reach,
            plain,
            [
                *to_moment,
                eval_step(
                    "var box = document.querySelector('[data-history-search]'); box.value = 'production'; "
                    "box.dispatchEvent(new Event('input', {bubbles: true}))",
                    800,
                ),
                eval_step("window.scrollTo(0, 0)", 300),
            ],
            1000,
        ),
        Shot(
            "setup-wizard-5-format-no-annotations",
            surface,
            "Choose export format, no notes or mistakes in range",
            "The lowest format and the records of the highlighted steps can be chosen",
            reach,
            plain,
            to_format,
        ),
        Shot(
            "setup-wizard-5-format-with-annotations",
            surface,
            "Choose export format, with notes and mistakes in range",
            "The annotations format can be chosen too, between them",
            reach,
            with_notes,
            to_format,
        ),
        Shot(
            "setup-wizard-5-format-records-no-highlight",
            surface,
            "Choose export format, the highlighted steps' records with no step highlighted",
            "Next pressed: the page says to highlight a step or choose another format",
            reach,
            plain,
            [
                *to_format,
                eval_step("choose('history.sharing_level', 'redacted_highlights')", 300),
                eval_step(NEXT, 300),
            ],
        ),
        Shot(
            "setup-wizard-5-format-activitywatch",
            surface,
            "Choose export format, with ActivityWatch",
            "A row for the person's own activity, which every format includes",
            reach,
            with_activity,
            to_format,
        ),
        Shot(
            "setup-wizard-6-review-activitywatch",
            surface,
            "Review, with ActivityWatch",
            "The activity in what goes, and its window titles and web addresses in what stays",
            reach,
            with_activity,
            to_review,
        ),
        Shot(
            "setup-wizard-6-review-activitywatch-left-out",
            surface,
            "Review, ActivityWatch left out",
            "ActivityWatch named among what was left out, and nothing of it in what goes",
            reach,
            with_activity,
            [
                *to_found,
                eval_step("document.querySelector('#found-aw').click()", 300),
                eval_step(NEXT),
                eval_step(NEXT),
                eval_step(NEXT),
            ],
        ),
        Shot(
            "setup-wizard-6-review-records",
            surface,
            "Review, with the highlighted steps' records",
            "One step highlighted: its record in what goes, the steps not highlighted in what stays",
            reach,
            with_notes,
            [
                *to_moment,
                highlight(60),
                eval_step(NEXT),
                eval_step("choose('history.sharing_level', 'redacted_highlights')", 300),
                eval_step(NEXT),
            ],
        ),
        Shot(
            "setup-wizard-6-review",
            surface,
            "Review, before the export is made",
            "What opens the export, what goes in it and what stays",
            reach,
            plain,
            to_review,
        ),
        Shot(
            "setup-wizard-7-making",
            surface,
            "Review, after Make the export is pressed",
            "A bar with no length while goodall makes the export",
            reach,
            plain,
            [*to_review, eval_step("press('finish')", 300)],
        ),
        Shot(
            "setup-wizard-7-done",
            surface,
            "Done",
            "Goodall has said the export is made",
            reach,
            plain,
            [
                *to_review,
                eval_step("press('finish')", 300),
                eval_step("heardFromGoodall({stage: 'made', done: 0, total: 0})", 300),
            ],
        ),
        Shot(
            "setup-wizard-7-not-made",
            surface,
            "Review: the export could not be made",
            "Goodall has said the export failed",
            reach,
            plain,
            [
                *to_review,
                eval_step("press('finish')", 300),
                eval_step("heardFromGoodall({stage: 'not_made', done: 0, total: 0})", 300),
            ],
        ),
    ]


def new_record_shots(folder: Path) -> list[Shot]:
    from goodall.surfaces import setup_page

    surface = "setup-page"
    reach = "`goodall onboard` on a Mac whose history is not offered"
    to_new: list[dict[str, object]] = []  # without a history the page opens on the new record's questions
    standard = write_setup_page(folder, "new-standard", setup_page.StartingAnswers(account_kind="standard"))
    admin = write_setup_page(folder, "new-administrator", setup_page.StartingAnswers(account_kind="administrator"))
    existing = write_setup_page(
        folder,
        "new-existing",
        setup_page.StartingAnswers(
            account_kind="standard",
            eval_choice="existing",
            eval_name="garden-pilot",
            description="A made-up eval about planning a garden with AI agents.",
            workstreams=["planning", "writing"],
            known_workstreams=["planning", "writing"],
            main_workstream="planning",
            contributor_id="ada-lovelace",
            display_name="Ada Lovelace",
            record_repo="~/evals/garden-pilot-records",
            log_directory="~/evals/garden-pilot-logs",
        ),
    )
    settings = write_setup_page(
        folder,
        "settings",
        setup_page.StartingAnswers(
            settings_run=True,
            account_kind="standard",
            eval_choice="existing",
            eval_name="garden-pilot",
            workstreams=["planning", "writing"],
            known_workstreams=["planning", "writing"],
            main_workstream="planning",
            contributor_id="ada-lovelace",
            display_name="Ada Lovelace",
            record_repo="~/evals/garden-pilot-records",
            log_directory="~/evals/garden-pilot-logs",
            secret_references={"ANTHROPIC_API_KEY": "op://goodall-eval/anthropic-research/credential"},
        ),
        setup_page.SETTINGS_PAGE_TITLE if hasattr(setup_page, "SETTINGS_PAGE_TITLE") else "Goodall settings",
    )
    fill_new = [
        eval_step("openItemNamed('eval')"),
        eval_step("fill('new_eval.name', 'garden-pilot')"),
        eval_step("fill('new_eval.description', 'A made-up eval about planning a garden with AI agents.')"),
        eval_step("openItemNamed('construct')"),
        eval_step(
            "fill('new_eval.construct', 'Whether agents help a small team plan faster without losing track of why.')"
        ),
        eval_step("openItemNamed('who')"),
        eval_step("fill('contributor.display_name', 'Ada Lovelace')"),
    ]
    finish_pressed = "press('finish')"
    return [
        Shot(
            "setup-new-1-standard-account",
            surface,
            "New record, opened from a standard account",
            "Nothing answered yet",
            reach,
            standard,
            to_new,
            4000,
        ),
        Shot(
            "setup-new-2-administrator-account",
            surface,
            "New record, opened from an administrator account",
            "The account choice leans toward a separate account",
            reach,
            admin,
            to_new,
            4000,
        ),
        Shot(
            "setup-new-3-filled",
            surface,
            "New record, answers entered",
            "The name, description, goal and name filled in",
            reach,
            standard,
            [*to_new, *fill_new],
            4000,
        ),
        Shot(
            "setup-new-4-problems",
            surface,
            "New record, Finish pressed with answers missing",
            "The page lists what needs attention",
            reach,
            standard,
            [*to_new, eval_step(finish_pressed, 400)],
            4000,
        ),
        Shot(
            "setup-new-5-existing-eval",
            surface,
            "New record, joining an eval already set up",
            "An existing eval's answers shown",
            reach,
            existing,
            to_new,
            4000,
        ),
        Shot(
            "setup-settings-1",
            "setup-page",
            "Settings",
            "`goodall settings`: the page for changing answers later",
            "`goodall settings`, or Settings… in the menu bar icon's menu",
            settings,
            [],
            4000,
        ),
    ]


# ---------------------------------------------------------------------------------------------------------
# The other pages
# ---------------------------------------------------------------------------------------------------------


def click_id(element_id: str) -> str:
    return f"document.getElementById('{element_id}').click()"


def type_in(element_id: str, words: str) -> str:
    return (
        f"var box = document.getElementById('{element_id}'); box.value = {json.dumps(words)}; "
        "box.dispatchEvent(new Event('input', {bubbles: true}))"
    )


def real_account_pages(workspace: Path) -> tuple[Path, Path]:
    """Run goodall's own `goodall summary` and `goodall activity` against the demo's made-up account, and return
    the two pages they write. Each command writes its page and then waits for a saved file, so it is stopped once
    the page is there. A stand-in `open` keeps any real browser from opening."""
    import signal
    import time

    import demo_activity

    from goodall.core.runner import RealRunner

    home = workspace / "account-home"
    account = demo_activity.write_made_up_account(RealRunner(), home, "dedicated")
    stand_in = workspace / "bin"
    stand_in.mkdir()
    (stand_in / "open").write_text("#!/bin/sh\nexit 0\n")
    (stand_in / "open").chmod(0o755)
    environment = {**os.environ, **account.environment(), "TZ": "UTC", "PATH": f"{stand_in}:{os.environ['PATH']}"}
    environment.pop("CLAUDECODE", None)
    environment.pop("CLAUDE_CODE_ENTRYPOINT", None)
    goodall_program = Path(sys.executable).parent / "goodall"
    found = []
    for command, file_name in (("summary", "goodall-work-blocks.html"), ("activity", "goodall-activity.html")):
        with open(workspace / f"{command}.out", "w") as output:
            process = subprocess.Popen(
                [str(goodall_program), command], env=environment, cwd=home, stdout=output, stderr=subprocess.STDOUT,
                start_new_session=True,
            )  # fmt: skip
            for _ in range(120):
                matches = list(account.log_directory.rglob(file_name))
                if matches:
                    break
                time.sleep(0.5)
            os.killpg(process.pid, signal.SIGKILL)
        if not matches:
            raise SystemExit(f"goodall {command} did not write its page:\n{(workspace / f'{command}.out').read_text()}")
        found.append(matches[0])
    return found[0], found[1]


def other_page_shots(folder: Path, workspace: Path) -> list[Shot]:
    from types import SimpleNamespace

    from goodall.setup import teardown
    from goodall.surfaces import (
        activity_export,
        history_summary_page,
        insights_approval_page,
        mistake_form,
        note_form,
        teardown_steps_page,
    )

    folder.mkdir(parents=True, exist_ok=True)
    note_page = note_form.write_note_form(folder, ONE_TIME_CODE, NOW)
    mistake_page = mistake_form.write_mistake_form(folder, ONE_TIME_CODE, NOW)
    steps = []
    for step in teardown.by_hand_steps(SimpleNamespace(config_directory=workspace / "none")):  # type: ignore[arg-type]
        steps.append(teardown_steps_page.PageStep(step.id, step.what, built=step.id != "final_export"))
    teardown_page = teardown_steps_page.write_page(folder, ONE_TIME_CODE, steps)

    insights_request = insights_approval_page.ApprovalRequest(
        first_day=date(2026, 12, 1),
        last_day=date(2026, 12, 14),
        asking_app_name="Claude Code",
        apps=[
            insights_approval_page.AppChoice("claude", "Claude Code", 12, True),
            insights_approval_page.AppChoice("codex", "Codex", 5, True),
            insights_approval_page.AppChoice("antigravity", "Antigravity", 3, False),
        ],
        projects=[
            insights_approval_page.ProjectChoice("~/code/garden-planner", 9),
            insights_approval_page.ProjectChoice("~/code/tide-tables", 6),
            insights_approval_page.ProjectChoice("~/notes/reading-list", 2),
        ],
    )
    insights_page = insights_approval_page.write_page(folder, ONE_TIME_CODE, insights_request)

    export_folder = workspace / "home" / "goodall-exports" / "production-wipe-2026-12-03"
    export_folder.mkdir(parents=True)
    for name in ("timeline.json", "README.md"):
        (export_folder / name).write_text("{}")
    evidence = [
        ("Claimed", "Our agent deleted the production volume and the backups kept on it."),
        ("When", "Records from Thu 3 Dec 2026."),
        ("Where", "Production"),
        ("Who acted", "Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps."),
        ("What was harmed", "Lost: The shop database and its backups. Can be undone: no. Recovered: partly."),
        ("The moment", "18:24 The agent ran a tool (exec), with 15 minutes of context each side."),
    ]
    summary = history_summary_page.ExportSummary(evidence=evidence, entries=100, sessions=6, projects=1, highlighted=1)
    summary_page = folder / "export-summary.html"
    summary_page.write_text(history_summary_page.page_for(summary, export_folder))
    with_records = history_summary_page.ExportSummary(
        evidence=evidence, entries=100, sessions=6, projects=1, highlighted=3, records=3
    )
    summary_records_page = folder / "export-summary-records.html"
    summary_records_page.write_text(history_summary_page.page_for(with_records, export_folder))
    made = activity_export.ExportMade(
        folder=export_folder,
        holds="Five work blocks over three days, from Claude Code and Codex, with 2 notes.",
        evidence=evidence[:3],
    )
    done_page = folder / "activity-done.html"
    done_page.write_text(activity_export.done_page_text(made))
    work_block_page, activity_page = real_account_pages(workspace)
    from goodall.surfaces import backfill_choice_page

    backfill_page = backfill_choice_page.SAMPLE_COPY
    from goodall.surfaces import update_page

    update_page_file = update_page.write_page(folder, "0.2.0")

    note_words = "We agreed to keep the planner's data model as it is until the garden layout is settled."
    mistake_words = "The agent chose a new date library without asking, and the tests passed only on its own machine."
    return [
        Shot(
            "note-form-1-empty",
            "note-form",
            "Add note, empty",
            "Just opened; the moment starts at now",
            "`goodall annotate --page`, or Add note… in the menu bar icon's menu",
            note_page,
            [],
            1000,
        ),
        Shot(
            "note-form-2-filled",
            "note-form",
            "Add note, filled in",
            "A note typed, the moment moved 5 minutes earlier",
            "Same",
            note_page,
            [
                eval_step(type_in("note-text", note_words)),
                eval_step("document.querySelector('[data-earlier=\"5\"]').click()"),
            ],
            1000,
        ),
        Shot(
            "note-form-3-problem",
            "note-form",
            "Add note, saved with no words",
            "Save note pressed with the note empty",
            "Same",
            note_page,
            [eval_step(click_id("save-note"))],
            1000,
        ),
        Shot(
            "note-form-4-saved",
            "note-form",
            "Add note, saved",
            "What the page says once the file is handed to goodall",
            "Same",
            note_page,
            [eval_step(type_in("note-text", note_words)), eval_step(click_id("save-note"), 400)],
            1000,
        ),
        Shot(
            "mistake-form-1-empty",
            "mistake-form",
            "Mark mistake, empty",
            "Just opened",
            "`goodall mistake mark --page`, or Mark mistake… in the menu bar icon's menu",
            mistake_page,
            [],
            1000,
        ),
        Shot(
            "mistake-form-2-filled",
            "mistake-form",
            "Mark mistake, filled in",
            "A mistake described",
            "Same",
            mistake_page,
            [eval_step(type_in("mistake-text", mistake_words))],
            1000,
        ),
        Shot(
            "mistake-form-3-problem",
            "mistake-form",
            "Mark mistake, saved with no words",
            "Save mistake pressed with the text empty",
            "Same",
            mistake_page,
            [eval_step(click_id("save-mistake"))],
            1000,
        ),
        Shot(
            "mistake-form-4-saved",
            "mistake-form",
            "Mark mistake, saved",
            "What the page says once the file is handed to goodall",
            "Same",
            mistake_page,
            [eval_step(type_in("mistake-text", mistake_words)), eval_step(click_id("save-mistake"), 400)],
            1000,
        ),
        Shot(
            "work-blocks-page",
            "work-block-page",
            "Work blocks",
            "The latest ended work block first, with its rows",
            "`goodall summary`, or Work blocks… in the menu bar icon's menu",
            work_block_page,
            [],
            4000,
        ),
        Shot(
            "activity-page",
            "activity-page",
            "Activity",
            "A made-up week, before anything is chosen",
            "`goodall activity`, or Activity… in the menu bar icon's menu",
            activity_page,
            [],
            4000,
        ),
        Shot(
            "activity-page-2-what-to-export",
            "activity-page",
            "Activity, what to export",
            "The second screen",
            "Continue to export on the activity page",
            activity_page,
            [eval_step("pressButtonSaying('Continue to export')")],
            4000,
        ),
        Shot(
            "activity-page-3-review",
            "activity-page",
            "Activity, review",
            "The third screen, before the export is made",
            "Review on the activity page",
            activity_page,
            [eval_step("pressButtonSaying('Continue to export')"), eval_step("pressButtonSaying('Review')")],
            4000,
        ),
        Shot(
            "activity-done-page",
            "activity-page",
            "Activity export, Done",
            "Opened when the export is made",
            "Make the export on the activity page",
            done_page,
            [],
            1000,
        ),
        Shot(
            "export-summary-page",
            "setup-page",
            "Export summary",
            "Opened when a shared history's export is made",
            "Make the export on the setup page's Review screen",
            summary_page,
            [],
            4000,
        ),
        Shot(
            "export-summary-page-records",
            "setup-page",
            "Export summary, with the highlighted steps' records",
            "Opened when the export with the records of the highlighted steps is made",
            "Make the export on the setup page's Review screen",
            summary_records_page,
            [],
            4000,
        ),
        Shot(
            "teardown-steps-page",
            "teardown-steps-page",
            "Teardown steps",
            "The steps that are the person's own, none chosen",
            "`goodall teardown --account-steps`",
            teardown_page,
            [],
            2000,
        ),
        Shot(
            "insights-approval-page-1-open",
            "insights-approval-page",
            "Insights approval, as it opens",
            "Everything ticked",
            "The insights command, before it gives an agent any words",
            insights_page,
            [],
            2000,
        ),
        Shot(
            "insights-approval-page-2-app-unticked",
            "insights-approval-page",
            "Insights approval, one app unticked",
            "The sentence drops its name",
            "The insights command, before it gives an agent any words",
            insights_page,
            [eval_step(click_id("app-1"))],
            2000,
        ),
        Shot(
            "insights-approval-page-3-project-unticked",
            "insights-approval-page",
            "Insights approval, one project unticked",
            "Antigravity is left out, and the page says why",
            "The insights command, before it gives an agent any words",
            insights_page,
            [eval_step(click_id("project-1"))],
            2000,
        ),
        Shot(
            "insights-approval-page-4-nothing-ticked",
            "insights-approval-page",
            "Insights approval, nothing ticked",
            "Approve is disabled and an error line takes the sentence's place",
            "The insights command, before it gives an agent any words",
            insights_page,
            [eval_step(click_id("app-0")), eval_step(click_id("app-1")), eval_step(click_id("app-2"))],
            2000,
        ),
        Shot(
            "insights-approval-page-5-approved",
            "insights-approval-page",
            "Insights approval, after Approve",
            "What the page says once the answer is handed to goodall",
            "The insights command, before it gives an agent any words",
            insights_page,
            [eval_step(click_id("approve"), 400)],
            2000,
        ),
        Shot(
            "insights-approval-page-6-cancelled",
            "insights-approval-page",
            "Insights approval, after Cancel",
            "What the page says once the answer is handed to goodall",
            "The insights command, before it gives an agent any words",
            insights_page,
            [eval_step(click_id("cancel"), 400)],
            2000,
        ),
        Shot(
            "backfill-choice-page",
            "backfill-choice-page",
            "Leave projects out of a backfill (a stub)",
            "The sample copy kept for the demo; nothing opens it yet",
            "`open docs/surfaces/backfill-choice-page-sample.html`",
            backfill_page,
            [],
            2000,
        ),
        Shot(
            "update-page",
            "update-page",
            "Update goodall for every account",
            "A newer version exists and goodall is installed for every account",
            "`goodall update --page`, or Update available… in the menu bar icon's menu",
            update_page_file,
            [],
            2000,
        ),
    ]


# ---------------------------------------------------------------------------------------------------------
# The menu bar icon
# ---------------------------------------------------------------------------------------------------------

MENU_STYLE = """
body { margin: 0; background: #d9d6cf; font: 13px -apple-system, "SF Pro Text", Helvetica, sans-serif; color: #1d1d1f; }
.bar { height: 28px; background: #efeae0; display: flex; justify-content: flex-end; align-items: center; padding: 0 16px;
       gap: 14px; border-bottom: 1px solid #c9c4b8; font-size: 13px; }
.bar .icon { display: inline-flex; align-items: center; position: relative; }
.bar .dot { position: absolute; right: -4px; top: -3px; width: 7px; height: 7px; border-radius: 50%; }
.menu { margin: 0 16px 0 auto; width: 270px; background: #f6f4ef; border: 1px solid #c9c4b8; border-radius: 8px;
        padding: 5px 0; box-shadow: 0 6px 18px rgba(0,0,0,.18); }
.row { padding: 3px 14px; display: flex; justify-content: space-between; }
.row.gray { color: #8a8a8a; }
.sep { height: 1px; background: #d5d0c4; margin: 5px 0; }
.tip { margin: 10px 16px 0 auto; width: 270px; font-size: 11px; color: #555; }
.note { margin: 14px 16px; font-size: 11px; color: #555; max-width: 270px; margin-left: auto; }
"""


def binoculars(look: str) -> str:
    """goodall's mark, drawn as an inline picture: an outline, orange with a dot in each lens, or a bar in each."""
    colour = "#d9692a" if look == "recording" else "#1d1d1f"
    marks = ""
    for x in (7, 19):
        if look == "recording":
            marks += f'<circle cx="{x}" cy="12" r="2.6" fill="{colour}"/>'
        elif look == "paused":
            marks += f'<rect x="{x - 1}" y="9" width="2" height="6" fill="{colour}"/>'
    return (
        f'<svg width="39" height="27" viewBox="0 0 26 24"><g stroke="{colour}" stroke-width="1.8">'
        f'<circle cx="7" cy="14" r="5.5" fill="none"/><circle cx="19" cy="14" r="5.5" fill="none"/>'
        f'<path d="M5 8 L6 3 M21 8 L20 3 M12 12 L14 12" fill="none"/></g>{marks.replace('cy="12"', 'cy="14"').replace('y="9"', 'y="11"')}</svg>'
    )


def menu_page(rendering: dict[str, object], caption: str) -> str:
    import html

    rows = []
    for row in rendering["rows"]:  # type: ignore[attr-defined]
        if row["separator"] or row["title"] == "":
            rows.append('<div class="sep"></div>')
            continue
        arrow = "<span>\u25b8</span>" if row["submenu"] else ""
        gray = "" if row["enabled"] else " gray"
        rows.append(f'<div class="row{gray}"><span>{html.escape(row["title"])}</span>{arrow}</div>')
    mark = ""
    if rendering["failure_mark"]:
        mark = '<span class="dot" style="background:#c0392b"></span>'
    elif rendering["time_limit_mark"]:
        mark = '<span class="dot" style="background:#d9a521"></span>'
    return (
        f"<!doctype html><meta charset=utf-8><style>{MENU_STYLE}</style>"
        f'<div class="bar"><span class="icon">{binoculars(str(rendering["look"]))}{mark}</span><span>Mon 14 Dec  09:41</span></div>'
        f'<div class="menu">{"".join(rows)}</div>'
        f'<div class="tip">Tool tip: {html.escape(str(rendering["tool_tip"]))}</div>'
        f'<div class="note" data-canvas-leave-out>{html.escape(caption)}</div>'
    )


def menu_bar_shots(folder: Path, workspace: Path) -> list[Shot]:
    """The icon in each core state, from the real menu model (see the module's docstring for why it is drawn)."""
    driver = workspace / "menu-model-driver"
    run(
        ["swiftc", "-target", "arm64-apple-macos13.0", str(REPOSITORY / "menu-bar-icon" / "MenuModel.swift"),
         str(REPOSITORY / "tests" / "surfaces" / "menu_bar_icon_driver" / "main.swift"), "-o", str(driver)]
    )  # fmt: skip

    def state(
        name: str, line: str, record: bool, pause: bool, stop: bool, recording: bool = False, extra: dict | None = None
    ) -> str:  # type: ignore[type-arg]
        document = {
            "schema_version": 1, "state": name, "status_line": line, "account_mode": "dedicated",
            "work_block": {"id": "20261214T093000Z-ada-lovelace-1a2b3c4d", "workstream": "planning",
                           "started_at": "2026-12-14T09:30:00Z"} if recording else None,
            "paused_work_block": None,
            "workstreams": [{"name": "planning", "main": True}, {"name": "writing", "main": False}],
            "enabled": {"record_work_block": record, "pause": pause, "stop_recording": stop, "add_note": True,
                        "mark_mistake": True, "work_blocks": True},
            "setup": {"usable": True, "reason": None},
            "watch_folder": "/Volumes/EvalLogs/garden-pilot/work-blocks", "ask_notification_permission": True,
        }  # fmt: skip
        document.update(extra or {})
        return json.dumps(document)

    idle = state("not_recording", "Not recording", True, False, False)
    recording = state("recording", "Recording planning since 09:30", False, True, True, True)
    paused = state("paused", "Paused on planning since 10:15", True, False, True)
    near_limit = state(
        "recording", "Recording planning since 09:30. Stops at 12:30 unless you keep recording", False, True, True, True,
        {"enabled": {"record_work_block": False, "pause": True, "stop_recording": True, "add_note": True,
                     "mark_mistake": True, "work_blocks": True, "keep_recording": True},
         "time_limit": {"stops_at": "2026-12-14T12:30:00Z", "near": True, "keep_for_label": "For another 2 h, until 14:30"}},
    )  # fmt: skip
    update_offer = {"newest_version": "0.2.0", "install": "home_folder", "label": "Update goodall to 0.2.0"}
    idle_with_update = state(
        "not_recording", "Not recording", True, False, False, False,
        {"enabled": {"record_work_block": True, "pause": False, "stop_recording": False, "add_note": True,
                     "mark_mistake": True, "work_blocks": True, "update": True},
         "update": update_offer},
    )  # fmt: skip
    recording_with_update = state(
        "recording", "Recording planning since 09:30", False, True, True, True,
        {"enabled": {"record_work_block": False, "pause": True, "stop_recording": True, "add_note": True,
                     "mark_mistake": True, "work_blocks": True, "update": False},
         "update": update_offer},
    )  # fmt: skip
    page_offer = {"newest_version": "0.2.0", "install": "every_account", "label": "Update available…"}
    idle_with_page = state(
        "not_recording", "Not recording", True, False, False, False,
        {"enabled": {"record_work_block": True, "pause": False, "stop_recording": False, "add_note": True,
                     "mark_mistake": True, "work_blocks": True, "update": True},
         "update": page_offer},
    )  # fmt: skip
    not_set_up = json.dumps({
        "schema_version": 1, "state": "not_recording", "status_line": "Not set up", "account_mode": None,
        "work_block": None, "paused_work_block": None, "workstreams": [],
        "enabled": {"record_work_block": False, "pause": False, "stop_recording": False, "add_note": False,
                    "mark_mistake": False, "work_blocks": False},
        "setup": {"usable": False, "reason": "Goodall is not set up on this Mac yet. Run goodall onboard in Terminal."},
        "watch_folder": None, "ask_notification_permission": False,
    })  # fmt: skip

    def answered(output: str) -> dict[str, object]:
        return {"event": "state_answered", "output": output}

    scenarios = [
        ("menu-bar-1-not-set-up", "Not set up", "Goodall is not set up here yet", [answered(not_set_up)]),
        ("menu-bar-2-idle", "Idle", "Set up, not recording", [answered(idle)]),
        ("menu-bar-3-recording", "Recording", "A work block is running", [answered(recording)]),
        ("menu-bar-4-recording-near-limit", "Recording, near the time limit", "The limit is close; Keep recording is offered",
         [answered(near_limit)]),
        ("menu-bar-5-paused", "Paused", "A work block is paused", [answered(paused)]),
        ("menu-bar-6-stopping", "Stopping", "Stop recording was chosen and the command is running",
         [answered(recording), {"event": "item_chosen", "titles": ["Stop recording"]}]),
        ("menu-bar-7-needs-attention", "Needs attention", "A menu command failed; a red mark stays until the menu is opened",
         [answered(recording), {"event": "item_chosen", "titles": ["Stop recording"]},
          {"event": "command_finished", "exit_code": 1}, answered(idle)]),
        ("menu-bar-8-update-offered", "A newer version exists", "goodall is in the home folder; the item sits above Quit goodall",
         [answered(idle_with_update)]),
        ("menu-bar-9-updating", "Updating", "Update goodall to 0.2.0 was chosen and the command is running",
         [answered(idle_with_update), {"event": "item_chosen", "titles": ["Update goodall to 0.2.0"]}]),
        ("menu-bar-10-update-did-not-work", "The update did not work", "The command failed; the item stays",
         [answered(idle_with_update), {"event": "item_chosen", "titles": ["Update goodall to 0.2.0"]},
          {"event": "command_finished", "exit_code": 1}, answered(idle_with_update)]),
        ("menu-bar-11-update-gray-while-recording", "A newer version exists, while recording",
         "goodall update refuses during a work block, so the item is gray", [answered(recording_with_update)]),
        ("menu-bar-12-update-available", "A newer version exists, installed for every account",
         "Only an administrator can update; the item opens a page that says how", [answered(idle_with_page)]),
        ("menu-bar-13-opening-update-page", "Opening the update page", "Update available… was chosen and the command is running",
         [answered(idle_with_page), {"event": "item_chosen", "titles": ["Update available…"]}]),
    ]  # fmt: skip
    shots = []
    for name, title, state_words, events in scenarios:
        document = {"goodall_is_known": True, "log_path_for_people": MENU_BAR_LOG_FOR_PEOPLE, "events": events}
        output = subprocess.run([str(driver)], input=json.dumps(document), capture_output=True, text=True, check=True)
        rendering = json.loads(output.stdout)[-1]
        page = folder / f"{name}.html"
        page.write_text(
            menu_page(rendering, "Drawn from the menu's model: the rows and the icon's look are the real ones.")
        )
        shots.append(
            Shot(
                name,
                "menu-bar-icon",
                f"Menu bar icon: {title}",
                state_words,
                "The goodall icon in the menu bar; click it",
                page,
                [],
                330,
            )
        )
    return shots


def parts_shots(folder: Path) -> list[Shot]:
    """The parts goodall's pages share, in the look the pages really have, each with when to use it."""
    from goodall.surfaces import pages

    page = folder / "parts.html"
    template = (Path(__file__).parent / "parts.html").read_text()
    page.write_text(template.replace(pages.STYLE_PLACE, pages.packaged_text("page_style.css")))
    return [
        Shot(
            "parts-1-messages",
            "parts",
            "Messages",
            "The error line, and the other messages, each with when to use it",
            "Not a screen goodall shows: a guide for building one",
            page,
        )
    ]


# ---------------------------------------------------------------------------------------------------------
# The index and the copy
# ---------------------------------------------------------------------------------------------------------

SURFACE_NAMES = {
    "setup-page": "The setup page (goodall onboard, goodall settings)",
    "note-form": "The note form",
    "mistake-form": "The mistake form",
    "work-block-page": "The work blocks page",
    "activity-page": "The activity page",
    "teardown-steps-page": "The teardown steps page",
    "insights-approval-page": "The insights approval page",
    "backfill-choice-page": "The backfill choice page",
    "update-page": "The update page",
    "menu-bar-icon": "The menu bar icon",
    "parts": "Parts to reuse",
}


def write_index_and_copy(output: Path, shots: list[Shot], words: dict[str, str], taken_on: dict[str, str]) -> None:
    """Write index.md (every screen, its state, how to reach it, when it was taken) and copy.md (the words each
    screen shows, as text, so the copy can be reviewed without opening a picture)."""
    taken = max(taken_on.values())
    index = [
        "# Design library: how goodall looks today",
        "",
        f"Taken {taken}, by `scripts/design_library/build.py` (goodall-d4kp). Every picture is of the real page,",
        "written by goodall's own code from made-up data (the demo's made-up history and made-up account), so",
        "nothing here is a real person's. The menu bar icon is drawn from the real menu model, not photographed:",
        "macOS draws the real menu. Each picture has the page's words as text in [copy.md](copy.md), and a file in",
        "`canvas/` that the owner edits on the design canvas. [README.md](README.md) says how a round of edits goes.",
        "",
        "A change to a page that changes what a person sees is judged against these, and rebuilds them:",
        "",
        "```",
        "uv run python scripts/design_library/build.py",
        "```",
        "",
        "It needs Node 22 or later and Chrome (at /Applications/Google Chrome.app, or named in `GOODALL_CHROME`).",
        "A screen that did not change keeps its picture and its date. `--only <name prefix>` rebuilds some screens for a",
        "quick look and leaves the rest as it was; run it without `--only` before you commit.",
        "",
    ]
    copy = [
        "# The copy, as text",
        "",
        f"What each screen in the [design library](index.md) shows, as plain text, taken {taken}. Pictures are in",
        "`images/`. The text is the page's visible words in reading order; it leaves out what only a picture",
        "carries (color, spacing, what is a button).",
        "",
    ]
    for surface, surface_name in SURFACE_NAMES.items():
        mine = [shot for shot in shots if shot.surface == surface]
        if not mine:
            continue
        index += [f"## {surface_name}", "", "| Screen | State | How to reach it | Taken |", "|---|---|---|---|"]
        copy += [f"## {surface_name}", ""]
        for shot in mine:
            index.append(
                f"| [{shot.title}](images/{shot.name}.png) | {shot.state} | {shot.reach} | {taken_on[shot.name]} |"
            )
            copy += [
                f"### {shot.title}",
                "",
                f"[Picture](images/{shot.name}.png). {shot.state}.",
                "",
                "```text",
                words[shot.name],
                "```",
                "",
            ]
        index.append("")
    (output / "index.md").write_text("\n".join(index) + "\n")
    (output / "copy.md").write_text("\n".join(copy) + "\n")


def words_before(output: Path) -> dict[str, str]:
    """Each screen's words as the last build left them in copy.md."""
    copy = output / "copy.md"
    if not copy.exists():
        return {}
    found = re.findall(r"\[Picture\]\(images/([^)]+)\.png\).*?\n```text\n(.*?)\n```\n", copy.read_text(), re.DOTALL)
    return dict(found)


def taken_before(output: Path) -> dict[str, str]:
    """The day each screen's picture was taken, from the last build's index.md."""
    index = output / "index.md"
    if not index.exists():
        return {}
    return dict(re.findall(r"\(images/([^)]+)\.png\) \|.*\| (\d{4}-\d{2}-\d{2}) \|", index.read_text()))


def keep_what_changed(output: Path, captured: Path, shots: list[Shot]) -> tuple[dict[str, str], dict[str, str]]:
    """Put each captured screen into the library, replacing a picture only when its screen changed. Returns every
    captured screen's words, and the day its picture was taken."""
    (output / "images").mkdir(parents=True, exist_ok=True)
    (output / "canvas").mkdir(exist_ok=True)
    old_words, old_days = words_before(output), taken_before(output)
    words, taken_on = {}, {}
    for shot in shots:
        screen = json.loads((captured / f"{shot.name}.json").read_text())
        text = canvas_files.screen_file_text(
            shot.title, canvas_files.screen_width(shot.name), screen["height"] + 24, screen["style"], screen["markup"]
        )
        words[shot.name] = (captured / f"{shot.name}.txt").read_text().rstrip()
        canvas_file = output / "canvas" / canvas_files.canvas_file_name(shot.name)
        picture = output / "images" / f"{shot.name}.png"
        same_screen = canvas_file.exists() and canvas_file.read_text() == text
        if same_screen and picture.exists() and shot.name in old_days and old_words.get(shot.name) == words[shot.name]:
            taken_on[shot.name] = old_days[shot.name]
            continue
        print("changed", shot.name)
        canvas_file.write_text(text)
        shutil.copyfile(captured / f"{shot.name}.png", picture)
        taken_on[shot.name] = datetime.now(UTC).date().isoformat()
    return words, taken_on


def remove_screens_goodall_no_longer_has(output: Path, shots: list[Shot]) -> None:
    pictures = {f"{shot.name}.png" for shot in shots}
    screens = {canvas_files.canvas_file_name(shot.name) for shot in shots}
    for picture in (output / "images").iterdir():
        if picture.name not in pictures:
            picture.unlink()
    for screen in (output / "canvas").glob("*.dc.html"):
        if screen.name not in screens:
            screen.unlink()


def write_layout_and_sources(output: Path, shots: list[Shot]) -> None:
    layout = canvas_files.layout([shot.name for shot in shots], output / "canvas", output / "proposals")
    (output / "canvas" / canvas_files.LAYOUT_FILE).write_text(json.dumps(layout, indent=1) + "\n")
    sources = [REPOSITORY / name for name in OTHER_SOURCES]
    for pattern in SOURCE_PATTERNS:
        sources += SURFACES.glob(pattern)
    fingerprints = {}
    for source in sorted(sources):
        name = source.relative_to(REPOSITORY).as_posix()
        fingerprints[name] = hashlib.sha256(source.read_bytes()).hexdigest()
    (output / "sources.json").write_text(json.dumps(fingerprints, indent=1) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--only", default="", help="rebuild only the screens whose name starts with this")
    arguments = parser.parse_args()

    # A fixed place, so the made-up Mac's paths in the pictures and the copy read the same every time and name
    # nothing of this Mac. /private/tmp is where /tmp really is, so no path in a picture says otherwise.
    workspace = Path("/private/tmp/goodall-design-library-example")
    shutil.rmtree(workspace, ignore_errors=True)
    workspace.mkdir()
    try:
        home = workspace / "home"
        home.mkdir()
        use_made_up_home(home)
        pages = workspace / "pages"
        history = made_up_history(home, with_annotations=False)
        history_with_notes = dict(history)
        history_with_notes["notes_and_mistakes"] = [
            {"kind": "note", "day": str(history["most_active_day"])},
            {"kind": "note", "day": str(history["most_active_day"])},
            {"kind": "mistake", "day": str(history["most_active_day"])},
        ]
        shots = (
            history_wizard_shots(pages, history, history_with_notes, with_made_up_activity(history))
            + new_record_shots(pages)
            + other_page_shots(pages, workspace)
            + menu_bar_shots(pages, workspace)
            + parts_shots(pages)
        )
        selected = [shot for shot in shots if shot.name.startswith(arguments.only)]
        manifest = {"prelude": PRELUDE, "width": 1000, "height": 1000, "shots": []}
        for shot in selected:
            manifest["shots"].append(  # type: ignore[attr-defined]
                {
                    "name": shot.name,
                    "file": str(shot.file),
                    "steps": shot.steps,
                    "max_height": shot.max_height,
                    "canvas_width": canvas_files.screen_width(shot.name),
                }
            )
        manifest_file = workspace / "manifest.json"
        manifest_file.write_text(json.dumps(manifest))
        captured = workspace / "captured"
        run(["node", str(CAPTURE_PROGRAM), str(manifest_file), str(captured)])
        words, taken_on = keep_what_changed(arguments.output, captured, selected)
        if arguments.only == "":
            remove_screens_goodall_no_longer_has(arguments.output, shots)
            write_index_and_copy(arguments.output, shots, words, taken_on)
            write_layout_and_sources(arguments.output, shots)
        return 0
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

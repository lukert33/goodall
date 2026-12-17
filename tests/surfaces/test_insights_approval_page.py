"""The insights approval page (ADR 0048): what it shows, and how goodall reads the answer it saves.

The page (goodall.surfaces.insights_approval_page) is written in Python
with every app and folder name escaped, so Python's own html.parser can
check what it shows (tests/surfaces/page_accessibility.py). Its script is
tested in test_insights_approval_page_script.py. Here the fake runner stands
in for `open` and for the person at the browser, as in
tests/setup/test_teardown_account_steps.py: when goodall "opens" the page,
the test reads its one-time code and saves a file into Downloads.
"""

import io
import json
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from page_accessibility import Element, fields_without_a_name, parse

from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import insights_approval_page, pages
from goodall.surfaces.insights_approval_page import AppChoice, ApprovalRequest, ProjectChoice

CODE = "0123456789abcdef"
REQUEST = ApprovalRequest(
    first_day=date(2026, 12, 1),
    last_day=date(2026, 12, 14),
    asking_app_name="Claude Code",
    apps=[
        AppChoice(source="claude", name="Claude Code", sessions=12, arranged_in_folders=True),
        AppChoice(source="codex", name="Codex", sessions=5, arranged_in_folders=True),
        AppChoice(source="antigravity", name="Antigravity", sessions=3, arranged_in_folders=False),
    ],
    projects=[
        ProjectChoice(folder="~/code/garden-planner", sessions=9),
        ProjectChoice(folder="~/code/tide-tables", sessions=6),
        ProjectChoice(folder="~/notes/reading-list", sessions=2),
    ],
)


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    pauses: list[float] = []
    monkeypatch.setattr(pages, "pause", pauses.append)
    return pauses


def written_page(tmp_path: Path, request: ApprovalRequest = REQUEST) -> str:
    return insights_approval_page.write_page(tmp_path, CODE, request).read_text()


def text_of(html: str) -> str:
    return " ".join(parse(html).text().split())


def checkboxes(html: str) -> list[Element]:
    found = []
    for element in parse(html).descendants():
        if element.tag == "input" and element.attributes.get("type") == "checkbox":
            found.append(element)
    return found


def page_document(page_text: str) -> dict[str, Any]:
    match = re.search(
        r'<script type="application/json" id="goodall-insights-approval">(.*?)</script>', page_text, re.DOTALL
    )
    assert match is not None
    document: dict[str, Any] = json.loads(match.group(1))
    return document


# What the page shows.


def test_the_title_names_the_app_that_asked() -> None:
    text = text_of(insights_approval_page.write_page_text(CODE, REQUEST))

    assert "Share these sessions with Claude Code?" in text


def test_the_title_says_your_agent_when_goodall_cannot_tell_which_app_asked(tmp_path: Path) -> None:
    unknown = ApprovalRequest(REQUEST.first_day, REQUEST.last_day, None, REQUEST.apps, REQUEST.projects)

    assert "Share these sessions with your agent?" in text_of(written_page(tmp_path, unknown))


def test_agent_apps_come_before_projects_and_every_box_starts_ticked(tmp_path: Path) -> None:
    page = written_page(tmp_path)
    text = text_of(page)

    assert text.index("Agent apps") < text.index("Claude Code 12 sessions") < text.index("Projects")
    assert "Codex 5 sessions" in text
    assert "~/code/garden-planner 9 sessions" in text
    boxes = checkboxes(page)
    assert len(boxes) == 6
    for box in boxes:
        assert "checked" in box.attributes
        assert "disabled" not in box.attributes


def test_days_have_no_tick_boxes_and_the_sentence_says_the_range(tmp_path: Path) -> None:
    text = text_of(written_page(tmp_path))

    assert (
        "If you approve, goodall will give the agent that asked the words of your Claude Code, Codex and "
        "Antigravity sessions from December 1 to December 14. Do you agree to send this request?"
    ) in text


def test_a_count_of_one_reads_as_one_session(tmp_path: Path) -> None:
    one = ApprovalRequest(REQUEST.first_day, REQUEST.last_day, None, REQUEST.apps, [ProjectChoice("~/a", 1)])

    assert "~/a 1 session" in text_of(written_page(tmp_path, one))


def test_approve_comes_before_cancel_and_neither_submits_anything(tmp_path: Path) -> None:
    buttons = []
    for element in parse(written_page(tmp_path)).descendants():
        if element.tag == "button":
            buttons.append((element.text(), element.attributes.get("type")))

    assert buttons == [("Approve", "button"), ("Cancel", "button")]


def test_every_box_is_named_for_a_screen_reader(tmp_path: Path) -> None:
    assert fields_without_a_name(written_page(tmp_path)) == []


def test_a_folder_or_app_name_shows_as_text_and_never_as_markup(tmp_path: Path) -> None:
    odd = ApprovalRequest(
        REQUEST.first_day,
        REQUEST.last_day,
        "<i>App</i>",
        [AppChoice("claude", "<b>Claude</b>", 1, True)],
        [ProjectChoice("~/<b>odd</b> & co", 1)],
    )

    page = written_page(tmp_path, odd)

    assert "<b>odd</b>" not in page
    assert "<b>Claude</b>" not in page
    assert "<i>App</i>" not in page
    assert "~/<b>odd</b> & co" in text_of(page)


def test_the_page_loads_nothing_remembers_nothing_and_posts_nowhere(tmp_path: Path) -> None:
    page = written_page(tmp_path)

    assert "default-src 'none'" in page
    assert "form-action 'none'" in page
    for forbidden in ("localStorage", "sessionStorage", "document.cookie", "fetch(", "XMLHttpRequest"):
        assert forbidden not in page
    for element in parse(page).descendants():
        assert element.tag not in ("form", "a", "link", "img", "iframe")


def test_the_page_document_holds_the_apps_projects_and_days(tmp_path: Path) -> None:
    document = page_document(written_page(tmp_path))

    assert document["one_time_code"] == CODE
    assert document["first_day"] == "2026-12-01"
    assert document["last_day"] == "2026-12-14"
    assert [app["source"] for app in document["apps"]] == ["claude", "codex", "antigravity"]
    assert document["apps"][2]["arranged_in_folders"] is False
    assert [project["folder"] for project in document["projects"]] == [
        "~/code/garden-planner",
        "~/code/tide-tables",
        "~/notes/reading-list",
    ]


# Asking: the page opens, the person answers, goodall reads the file.


class PersonAtTheBrowser:
    """Stands in for `open` and the person: saves `file_text(document)` into Downloads when the page opens."""

    def __init__(self, file_text: Callable[[dict[str, Any]], str | None], downloads: Path) -> None:
        self.file_text = file_text
        self.downloads = downloads
        self.opened = 0

    def open(self, command: Command) -> ScriptedAnswer:
        self.opened += 1
        document = page_document(Path(command.arguments[1]).read_text())
        text = self.file_text(document)
        if text is not None:
            self.downloads.mkdir(parents=True, exist_ok=True)
            (self.downloads / "goodall-insights-approval.toml").write_text(text)
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)


def saved_file(
    code: str, outcome: str, apps: list[str] | None = None, folders: list[str] | None = None, version: int = 1
) -> str:
    lines = [f"schema_version = {version}", f'one_time_code = "{code}"', f'outcome = "{outcome}"']
    if apps is not None:
        lines.append("apps = " + json.dumps(apps))
    if folders is not None:
        lines.append("folders = " + json.dumps(folders))
    return "\n".join(lines) + "\n"


ALL_APPS = ["claude", "codex", "antigravity"]
ALL_FOLDERS = ["~/code/garden-planner", "~/code/tide-tables", "~/notes/reading-list"]


def ask_with(
    tmp_path: Path, file_text: Callable[[dict[str, Any]], str | None], wait_minutes: int = 60
) -> tuple[insights_approval_page.ApprovalAnswer, str, PersonAtTheBrowser]:
    person = PersonAtTheBrowser(file_text, Path.home() / "Downloads")
    runner = FakeRunner()
    runner.answer_with("open", person.open)
    screen = io.StringIO()
    terminal = Terminal(screen, screen, standard_input=io.StringIO())
    answer = insights_approval_page.ask(terminal, runner, REQUEST, wait_minutes)
    return answer, screen.getvalue(), person


def test_approve_returns_what_stayed_ticked(tmp_path: Path) -> None:
    answer, _, _ = ask_with(
        tmp_path,
        lambda document: saved_file(document["one_time_code"], "approved", ["claude", "codex"], ALL_FOLDERS),
    )

    assert answer.outcome == "approved"
    assert answer.app_sources == ("claude", "codex")
    assert answer.folders == tuple(ALL_FOLDERS)


def test_cancel_returns_cancelled_with_nothing_kept(tmp_path: Path) -> None:
    answer, _, _ = ask_with(tmp_path, lambda document: saved_file(document["one_time_code"], "cancelled"))

    assert answer.outcome == "cancelled"
    assert answer.app_sources == ()
    assert answer.folders == ()


def test_no_file_in_time_is_no_answer_and_the_wait_is_the_minutes_asked_for(
    tmp_path: Path, no_real_waiting: list[float]
) -> None:
    answer, _, person = ask_with(tmp_path, lambda document: None, wait_minutes=2)

    assert answer.outcome == "no_answer"
    assert person.opened == 1
    assert len(no_real_waiting) == 120


def test_control_c_while_waiting_is_stopped_not_no_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def press_control_c(*arguments: object, **keywords: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(pages, "wait_for_saved_file", press_control_c)

    answer, _, _ = ask_with(tmp_path, lambda document: None)

    assert answer.outcome == "stopped"
    assert answer.app_sources == () and answer.folders == ()


def test_antigravity_is_refused_when_a_project_was_left_unticked(tmp_path: Path) -> None:
    answer, screen, _ = ask_with(
        tmp_path,
        lambda document: saved_file(document["one_time_code"], "approved", ALL_APPS, ALL_FOLDERS[:2]),
    )

    assert answer.outcome == "no_answer"
    assert "Antigravity" in screen
    assert "does not record which project" in screen


def test_an_approval_with_no_app_or_no_folder_is_refused(tmp_path: Path) -> None:
    answer, screen, _ = ask_with(
        tmp_path, lambda document: saved_file(document["one_time_code"], "approved", [], ALL_FOLDERS)
    )

    assert answer.outcome == "no_answer"
    assert "nothing to share" in screen


def test_an_app_or_folder_the_page_never_offered_is_refused(tmp_path: Path) -> None:
    answer, screen, _ = ask_with(
        tmp_path,
        lambda document: saved_file(document["one_time_code"], "approved", ["claude", "gemini"], ALL_FOLDERS),
    )

    assert answer.outcome == "no_answer"
    assert "gemini" in screen


def test_a_file_with_another_pages_code_is_ignored(tmp_path: Path) -> None:
    answer, screen, _ = ask_with(
        tmp_path, lambda document: saved_file("ffffffffffffffff", "approved", ["claude"], ALL_FOLDERS)
    )

    assert answer.outcome == "no_answer"
    assert screen == "" or "ffffffff" not in screen


def test_a_file_with_an_unknown_layout_version_is_refused_with_what_to_do(tmp_path: Path) -> None:
    answer, screen, _ = ask_with(
        tmp_path, lambda document: saved_file(document["one_time_code"], "approved", ["claude"], ALL_FOLDERS, version=9)
    )

    assert answer.outcome == "no_answer"
    assert "report" in screen


def test_a_page_that_could_not_open_stops_at_once_and_leaves_the_words_to_the_caller(
    tmp_path: Path, no_real_waiting: list[float]
) -> None:
    runner = FakeRunner()
    runner.answer_with("open", lambda command: ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=1))
    screen = io.StringIO()
    terminal = Terminal(screen, screen, standard_input=io.StringIO())

    answer = insights_approval_page.ask(terminal, runner, REQUEST, 1)

    assert answer.outcome == "page_not_opened"
    assert answer.app_sources == ()
    assert no_real_waiting == []
    assert screen.getvalue() == ""

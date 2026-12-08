"""The stub page for choosing which projects a backfill leaves out (goodall-1wj.7).

The page is a stub for the 14 December backfill demo: it shows what a
backfill found as tick boxes and is wired to nothing, and says so at the
top. These tests hold what it says, that it stays honest about doing
nothing, and that the sample copy kept in docs/surfaces/ is the page the
code writes today.
"""

from datetime import date
from pathlib import Path

from page_accessibility import Element, fields_without_a_name, parse

from goodall.surfaces import backfill_choice_page
from goodall.surfaces.backfill_choice_page import InventoryGroup

SAMPLE_COPY = Path(__file__).parents[2] / "docs" / "surfaces" / "backfill-choice-page-sample.html"


def checkboxes(root: Element) -> list[Element]:
    found = []
    for element in root.descendants():
        if element.tag == "input" and element.attributes.get("type") == "checkbox":
            found.append(element)
    return found


def text_of(html: str) -> str:
    return " ".join(parse(html).text().split())


def test_the_sample_copy_in_the_docs_is_the_page_goodall_writes_today() -> None:
    written = backfill_choice_page.page_for(backfill_choice_page.SAMPLE_INVENTORY)

    assert SAMPLE_COPY.read_text() == written, (
        "docs/surfaces/backfill-choice-page-sample.html is out of date. Write it again with: "
        "uv run python -c 'from goodall.surfaces import backfill_choice_page as page; page.write_sample_copy()'"
    )


def test_the_page_says_first_that_ticking_does_nothing_and_what_to_do_today() -> None:
    text = text_of(backfill_choice_page.page_for(backfill_choice_page.SAMPLE_INVENTORY))

    warning = "Not built yet: ticking does nothing. Use goodall backfill --dry-run --exclude <folder> today."
    assert warning in text
    assert text.index(warning) < text.index("Leave out projects")


def test_each_repository_is_a_ticked_box_and_the_unplaced_sessions_are_not() -> None:
    inventory = [
        InventoryGroup(folder="/Users/example/code/garden-planner", sessions=12,
                       first_day=date(2026, 11, 23), last_day=date(2026, 12, 7)),
        InventoryGroup(folder=None, sessions=3, first_day=date(2026, 11, 30), last_day=date(2026, 12, 2)),
    ]  # fmt: skip

    boxes = checkboxes(parse(backfill_choice_page.page_for(inventory)))

    assert len(boxes) == 2
    assert "checked" in boxes[0].attributes
    assert "checked" not in boxes[1].attributes


def test_each_row_names_its_folder_and_gives_its_sessions_and_dates() -> None:
    inventory = [
        InventoryGroup(folder="/Users/example/code/garden-planner", sessions=12,
                       first_day=date(2026, 11, 23), last_day=date(2026, 12, 7)),
        InventoryGroup(folder="/Users/example/code/tide-tables", sessions=1,
                       first_day=date(2026, 12, 4), last_day=date(2026, 12, 4)),
        InventoryGroup(folder=None, sessions=3, first_day=date(2026, 11, 30), last_day=date(2026, 12, 2)),
    ]  # fmt: skip

    text = text_of(backfill_choice_page.page_for(inventory))

    assert "/Users/example/code/garden-planner 12 sessions, 23 Nov 2026 to 7 Dec 2026" in text
    assert "/Users/example/code/tide-tables 1 session, 4 Dec 2026" in text
    assert "Sessions goodall could not place in a repository 3 sessions, 30 Nov 2026 to 2 Dec 2026" in text


def test_every_box_is_named_by_its_folder_for_a_screen_reader() -> None:
    assert fields_without_a_name(backfill_choice_page.page_for(backfill_choice_page.SAMPLE_INVENTORY)) == []


def test_a_folder_name_is_shown_as_text_never_as_markup() -> None:
    inventory = [
        InventoryGroup(folder="/Users/example/<b>odd</b> & co", sessions=2,
                       first_day=date(2026, 12, 1), last_day=date(2026, 12, 3)),
    ]  # fmt: skip

    html = backfill_choice_page.page_for(inventory)

    assert "<b>odd</b>" not in html
    assert "/Users/example/<b>odd</b> & co" in text_of(html)


def test_the_page_loads_nothing_and_sends_nothing() -> None:
    html = backfill_choice_page.page_for(backfill_choice_page.SAMPLE_INVENTORY)
    root = parse(html)

    assert "default-src 'none'" in html
    for element in root.descendants():
        assert element.tag not in ("script", "form", "button", "a")

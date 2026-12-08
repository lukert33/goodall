"""The mistake form is usable from the keyboard and by a screen reader, and asks for words only.

Like the note form, the mistake form is written in full in
mistake_form.html and its script only fills values in, so the HTML goodall
writes is what a screen reader reads, and Python's own html.parser can
check it without a browser (tests/surfaces/page_accessibility.py). What a
screen reader makes of it, and whether the focus really lands in the text
box, are hand checks (docs/surfaces/mistake-form.md).
"""

from datetime import UTC, datetime
from pathlib import Path

from page_accessibility import Element, fields_without_a_name, parse

from goodall.surfaces import mistake_form

OPENED_AT = datetime(2026, 12, 1, 14, 5, 37, tzinfo=UTC)


def written_form(tmp_path: Path) -> str:
    return mistake_form.write_mistake_form(tmp_path, "0123456789abcdef", OPENED_AT).read_text()


def element_with_id(root: Element, element_id: str) -> Element:
    for element in root.descendants():
        if element.attributes.get("id") == element_id:
            return element
    raise AssertionError(f"no element with id {element_id}")


def test_every_field_on_the_mistake_form_has_an_accessible_name(tmp_path: Path) -> None:
    assert fields_without_a_name(written_form(tmp_path)) == []


def test_the_form_asks_for_the_persons_words_and_nothing_else(tmp_path: Path) -> None:
    # ADR 0039: marking a mistake during a work block asks for prose only.
    fields = []
    for element in parse(written_form(tmp_path)).descendants():
        if element.tag in ["input", "textarea", "select"]:
            fields.append(element)

    [text_box] = fields
    assert text_box.tag == "textarea"
    assert text_box.attributes["id"] == "mistake-text"


def test_the_text_box_is_named_by_its_visible_title_and_has_the_focus(tmp_path: Path) -> None:
    root = parse(written_form(tmp_path))
    text_box = element_with_id(root, "mistake-text")

    assert element_with_id(root, text_box.attributes["aria-labelledby"]).text() == "What went wrong"
    assert "autofocus" in text_box.attributes


def test_the_moment_it_is_marked_at_is_read_with_the_text_box(tmp_path: Path) -> None:
    # The form shows the moment and does not ask it, so a screen reader
    # announces it with the box the person is typing in.
    root = parse(written_form(tmp_path))
    help_ids = element_with_id(root, "mistake-text").attributes["aria-describedby"].split()

    assert "mistake-moment" in help_ids
    assert element_with_id(root, "mistake-moment").tag == "p"


def test_the_one_button_says_what_it_does_and_does_not_submit(tmp_path: Path) -> None:
    buttons = []
    for element in parse(written_form(tmp_path)).descendants():
        if element.tag == "button":
            buttons.append(element)

    [button] = buttons
    assert button.attributes.get("type") == "button"
    assert button.text() == "Save mistake"


def test_the_text_box_help_names_the_save_shortcut_as_a_screen_reader_reads_it(tmp_path: Path) -> None:
    root = parse(written_form(tmp_path))
    help_ids = element_with_id(root, "mistake-text").attributes["aria-describedby"].split()

    help_text = element_with_id(root, help_ids[0])

    assert "Press ⌘+Return to save." in help_text.text()
    assert help_text.attributes.get("aria-hidden") != "true"


def test_the_form_says_what_comes_later_and_to_allow_the_download(tmp_path: Path) -> None:
    text = " ".join(parse(written_form(tmp_path)).text().split())

    assert "start as unknown" in text
    assert "goodall mistake change" in text
    assert "may ask whether this page may download a file. Allow it" in text
    assert "deletes that downloaded file" in text

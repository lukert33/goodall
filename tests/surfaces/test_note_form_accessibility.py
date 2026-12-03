"""The note form is usable from the keyboard and by a screen reader.

Unlike the setup page, the note form is written in full in note_form.html
and its script only fills values in, so the HTML goodall writes is what a
screen reader reads, and Python's own html.parser can check it without a
browser (tests/surfaces/page_accessibility.py). What a screen reader makes of it, and
whether the focus really lands in the text box, are hand checks
(docs/surfaces/note-form.md).
"""

from datetime import UTC, datetime
from pathlib import Path

from page_accessibility import Element, fields_without_a_name, parse

from goodall.surfaces import note_form

OPENED_AT = datetime(2026, 12, 1, 14, 5, 37, tzinfo=UTC)


def written_form(tmp_path: Path) -> str:
    return note_form.write_note_form(tmp_path, "0123456789abcdef", OPENED_AT).read_text()


def element_with_id(root: Element, element_id: str) -> Element:
    for element in root.descendants():
        if element.attributes.get("id") == element_id:
            return element
    raise AssertionError(f"no element with id {element_id}")


def test_every_field_on_the_note_form_has_an_accessible_name(tmp_path: Path) -> None:
    assert fields_without_a_name(written_form(tmp_path)) == []


def test_the_two_fields_are_named_by_their_visible_titles(tmp_path: Path) -> None:
    root = parse(written_form(tmp_path))

    text_box = element_with_id(root, "note-text")
    moment_box = element_with_id(root, "note-moment")

    assert text_box.tag == "textarea"
    assert element_with_id(root, text_box.attributes["aria-labelledby"]).text() == "Your note"
    assert moment_box.attributes["type"] == "datetime-local"
    assert element_with_id(root, moment_box.attributes["aria-labelledby"]).text() == "The moment it is about"


def test_the_text_box_has_the_focus_when_the_form_opens(tmp_path: Path) -> None:
    root = parse(written_form(tmp_path))

    assert "autofocus" in element_with_id(root, "note-text").attributes


def test_every_button_says_what_it_does_and_none_submits(tmp_path: Path) -> None:
    buttons = []
    for element in parse(written_form(tmp_path)).descendants():
        if element.tag == "button":
            buttons.append(element)

    titles = []
    for button in buttons:
        assert button.attributes.get("type") == "button"
        titles.append(button.text())
    assert titles == ["1 min earlier", "5 min earlier", "15 min earlier", "When I opened this form", "Save note"]


def test_the_form_says_a_note_is_never_edited_and_to_allow_the_download(tmp_path: Path) -> None:
    text = " ".join(parse(written_form(tmp_path)).text().split())

    assert "A note is never edited. To correct the record, add a new note." in text
    assert "may ask whether this page may download a file. Allow it" in text
    assert "deletes that downloaded file" in text


def test_the_text_box_help_names_the_save_shortcut_as_a_screen_reader_reads_it(tmp_path: Path) -> None:
    # The owner's wording: the symbol and a plus sign, "⌘+Return". VoiceOver
    # reads ⌘ as "command", so the help is announced with the text box, and
    # it must not be hidden from a screen reader.
    root = parse(written_form(tmp_path))
    text_box = element_with_id(root, "note-text")
    help_ids = text_box.attributes["aria-describedby"].split()

    help_text = element_with_id(root, help_ids[0])

    assert "Press ⌘+Return to save." in help_text.text()
    assert help_text.attributes.get("aria-hidden") != "true"
    assert "Command-Return" not in written_form(tmp_path)

"""The teardown steps page: what it shows, how a screen reader reads it, and how goodall reads its file.

The page (goodall.surfaces.teardown_steps_page) is written in Python with
every step's words escaped, so, as with the note form, Python's own
html.parser can check it without a browser (tests/surfaces/page_accessibility.py).
How it behaves end to end is tested in tests/setup/test_teardown_account_steps.py,
and its script in tests/surfaces/test_teardown_steps_page_script.py.
"""

import re
from pathlib import Path

from page_accessibility import fields_without_a_name, parse

from goodall.surfaces import teardown_steps_page
from goodall.surfaces.teardown_steps_page import PageStep

CODE = "0123456789abcdef"
STEPS = [
    PageStep("final_export", "Make a final export.", built=False),
    PageStep("revoke_secrets", "Revoke ANTHROPIC_API_KEY & <b>friends</b>.", built=True),
    PageStep("close_paid_accounts", "Close paid accounts.", built=True),
]


def written_page(tmp_path: Path) -> str:
    return teardown_steps_page.write_page(tmp_path, CODE, STEPS).read_text()


def test_every_radio_button_has_an_accessible_name(tmp_path: Path) -> None:
    assert fields_without_a_name(written_page(tmp_path)) == []


def test_each_step_that_can_be_chosen_offers_two_radio_buttons_and_the_final_export_none(tmp_path: Path) -> None:
    names = []
    for element in parse(written_page(tmp_path)).descendants():
        if element.tag == "input":
            names.append((element.attributes["name"], element.attributes["value"]))

    assert names == [
        ("revoke_secrets", "confirmed"),
        ("revoke_secrets", "skipped"),
        ("close_paid_accounts", "confirmed"),
        ("close_paid_accounts", "skipped"),
    ]


def test_a_step_that_is_not_built_says_so_on_the_page(tmp_path: Path) -> None:
    text = " ".join(parse(written_page(tmp_path)).text().split())

    assert "Not built yet" in text


def test_a_steps_words_show_as_text_and_never_as_markup(tmp_path: Path) -> None:
    page = written_page(tmp_path)

    assert "<b>friends</b>" not in page
    assert "&lt;b&gt;friends&lt;/b&gt;" in page


def test_the_page_loads_nothing_and_posts_nowhere(tmp_path: Path) -> None:
    page = written_page(tmp_path)

    assert "default-src 'none'" in page
    assert "form-action 'none'" in page
    assert re.search(r"(src|href)=[\"']https?:", page) is None


def test_the_save_button_does_not_submit_anything(tmp_path: Path) -> None:
    buttons = []
    for element in parse(written_page(tmp_path)).descendants():
        if element.tag == "button":
            buttons.append(element)

    assert [button.text() for button in buttons] == ["Save my choices"]
    assert buttons[0].attributes["type"] == "button"

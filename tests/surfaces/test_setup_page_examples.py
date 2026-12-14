"""The setup page and the history-sharing wizard have no placeholder text in any field.

Example text inside a box looked like an answer already given, and kept echoing
the scenario being discussed (goodall-prq, goodall-wne8). The owner's decision
on 2026-12-14: remove every placeholder from the free-text fields. These tests
read the page's source, so they need no browser.
"""

import re
from pathlib import Path

SURFACES = Path(__file__).resolve().parents[2] / "src" / "goodall" / "surfaces"
SOURCES = {
    "setup_page.html": (SURFACES / "setup_page.html").read_text(),
    "setup_page_answers.js": (SURFACES / "setup_page_answers.js").read_text(),
    "setup_page_wizard.js": (SURFACES / "setup_page_wizard.js").read_text(),
}


def test_no_field_carries_a_placeholder_attribute() -> None:
    for name, text in SOURCES.items():
        assert "placeholder=" not in text, name


def test_field_helpers_take_no_placeholder_parameter() -> None:
    for name, text in SOURCES.items():
        for signature in re.findall(r"function (?:textField|textAreaField|chipsField)\(([^)]*)\)", text):
            assert "placeholder" not in signature, name


def test_no_example_is_the_owners_own_project() -> None:
    for text in SOURCES.values():
        assert "recurring revenue" not in text
        assert "book-venture" not in text

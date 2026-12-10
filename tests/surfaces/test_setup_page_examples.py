"""The setup page's example text is made up, not a person's own earlier answers.

A placeholder that looks like an answer already given is hard to tell from
one (goodall-prq). The owner confirmed on 2026-12-10 that "book-venture" on
both the project name and the account name, and the "first recurring revenue"
research question, read as their own prior answers. These tests read the
page's source, so they need no browser.
"""

import re
from pathlib import Path

SURFACES = Path(__file__).resolve().parents[2] / "src" / "goodall" / "surfaces"
PAGE_HTML = (SURFACES / "setup_page.html").read_text()
PAGE_SCRIPT = (SURFACES / "setup_page_answers.js").read_text()


def example_for(field: str) -> str:
    match = re.search(r'textField\("' + re.escape(field) + r'",.*?, "([^"]*)"\)', PAGE_HTML)
    assert match, field
    return match.group(1)


def test_account_name_example_differs_from_project_name_example() -> None:
    assert example_for("eval_account.name") != example_for("new_eval.name")


def test_no_example_is_the_owners_own_project() -> None:
    for text in [PAGE_HTML, PAGE_SCRIPT]:
        assert "recurring revenue" not in text
        assert "book-venture" not in text

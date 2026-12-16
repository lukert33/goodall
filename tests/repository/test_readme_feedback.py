"""The README says where to send a bug or an idea, and links the one form.

Goodall's public channel is the single GitHub issue form (goodall-xnjl.1). The
README asked for feedback while naming no place to send it (goodall-k58), and
its contributor list said issues are not in GitHub Issues, which would have
sent a stranger away from the form.
"""

from pathlib import Path

README = Path(__file__).resolve().parents[2] / "README.md"
FORM_ADDRESS = "https://github.com/lukert33/goodall/issues/new"


def test_readme_links_the_issue_form() -> None:
    assert FORM_ADDRESS in README.read_text()


def test_readme_tells_a_sender_to_say_how_much_it_got_in_the_way() -> None:
    assert "how much" in README.read_text().lower()


def test_readme_does_not_send_outsiders_away_from_github_issues() -> None:
    assert "not in GitHub Issues" not in README.read_text()

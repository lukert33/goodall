"""The steps list keeps a day heading in view under the sticky search bar (goodall-cojk).

A browser is not available to the tests, so these pin the pieces that make it
work: each day sits in its own section, the heading sticks just below the
bar, and the script measures the bar instead of guessing its height.
"""

from goodall.surfaces import pages

PAGE = pages.packaged_text("setup_page.html")
SCRIPT = pages.packaged_text("setup_page_wizard.js")


def test_day_heading_sticks_below_the_bar_by_its_measured_height() -> None:
    rule = next(line for line in PAGE.splitlines() if ".day-heading {" in line)
    assert "position: sticky" in rule
    assert "var(--timeline-top-height" in rule


def test_each_day_is_its_own_section_so_headings_replace_each_other() -> None:
    assert '<section class="day">' in SCRIPT


def test_script_measures_the_bar_when_the_list_is_drawn() -> None:
    assert "--timeline-top-height" in SCRIPT

"""The work block page says "Mistake impact", never "Impact" alone.

GLOSSARY.md (Mistake impact) says to avoid "Impact" by itself where a person
reads it; the record key stays `impact` (goodall-i9rk). The saved versions of a
mistake build their facts line in the page's script, so this reads the page's
source for the label.
"""

from pathlib import Path

from goodall.surfaces import work_block_page

PAGE_SOURCE = (Path(work_block_page.__file__).parent / "work_block_page.html").read_text(encoding="utf-8")


def test_saved_versions_of_a_mistake_label_its_impact_as_mistake_impact() -> None:
    assert '"Mistake impact: " + valueWords(version.mistake.impact)' in PAGE_SOURCE


def test_no_text_the_page_shows_starts_with_a_bare_impact_label() -> None:
    assert '"Impact: ' not in PAGE_SOURCE

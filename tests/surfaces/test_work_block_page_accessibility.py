"""The work block page is usable from the keyboard and by a screen reader, and shows words only as text.

The page is written in full in work_block_page.html and its script only fills
values in, so the HTML goodall writes is what a screen reader reads, and
Python's own html.parser can check it without a browser
(tests/surfaces/page_accessibility.py). What a screen reader makes of it is a
hand check (docs/surfaces/work-block-page.md).
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from page_accessibility import Element, fields_without_a_name, parse

from goodall.attribution import timeline, work_block_summary
from goodall.surfaces import pages, work_block_page
from work_block_account import PROMPT_TEXT, make_account, write_work_block


def written_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prompt: str = PROMPT_TEXT) -> str:
    account = make_account(tmp_path, monkeypatch)
    started_at = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
    write_work_block(account, started_at, prompt=prompt)
    build = timeline.build_timeline(account.log_directory, account.record_repo, started_at)
    summaries = work_block_summary.summarize_work_blocks(
        account.log_directory, account.record_repo, build.timeline_file
    )
    return work_block_page.page_text_for(summaries, summaries[0].id, "code", [])


def element_with_id(root: Element, element_id: str) -> Element:
    for element in root.descendants():
        if element.attributes.get("id") == element_id:
            return element
    raise AssertionError(f"no element with id {element_id}")


def test_every_field_on_the_work_block_page_has_an_accessible_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fields_without_a_name(written_page(tmp_path, monkeypatch)) == []


def test_the_picker_is_a_select_named_by_its_visible_label_and_help(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = parse(written_page(tmp_path, monkeypatch))
    picker = element_with_id(root, "work-block-picker")

    labels = []
    for element in root.descendants():
        if element.tag == "label" and element.attributes.get("for") == "work-block-picker":
            labels.append(element)
    [label] = labels
    assert picker.tag == "select"
    assert label.text() == "Work block"
    assert "work-block-picker-help" in picker.attributes["aria-describedby"].split()


def test_the_page_has_one_main_landmark_and_a_heading_for_the_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = parse(written_page(tmp_path, monkeypatch))

    mains = []
    for element in root.descendants():
        if element.tag == "main":
            mains.append(element)
    assert len(mains) == 1
    summary = element_with_id(root, "summary-heading")
    assert summary.tag == "h2"


def test_the_page_loads_nothing_and_cannot_submit_anything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page = written_page(tmp_path, monkeypatch)

    assert "default-src 'none'" in page
    assert "form-action 'none'" in page
    assert "<form" not in page
    assert "http://" not in page
    assert "https://" not in page


def test_a_prompt_holding_markup_cannot_end_the_documents_script_element(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = written_page(tmp_path, monkeypatch, prompt="</script><img src=x onerror=alert(1)> then work")

    assert "</script><img" not in page
    assert "\\u003c/script\\u003e" in page


def test_the_pages_script_puts_words_in_with_text_content_never_as_markup() -> None:
    template = pages.packaged_text("work_block_page.html")

    assert "innerHTML" not in template
    assert "insertAdjacentHTML" not in template
    assert "document.write" not in template

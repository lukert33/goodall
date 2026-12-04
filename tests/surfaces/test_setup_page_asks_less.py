"""The setup page asks a new person only what they must decide, in words they know.

The owner walked through onboarding on 2026-12-04 and found the page asked
for things a first user should not have to think about, in insider words
(goodall-ayy.38, goodall-ayy.39). The owner's decisions, which these tests
hold the page to:

- "eval" is "project" on the page, or "recorded project" where that is
  clearer; "repo" and "construct" are not on it at all. GLOSSARY.md keeps
  the terms for code and docs.
- A new project's folders take the suggested places and are not asked for.
  An answers file can still name others (docs/setup/answers-file.md).
- The page does not ask about API keys during setup. `goodall settings`
  still does, with one key, not one for each workstream.
- The page does not list the files goodall will make. Terminal lists every
  change before goodall makes one (ADR 0022), and that list is the one a
  person agrees to.
- A step done away from the page is plain text, never a checkbox that
  changes nothing.

The drawings come from the page's own script, run as
tests/surfaces/test_setup_page_accessibility.py runs it.
"""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from test_setup_page_accessibility import draw_every_scenario
from test_setup_page_script import driver_script, fresh_page_document, new_eval_changes, read_back, run_page_script

__all__ = ["driver_script"]  # the fixture that writes the page's portable part where osascript can run it

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the setup page's script is run with osascript, which only macOS has",
)

INSIDER_WORDS = re.compile(r"\b(evals?|repos?|repository|construct)\b", re.IGNORECASE)


def words_a_person_reads(html: str) -> str:
    """The page's text and its placeholders, without tags, ids and the other attributes nobody sees."""
    placeholders = " ".join(re.findall(r'placeholder="([^"]*)"', html))
    return re.sub(r"<[^>]+>", " ", html) + " " + placeholders


def drawings_a_new_person_reaches(tmp_path: Path) -> list[dict[str, str]]:
    found = []
    for drawing in draw_every_scenario(tmp_path):
        if not drawing["name"].startswith("goodall settings"):
            found.append(drawing)
    return found


def test_no_drawing_uses_eval_repo_or_construct(tmp_path: Path) -> None:
    found = {}
    for drawing in draw_every_scenario(tmp_path):
        insider = sorted(set(match.group(0) for match in INSIDER_WORDS.finditer(words_a_person_reads(drawing["html"]))))
        if insider:
            found[drawing["name"]] = insider
    assert found == {}


def test_no_problem_the_page_reports_uses_eval_repo_or_construct(driver_script: Path) -> None:
    blank = [["eval_account.choice", ""], ["folders.record_repo", "relative"], ["folders.log_directory", "relative"]]
    for changes in [[], blank, [["eval", "existing"], *blank], [["eval_account.choice", "create"]]]:
        problems = json.loads(run_page_script(driver_script, fresh_page_document(), changes, "problems"))
        assert problems != {}
        for place, problem in problems.items():
            assert INSIDER_WORDS.search(problem) is None, (place, problem)


def test_a_new_project_is_not_asked_for_folders_keys_or_reminders(tmp_path: Path) -> None:
    for drawing in drawings_a_new_person_reaches(tmp_path):
        html = drawing["html"]
        if "the eval already on this Mac" in drawing["name"]:
            continue
        assert 'data-field="folders.' not in html, drawing["name"]
    for drawing in drawings_a_new_person_reaches(tmp_path):
        html = drawing["html"]
        assert "data-reference-value" not in html, drawing["name"]
        assert "API key" not in html, drawing["name"]
        assert "1Password" not in html, drawing["name"]
        # A reminder of a step done elsewhere is never a checkbox (the owner's rule of 2026-12-03).
        assert "data-tick" not in html, drawing["name"]


def test_an_existing_project_is_still_asked_where_its_record_is(tmp_path: Path) -> None:
    for drawing in draw_every_scenario(tmp_path):
        if drawing["name"] == "the eval already on this Mac, where step open":
            assert 'data-field="folders.record_repo"' in drawing["html"]
            return
    raise AssertionError("no drawing of the where step for an existing project")


def test_goodall_settings_still_asks_about_keys_and_starts_with_one(tmp_path: Path) -> None:
    for drawing in draw_every_scenario(tmp_path):
        if drawing["name"] == "goodall settings, secrets step open":
            assert "data-reference-value" in drawing["html"]
            return
    raise AssertionError("no drawing of the secrets step in goodall settings")


def test_the_page_lists_no_files_and_says_terminal_lists_every_change(tmp_path: Path) -> None:
    page = (Path(__file__).parents[2] / "src" / "goodall" / "surfaces" / "setup_page.html").read_text(encoding="utf-8")

    assert "filelist" not in page
    assert "changesGoodallMakes" not in page
    assert "Goodall lists every change and every command in Terminal before it runs one" in page


def test_a_new_project_s_folders_are_the_suggested_ones_without_anyone_typing_them(
    driver_script: Path, tmp_path: Path
) -> None:
    changes = []
    for change in new_eval_changes(tmp_path):
        if not change[0].startswith("folders."):
            changes.append(change)

    assert json.loads(run_page_script(driver_script, fresh_page_document(), changes, "problems")) == {}
    text = run_page_script(driver_script, fresh_page_document(), changes, "answers")

    assert 'record_repo = "~/evals/goodall-pilot-records"' in text
    assert 'log_directory = "~/evals/goodall-pilot-logs.noindex"' in text
    read_back(text, tmp_path)

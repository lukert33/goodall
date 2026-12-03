"""What the setup page tells a person before it asks them anything, and why its recommendation is safe.

A new person decides on this page whether to let goodall record their
work. Walking through it as one (2026-12-03) showed that the page named
its recommendation, an eval account, without saying what that protects,
and said what goodall records only in the README. These tests hold the
page to saying, in every drawing a new person can reach:

- what goodall does with their work, and what it never does;
- why an eval account is the recommended way to record;
- what happens next, as steps, once Finish setup is pressed.

Each claim on the page is one goodall keeps today, and the test beside it
names where: an invariant in AGENTS.md, an ADR, or the command that does
it. The drawings come from the page's own script, run as
tests/surfaces/test_setup_page_accessibility.py runs it.
"""

import shutil
import sys
from pathlib import Path

import pytest
from test_setup_page_accessibility import draw_every_scenario

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("osascript") is None,
    reason="the setup page's script is run with osascript, which only macOS has",
)


def drawing_named(tmp_path: Path, name: str) -> str:
    for drawing in draw_every_scenario(tmp_path):
        if drawing["name"] == name:
            return drawing["html"]
    raise AssertionError(f"no drawing named {name}")


def test_a_new_person_reads_what_goodall_does_and_never_does_before_any_question(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "a new eval in an eval account, no step open")

    promises = html.split('id="stage-how"')[0]
    # Nothing is recorded outside a work block, and the menu bar icon shows one (README, ADR 0024).
    assert "only while a work block is running" in promises
    assert "binoculars" in promises
    # Raw records stay local, the record repo is never pushed, goodall makes no network calls (invariants 6 and 9).
    assert "stays on this Mac" in promises
    assert "makes no network connections of its own" in promises
    # Secrets stay in the secrets manager, and sudo asks for passwords itself (invariant 4, ADR 0022).
    assert "never sees a password or a key" in promises
    # `goodall delete` and `goodall teardown`.
    assert "goodall delete" in promises
    assert "goodall teardown" in promises


def test_the_promises_come_before_the_first_question_in_try_it_out_too(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "Try it out, with no workstreams, no step open")

    assert "only while a work block is running" in html.split('id="stage-how"')[0]


def test_goodall_settings_does_not_repeat_the_promises(tmp_path: Path) -> None:
    # Settings is opened by someone already recording; its first section is Workstreams.
    html = drawing_named(tmp_path, "goodall settings, no step open")

    assert "only while a work block is running" not in html


def test_the_eval_account_choice_says_what_it_protects(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "a new eval in an eval account, no step open")

    # Why it is recommended, in a person's terms: their own things are not in that account,
    # so goodall cannot record them and an agent run there cannot reach them (ADR 0021).
    assert "Your own files, mail and browsing are not in it" in html
    assert "the agents you run there cannot reach them" in html


def test_creating_the_eval_account_says_goodall_shows_every_command_first(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "creating the eval account, no step open")

    assert "shows every command in Terminal before it runs one" in html
    # The step is done after this page, in Terminal, so the heading no longer says "Before this page".
    assert "Before this page" not in html

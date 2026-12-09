"""What the setup page tells a person before it asks them anything, and why its recommendation is safe.

A new person decides on this page whether to let goodall record their
work. Walking through it as one (2026-12-03) showed that the page named
its recommendation, an eval account, without saying what that protects,
and said what goodall records only in the README. These tests hold the
page to saying, in every drawing a new person can reach:

- what goodall does with their work, and what it never does;
- what an eval account is, and what goodall records there;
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

from goodall.surfaces import setup_page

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
    # Recording happens in work blocks, and the menu bar icon shows one (README, ADR 0024). The page does
    # not say "only": a conversation continued in a work block is copied whole, and ActivityWatch has no range.
    assert "It records during a work block" in promises
    assert "A work block is a stretch of work that you start and stop" in promises
    assert "a pair of binoculars in the menu bar" in promises
    assert "goodall copies the whole conversation, including the part from before" in promises
    # That is the one way something from outside a work block reaches the record: goodall copies nothing
    # that conversations share, so not Claude Code's prompt history or a project's memory (ADR 0034).
    assert "prompt history" not in promises
    assert "not cut to the work block" not in promises
    # What an export holds today, so that sharing is a well-informed choice (goodall.export.scout_export).
    # Redaction is by pattern and misses names and context (docs/export/redaction-rules.md).
    assert "An export holds your Claude Code conversations in full" in promises
    assert "replaces text that matches known patterns" in promises
    assert "misses names and anything only context reveals" in promises
    assert "look through an export before you share it" in promises
    assert "only" not in promises.split("It records during a work block")[1].split("</li>")[0]
    # What is kept is the whole list: conversations, telemetry, notes, and ActivityWatch's titles and addresses.
    assert "The telemetry Claude Code sends" in promises
    assert "the title and web address of the window in front" in promises
    assert "not only during a work block" in promises
    # Raw records stay local and the record repo is never pushed (invariants 1 and 6). Goodall makes no
    # network calls of its own (invariant 9), but two setup commands download software, so the page says so.
    assert "The record stays on this Mac" in promises
    assert "Goodall uploads nothing, and the record goes nowhere, with one exception" in promises
    assert "some commands download software" in promises
    assert "Your agents still talk to their AI providers" in promises
    # Secrets stay in the secrets manager, and sudo asks for passwords itself (invariant 4, ADR 0022).
    # A secret pasted into a conversation is in the copy of it, so the page does not say goodall never sees one.
    assert "It never asks you for a password or a key" in promises
    assert "If you paste a secret into a conversation with an agent, it is in the copy" in promises
    assert "never sees a password" not in promises
    # `goodall delete` and `goodall teardown`. An earlier copy that is replaced is kept, not deleted
    # (goodall.capture.verbatim_copies).
    assert "goodall delete" in promises
    assert "goodall teardown" in promises
    assert "Goodall deletes a record only when you tell it to" in promises


def test_the_promises_use_words_a_new_person_knows(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "a new eval in an eval account, no step open")

    promises = html.split('id="stage-how"')[0]
    # GLOSSARY.md keeps "capture" out of words shown to a person; one term for a conversation with an agent.
    assert "captured" not in promises
    assert "agent session" not in promises


def test_the_promises_come_before_the_first_question_in_try_it_out_too(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "Try it out, with no workstreams, no step open")

    assert "It records during a work block" in html.split('id="stage-how"')[0]


def test_goodall_settings_does_not_repeat_the_promises(tmp_path: Path) -> None:
    # Settings is opened by someone already recording; its first section is Workstreams.
    html = drawing_named(tmp_path, "goodall settings, no step open")

    assert "It records during a work block" not in html


def test_the_eval_account_choice_says_what_goodall_records_and_nothing_about_what_agents_reach(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "a new eval in an eval account, no step open")

    # What the account is, and what goodall records (ADR 0021). The card makes no claim either way about
    # what an agent in the account can read, and does not say goodall records nothing of a person's own
    # files: a conversation is copied whole, whatever an agent read. The rule is the owner's, in
    # docs/strategy-briefs/human-maintained/storytelling-context.md.
    assert "Goodall records the work done in this account, and not the work done in your own" in html
    assert "Signing in to this account starts recording, unless your local settings turn that off" in html
    assert "macOS closes" not in html
    assert "can usually be read" not in html
    assert "cannot reach them" not in html
    assert "so goodall does not record them" not in html
    assert "by an agent you run" not in html


def test_creating_the_eval_account_says_what_it_needs_before_finish_setup(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "creating the eval account, no step open")

    assert "lists every command in Terminal before it runs any" in html
    # The passwords are named before Finish setup, in the one form used everywhere.
    assert "the password you sign in to this Mac with, and a new password for the new account" in html
    assert "administrator password" not in html
    # The heading names what is under it, in the page's own word for an eval.
    assert "The account for this project" in html
    assert "outside this page" not in html


def test_after_finish_setup_the_page_claims_only_what_it_can_know() -> None:
    # No drawing reaches the words shown after Finish setup, so this reads them in the page itself.
    page = (Path(setup_page.__file__).parent / "setup_page.html").read_text(encoding="utf-8")

    after_finish = page.split("data-handed")[1].split("</div>")[0]
    # The page cannot know that goodall has found the file, or that nothing has changed by the time it is read.
    assert "Goodall has picked up the file" not in after_finish
    assert "Nothing has changed on this Mac yet" not in after_finish
    assert "Goodall changes nothing until it has listed every change and every command in Terminal" in after_finish
    assert "If Terminal shows nothing new, your browser saved the file somewhere else" in after_finish
    # The same words for the passwords as Terminal uses, and both of the last step's passwords.
    assert "the password you sign in to this Mac with" in after_finish
    assert "macOS asks for two passwords" in after_finish
    assert "administrator password" not in after_finish
    # The first sign-in starts recording (goodall.setup.sign_in), so the page says so.
    assert "starts recording unless your local settings turn that off. A notification says" in after_finish


def test_try_it_out_says_what_is_copied_from_outside_a_work_block(tmp_path: Path) -> None:
    html = drawing_named(tmp_path, "Try it out, with no workstreams, no step open")

    # In an account used for other things, this is what a person most needs to know before choosing it.
    assert "Nothing is recorded until you start a work block" not in html
    assert "Nothing is copied until a work block ends" in html
    assert "whole, including any part from before the work block" in html
    # Goodall no longer copies Claude Code's prompt history (ADR 0034).
    assert "prompt history" not in html


def test_the_record_stays_on_this_mac_promise_names_the_one_exception_and_that_it_is_off_until_turned_on(
    tmp_path: Path,
) -> None:
    html = drawing_named(tmp_path, "a new eval in an eval account, no step open")

    promises = html.split('id="stage-how"')[0]
    # ADR 0038: use of a remote model provider is off until the person turns it on and names the model.
    assert "one exception that is off until you turn it on" in promises
    assert "your own Claude Code send that work block" in promises
    assert "to the company that runs the model you name" in promises
    # Goodall itself still uploads nothing (ADR 0011).
    assert "Goodall uploads nothing" in promises


def test_the_eval_account_choice_does_not_promise_that_signing_out_stops_recording(tmp_path: Path) -> None:
    # Nothing runs at sign-out yet (docs/setup/administrator-install.md, "Signing out"): the work block
    # closes by the three-hour idle rule, so the page must not say signing out stops it (goodall-ayy.31).
    html = drawing_named(tmp_path, "a new eval in an eval account, no step open")

    assert "signing out stops" not in html
    assert "closes the work block after three hours" in html

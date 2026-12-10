"""Outside-in tests for `goodall teardown --account-steps`: the steps that are the person's own, confirmed on a page.

Teardown removes what goodall installed; four steps of winding an eval
down are the person's own (a final export, revoking tokens and API keys,
closing paid accounts, deleting the eval account). With `--account-steps`
goodall opens a page listing them, the person confirms or skips each, and
the outcome is written into the teardown record (goodall-ayy.20). The
terminal never asks (ADR 0030), so the page is the only place that does.

As in tests/surfaces/test_note_form.py, the fake runner stands in for
`open` and for the person at the browser: when goodall "opens" the page,
the test reads the one-time code out of the page goodall wrote and saves a
file into the Downloads folder, as pressing the page's Save button would.
Everything else is set up as in tests/setup/test_teardown.py, whose fixtures
and helpers are reused.
"""

import io
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_teardown import (
    NOW,
    GoodallRun,
    Mac,
    NoKeyboard,
    git,
    onboard_this_account,
    teardown_records,
)

from goodall.capture import records
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import pages

pytest_plugins = ["test_teardown"]


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Make every pause between looks at the Downloads folder instant."""
    pauses: list[float] = []
    monkeypatch.setattr(pages, "pause", pauses.append)
    return pauses


def downloads_folder() -> Path:
    return Path(os.environ["HOME"]) / "Downloads"


def page_document(page_text: str) -> dict[str, Any]:
    """What goodall wrote into the page for its script to read."""
    match = re.search(
        r'<script type="application/json" id="goodall-teardown-steps">(.*?)</script>', page_text, re.DOTALL
    )
    assert match is not None, "the page has no document for its script"
    document: dict[str, Any] = json.loads(match.group(1))
    return document


def steps_file_text(one_time_code: str, outcomes: list[tuple[str, str]]) -> str:
    """What the page's Save button makes the browser save (src/goodall/surfaces/teardown_steps_page.js)."""
    lines = ["schema_version = 1", f'one_time_code = "{one_time_code}"']
    for step, outcome in outcomes:
        lines += ["", "[[steps]]", f'step = "{step}"', f'outcome = "{outcome}"']
    return "\n".join(lines) + "\n"


ALL_DONE = [
    ("revoke_secrets", "confirmed"),
    ("close_paid_accounts", "skipped"),
    ("delete_eval_account", "confirmed"),
]


class PersonAtTheBrowser:
    """Stands in for `open` and for the person: saves a file when goodall opens the page.

    `save` is given the page's document and returns the file text to save
    into the Downloads folder, or None to save nothing.
    """

    def __init__(self, save: Callable[[dict[str, Any]], str | None]) -> None:
        self.save = save
        self.pages: list[str] = []
        self.documents: list[dict[str, Any]] = []

    def open(self, command: Command) -> ScriptedAnswer:
        page_text = Path(command.arguments[1]).read_text()
        self.pages.append(page_text)
        document = page_document(page_text)
        self.documents.append(document)
        saved = self.save(document)
        if saved is not None:
            downloads_folder().mkdir(parents=True, exist_ok=True)
            (downloads_folder() / "goodall-teardown-steps.toml").write_text(saved)
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)


def person_saves(outcomes: list[tuple[str, str]]) -> PersonAtTheBrowser:
    return PersonAtTheBrowser(lambda document: steps_file_text(document["one_time_code"], outcomes))


def run_goodall(arguments: list[str], person: PersonAtTheBrowser | None = None) -> GoodallRun:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    runner = Mac().runner()
    if person is not None:
        runner.answer_with("open", person.open)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), runner)


def only_teardown_record(record_repo: Path) -> records.Teardown:
    [record_file] = teardown_records(record_repo)
    parsed = records.parse_teardown(record_file.read_text())
    assert parsed.problems == []
    assert parsed.record is not None
    return parsed.record


def test_each_confirmed_or_skipped_step_is_written_to_the_teardown_record(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    person = person_saves(ALL_DONE)

    run = run_goodall(["teardown", "--remove-setup", "--account-steps"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    record = only_teardown_record(eval_account.record_repo)
    assert record.account_steps == (
        records.AccountStep("final_export", "not_built"),
        records.AccountStep("revoke_secrets", "confirmed"),
        records.AccountStep("close_paid_accounts", "skipped"),
        records.AccountStep("delete_eval_account", "confirmed"),
    )
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert "revoke" in run.screen.lower()
    assert "skipped" in run.screen


def test_the_page_lists_the_four_steps_and_says_the_final_export_is_not_built(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    person = person_saves(ALL_DONE)

    run_goodall(["teardown", "--remove-setup", "--account-steps"], person)

    [document] = person.documents
    ids = []
    for step in document["steps"]:
        ids.append(step["id"])
    assert ids == ["final_export", "revoke_secrets", "close_paid_accounts", "delete_eval_account"]
    assert document["steps"][0]["built"] is False
    assert document["steps"][1]["built"] is True
    assert "not built" in " ".join(person.pages[0].split()).lower()


def test_teardown_removes_what_it_installed_before_it_opens_the_page(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    settings_seen_by_the_page: list[bool] = []

    def save(document: dict[str, Any]) -> str:
        settings_seen_by_the_page.append((Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml").exists())
        return steps_file_text(document["one_time_code"], ALL_DONE)

    run_goodall(["teardown", "--remove-setup", "--account-steps"], PersonAtTheBrowser(save))

    assert settings_seen_by_the_page == [False]


def test_without_remove_setup_the_flag_is_a_usage_error_and_nothing_is_opened(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    person = person_saves(ALL_DONE)

    run = run_goodall(["teardown", "--account-steps"], person)

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert person.pages == []
    assert "--remove-setup" in run.screen


def test_with_nothing_to_remove_no_page_is_opened() -> None:
    person = person_saves(ALL_DONE)

    run = run_goodall(["teardown", "--remove-setup", "--account-steps"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert person.pages == []


def test_when_no_file_arrives_teardown_still_succeeds_and_the_steps_stay_by_hand(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    person = PersonAtTheBrowser(lambda document: None)

    run = run_goodall(["teardown", "--remove-setup", "--account-steps"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    record = only_teardown_record(eval_account.record_repo)
    assert record.account_steps == ()
    assert "revoke" in run.screen.lower()
    assert "no choices arrived" in run.screen.lower()
    assert "do the steps listed above by hand" in run.screen.lower()


def test_a_file_from_another_page_is_ignored(tmp_path: Path) -> None:
    eval_account = onboard_this_account(tmp_path)
    person = PersonAtTheBrowser(lambda document: steps_file_text("ffffffffffffffff", ALL_DONE))

    run = run_goodall(["teardown", "--remove-setup", "--account-steps"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert only_teardown_record(eval_account.record_repo).account_steps == ()


def test_a_file_missing_a_step_is_refused_and_goodall_keeps_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_account = onboard_this_account(tmp_path)
    person = PersonAtTheBrowser(
        lambda document: steps_file_text(document["one_time_code"], [("revoke_secrets", "confirmed")])
    )

    def person_corrects_the_page_and_saves_again(seconds: float) -> None:
        corrected = steps_file_text(person.documents[0]["one_time_code"], ALL_DONE)
        (downloads_folder() / "goodall-teardown-steps.toml").write_text(corrected)
        monkeypatch.setattr(pages, "pause", lambda seconds: None)

    monkeypatch.setattr(pages, "pause", person_corrects_the_page_and_saves_again)

    run = run_goodall(["teardown", "--remove-setup", "--account-steps"], person)

    assert run.exit_code == exit_codes.SUCCESS, run.screen
    assert "close_paid_accounts" in run.screen
    record = only_teardown_record(eval_account.record_repo)
    assert record.account_steps[-1] == records.AccountStep("delete_eval_account", "confirmed")


def test_json_says_how_each_step_ended_and_null_when_not_asked(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)
    person = person_saves(ALL_DONE)

    run = run_goodall(["teardown", "--remove-setup", "--account-steps", "--json"], person)

    document = json.loads(run.output)
    assert document["account_steps"] == [
        {"step": "final_export", "outcome": "not_built"},
        {"step": "revoke_secrets", "outcome": "confirmed"},
        {"step": "close_paid_accounts", "outcome": "skipped"},
        {"step": "delete_eval_account", "outcome": "confirmed"},
    ]


def test_the_terminal_never_asks_even_with_account_steps(tmp_path: Path) -> None:
    onboard_this_account(tmp_path)

    # NoKeyboard fails the test if goodall reads from it; none of the runs above would reach here otherwise.
    run = run_goodall(["teardown", "--remove-setup", "--account-steps"], person_saves(ALL_DONE))

    assert run.exit_code == exit_codes.SUCCESS, run.screen

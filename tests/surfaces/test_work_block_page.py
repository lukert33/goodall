"""Outside-in tests for `goodall summary`: the work block page, driven through `cli.main`.

`goodall summary` is what the menu bar icon's "Work blocks…" item runs
(ADR 0030). It writes one page that lists the eval's ended work blocks and
shows one work block summary's factual part for each, opens it with `open`,
says where it is, and then listens for the edits the page saves (tests/surfaces/test_work_block_page_edits.py).

As in tests/surfaces/test_mistake_form.py, the fake runner stands in for
`open`: the test reads the page goodall opened, as a browser would. No real
browser is opened, and the account is a made-up one in tmp_path
(tests/surfaces/work_block_account.py). The page's script is tested in
tests/surfaces/test_work_block_page_script.py.
"""

import io
import json
import re
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from goodall.capture import work_blocks
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.derived_folders import TIMELINE_FOLDER_NAME
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import pages
from work_block_account import (
    MISTAKE_TEXT,
    NOTE_TEXT,
    PROMPT_TEXT,
    REPLY_TEXT,
    Account,
    git,
    make_account,
    write_work_block,
)

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
FIRST_STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
SECOND_STARTED_AT = datetime(2026, 12, 7, 14, 0, 0, tzinfo=UTC)
SECOND_SESSION_ID = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
SECOND_PROMPT = "Now make the planting calendar print on one page."


class NoKeyboard(io.StringIO):
    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall summary tried to read from the terminal; the terminal never asks")


@dataclass
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str
    opened_pages: list[Path]
    page_texts: list[str]

    @property
    def everything_printed(self) -> str:
        return self.standard_output + "\n" + self.standard_error


def run_goodall(arguments: list[str]) -> GoodallRun:
    opened_pages: list[Path] = []
    page_texts: list[str] = []

    def open_page(command: Command) -> ScriptedAnswer:
        page = Path(command.arguments[1])
        opened_pages.append(page)
        page_texts.append(page.read_text())
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    runner = FakeRunner()
    runner.answer_with("open", open_page)
    exit_code = cli.main(arguments, terminal=terminal, runner=runner, clock=lambda: NOW)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), opened_pages, page_texts)


def page_document(page_text: str) -> dict[str, Any]:
    """What goodall wrote into the page for its script to read."""
    match = re.search(r'<script type="application/json" id="goodall-work-blocks">(.*?)</script>', page_text, re.DOTALL)
    assert match is not None, "the page has no document for its script"
    document: dict[str, Any] = json.loads(match.group(1))
    return document


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command listens for edits for up to an hour between looks at the Downloads folder; make each look instant."""
    monkeypatch.setattr(pages, "pause", lambda seconds: None)


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    return make_account(tmp_path, monkeypatch)


def test_summary_writes_the_page_opens_it_and_says_where_it_is_without_waiting(account: Account) -> None:
    first_id = write_work_block(account, FIRST_STARTED_AT, with_note=True, with_mistake=True)
    second_id = write_work_block(account, SECOND_STARTED_AT, prompt=SECOND_PROMPT, session_id=SECOND_SESSION_ID)

    run = run_goodall(["summary"])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    [page] = run.opened_pages
    assert page.exists(), "the page must still be there after the command returns, for the browser"
    assert str(page) in run.standard_output
    document = page_document(run.page_texts[0])
    # Newest first, and the latest one is the one shown.
    assert [block["id"] for block in document["work_blocks"]] == [second_id, first_id]
    assert document["selected_work_block_id"] == second_id
    first = document["work_blocks"][1]
    row_texts = [row["text"] for row in first["rows"]]
    assert PROMPT_TEXT in row_texts
    assert REPLY_TEXT in row_texts
    assert NOTE_TEXT in row_texts
    assert MISTAKE_TEXT in row_texts


def test_the_terminal_never_shows_a_prompt_a_reply_a_note_or_a_mistake(account: Account) -> None:
    write_work_block(account, FIRST_STARTED_AT, with_note=True, with_mistake=True)

    run = run_goodall(["summary"])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    for private_text in [PROMPT_TEXT, REPLY_TEXT, NOTE_TEXT, MISTAKE_TEXT]:
        assert private_text not in run.everything_printed


def test_the_page_is_readable_only_by_this_account_in_a_folder_only_it_can_open(account: Account) -> None:
    write_work_block(account, FIRST_STARTED_AT)

    run = run_goodall(["summary"])

    [page] = run.opened_pages
    assert stat.S_IMODE(page.stat().st_mode) == 0o600
    assert stat.S_IMODE(page.parent.stat().st_mode) == 0o700


def test_the_page_is_in_the_log_directory_and_the_record_repo_stays_clean(account: Account) -> None:
    write_work_block(account, FIRST_STARTED_AT)

    run = run_goodall(["summary"])

    [page] = run.opened_pages
    assert page.is_relative_to(account.log_directory)
    assert git(account.record_repo, "status", "--porcelain") == ""


def test_opening_the_page_again_rewrites_it_in_the_same_place_still_private(account: Account) -> None:
    write_work_block(account, FIRST_STARTED_AT)
    first_run = run_goodall(["summary"])
    write_work_block(account, SECOND_STARTED_AT, session_id=SECOND_SESSION_ID)

    second_run = run_goodall(["summary"])

    assert second_run.opened_pages == first_run.opened_pages
    assert len(page_document(second_run.page_texts[0])["work_blocks"]) == 2
    assert stat.S_IMODE(second_run.opened_pages[0].stat().st_mode) == 0o600


def test_an_id_picks_the_work_block_the_page_shows_first(account: Account) -> None:
    first_id = write_work_block(account, FIRST_STARTED_AT)
    write_work_block(account, SECOND_STARTED_AT, session_id=SECOND_SESSION_ID)

    run = run_goodall(["summary", first_id])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert page_document(run.page_texts[0])["selected_work_block_id"] == first_id


def test_an_unknown_id_lists_the_latest_and_a_malformed_one_is_a_usage_error(account: Account) -> None:
    first_id = write_work_block(account, FIRST_STARTED_AT)

    unknown = run_goodall(["summary", "20200101T000000Z-ada-lovelace-00000000"])
    malformed = run_goodall(["summary", "not-an-id"])

    assert unknown.exit_code == exit_codes.ERROR
    assert first_id in unknown.standard_error
    assert unknown.opened_pages == []
    assert malformed.exit_code == exit_codes.USAGE_ERROR
    assert malformed.opened_pages == []


def test_an_id_whose_record_in_the_record_repo_cannot_be_read_names_the_file_rather_than_an_unknown_id(
    account: Account,
) -> None:
    first_id = write_work_block(account, FIRST_STARTED_AT)
    second_id = write_work_block(account, SECOND_STARTED_AT, session_id=SECOND_SESSION_ID)
    record_file = account.record_repo / "work-blocks" / f"{first_id}.json"
    # Cut short, as a file edited by hand or half written may be.
    record_file.write_text('{"record_type": "work_block", "id": ')

    run = run_goodall(["summary", first_id])

    assert run.exit_code == exit_codes.ERROR, run.everything_printed
    printed = " ".join(run.standard_error.split())
    assert f"Goodall could not read the work block record {record_file}" in printed
    assert "git log -p shows how it changed, and git restore can put back the last committed version" in printed
    assert second_id not in printed, "the latest ids are for an id that is unknown, and this one is not"
    assert run.opened_pages == []


def test_an_id_whose_waiting_record_cannot_be_read_names_the_file_in_the_log_directory(account: Account) -> None:
    write_work_block(account, FIRST_STARTED_AT)
    waiting_id = "20261207T140000Z-ada-lovelace-7f3a9c2e"
    waiting_file = work_blocks.WorkBlockFiles(account.log_directory).unrecorded_file(waiting_id)
    waiting_file.parent.mkdir(parents=True, exist_ok=True)
    waiting_file.write_text("not a record at all\n")

    run = run_goodall(["summary", waiting_id])

    assert run.exit_code == exit_codes.ERROR, run.everything_printed
    printed = " ".join(run.standard_error.split())
    assert f"Goodall could not read the work block record {waiting_file}" in printed
    assert "If it is in the record repo, git log -p shows how it changed" in printed
    assert run.opened_pages == []


def test_an_id_whose_only_record_cannot_be_read_names_the_file_rather_than_saying_no_work_block_ended(
    account: Account,
) -> None:
    work_block_id = write_work_block(account, FIRST_STARTED_AT)
    record_file = account.record_repo / "work-blocks" / f"{work_block_id}.json"
    record_file.write_text('{"record_type": "work_block", "id": ')

    run = run_goodall(["summary", work_block_id])

    assert run.exit_code == exit_codes.ERROR, run.everything_printed
    printed = " ".join(run.standard_error.split())
    assert f"Goodall could not read the work block record {record_file}" in printed
    assert run.opened_pages == []


def test_a_record_with_no_end_state_is_still_listed_and_shown_by_its_id(account: Account) -> None:
    # goodall.capture.work_block_records calls such a record unreadable; the
    # timeline the page is read from has always listed it.
    work_block_id = write_work_block(account, FIRST_STARTED_AT)
    record_file = account.record_repo / "work-blocks" / f"{work_block_id}.json"
    record = json.loads(record_file.read_text())
    del record["end_state"]
    record_file.write_text(json.dumps(record))

    run = run_goodall(["summary", work_block_id])

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    assert page_document(run.page_texts[0])["selected_work_block_id"] == work_block_id


def test_with_no_work_block_that_has_ended_it_says_so_and_what_to_do_next(account: Account) -> None:
    run = run_goodall(["summary"])

    assert run.exit_code == exit_codes.ERROR
    assert "goodall start" in run.standard_error
    assert run.opened_pages == []


def test_inside_claude_code_it_refuses_and_writes_nothing(account: Account, monkeypatch: pytest.MonkeyPatch) -> None:
    write_work_block(account, FIRST_STARTED_AT)
    monkeypatch.setenv("CLAUDECODE", "1")

    run = run_goodall(["summary"])

    assert run.exit_code == exit_codes.ERROR
    assert "Terminal" in run.standard_error
    assert run.opened_pages == []
    assert not (account.log_directory / "timeline" / "work-block-page").exists()


def test_when_open_fails_it_is_a_warning_with_the_path_and_the_exit_code_is_still_0(account: Account) -> None:
    write_work_block(account, FIRST_STARTED_AT)
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    runner = FakeRunner()
    runner.answer_with("open", lambda command: ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=1))

    exit_code = cli.main(["summary"], terminal=terminal, runner=runner, clock=lambda: NOW)

    assert exit_code == exit_codes.SUCCESS
    assert "work-block-page" in standard_error.getvalue() + standard_output.getvalue()


def test_the_page_is_kept_inside_the_timelines_folder_which_goodall_delete_removes_whole(account: Account) -> None:
    # The page is kept inside the timeline's folder, which `goodall delete` removes whole.
    write_work_block(account, FIRST_STARTED_AT)
    page = run_goodall(["summary"]).opened_pages[0]

    assert page.is_relative_to(account.log_directory / TIMELINE_FOLDER_NAME)


def test_the_shared_style_keeps_an_element_hidden_that_the_page_hid() -> None:
    # The model field is hidden with the hidden attribute while use of a remote model provider is on;
    # a class that sets display (.field) would show it again without this rule.
    from goodall.surfaces import pages

    assert "[hidden] { display: none !important; }" in pages.packaged_text("page_style.css")

"""Outside-in tests for the work block page's retrospective: marking, completing, tracing and restoring mistakes.

`goodall summary` writes the work block page with a one-time code in it, opens it,
and listens for the files its Save buttons make the browser save into the
Downloads folder (goodall.surfaces.retrospective). Each file is one edit of a
marked mistake, applied with the same functions `goodall mistake` uses, so it is
one commit in the record repo.

As in tests/surfaces/test_mistake_form.py, the fake runner stands in for `open`
and the person: a list of saves is made one per pause between looks at the
Downloads folder, the first as goodall opens the page. No real browser is
opened; git runs for real in a record repo built in tmp_path.
"""

import io
import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome
from goodall.core.terminal import Terminal
from goodall.surfaces import menu_bar_icon, pages
from work_block_account import MISTAKE_TEXT, Account, git, make_account, write_work_block

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
FAKE_KEY = "sk-ant-api03-" + "x" * 40
POSTMORTEM = "The agent had no rule against editing dates, and I did not give it one."
NEW_MISTAKE = "I accepted the plan without reading the second step."


class NoKeyboard(io.StringIO):
    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall summary tried to read from the terminal; the terminal never asks")


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    return make_account(tmp_path, monkeypatch)


def downloads_folder() -> Path:
    return Path(os.environ["HOME"]) / "Downloads"


def page_document(page_text: str) -> dict[str, Any]:
    match = re.search(r'<script type="application/json" id="goodall-work-blocks">(.*?)</script>', page_text, re.DOTALL)
    assert match is not None
    document: dict[str, Any] = json.loads(match.group(1))
    return document


def toml_text(code: str, lines: list[str]) -> str:
    return "schema_version = 1\n" + f'one_time_code = "{code}"\n' + "\n".join(lines) + "\n"


class Session:
    """Runs `goodall summary` while a person saves one edit per look at the Downloads folder.

    `saves` are functions given the page's document, returning the lines of a file to
    save (without its schema and code, which are added) or None to save nothing.
    """

    def __init__(self, account: Account, monkeypatch: pytest.MonkeyPatch) -> None:
        self.account = account
        self.monkeypatch = monkeypatch
        self.page: Path | None = None
        self.documents: list[dict[str, Any]] = []
        self.notifications: list[tuple[str, str]] = []
        self.standard_output = io.StringIO()
        self.standard_error = io.StringIO()

    def run(
        self,
        saves: list[Callable[[dict[str, Any]], list[str] | None]],
        other_programs: dict[str, Callable[[Command], ScriptedAnswer]] | None = None,
    ) -> int:
        queue = list(saves)
        code_holder: list[str] = []

        def save_next() -> None:
            if not queue or self.page is None:
                return
            document = page_document(self.page.read_text())
            self.documents.append(document)
            lines = queue.pop(0)(document)
            if lines is None:
                return
            downloads_folder().mkdir(parents=True, exist_ok=True)
            number = len(self.documents)
            name = "goodall-mistake-edit.toml" if number == 1 else f"goodall-mistake-edit ({number}).toml"
            (downloads_folder() / name).write_text(toml_text(document["one_time_code"], lines))
            code_holder.append(document["one_time_code"])

        def pause(seconds: float) -> None:
            save_next()

        self.monkeypatch.setattr(pages, "pause", pause)

        def open_page(command: Command) -> ScriptedAnswer:
            self.page = Path(command.arguments[1])
            return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

        applications_folder = menu_bar_icon.APPLICATIONS_FOLDER
        (applications_folder / "goodall.app").mkdir(exist_ok=True)
        helper = str(applications_folder / "goodall.app" / "Contents" / "MacOS" / "goodall-menu-bar-icon")

        def notify(command: Command) -> ScriptedAnswer:
            self.notifications.append((command.arguments[2], command.arguments[3]))
            return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

        terminal = Terminal(self.standard_output, self.standard_error, standard_input=NoKeyboard())
        runner = FakeRunner()
        runner.answer_with("open", open_page)
        runner.answer_with(helper, notify)
        for program, answer in (other_programs or {}).items():
            runner.answer_with(program, answer)
        return cli.main(["summary"], terminal=terminal, runner=runner, clock=lambda: NOW)

    def final_document(self) -> dict[str, Any]:
        assert self.page is not None
        return page_document(self.page.read_text())


@pytest.fixture
def session(account: Account, monkeypatch: pytest.MonkeyPatch) -> Session:
    return Session(account, monkeypatch)


def mistake_files(account: Account) -> list[Path]:
    return sorted((account.record_repo / "mistakes").glob("*.md"))


def change_lines(document: dict[str, Any], *lines: str) -> list[str]:
    return ['action = "change"', f'mistake_id = "{document["mistakes"][0]["id"]}"', *lines]


def test_the_page_holds_each_mistake_with_its_versions_and_each_entry_with_its_event_address(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    exit_code = session.run([lambda document: None])

    assert exit_code == exit_codes.SUCCESS
    document = session.documents[0]
    [mistake] = document["mistakes"]
    assert mistake["text"] == MISTAKE_TEXT
    assert mistake["impact"] == "unknown"
    assert document["impacts"] == ["quick_fix", "costly_fix", "project_damage", "harm_beyond_the_project", "unknown"]
    rows_with_addresses = [row for row in document["work_blocks"][0]["rows"] if row.get("address")]
    assert rows_with_addresses, "an entry the mistake could point to needs its event address"
    assert set(rows_with_addresses[0]["address"]) == {"kept_in", "path", "position", "content_block", "kind"}


def test_marking_a_new_mistake_on_the_page_commits_it_removes_the_file_and_the_page_shows_it(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT)

    exit_code = session.run([lambda document: ['action = "mark"', f'text = """\n{NEW_MISTAKE}\n"""']])

    assert exit_code == exit_codes.SUCCESS, session.standard_error.getvalue()
    [mistake_file] = mistake_files(account)
    assert NEW_MISTAKE in mistake_file.read_text()
    assert git(account.record_repo, "status", "--porcelain") == ""
    assert list(downloads_folder().iterdir()) == []
    [shown] = session.final_document()["mistakes"]
    assert shown["text"] == NEW_MISTAKE
    assert shown["marked_at"] == "2026-12-08T12:00:00Z"
    assert NEW_MISTAKE not in session.standard_output.getvalue() + session.standard_error.getvalue()


def test_completing_a_mistake_sets_each_field_and_the_edit_is_a_new_version_behind_the_first(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    exit_code = session.run(
        [
            lambda document: change_lines(
                document,
                'impact = "costly_fix"',
                'made_by = "agent"',
                'caught = "at_review"',
                f'postmortem_summary = """\n{POSTMORTEM}\n"""',
            )
        ]
    )

    assert exit_code == exit_codes.SUCCESS, session.standard_error.getvalue()
    [shown] = session.final_document()["mistakes"]
    assert (shown["impact"], shown["made_by"], shown["caught"]) == ("costly_fix", "agent", "at_review")
    assert shown["postmortem_summary"] == POSTMORTEM
    assert shown["text"] == MISTAKE_TEXT
    assert len(shown["versions"]) == 2, "the edit is a version, with the first behind it"
    latest, first = shown["versions"]
    assert latest["mistake"]["impact"] == "costly_fix"
    assert first["mistake"]["impact"] == "unknown"
    assert first["mistake"]["text"] == MISTAKE_TEXT
    assert list(downloads_folder().iterdir()) == []


def test_tracing_a_mistake_points_it_at_an_entry_shown_by_its_event_address_and_untracing_empties_it(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)
    chosen: list[dict[str, Any]] = []

    def trace(document: dict[str, Any]) -> list[str]:
        rows = [row for row in document["work_blocks"][0]["rows"] if row.get("address") and row["kind"] == "prompt"]
        address = rows[0]["address"]
        chosen.append(address)
        lines = ["set_mistake_origin = true", "[[mistake_origin]]"]
        lines.append(f'kept_in = "{address["kept_in"]}"')
        lines.append(f'path = "{address["path"]}"')
        for key in ["position", "content_block"]:
            if address[key] is not None:
                lines.append(f"{key} = {address[key]}")
        lines.append(f'kind = "{address["kind"]}"')
        return change_lines(document, *lines)

    def untrace(document: dict[str, Any]) -> list[str]:
        return change_lines(document, "set_mistake_origin = true")

    exit_code = session.run([trace, lambda document: None, untrace])

    assert exit_code == exit_codes.SUCCESS, session.standard_error.getvalue()
    assert session.documents[1]["mistakes"][0]["mistake_origin"] == [chosen[0]]
    assert session.final_document()["mistakes"][0]["mistake_origin"] == []


def test_restoring_an_earlier_version_puts_it_back_as_a_new_version(account: Account, session: Session) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)
    first_version: list[str] = []

    def change(document: dict[str, Any]) -> list[str]:
        first_version.append(document["mistakes"][0]["versions"][-1]["version"])
        return change_lines(document, 'impact = "project_damage"')

    def restore(document: dict[str, Any]) -> list[str]:
        return [
            'action = "restore"',
            f'mistake_id = "{document["mistakes"][0]["id"]}"',
            f'version = "{first_version[0]}"',
        ]

    exit_code = session.run([change, lambda document: None, restore])

    assert exit_code == exit_codes.SUCCESS, session.standard_error.getvalue()
    [shown] = session.final_document()["mistakes"]
    assert shown["impact"] == "unknown"
    assert len(shown["versions"]) == 3


def test_a_refused_edit_says_why_in_a_notification_removes_the_file_and_goodall_keeps_listening(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    def with_a_secret(document: dict[str, Any]) -> list[str]:
        return change_lines(document, f'postmortem_summary = """\nIt printed {FAKE_KEY} in the log.\n"""')

    def corrected(document: dict[str, Any]) -> list[str]:
        return change_lines(document, 'impact = "quick_fix"')

    exit_code = session.run([with_a_secret, lambda document: None, corrected])

    assert exit_code == exit_codes.SUCCESS
    assert "secret" in session.standard_error.getvalue()
    assert FAKE_KEY not in session.standard_error.getvalue() + session.standard_output.getvalue()
    [(title, body)] = session.notifications
    assert title == "Edit not saved"
    assert "Mark mistake or Save changes" in body
    assert session.final_document()["mistakes"][0]["impact"] == "quick_fix"
    assert FAKE_KEY not in mistake_files(account)[0].read_text()
    assert list(downloads_folder().iterdir()) == []


def test_a_refusal_the_page_cannot_fix_keeps_its_own_next_step_instead_of_press_save_again(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    def names_no_such_mistake(document: dict[str, Any]) -> list[str]:
        return ['action = "change"', 'mistake_id = "no-such-mistake"', 'impact = "quick_fix"']

    session.run([names_no_such_mistake])

    errors = session.standard_error.getvalue()
    assert "no-such-mistake" in errors or "not" in errors
    assert "press Save again" not in errors
    assert "goodall mistake list" in errors


def test_a_change_git_refuses_does_not_tell_the_person_to_press_save_on_a_fixed_page(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)
    hook = account.record_repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho refused by a hook >&2\nexit 1\n")
    hook.chmod(0o755)

    session.run([lambda document: change_lines(document, 'impact = "quick_fix"')])

    errors = session.standard_error.getvalue()
    assert "git" in errors.lower()
    assert "press Save again" not in errors


def test_a_file_with_another_pages_code_is_left_alone(account: Account, session: Session) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    def another_pages_file(document: dict[str, Any]) -> list[str]:
        downloads_folder().mkdir(parents=True, exist_ok=True)
        (downloads_folder() / "goodall-mistake-edit (9).toml").write_text(
            toml_text("not-this-pages-code", change_lines(document, 'impact = "quick_fix"'))
        )
        return []

    session.run([another_pages_file])

    assert session.final_document()["mistakes"][0]["impact"] == "unknown"
    assert (downloads_folder() / "goodall-mistake-edit (9).toml").exists()


def test_the_edit_never_reaches_the_terminal_in_words_and_the_page_stays_private(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_mistake=True)

    session.run([lambda document: change_lines(document, f'postmortem_summary = """\n{POSTMORTEM}\n"""')])

    assert POSTMORTEM not in session.standard_output.getvalue() + session.standard_error.getvalue()
    assert session.page is not None
    assert (session.page.stat().st_mode & 0o777) == 0o600

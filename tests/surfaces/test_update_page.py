"""The page `goodall update --page` opens for a goodall installed for every account (goodall-oxkk.6).

The menu bar icon's "Update available…" item runs this command. The page tells an administrator what to run; it
changes nothing itself, so these tests hold its words, that it can do nothing but show them, and how the command
behaves around it. The fake runner takes the place of `open`.
"""

import io
import json
from pathlib import Path

import pytest
from page_accessibility import parse

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal
from goodall.setup import update_command
from goodall.surfaces import update_page


@pytest.fixture(autouse=True)
def installed_for_every_account(monkeypatch: pytest.MonkeyPatch) -> None:
    """The page is for the every-account install; the one test about a home-folder install undoes this."""
    monkeypatch.setattr(update_command, "running_from_every_account_install", lambda: True)


@pytest.fixture
def config_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "config"
    folder.mkdir()
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(folder))
    return folder


def keep_answer(config_directory: Path, newest_version: str = "0.2.0") -> None:
    answer = {
        "schema_version": 1,
        "checked_at": "2026-12-16T12:00:00+00:00",
        "installed_version": "0.1.0",
        "newest_version": newest_version,
        "update_available": True,
    }
    (config_directory / "update-check.json").write_text(json.dumps(answer))


def run_page(runner: FakeRunner, *extra: str) -> tuple[int, str, str]:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error)
    exit_code = cli.main(["update", "--page", *extra], terminal=terminal, runner=runner)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


def text_of(page_text: str) -> str:
    return " ".join(parse(page_text).text().split())


def test_the_page_says_what_an_administrator_runs_to_install_the_newest_version() -> None:
    text = text_of(update_page.page_for("0.2.0"))

    assert "Goodall 0.2.0 is out" in text
    assert (
        "Goodall is installed for every account on this Mac, so an administrator has to update it. "
        "In Terminal, they go to the goodall folder they installed from and run these commands."
    ) in text
    assert "git fetch --tags" in text
    assert "git switch --detach v0.2.0" in text
    assert "scripts/install-for-every-account.sh" in text


def test_the_commands_are_one_to_a_line_in_the_order_they_run() -> None:
    page_text = update_page.page_for("0.2.0")

    assert (
        page_text.index("git fetch --tags")
        < page_text.index("git switch --detach v0.2.0")
        < page_text.index("scripts/install-for-every-account.sh")
    )
    assert "git fetch --tags\ngit switch --detach v0.2.0\nscripts/install-for-every-account.sh" in page_text


def test_the_page_can_load_nothing_and_has_no_script_form_or_link() -> None:
    page_text = update_page.page_for("0.2.0")

    assert "default-src 'none'" in page_text
    for tag in ("<script", "<form", "<a ", "<button"):
        assert tag not in page_text


def test_a_version_is_shown_as_text_never_as_markup() -> None:
    page_text = update_page.page_for("0.2.0<script>x</script>")

    assert "<script>x" not in page_text


def test_the_command_writes_the_page_for_the_newest_version_and_opens_it(config_directory: Path) -> None:
    keep_answer(config_directory, "0.10.0")
    runner = FakeRunner()
    runner.answer(["open", str(config_directory / "update-page.html")])

    exit_code, _, standard_error = run_page(runner)

    assert exit_code == exit_codes.SUCCESS
    assert standard_error == ""
    page_file = config_directory / "update-page.html"
    assert "Goodall 0.10.0 is out" in text_of(page_file.read_text())
    assert [call.arguments for call in runner.calls] == [["open", str(page_file)]]
    assert page_file.stat().st_mode & 0o777 == 0o600


def test_the_command_says_to_check_first_when_no_check_has_found_a_version(config_directory: Path) -> None:
    runner = FakeRunner()

    exit_code, standard_output, standard_error = run_page(runner)

    assert exit_code == exit_codes.ERROR
    assert "goodall update --check" in standard_output + standard_error
    assert runner.calls == []


def test_the_command_says_where_the_page_is_when_the_browser_would_not_open(config_directory: Path) -> None:
    keep_answer(config_directory)
    runner = FakeRunner()
    runner.answer(["open", str(config_directory / "update-page.html")], exit_code=1, standard_error="no browser")

    exit_code, standard_output, standard_error = run_page(runner)

    assert exit_code == exit_codes.ERROR
    assert str(config_directory / "update-page.html") in " ".join((standard_output + standard_error).split())


def test_the_command_reports_page_not_opened_in_json_when_the_browser_would_not_open(config_directory: Path) -> None:
    keep_answer(config_directory)
    runner = FakeRunner()
    runner.answer(["open", str(config_directory / "update-page.html")], exit_code=1, standard_error="no browser")

    exit_code, standard_output, _ = run_page(runner, "--json")

    assert exit_code == exit_codes.ERROR
    document = json.loads(standard_output)
    assert document["outcome"] == "page_not_opened"
    assert document["page"] == str(config_directory / "update-page.html")


def test_the_command_refuses_in_a_home_folder_install_and_says_to_run_goodall_update(
    config_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_command, "running_from_every_account_install", lambda: False)
    keep_answer(config_directory)
    runner = FakeRunner()

    exit_code, standard_output, standard_error = run_page(runner)

    assert exit_code == exit_codes.ERROR
    assert "goodall update" in standard_output + standard_error
    assert runner.calls == []
    assert not (config_directory / "update-page.html").exists()

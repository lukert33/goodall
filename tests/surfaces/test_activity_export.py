"""Tests of the activity page's export step: the file the page saves, the export goodall makes, and the Done page.

Each test stands in for the person: when the page opens, it puts in the
Downloads folder the file the page's Make the export button would save.
"""

import json
from pathlib import Path

import pytest

from activity_account import ONE_TIME_CODE, GoodallRun, make_account, run_activity
from goodall.core import exit_codes
from goodall.surfaces import activity_export, pages


def request_text(sharing_level: str = "metadata", more: str = "", one_time_code: str = ONE_TIME_CODE) -> str:
    return (
        "schema_version = 1\n"
        'action = "export"\n'
        f'one_time_code = "{one_time_code}"\n'
        f'sharing_level = "{sharing_level}"\n' + more
    )


def run_with_request(text: str) -> tuple[GoodallRun, Path]:
    """Run `goodall activity` with the page saving `text` as its export request; the run, and the saved file."""
    saved_file = pages.downloads_folder() / activity_export.EXPORT_FILE_NAME

    def save_the_file() -> None:
        saved_file.parent.mkdir(parents=True, exist_ok=True)
        saved_file.write_text(text)

    return run_activity(save_the_file), saved_file


def test_the_metadata_export_is_made_where_its_own_command_puts_it_and_the_done_page_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)

    run, saved_file = run_with_request(request_text("metadata", "only_chosen_days = false\n"))

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    export_folder = account.log_directory / "exports" / "metadata"
    exported = json.loads((export_folder / "timeline.json").read_text())
    assert len(exported["work_blocks"]) == 5
    assert not saved_file.exists(), "goodall removes the request once it has read it"
    activity_page, done_page = run.opened_pages
    assert done_page.parent == activity_page.parent
    done_text = run.page_texts[1]
    assert pages.as_written_for_people(export_folder) in done_text
    assert export_folder.as_uri() in done_text
    assert "<script" not in done_text
    assert "Your export is ready" in run.standard_output


@pytest.mark.parametrize("account_mode", ["dedicated", "mixed"])
def test_only_the_chosen_days_makes_the_days_export_which_holds_agent_sessions_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, account_mode: str
) -> None:
    account = make_account(tmp_path, monkeypatch, account_mode=account_mode)

    run, _saved_file = run_with_request(
        request_text("metadata", "only_chosen_days = true\nsince = 2026-12-05\nuntil = 2026-12-07\n")
    )

    assert run.exit_code == exit_codes.SUCCESS, run.everything_printed
    export_folder = account.log_directory / activity_export.DAYS_EXPORT_FOLDER
    exported = json.loads((export_folder / "timeline.json").read_text())
    assert exported["work_blocks"] == []
    assert exported["entries"]
    for entry in exported["entries"]:
        assert "2026-12-05" <= entry["started_at"][:10] <= "2026-12-07"
    assert not (account.log_directory / "exports" / "metadata").exists()


def test_a_request_goodall_cannot_follow_is_refused_and_goodall_keeps_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account(tmp_path, monkeypatch)

    run, _saved_file = run_with_request(
        request_text("redacted", "only_chosen_days = true\nsince = 2026-12-05\nuntil = 2026-12-07\n")
    )

    assert run.exit_code == exit_codes.SUCCESS
    assert "every work block" in run.standard_error
    assert len(run.opened_pages) == 1, "no Done page: nothing was exported"
    assert not (account.log_directory / "exports").exists()


def test_a_file_with_another_pages_code_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    account = make_account(tmp_path, monkeypatch)

    run, saved_file = run_with_request(request_text(one_time_code="ffffffffffffffff"))

    assert run.exit_code == exit_codes.SUCCESS
    assert saved_file.exists()
    assert not (account.log_directory / "exports").exists()


def test_a_request_for_the_redacted_record_is_read_as_one(tmp_path: Path) -> None:
    saved_file = tmp_path / activity_export.EXPORT_FILE_NAME
    saved_file.write_text(request_text("redacted", "only_chosen_days = false\n"))

    asked = activity_export.read_export_file(saved_file, ONE_TIME_CODE)

    assert asked == activity_export.ExportAsked("redacted", False, None, None)


def test_the_done_page_escapes_what_it_shows(tmp_path: Path) -> None:
    made = activity_export.ExportMade(tmp_path / "export", "It holds <b>this</b>.", [("Claimed", "<script>x</script>")])

    page_text = activity_export.done_page_text(made)

    assert "<script>x</script>" not in page_text
    assert "&lt;script&gt;x&lt;/script&gt;" in page_text
    assert "&lt;b&gt;this&lt;/b&gt;" in page_text

"""Tests of doctor's check of the daily update check (goodall-oxkk.5), driven through `cli.main`.

The account is test_doctor.py's healthy eval account, whose LaunchAgent and
last answer are made here. Doctor only reads them (AGENTS.md invariant 5).
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_doctor import EvalAccount, check_document, doctor_json, healthy_account  # noqa: F401

from goodall.core import exit_codes
from goodall.setup import system_places

CHECK_ID = "updates.daily_check"


@pytest.fixture
def account(request: pytest.FixtureRequest) -> EvalAccount:
    """test_doctor.py's healthy eval account, with the update check's LaunchAgent and an answer from 2 hours ago."""
    healthy: EvalAccount = request.getfixturevalue("healthy_account")
    return healthy


def write_last_answer(account: EvalAccount, checked_at: datetime) -> Path:
    answer_file = account.config_directory / "update-check.json"
    answer = {
        "schema_version": 1,
        "checked_at": checked_at.isoformat(),
        "installed_version": "0.1.0",
        "newest_version": "0.1.0",
        "update_available": False,
    }
    answer_file.write_text(json.dumps(answer))
    return answer_file


def set_written_at(path: Path, written_at: datetime) -> None:
    os.utime(path, (written_at.timestamp(), written_at.timestamp()))


def update_check() -> tuple[int, dict[str, Any]]:
    """Run `goodall doctor --json`; return its exit code and this check's part of the document."""
    exit_code, document = doctor_json()
    return exit_code, dict(check_document(document, CHECK_ID))


def test_a_check_that_looked_today_passes_and_says_when(account: EvalAccount) -> None:
    write_last_answer(account, datetime.now(UTC) - timedelta(hours=2, seconds=30))

    exit_code, check = update_check()

    assert exit_code == exit_codes.SUCCESS
    assert check["status"] == "pass"
    assert check["group"] == "Updates"
    assert check["note"] == "Goodall last looked for a newer version 2 hours ago."


def test_a_check_turned_off_in_local_settings_warns_and_says_how_to_turn_it_on(account: EvalAccount) -> None:
    account.settings_file.write_text(account.settings_text() + "check_for_updates = false\n")

    exit_code, check = update_check()

    assert exit_code == exit_codes.SUCCESS
    assert check["status"] == "warn"
    assert [failure["kind"] for failure in check["failures"]] == ["update_check_turned_off"]
    assert "check_for_updates = true" in check["next_step"]


@pytest.mark.parametrize(
    "line", ["check_for_updates = off", 'check_for_updates = "no"'], ids=["not TOML", "not true or false"]
)
def test_settings_that_cannot_say_whether_the_check_is_on_warn_that_it_asks_nothing(
    account: EvalAccount, line: str
) -> None:
    account.settings_file.write_text(account.settings_text() + line + "\n")

    _, check = update_check()

    assert check["status"] == "warn"
    [failure] = check["failures"]
    assert failure["kind"] == "update_check_settings_unreadable"
    assert "did not look" in failure["what_happened"] or "does not look" in failure["what_happened"]
    assert "check_for_updates = false" in check["next_step"]


def test_a_missing_launch_agent_warns_and_says_how_to_get_one(account: EvalAccount) -> None:
    system_places.update_check_agent_file().unlink()

    exit_code, check = update_check()

    assert exit_code == exit_codes.SUCCESS
    assert check["status"] == "warn"
    assert [failure["kind"] for failure in check["failures"]] == ["update_check_agent_missing"]
    assert str(system_places.update_check_agent_file()) in check["detail"]
    assert "goodall onboard" in check["next_step"]


def test_a_check_that_has_not_looked_for_four_days_warns(account: EvalAccount) -> None:
    write_last_answer(account, datetime.now(UTC) - timedelta(days=4, minutes=1))

    exit_code, check = update_check()

    assert exit_code == exit_codes.SUCCESS
    assert check["status"] == "warn"
    assert [failure["kind"] for failure in check["failures"]] == ["update_check_not_run_lately"]
    assert "4 days ago" in check["detail"]
    assert "goodall update --check" in check["next_step"]


def test_an_old_answer_says_how_to_tell_whether_the_daily_run_works(account: EvalAccount) -> None:
    write_last_answer(account, datetime.now(UTC) - timedelta(days=4, minutes=1))

    _, check = update_check()

    next_step = " ".join(check["next_step"].split())
    assert "sign out" in next_step
    assert "goodall doctor" in next_step


def test_a_launch_agent_written_today_that_has_not_looked_yet_passes(account: EvalAccount) -> None:
    (account.config_directory / "update-check.json").unlink()

    exit_code, check = update_check()

    assert exit_code == exit_codes.SUCCESS
    assert check["status"] == "pass"
    assert check["note"] == "Goodall has not looked for a newer version yet. It looks once a day."


def test_a_launch_agent_written_days_ago_that_has_never_looked_warns(account: EvalAccount) -> None:
    (account.config_directory / "update-check.json").unlink()
    set_written_at(system_places.update_check_agent_file(), datetime.now(UTC) - timedelta(days=5, minutes=1))

    exit_code, check = update_check()

    assert exit_code == exit_codes.SUCCESS
    assert check["status"] == "warn"
    assert [failure["kind"] for failure in check["failures"]] == ["update_check_not_run_lately"]
    assert "5 days ago" in check["detail"]


def test_the_check_waits_for_local_settings_to_be_found(account: EvalAccount) -> None:
    account.settings_file.unlink()

    _, check = update_check()

    assert check["status"] == "skip"
    assert check["waiting_for_check_id"] == "settings.local_settings_found"

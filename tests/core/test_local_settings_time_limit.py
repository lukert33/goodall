"""Tests of the optional local setting `work_block_time_limit_minutes`: a work block's time limit (ADR 0021)."""

from pathlib import Path

import pytest

from goodall.core import local_settings

REQUIRED = {
    "schema_version": 1,
    "contributor": "ada-lovelace",
    "main_workstream": "research",
    "record_repo": "/Users/ada/records",
    "log_directory": "/Users/ada/logs",
    "secrets_manager": "1password",
}
SETTINGS_FILE = Path("/Users/ada/.config/goodall/local-settings.toml")


def settings_from(table: dict[str, object]) -> local_settings.LocalSettings:
    settings = local_settings.check_settings_table(SETTINGS_FILE, table)
    assert isinstance(settings, local_settings.LocalSettings), settings
    return settings


def test_a_dedicated_account_has_no_time_limit_when_the_file_does_not_say() -> None:
    assert settings_from(dict(REQUIRED)).time_limit_minutes() is None


def test_a_mixed_account_has_a_two_hour_time_limit_when_the_file_does_not_say() -> None:
    assert settings_from({**REQUIRED, "account_mode": "mixed"}).time_limit_minutes() == 120


@pytest.mark.parametrize("account_mode", ["dedicated", "mixed"])
def test_a_time_limit_in_the_file_is_used_in_either_account_mode(account_mode: str) -> None:
    table = {**REQUIRED, "account_mode": account_mode, "work_block_time_limit_minutes": 90}

    assert settings_from(table).time_limit_minutes() == 90


def test_zero_turns_the_time_limit_off_in_a_mixed_account() -> None:
    table = {**REQUIRED, "account_mode": "mixed", "work_block_time_limit_minutes": 0}

    assert settings_from(table).time_limit_minutes() is None


@pytest.mark.parametrize("value", [-5, 7, 1441, "120", True, 1.5])
def test_a_time_limit_that_is_not_0_or_15_to_1440_minutes_is_refused_without_quoting_it(value: object) -> None:
    problems = local_settings.check_settings_table(
        SETTINGS_FILE, {**REQUIRED, "work_block_time_limit_minutes": value}
    )

    assert isinstance(problems, list)
    [problem] = problems
    assert "work_block_time_limit_minutes" in problem.what_happened
    assert "work_block_time_limit_minutes = 120" in problem.what_to_do_next
    assert str(value) not in problem.what_happened + problem.why

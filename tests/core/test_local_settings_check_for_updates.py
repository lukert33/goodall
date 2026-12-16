"""Tests of the optional local setting `check_for_updates`, which turns the daily update check off (goodall-oxkk.5)."""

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


def test_the_update_check_is_on_when_the_file_does_not_say() -> None:
    settings = local_settings.check_settings_table(SETTINGS_FILE, dict(REQUIRED))

    assert isinstance(settings, local_settings.LocalSettings)
    assert settings.check_for_updates is True


def test_false_turns_the_update_check_off() -> None:
    settings = local_settings.check_settings_table(SETTINGS_FILE, {**REQUIRED, "check_for_updates": False})

    assert isinstance(settings, local_settings.LocalSettings)
    assert settings.check_for_updates is False


@pytest.mark.parametrize("value", ["no", 0])
def test_a_value_that_is_not_true_or_false_is_refused_with_a_correct_line(value: object) -> None:
    problems = local_settings.check_settings_table(SETTINGS_FILE, {**REQUIRED, "check_for_updates": value})

    assert isinstance(problems, list)
    [problem] = problems
    assert "check_for_updates" in problem.what_happened
    assert "check_for_updates = false" in problem.what_to_do_next


def test_the_lenient_reader_counts_a_missing_settings_file_as_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "nowhere"))

    assert local_settings.read_check_for_updates() is True


def test_the_lenient_reader_reads_false_from_settings_that_are_otherwise_broken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path))
    (tmp_path / "local-settings.toml").write_text("schema_version = 99\ncheck_for_updates = false\n")

    assert local_settings.read_check_for_updates() is False

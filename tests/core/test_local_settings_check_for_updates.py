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


def use_settings_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> Path:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path))
    settings_file = tmp_path / "local-settings.toml"
    settings_file.write_text(text)
    return settings_file


def test_the_lenient_reader_counts_a_missing_settings_file_as_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "nowhere"))

    setting = local_settings.read_check_for_updates()

    assert setting.turned_on is True
    assert setting.problem is None


def test_the_lenient_reader_counts_settings_without_the_line_as_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_settings_text(tmp_path, monkeypatch, "schema_version = 1\n")

    assert local_settings.read_check_for_updates().turned_on is True


def test_the_lenient_reader_reads_false_from_settings_that_parse_but_are_otherwise_wrong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_settings_text(tmp_path, monkeypatch, "schema_version = 99\ncheck_for_updates = false\n")

    setting = local_settings.read_check_for_updates()

    assert setting.turned_on is False
    assert setting.problem is None


@pytest.mark.parametrize(
    "text",
    [
        "check_for_updates = off\n",
        "check_for_updates = False\n",
        "check_for_updates = false\nrecord_repo = /Users/ada/records\n",
        'check_for_updates = "no"\n',
    ],
    ids=["bare word", "capitalized", "syntax error on another line", "not true or false"],
)
def test_the_lenient_reader_turns_the_check_off_when_it_cannot_tell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    use_settings_text(tmp_path, monkeypatch, text)

    setting = local_settings.read_check_for_updates()

    assert setting.turned_on is False
    assert setting.problem is not None


def test_the_lenient_reader_turns_the_check_off_when_the_file_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings_file = use_settings_text(tmp_path, monkeypatch, "check_for_updates = true\n")
    settings_file.chmod(0)

    try:
        setting = local_settings.read_check_for_updates()
    finally:
        settings_file.chmod(0o600)

    assert setting.turned_on is False
    assert setting.problem is not None
    assert str(settings_file) in setting.problem


def test_the_lenient_reader_does_not_repeat_text_from_a_file_it_cannot_parse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_settings_text(tmp_path, monkeypatch, "sk-ant-secretvalue123 = = 1\n")

    setting = local_settings.read_check_for_updates()

    assert setting.problem is not None
    assert "sk-ant-secretvalue123" not in setting.problem

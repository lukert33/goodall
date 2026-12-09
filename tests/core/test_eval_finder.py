"""Tests for the read-only first step of finding this account's eval, shared by the commands that only read."""

from pathlib import Path

import pytest

from goodall.core.eval_finder import find_settings_with_record_repo
from goodall.core.local_settings import LocalSettings


def write_settings(config_directory: Path, record_repo: Path) -> None:
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        f'record_repo = "{record_repo}"\n'
        f'log_directory = "{record_repo.parent / "logs"}"\n'
        'secrets_manager = "1password"\n'
    )


def test_settings_are_returned_when_the_record_repo_is_there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    record_repo = tmp_path / "record-repo"
    record_repo.mkdir()
    write_settings(config_directory, record_repo)
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))

    reading = find_settings_with_record_repo()

    assert isinstance(reading, LocalSettings)
    assert reading.record_repo.path == record_repo


def test_a_missing_record_repo_is_one_failure_that_says_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    write_settings(config_directory, tmp_path / "no-such-folder")
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))

    reading = find_settings_with_record_repo()

    assert isinstance(reading, list)
    assert [failure.kind for failure in reading] == ["record_repo_missing"]


def test_missing_local_settings_are_reported_as_the_settings_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_directory = tmp_path / "empty-config"
    config_directory.mkdir()
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))

    reading = find_settings_with_record_repo()

    assert isinstance(reading, list)
    assert len(reading) == 1

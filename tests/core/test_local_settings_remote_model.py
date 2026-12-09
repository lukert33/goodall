"""Tests of the optional local setting `remote_model`: use of a remote model provider, and which model (ADR 0038)."""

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


def test_use_of_a_remote_model_provider_is_off_when_the_file_does_not_name_a_model() -> None:
    settings = local_settings.check_settings_table(SETTINGS_FILE, dict(REQUIRED))

    assert isinstance(settings, local_settings.LocalSettings)
    assert settings.remote_model is None


@pytest.mark.parametrize("model", ["sonnet", "claude-sonnet-5-5", "claude-opus-5-5[1m]", "opus"])
def test_a_models_name_or_alias_turns_use_of_a_remote_model_provider_on(model: str) -> None:
    settings = local_settings.check_settings_table(SETTINGS_FILE, {**REQUIRED, "remote_model": model})

    assert isinstance(settings, local_settings.LocalSettings)
    assert settings.remote_model == model


@pytest.mark.parametrize("value", ["", "--tools", "sonnet --tools Bash", True, 3])
def test_a_remote_model_that_is_not_a_models_name_is_refused_without_quoting_it(value: object) -> None:
    problems = local_settings.check_settings_table(SETTINGS_FILE, {**REQUIRED, "remote_model": value})

    assert isinstance(problems, list)
    [problem] = problems
    assert "remote_model" in problem.what_happened
    assert 'remote_model = "sonnet"' in problem.what_to_do_next
    if isinstance(value, str) and value:
        assert value not in problem.what_happened + problem.why + problem.what_to_do_next

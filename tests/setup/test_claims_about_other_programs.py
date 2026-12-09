"""Messages must not state, as fact, what goodall has not checked about other programs (goodall-01e)."""

from pathlib import Path

from goodall.core import local_settings
from goodall.core.runner import Command
from goodall.setup import activitywatch_application, answers_file


def test_homebrew_failure_does_not_promise_the_mac_is_unchanged() -> None:
    failure = activitywatch_application.homebrew_failed_failure(Command(["brew", "install", "x"]), "exit 1")

    assert "leaves the Mac as it was" not in failure.why
    assert "Homebrew may have changed things" in failure.why


def test_default_port_failures_say_activitywatch_may_join_not_that_it_silently_does() -> None:
    settings_failure = local_settings.activitywatch_default_port_failure(Path("settings.toml"))
    answers_failure = answers_file.activitywatch_default_port_failure(Path("answers.toml"))

    for failure in (settings_failure, answers_failure):
        assert "silently joins" not in failure.why
        assert "may join" in failure.why

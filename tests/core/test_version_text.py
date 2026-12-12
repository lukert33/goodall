"""Unit tests for goodall.core.version_text, the line `goodall --version` prints."""

from datetime import datetime

from goodall import __version__
from goodall.core.version_text import installed_at, version_text


def test_version_text_names_the_install_time_so_two_installs_can_be_told_apart() -> None:
    text = version_text(datetime(2026, 12, 5, 14, 24))

    assert text == f"goodall {__version__} (installed 2026-12-05 14:24)"


def test_version_text_is_the_bare_version_when_there_is_no_install_time() -> None:
    assert version_text(None) == f"goodall {__version__}"


def test_installed_at_never_raises_whether_or_not_goodall_is_installed() -> None:
    result = installed_at()

    assert result is None or isinstance(result, datetime)

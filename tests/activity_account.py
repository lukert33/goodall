"""The made-up account the activity page's tests read (docs/outreach/demo_activity.py), and how they run goodall in it.

Not a test file itself: tests/surfaces/test_activity_page.py, its script's
tests and tests/surfaces/test_activity_export.py import it. The account is
written by the same module that makes the page's screenshots, so the tests
and the pictures show the same made-up week.
"""

import importlib.util
import io
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from goodall.command_line import cli
from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome, RealRunner
from goodall.core.terminal import Terminal
from goodall.surfaces import pages

OUTREACH = Path(__file__).resolve().parent.parent / "docs" / "outreach"
NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)
ONE_TIME_CODE = "0123456789abcdef"


def demo_activity() -> ModuleType:
    """docs/outreach/demo_activity.py, loaded once."""
    name = "demo_activity"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, OUTREACH / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def make_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, account_mode: str = "dedicated", activitywatch: bool = True
) -> Any:
    """Write the made-up account in a new home folder inside tmp_path, and make it this test's account."""
    home = tmp_path / "home"
    account = demo_activity().write_made_up_account(RealRunner(), home, account_mode, activitywatch)
    for name, value in account.environment().items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr(pages, "pause", lambda seconds: None)
    monkeypatch.setattr(pages, "new_one_time_code", lambda: ONE_TIME_CODE)
    return account


class NoKeyboard(io.StringIO):
    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall activity tried to read from the terminal; the terminal never asks")


@dataclass
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str
    opened_pages: list[Path]
    page_texts: list[str]

    @property
    def everything_printed(self) -> str:
        return self.standard_output + "\n" + self.standard_error


def run_activity(when_the_page_opens: Callable[[], None] | None = None) -> GoodallRun:
    """Run `goodall activity` as a person would. `when_the_page_opens` stands in for what they do on the page."""
    opened_pages: list[Path] = []
    page_texts: list[str] = []

    def open_page(command: Command) -> ScriptedAnswer:
        page = Path(command.arguments[1])
        opened_pages.append(page)
        page_texts.append(page.read_text())
        if len(opened_pages) == 1 and when_the_page_opens is not None:
            when_the_page_opens()
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0)

    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output, standard_error, standard_input=NoKeyboard())
    runner = FakeRunner()
    runner.answer_with("open", open_page)
    exit_code = cli.main(["activity"], terminal=terminal, runner=runner, clock=lambda: NOW)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue(), opened_pages, page_texts)


def page_document(page_text: str) -> dict[str, Any]:
    """What goodall wrote into the page for its script to read."""
    match = re.search(r'<script type="application/json" id="goodall-activity">(.*?)</script>', page_text, re.DOTALL)
    assert match is not None, "the page has no document for its script"
    document: dict[str, Any] = json.loads(match.group(1))
    return document

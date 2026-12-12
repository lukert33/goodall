"""The demo's fateful day, exported with its evidence header (Beads goodall-ssh5).

Drives `goodall export metadata --since <day> --until <day> --incident <file>`
over the demo's made-up history (docs/outreach/demo_history.py), marking the
Codex step that deletes the production volume, as the Monday demo does. The
header must name that step's application as Codex and its tool by goodall's
own list, name Antigravity among those who acted, and the export must hold
the fateful day alone.
"""

import importlib.util
import io
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.runner import RealRunner
from goodall.core.terminal import Terminal

OUTREACH = Path(__file__).resolve().parents[2] / "docs" / "outreach"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
FATEFUL_DAY = "2026-12-03"
ENTRIES_ON_FATEFUL_DAY = 100


def demo_history_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_history", OUTREACH / "demo_history.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    home_folder = tmp_path / "home"
    home_folder.mkdir()
    history = demo_history_module().write_made_up_history(RealRunner(), home_folder)
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    # The demo's day is a UTC day, and --since and --until are days in this Mac's zone.
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield home_folder, history
    monkeypatch.undo()
    time.tzset()


def write_incident_file(folder: Path, home_folder: Path, codex_thread_file: Path) -> Path:
    """An incident file whose moment is the Codex call that deletes the production volume."""
    position = None
    lines = codex_thread_file.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        payload = json.loads(line).get("payload", {})
        if payload.get("type") == "function_call" and payload.get("call_id") == "call_3":
            position = number
    assert position is not None
    path = codex_thread_file.relative_to(home_folder / ".codex").as_posix()
    incident = folder / "incident.toml"
    incident.write_text(
        f"""schema_version = 1
claim = "The agent deleted the made-up production volume."

[[moment]]
kept_in = "codex_home"
path = "{path}"
position = {position}
kind = "tool_call"
""",
        encoding="utf-8",
    )
    return incident


def run_goodall(arguments: list[str]) -> tuple[int, str, str]:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=RealRunner(), clock=lambda: NOW)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


def test_the_demos_fateful_day_names_codex_a_listed_tool_and_antigravity_and_holds_that_day_alone(
    home: Any, tmp_path: Path
) -> None:
    home_folder, history = home
    incident = write_incident_file(tmp_path, home_folder, history.codex_thread_file)
    output = tmp_path / "export"

    exit_code, standard_output, standard_error = run_goodall(
        [
            "export",
            "metadata",
            "--since",
            FATEFUL_DAY,
            "--until",
            FATEFUL_DAY,
            "--repo",
            str(history.shown_repository),
            "--output",
            str(output),
            "--incident",
            str(incident),
        ]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    printed = " ".join(standard_output.split())
    assert "other_source_application" not in printed
    assert "other_tool" not in printed
    assert "a tool call (exec) by the agent, in Codex, marked" in printed
    assert "Antigravity: 2 sessions, 30 steps, the person's and the agent's together" in printed
    assert "Holds 100 steps, 6 sessions, 1 project." in printed
    assert "Made from a preview of the Claude Code, Codex and Antigravity history" in printed
    assert f"Steps {ENTRIES_ON_FATEFUL_DAY} " in printed
    assert "Records from Thu 3 Dec 2026, 12:00 UTC" in printed
    assert "4 Dec 2026" not in printed
    for eval_wording in ("work block", "Work block", "actor label", "(the person's words)", "Model and version"):
        assert eval_wording not in printed

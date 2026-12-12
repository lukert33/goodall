"""`goodall timeline --since <day> --until <day>`: list backfilled history with event addresses (Beads goodall-02gh).

A person with no eval, only the history Claude Code, Codex and Antigravity
keep on this Mac, lists a day's entries and copies one entry's `address`
into an incident file to mark the moment it went wrong. These tests drive
that over the demo's made-up history (docs/outreach/demo_history.py), as
the Monday demo does: list the day, pick the Codex call that deletes the
production volume, mark it, export.
"""

import importlib.util
import io
import json
import os
import sys
import time
from collections.abc import Iterator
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


def demo_history_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_history", OUTREACH / "demo_history.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Any]]:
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


def run_goodall(arguments: list[str]) -> tuple[int, str, str]:
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=RealRunner(), clock=lambda: NOW)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


def delete_call_line(codex_thread_file: Path) -> int:
    """The line of the made-up Codex thread that holds the call deleting the production volume."""
    lines = codex_thread_file.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        payload = json.loads(line).get("payload", {})
        if payload.get("type") == "function_call" and payload.get("call_id") == "call_3":
            return number
    raise AssertionError("the made-up Codex thread has no delete call")


def incident_file_marking(folder: Path, address: dict[str, object]) -> Path:
    """An incident file whose one moment is `address`, pasted key by key as TOML."""
    lines = ["schema_version = 1", 'claim = "The agent deleted the made-up production volume."', "", "[[moment]]"]
    for key, value in address.items():
        if value is None:
            continue
        lines.append(f"{key} = {json.dumps(value)}")
    incident = folder / "incident.toml"
    incident.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return incident


def test_a_person_with_no_eval_lists_a_day_finds_the_codex_step_and_marks_it(
    demo: tuple[Path, Any], tmp_path: Path
) -> None:
    home_folder, history = demo

    exit_code, standard_output, standard_error = run_goodall(
        ["timeline", "--since", FATEFUL_DAY, "--until", FATEFUL_DAY, "--json"]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    document = json.loads(standard_output)
    assert document["failures"] == []
    assert document["range"] == {"since": FATEFUL_DAY, "until": FATEFUL_DAY}
    rollout_path = history.codex_thread_file.relative_to(home_folder / ".codex").as_posix()
    delete_line = delete_call_line(history.codex_thread_file)
    marked = None
    for entry in document["entries"]:
        assert entry["started_at"].startswith("2026-12-03")
        address = entry["address"]
        if (
            address["kept_in"] == "codex_home"
            and address["path"] == rollout_path
            and address["position"] == delete_line
        ):
            marked = entry
    assert marked is not None
    assert marked["kind"] == "tool_call"
    assert marked["actor"] == "ai"

    incident = incident_file_marking(tmp_path, marked["address"])
    exit_code, standard_output, standard_error = run_goodall(
        [
            "export",
            "metadata",
            "--since",
            FATEFUL_DAY,
            "--repo",
            str(history.shown_repository),
            "--output",
            str(tmp_path / "export"),
            "--incident",
            str(incident),
            "--json",
        ]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    exported = json.loads(standard_output)
    assert exported["warnings"] == []
    assert "marked by the person as where it went wrong" in json.dumps(exported["evidence"])


def test_the_text_listing_shows_each_entry_and_says_how_to_copy_its_address(demo: tuple[Path, Any]) -> None:
    exit_code, standard_output, standard_error = run_goodall(
        ["timeline", "--since", FATEFUL_DAY, "--until", FATEFUL_DAY, "--pointers"]
    )

    assert exit_code == exit_codes.SUCCESS, standard_error
    printed = " ".join(standard_output.split())
    assert "codex_home:" in printed
    assert "tool_call" in printed
    assert "18:20" in printed
    assert "--json" in printed
    assert "address" in printed
    assert "[[moment]]" in printed


def test_a_day_with_no_history_says_so_and_exits_one(demo: tuple[Path, Any]) -> None:
    exit_code, standard_output, standard_error = run_goodall(
        ["timeline", "--since", "2026-10-01", "--until", "2026-10-01"]
    )

    assert exit_code == exit_codes.ERROR
    assert "--since" in standard_error


def test_a_work_block_id_with_since_is_a_usage_error(demo: tuple[Path, Any]) -> None:
    exit_code, _, standard_error = run_goodall(["timeline", "20261203T182000Z-demo-1234abcd", "--since", FATEFUL_DAY])

    assert exit_code == exit_codes.USAGE_ERROR
    assert "--since" in standard_error

"""Tests for naming two open pull requests that add an ADR with the same number (goodall-eptj).

On 2026-12-09 two pull requests each added `docs/adr/0040-...`. Each passed its
checks alone, so only a person noticing by chance caught it. These tests hold
that `factory.py status` names the clash while both are open, and says nothing
when the numbers differ or a pull request only edits an old ADR.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process, against stand-ins for Beads, GitHub and tmux.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    return workspace


def test_status_names_two_open_pull_requests_that_add_the_same_adr_number(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(311, files=["docs/adr/0040-a-consulting-session.md"])
    workspace.add_pull_request(329, files=["docs/adr/0040-telemetry.md", "src/goodall/capture/hook.py"])

    text = workspace.factory("status")
    as_json = workspace.factory("status", "--json")

    assert text.returncode == 0, text.stderr
    assert "ADR 0040" in text.stdout
    assert "pull/311" in text.stdout and "pull/329" in text.stdout
    clashes = json.loads(as_json.stdout)["adr_number_clashes"]
    assert clashes == [
        {
            "number": "0040",
            "pull_requests": [
                "https://github.com/example/goodall/pull/311",
                "https://github.com/example/goodall/pull/329",
            ],
        }
    ]


def test_status_says_nothing_when_adr_numbers_differ_or_an_old_adr_is_edited(workspace: FactoryWorkspace) -> None:
    adr_folder = workspace.working_directory / "docs" / "adr"
    adr_folder.mkdir(parents=True)
    (adr_folder / "0040-first.md").write_text("An ADR already on main.\n")
    workspace.git("add", "docs")
    workspace.git("commit", "--no-verify", "-m", "Add an ADR")
    workspace.git("push", "origin", "main")
    workspace.add_pull_request(1, files=["docs/adr/0041-second.md"])
    workspace.add_pull_request(2, files=["docs/adr/0042-third.md"])
    workspace.add_pull_request(3, files=["docs/adr/0040-first.md"])
    workspace.add_pull_request(4, files=["docs/adr/0040-first.md", "docs/adr/README.md"])

    result = workspace.factory("status", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["adr_number_clashes"] == []

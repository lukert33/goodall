"""What the tests of the factory share: stand-ins on PATH and the files they keep.

The factory (`tools/factory.py`, ADR 0034) runs four other programs: `bd`,
`claude`, `tmux` and `gh`. No test may reach the real Beads database, start
a real agent, or touch GitHub, so a workspace puts a stand-in for each on
PATH (`fake_bd.py`, `fake_claude.py` and, where a test asks for them, the
others) and points each at a file inside the test's own temporary folder.

Each test runs the factory as a separate process, the way the owner does.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
FACTORY_COMMAND = REPOSITORY_ROOT / "tools" / "factory.py"
STAND_INS_DIRECTORY = Path(__file__).resolve().parent
SYSTEM_PYTHON = Path("/usr/bin/python3")

LOG_ISSUE_ID = "goodall-factory"


class FactoryWorkspace:
    """Stand-ins for `bd` and `claude` on PATH, and the files they keep."""

    def __init__(self, base_directory: Path) -> None:
        self.base_directory = base_directory
        self.fake_bin = base_directory / "fake-bin"
        self.fake_bin.mkdir()
        self.install_stand_in("bd", "fake_bd.py")
        self.install_stand_in("claude", "fake_claude.py")
        self.state_file = base_directory / "bd-state.json"
        self.state_file.write_text(json.dumps({"issues": {}, "comments": {}}))
        self.answers_file = base_directory / "claude-answers.json"
        self.answers_file.write_text("{}")
        self.calls_file = base_directory / "claude-calls.jsonl"
        self.extra_environment: dict[str, str] = {}

    def install_stand_in(self, command_name: str, stand_in_file: str) -> None:
        installed = self.fake_bin / command_name
        shutil.copy(STAND_INS_DIRECTORY / stand_in_file, installed)
        installed.chmod(installed.stat().st_mode | stat.S_IXUSR)

    def environment(self) -> dict[str, str]:
        environment = dict(os.environ)
        environment["PATH"] = str(self.fake_bin) + os.pathsep + environment["PATH"]
        environment["FAKE_BD_STATE"] = str(self.state_file)
        environment["FAKE_CLAUDE_ANSWERS"] = str(self.answers_file)
        environment["FAKE_CLAUDE_CALLS"] = str(self.calls_file)
        # A test must behave the same whether or not it is run from inside a seat's own agent session.
        environment.pop("GOODALL_SEAT", None)
        environment.update(self.extra_environment)
        return environment

    def factory(self, *arguments: str, python: Path = Path(sys.executable)) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(python), str(FACTORY_COMMAND), *arguments],
            capture_output=True,
            text=True,
            cwd=self.base_directory,
            env=self.environment(),
            timeout=120,
            check=False,
        )

    # --- Beads ---------------------------------------------------------------

    def state(self) -> dict[str, dict[str, object]]:
        state: dict[str, dict[str, object]] = json.loads(self.state_file.read_text())
        return state

    def add_issue(self, issue_id: str, **fields: object) -> None:
        """Add an open task, with any field of a Beads issue given by name."""
        issue: dict[str, object] = {
            "id": issue_id,
            "title": f"The title of {issue_id}",
            "description": f"The description of {issue_id}.",
            "status": "open",
            "priority": 2,
            "issue_type": "task",
            "created_at": "2026-12-01T09:00:00Z",
        }
        issue.update(fields)
        state = self.state()
        state["issues"][issue_id] = issue
        self.state_file.write_text(json.dumps(state))

    def issue(self, issue_id: str) -> dict[str, object]:
        issue = self.state()["issues"][issue_id]
        assert isinstance(issue, dict)
        return issue

    def labels(self, issue_id: str) -> list[str]:
        labels = self.issue(issue_id).get("labels") or []
        assert isinstance(labels, list)
        return labels

    def metadata(self, issue_id: str) -> dict[str, str]:
        metadata = self.issue(issue_id).get("metadata") or {}
        assert isinstance(metadata, dict)
        return metadata

    def comment_texts(self, issue_id: str) -> list[str]:
        comments = self.state()["comments"].get(issue_id, [])
        assert isinstance(comments, list)
        return [comment["text"] for comment in comments]

    def log_entries(self) -> list[dict[str, object]]:
        """Every entry in the calibration log, oldest first, as the factory wrote it."""
        entries: list[dict[str, object]] = []
        for text in self.comment_texts(LOG_ISSUE_ID):
            first_line = text.splitlines()[0]
            assert first_line.startswith("[factory] ")
            entries.append(json.loads(first_line[len("[factory] ") :]))
        return entries

    def pushes(self) -> int:
        return len(self.state().get("pushes", {}))

    def make_bd_fail(self) -> None:
        (self.base_directory / "bd-fails").write_text("")

    def make_push_fail(self) -> None:
        (self.base_directory / "bd-push-fails").write_text("")

    # --- The agent -----------------------------------------------------------

    def answer(self, piece_of_text: str, answer: object) -> None:
        """Prepare what the agent says to a question that holds this text.

        An answer that is not text is given as JSON, which is what the
        factory asks an agent for.
        """
        answers = json.loads(self.answers_file.read_text())
        answers[piece_of_text] = answer if isinstance(answer, str) else json.dumps(answer)
        self.answers_file.write_text(json.dumps(answers))

    def agent_calls(self) -> list[dict[str, object]]:
        if not self.calls_file.exists():
            return []
        calls: list[dict[str, object]] = []
        for line in self.calls_file.read_text().splitlines():
            calls.append(json.loads(line))
        return calls

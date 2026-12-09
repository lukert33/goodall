"""The person's Claude Code, as the fake runner plays it, for the tests of a model-written summary.

Used by tests/analysis/test_model_written_summary.py and
tests/surfaces/test_work_block_page_summary.py. It records what goodall
started and writes a transcript where Claude Code would, so the copy of
goodall's own session can be checked too. Everything here is invented.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from goodall.core.fake_runner import ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome

MODEL = "sonnet"
MODEL_USED = "claude-sonnet-5-5"
SUMMARY_TEXT = "Ada asked for a watering schedule; the agent added one and a test, and one test run failed."


@dataclass
class PretendClaude:
    """The person's Claude Code, as the fake runner plays it: what it was given, and what it says back."""

    summary: str = SUMMARY_TEXT
    exit_code: int = 0
    is_error: bool = False
    commands: list[Command] = field(default_factory=list)

    def respond(self, command: Command) -> ScriptedAnswer:
        self.commands.append(command)
        session_id = argument_after(command.arguments, "--session-id")
        write_headless_transcript(session_id, command.standard_input or "", self.summary)
        result = {
            "type": "result",
            "subtype": "error_during_execution" if self.is_error else "success",
            "is_error": self.is_error,
            "result": self.summary,
            "session_id": session_id,
            "modelUsage": {MODEL_USED: {"inputTokens": 1200, "outputTokens": 80}},
        }
        return ScriptedAnswer(
            outcome=CommandOutcome.COMPLETED, exit_code=self.exit_code, standard_output=json.dumps(result)
        )


def argument_after(arguments: list[str], flag: str) -> str:
    return arguments[arguments.index(flag) + 1]


def write_headless_transcript(session_id: str, prompt: str, summary: str) -> None:
    """Write the session file Claude Code would, where CLAUDE_CONFIG_DIR says (tests/conftest.py points it away)."""
    projects = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-private-tmp-goodall-summary"
    projects.mkdir(parents=True, exist_ok=True)
    timestamp = "2026-12-08T12:00:01.000Z"
    lines = [
        {
            "type": "user",
            "entrypoint": "sdk-cli",
            "sessionId": session_id,
            "timestamp": timestamp,
            "message": {"role": "user", "content": prompt},
        },
        {
            "type": "assistant",
            "entrypoint": "sdk-cli",
            "sessionId": session_id,
            "timestamp": timestamp,
            "message": {"role": "assistant", "content": [{"type": "text", "text": summary}]},
        },
    ]
    (projects / f"{session_id}.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))

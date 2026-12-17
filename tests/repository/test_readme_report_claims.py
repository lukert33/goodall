"""The README promises the moments you stepped in only for Claude Code.

Those moments come only from Claude Code's transcripts
(docs/analysis/preview-report.md, rule 10), so a Codex or Antigravity reader
must not be promised them (goodall-jdps.8).
"""

import re
from pathlib import Path

README = Path(__file__).resolve().parents[2] / "README.md"


def test_readme_ties_the_stepped_in_moments_to_claude_code() -> None:
    text = " ".join(README.read_text().split())
    assert re.search(r"For Claude Code it also shows the moments you stepped in", text)


def test_readme_does_not_promise_moments_to_every_agent_app() -> None:
    text = " ".join(README.read_text().split())
    assert "your sessions and the moments you stepped in" not in text

"""Keeps docs/agents/issue-tracker.md in agreement with AGENTS.md on closing.

AGENTS.md ("Git") says an issue stays in progress until its pull request
merges into main. The issue-tracker doc once said the opposite, and an agent
reading only that doc would close issues early.
"""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def closing_section() -> str:
    text = (REPOSITORY_ROOT / "docs/agents/issue-tracker.md").read_text()
    section = text.split("## How work is closed", 1)[1]
    return section.split("\n## ", 1)[0]


def test_issue_tracker_says_closing_waits_for_the_pull_request_to_merge() -> None:
    section = closing_section()
    assert "does not depend on a pull request merging" not in section
    assert "merges into `main`" in section

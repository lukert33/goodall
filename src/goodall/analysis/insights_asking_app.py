"""Which agent app ran `goodall insights`, and which of its sessions asked, read from the environment.

Called by goodall.analysis.insights_command. The answer names the app on
the approval page's title ("Share these sessions with Claude Code?"), sets
the size limit of the words, and leaves the asking session out of them.

The rule is the spike's (docs/analysis/insights-command-spike.md, Q3):

- Each app marks the commands it runs: Claude Code with `CLAUDECODE=1` and
  `CLAUDE_CODE_SESSION_ID`, Codex with `CODEX_THREAD_ID`, and Antigravity,
  by third-party report only, with `ANTIGRAVITY_AGENT=1` and
  `ANTIGRAVITY_TRAJECTORY_ID`.
- An app is named only when exactly one app's mark is present and its
  session id names a session file of that app in this account's own
  folder. A mark is inherited (Codex started from a Claude Code terminal
  carries both), and a wrong name would tell the person their words go to
  a company they do not.
- Antigravity is never named until a person's hand test confirms its
  marks (goodall-4ev6.11.9): the page says "your agent".
- Every session id present is left out of the words, whether or not the
  app is named. Leaving out a wrong session only gives less, never more.
- A session id is used only when it has the form of an id, so a value set
  by hand can never be read as a pattern of file names.

Trap: goodall.core.caller reads the same `CLAUDECODE` mark to refuse some
commands when an agent runs them. Insights is meant to be run by an agent
(ADR 0048), so it never refuses on a mark; tests/analysis/test_insights.py
holds that.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from goodall.capture import codex_family
from goodall.capture.records import CLAUDE_SESSION_ID_PATTERN

CLAUDE_MARK = "CLAUDECODE"
CLAUDE_SESSION_VARIABLE = "CLAUDE_CODE_SESSION_ID"
CODEX_THREAD_VARIABLE = "CODEX_THREAD_ID"
ANTIGRAVITY_MARK = "ANTIGRAVITY_AGENT"
ANTIGRAVITY_SESSION_VARIABLE = "ANTIGRAVITY_TRAJECTORY_ID"

# The names a person reads, by the app family's name in goodall's records.
CLAUDE_CODE_NAME = "Claude Code"
CODEX_NAME = "Codex"


@dataclass(frozen=True)
class AskingApp:
    """The app that asked, when goodall can tell, and the sessions to leave out of the words.

    `name` is what the page calls the app and `source` its family's name in
    goodall's records (`claude` or `codex`); both None when goodall cannot
    tell. `sessions_left_out` holds (app family, session id) pairs.
    """

    name: str | None = None
    source: str | None = None
    sessions_left_out: set[tuple[str, str]] = field(default_factory=set)


def asking_app_of(
    environment: Mapping[str, str], claude_projects_folder: Path, codex_folders: Collection[Path]
) -> AskingApp:
    """Read the marks in `environment` and check each session id against the app's own folder."""
    marked_sources = []
    sessions_left_out: set[tuple[str, str]] = set()

    claude_session_id = id_or_none(environment.get(CLAUDE_SESSION_VARIABLE))
    if environment.get(CLAUDE_MARK) == "1":
        marked_sources.append("claude")
    if claude_session_id is not None:
        sessions_left_out.add(("claude", claude_session_id))

    codex_thread_id = id_or_none(environment.get(CODEX_THREAD_VARIABLE))
    if environment.get(CODEX_THREAD_VARIABLE, "") != "":
        marked_sources.append("codex")
    if codex_thread_id is not None:
        sessions_left_out.add(("codex", codex_thread_id))

    antigravity_session_id = id_or_none(environment.get(ANTIGRAVITY_SESSION_VARIABLE))
    if environment.get(ANTIGRAVITY_MARK) == "1":
        marked_sources.append("antigravity")
    if antigravity_session_id is not None:
        sessions_left_out.add(("antigravity", antigravity_session_id))

    if len(marked_sources) != 1:
        return AskingApp(sessions_left_out=sessions_left_out)
    marked = marked_sources[0]
    if marked == "claude" and claude_session_id is not None:
        if claude_session_file_is_here(claude_projects_folder, claude_session_id):
            return AskingApp(CLAUDE_CODE_NAME, "claude", sessions_left_out)
    if marked == "codex" and codex_thread_id is not None:
        if codex_rollout_is_here(codex_folders, codex_thread_id):
            return AskingApp(CODEX_NAME, "codex", sessions_left_out)
    return AskingApp(sessions_left_out=sessions_left_out)


def id_or_none(value: str | None) -> str | None:
    """`value` when it has the form of a session id, else None."""
    if value is None or CLAUDE_SESSION_ID_PATTERN.fullmatch(value) is None:
        return None
    return value


def claude_session_file_is_here(projects_folder: Path, session_id: str) -> bool:
    """True when some project folder in Claude Code's projects folder holds `<session id>.jsonl`."""
    try:
        for project_folder in projects_folder.iterdir():
            if (project_folder / f"{session_id}.jsonl").is_file():
                return True
    except OSError:
        return False
    return False


def codex_rollout_is_here(codex_folders: Collection[Path], thread_id: str) -> bool:
    """True when one of the Codex folders holds a rollout file of thread `thread_id`."""
    for codex_folder in codex_folders:
        try:
            rollouts, _ = codex_family.list_rollouts(codex_folder)
        except OSError:
            continue
        if thread_id in rollouts:
            return True
    return False

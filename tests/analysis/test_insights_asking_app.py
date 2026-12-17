"""Tests of which agent app and session asked for goodall insights' words (goodall.analysis.insights_asking_app).

The rule is the spike's (docs/analysis/insights-command-spike.md, Q3): an
app is named only when exactly one app's mark is in the environment and its
session id names that app's own session file here; every session id
present is left out of the words, named or not.
"""

from pathlib import Path

from goodall.analysis.insights_asking_app import asking_app_of

CLAUDE_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
CODEX_ID = "019ae5b2-7c41-7d83-9f0a-0000000000aa"
ANTIGRAVITY_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def claude_session_file(projects_folder: Path, session_id: str = CLAUDE_ID) -> Path:
    transcript = projects_folder / "-Users-example-work-garden" / f"{session_id}.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("{}\n", encoding="utf-8")
    return transcript


def codex_rollout_file(codex_folder: Path, thread_id: str = CODEX_ID) -> Path:
    rollout = codex_folder / "sessions" / "2026" / "12" / "01" / f"rollout-2026-12-01T09-30-00-{thread_id}.jsonl"
    rollout.parent.mkdir(parents=True, exist_ok=True)
    rollout.write_text("{}\n", encoding="utf-8")
    return rollout


def test_claude_code_is_named_when_its_mark_and_session_file_agree(tmp_path: Path) -> None:
    projects = tmp_path / "projects"
    claude_session_file(projects)

    asking = asking_app_of({"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": CLAUDE_ID}, projects, [])

    assert asking.name == "Claude Code"
    assert asking.source == "claude"
    assert asking.sessions_left_out == {("claude", CLAUDE_ID)}


def test_codex_is_named_when_its_thread_id_names_a_rollout_file(tmp_path: Path) -> None:
    codex_folder = tmp_path / "codex"
    codex_rollout_file(codex_folder)

    asking = asking_app_of({"CODEX_THREAD_ID": CODEX_ID}, tmp_path / "projects", [codex_folder])

    assert asking.name == "Codex"
    assert asking.sessions_left_out == {("codex", CODEX_ID)}


def test_two_apps_marks_name_neither_and_leave_out_both_sessions(tmp_path: Path) -> None:
    projects = tmp_path / "projects"
    codex_folder = tmp_path / "codex"
    claude_session_file(projects)
    codex_rollout_file(codex_folder)
    environment = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": CLAUDE_ID, "CODEX_THREAD_ID": CODEX_ID}

    asking = asking_app_of(environment, projects, [codex_folder])

    assert asking.name is None
    assert asking.sessions_left_out == {("claude", CLAUDE_ID), ("codex", CODEX_ID)}


def test_a_mark_whose_session_file_is_not_here_names_no_app_but_still_leaves_the_session_out(tmp_path: Path) -> None:
    asking = asking_app_of({"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": CLAUDE_ID}, tmp_path / "projects", [])

    assert asking.name is None
    assert asking.sessions_left_out == {("claude", CLAUDE_ID)}


def test_a_session_id_that_is_not_an_id_is_never_looked_for(tmp_path: Path) -> None:
    projects = tmp_path / "projects"
    claude_session_file(projects)

    asking = asking_app_of({"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "*"}, projects, [])

    assert asking.name is None
    assert asking.sessions_left_out == set()


def test_antigravity_is_never_named_until_a_hand_test_confirms_its_marks(tmp_path: Path) -> None:
    environment = {"ANTIGRAVITY_AGENT": "1", "ANTIGRAVITY_TRAJECTORY_ID": ANTIGRAVITY_ID}

    asking = asking_app_of(environment, tmp_path / "projects", [])

    assert asking.name is None
    assert asking.sessions_left_out == {("antigravity", ANTIGRAVITY_ID)}


def test_no_mark_at_all_is_your_agent_with_nothing_left_out(tmp_path: Path) -> None:
    asking = asking_app_of({}, tmp_path / "projects", [])

    assert asking.name is None
    assert asking.source is None
    assert asking.sessions_left_out == set()

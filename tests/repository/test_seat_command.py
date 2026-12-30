"""Tests for `tools/seat.py`, the command that wakes a seat (ADR 0032).

These are outside-in tests: each one runs the command as a separate process,
the way an agent or a hook does. Beads is not real: `tests/repository/fake_bd.py` is
placed on PATH as `bd` and keeps its issues in a file, so no test touches the
real Beads database. The charters are the real ones in `docs/seats/`.

The command is repository tooling, not part of the `goodall` package, so
these tests call `subprocess` directly instead of going through the package's
runner gateway.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
SEAT_COMMAND = REPOSITORY_ROOT / "tools" / "seat.py"
FAKE_BD = Path(__file__).resolve().parent / "fake_bd.py"
SYSTEM_PYTHON = Path("/usr/bin/python3")


class Workspace:
    """A fake `bd` on PATH and the file it keeps its issues in."""

    def __init__(self, base_directory: Path) -> None:
        self.fake_bin = base_directory / "fake-bin"
        self.fake_bin.mkdir()
        fake_bd = self.fake_bin / "bd"
        shutil.copy(FAKE_BD, fake_bd)
        fake_bd.chmod(fake_bd.stat().st_mode | stat.S_IXUSR)
        self.state_file = base_directory / "bd-state.json"
        self.worktree = base_directory / "worktree"
        self.worktree.mkdir()

    def environment(self) -> dict[str, str]:
        environment = dict(os.environ)
        environment["PATH"] = str(self.fake_bin) + os.pathsep + environment["PATH"]
        environment["FAKE_BD_STATE"] = str(self.state_file)
        return environment

    def seat(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SEAT_COMMAND), *arguments],
            capture_output=True,
            text=True,
            cwd=self.worktree,
            env=self.environment(),
            timeout=60,
            check=False,
        )

    def wake(self, seat_key: str, session: str) -> subprocess.CompletedProcess[str]:
        return self.seat("wake", seat_key, "--session", session)

    def state(self) -> dict[str, dict[str, object]]:
        state: dict[str, dict[str, object]] = json.loads(self.state_file.read_text())
        return state

    def issue(self, seat_key: str) -> dict[str, object]:
        issue = self.state()["issues"][f"goodall-seat-{seat_key}"]
        assert isinstance(issue, dict)
        return issue

    def comment_texts(self, seat_key: str) -> list[str]:
        comments = self.state()["comments"][f"goodall-seat-{seat_key}"]
        assert isinstance(comments, list)
        return [comment["text"] for comment in comments]

    def add_comment(self, seat_key: str, text: str) -> None:
        state = self.state()
        comments = state["comments"][f"goodall-seat-{seat_key}"]
        assert isinstance(comments, list)
        comments.append({"text": text, "created_at": f"2026-12-03T11:00:{len(comments):02d}Z"})
        self.state_file.write_text(json.dumps(state))

    def add_issue(self, issue: dict[str, object]) -> None:
        state = self.state()
        state["issues"][str(issue["id"])] = issue
        self.state_file.write_text(json.dumps(state))

    def make_bd_fail(self) -> None:
        (self.state_file.parent / "bd-fails").write_text("")

    def make_the_next_show_fail_with_not_found(self) -> None:
        (self.state_file.parent / "bd-show-fails-once").write_text("")

    def make_the_push_fail(self) -> None:
        (self.state_file.parent / "bd-push-fails").write_text("")

    def push_count(self) -> int:
        return len(self.state().get("pushes", {}))

    def handoff(self, seat_key: str, session: str, note: str) -> subprocess.CompletedProcess[str]:
        note_file = self.worktree / "handoff-note.md"
        note_file.write_text(note)
        return self.seat("handoff", seat_key, "--session", session, "--note-file", str(note_file))

    def is_held(self, seat_key: str) -> bool:
        metadata = self.issue(seat_key).get("metadata") or {}
        assert isinstance(metadata, dict)
        return "held_session" in metadata


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


# --- Waking ---------------------------------------------------------------------


def test_waking_a_seat_prints_its_charter(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    assert result.returncode == 0, result.stderr
    assert "# The capture seat" in result.stdout
    assert "## Leaves to others" in result.stdout


def test_a_lookup_that_fails_once_with_not_found_does_not_stop_a_wake_of_a_seat_that_exists(
    workspace: Workspace,
) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("release", "capture")
    workspace.make_the_next_show_fail_with_not_found()

    result = workspace.wake("capture", "session-two")

    assert result.returncode == 0, result.stderr
    assert workspace.is_held("capture")


def test_a_lookup_that_fails_for_another_reason_says_why(workspace: Workspace) -> None:
    workspace.make_bd_fail()

    result = workspace.wake("capture", "session-one")

    assert result.returncode == 1
    assert "failed to open database" in result.stderr


def test_waking_marks_the_seat_as_held_by_that_agent_session(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    metadata = workspace.issue("capture")["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["held_session"] == "session-one"
    assert metadata["held_worktree"] == str(workspace.worktree.resolve())
    assert metadata["held_since"].endswith("Z")


def test_the_first_wake_makes_the_seats_issue_and_keeps_it_out_of_ready_work(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    issue = workspace.issue("capture")
    assert issue["status"] == "deferred"
    assert issue["labels"] == ["seat"]


def test_a_seat_that_is_held_refuses_a_second_agent_session(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.wake("capture", "session-two")

    assert result.returncode == 1
    assert "session-one" in result.stderr
    assert "seat.py release capture" in result.stderr
    metadata = workspace.issue("capture")["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["held_session"] == "session-one"


def test_the_agent_session_that_holds_a_seat_may_wake_it_again(workspace: Workspace) -> None:
    """After a compaction the same agent session needs its charter back."""
    workspace.wake("capture", "session-one")

    result = workspace.wake("capture", "session-one")

    assert result.returncode == 0, result.stderr
    assert "# The capture seat" in result.stdout


def test_two_seats_can_be_held_at_once(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.wake("analysis", "session-two")

    assert result.returncode == 0, result.stderr


def test_an_unknown_seat_is_a_usage_error_that_lists_the_seats(workspace: Workspace) -> None:
    result = workspace.wake("reviewer", "session-one")

    assert result.returncode == 2
    assert "capture" in result.stderr
    assert "setup-and-surfaces" in result.stderr


def test_a_seat_with_no_handoff_note_says_so(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    assert "No handoff note yet" in result.stdout


def test_waking_shows_only_the_latest_handoff_note(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("release", "capture")
    workspace.add_comment("capture", "The receiver test is half written.")
    workspace.add_comment("capture", "Telemetry receipts are done; next is the Antigravity hook.")

    result = workspace.wake("capture", "session-two")

    assert "next is the Antigravity hook" in result.stdout
    assert "half written" not in result.stdout


def test_a_note_the_factory_wrote_is_shown_on_waking_with_the_warning_that_the_session_left_none(
    workspace: Workspace,
) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("release", "capture")
    workspace.add_comment(
        "capture",
        "[seat] factory-note session=session-one at=2026-12-09T10:00:00Z how=ended\n"
        "This note was written by the factory.\nBranch: factory/goodall-aaa",
    )

    result = workspace.wake("capture", "session-two")

    assert "written by the factory" in result.stdout
    assert "Branch: factory/goodall-aaa" in result.stdout
    assert "ended without a handoff note" in result.stdout


def test_waking_lists_the_seats_issues_in_progress(workspace: Workspace) -> None:
    workspace.wake("analysis", "session-zero")
    workspace.add_issue(
        {
            "id": "goodall-fs9.30",
            "title": "Copy Antigravity transcripts",
            "status": "in_progress",
            "assignee": "capture",
        }
    )
    workspace.add_issue(
        {"id": "goodall-acp.9", "title": "Label tool results", "status": "in_progress", "assignee": "analysis"}
    )

    result = workspace.wake("capture", "session-one")

    assert "goodall-fs9.30" in result.stdout
    assert "Copy Antigravity transcripts" in result.stdout
    assert "goodall-acp.9" not in result.stdout


def test_waking_lists_the_issues_queued_for_the_seat_by_label(workspace: Workspace) -> None:
    workspace.wake("analysis", "session-zero")
    workspace.add_issue(
        {
            "id": "goodall-yjt.12",
            "title": "Queued for foundations",
            "status": "open",
            "labels": ["seat:foundations"],
        }
    )
    workspace.add_issue(
        {"id": "goodall-ep1", "title": "Queued for capture", "status": "open", "labels": ["seat:capture"]}
    )
    workspace.add_issue(
        {"id": "goodall-x.1", "title": "Closed one", "status": "closed", "labels": ["seat:foundations"]}
    )

    result = workspace.wake("foundations", "session-one")

    queue = result.stdout.split("## Your queue")[1].split("\n## ")[0]
    assert "goodall-yjt.12" in queue
    assert "Queued for foundations" in queue
    assert "goodall-ep1" not in queue
    assert "goodall-x.1" not in queue


def test_waking_says_the_queue_is_empty_when_nothing_is_labeled_for_the_seat(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    queue = result.stdout.split("## Your queue")[1].split("\n## ")[0]
    assert "None." in queue


def test_waking_gives_one_line_about_each_other_seat(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    other_seats = result.stdout.split("## The other seats")[1].split("\n## ")[0]
    assert "analysis" in other_seats
    assert "foundations" in other_seats
    assert "setup-and-surfaces" in other_seats
    assert "- capture" not in other_seats


def test_waking_states_how_work_is_credited(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    assert "bd update <issue id> -a capture -s in_progress" in result.stdout
    assert "Seat: <your name> (capture)" in result.stdout


# --- Names ----------------------------------------------------------------------


def test_a_seat_with_no_name_is_asked_to_choose_one_first(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    assert "seat.py name capture" in result.stdout


def test_a_seat_keeps_the_name_it_chose(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    named = workspace.seat("name", "capture", "Lark")
    result = workspace.wake("capture", "session-one")

    assert named.returncode == 0, named.stderr
    assert workspace.issue("capture")["title"] == "Lark"
    assert "Seat: Lark (capture)" in result.stdout
    assert "seat.py name capture" not in result.stdout


def test_two_seats_cannot_share_a_name(workspace: Workspace) -> None:
    workspace.seat("name", "capture", "Lark")

    result = workspace.seat("name", "analysis", "lark")

    assert result.returncode == 1
    assert "capture" in result.stderr
    assert workspace.issue("analysis")["title"] != "lark"


@pytest.mark.parametrize("name", ["", "Lark (the first)", "Lark\nSeat: other"])
def test_a_name_that_would_break_the_commit_trailer_is_refused(workspace: Workspace, name: str) -> None:
    result = workspace.seat("name", "capture", name)

    assert result.returncode == 1
    assert "one line" in result.stderr


# --- Releasing ------------------------------------------------------------------


def test_releasing_a_seat_frees_it_and_records_that_no_note_was_left(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    released = workspace.seat("release", "capture")
    result = workspace.wake("capture", "session-two")

    assert released.returncode == 0, released.stderr
    assert result.returncode == 0, result.stderr
    assert "session-one" in workspace.comment_texts("capture")[-1]
    assert "ended without a handoff note" in result.stdout


def test_a_note_written_after_a_release_is_shown_without_the_old_warning(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("release", "capture")
    workspace.add_comment("capture", "All merged. Nothing is in flight.")

    result = workspace.wake("capture", "session-two")

    assert "Nothing is in flight" in result.stdout
    assert "ended without a handoff note" not in result.stdout


def test_releasing_a_seat_nobody_holds_says_so(workspace: Workspace) -> None:
    result = workspace.seat("release", "capture")

    assert result.returncode == 0
    assert "not held" in result.stdout


# --- Handing off ----------------------------------------------------------------


def test_waking_says_how_to_hand_off_with_this_sessions_id(workspace: Workspace) -> None:
    result = workspace.wake("capture", "session-one")

    assert "seat.py handoff capture --session session-one --note-file" in result.stdout


def test_a_handoff_keeps_the_note_and_frees_the_seat(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.handoff("capture", "session-one", "Receipts are merged.\n\nNext: the Antigravity hook.\n")

    assert result.returncode == 0, result.stderr
    assert workspace.comment_texts("capture") == ["Receipts are merged.\n\nNext: the Antigravity hook.\n"]
    assert not workspace.is_held("capture")


def test_the_next_holder_wakes_to_the_note_that_was_handed_off(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.handoff("capture", "session-one", "Next: the Antigravity hook.")

    result = workspace.wake("capture", "session-two")

    assert result.returncode == 0, result.stderr
    assert "Next: the Antigravity hook." in result.stdout
    assert "ended without a handoff note" not in result.stdout


def test_a_handoff_pushes_the_beads_database(workspace: Workspace) -> None:
    """The note is the only copy of where the work stands, so it is backed up at once."""
    workspace.wake("capture", "session-one")

    workspace.handoff("capture", "session-one", "Next: the Antigravity hook.")

    assert workspace.push_count() == 1


def test_a_handoff_whose_push_fails_still_happens_and_says_to_push(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.make_the_push_fail()

    result = workspace.handoff("capture", "session-one", "Next: the Antigravity hook.")

    assert result.returncode == 0
    assert not workspace.is_held("capture")
    assert "bd dolt push" in result.stderr


def test_only_the_agent_session_that_holds_a_seat_can_hand_it_off(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.handoff("capture", "session-two", "I was never here.")

    assert result.returncode == 1
    assert "does not hold" in result.stderr
    assert workspace.comment_texts("capture") == []
    assert workspace.is_held("capture")


@pytest.mark.parametrize("note", ["", "  \n\n"])
def test_an_empty_handoff_note_is_refused(workspace: Workspace, note: str) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.handoff("capture", "session-one", note)

    assert result.returncode == 1
    assert "empty" in result.stderr
    assert workspace.is_held("capture")


def test_a_handoff_note_file_that_is_missing_is_refused(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.seat("handoff", "capture", "--session", "session-one", "--note-file", "no-such-file.md")

    assert result.returncode == 1
    assert "no-such-file.md" in result.stderr
    assert workspace.is_held("capture")


# --- An agent session that ends without handing off ---------------------------


def test_a_session_that_ends_holding_a_seat_frees_it_and_records_that_no_note_was_left(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    ended = workspace.seat("session-end", "--session", "session-one")
    result = workspace.wake("capture", "session-two")

    assert ended.returncode == 0, ended.stderr
    assert result.returncode == 0, result.stderr
    assert "ended without a handoff note" in result.stdout


def test_a_session_that_ends_after_handing_off_changes_nothing(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.handoff("capture", "session-one", "Next: the Antigravity hook.")

    ended = workspace.seat("session-end", "--session", "session-one")

    assert ended.returncode == 0, ended.stderr
    assert workspace.comment_texts("capture") == ["Next: the Antigravity hook."]


def test_a_session_that_ends_holding_no_seat_changes_nothing(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    ended = workspace.seat("session-end", "--session", "session-two")

    assert ended.returncode == 0, ended.stderr
    assert workspace.is_held("capture")
    assert workspace.comment_texts("capture") == []


def test_a_session_that_comes_back_after_ending_gets_its_seat_again(workspace: Workspace) -> None:
    """Claude Code ends a session when its window closes, and the same session can be resumed later."""
    workspace.wake("capture", "session-one")
    workspace.seat("session-end", "--session", "session-one")

    result = workspace.seat("session-start", "--session", "session-one")

    assert result.returncode == 0, result.stderr
    assert "# The capture seat" in result.stdout
    assert "This agent session held the seat before" in result.stdout
    assert workspace.is_held("capture")


def test_a_session_that_comes_back_to_a_seat_someone_else_now_holds_is_shown_the_roster(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("session-end", "--session", "session-one")
    workspace.wake("capture", "session-two")

    result = workspace.seat("session-start", "--session", "session-one")

    assert result.returncode == 0, result.stderr
    assert "# The capture seat" not in result.stdout
    assert "This session is consulting" in result.stdout


def test_a_session_started_without_a_seat_key_is_told_it_is_consulting_and_what_that_allows(
    workspace: Workspace,
) -> None:
    """ADR 0042: no GOODALL_SEAT means consulting, so the text does not tell it to take a seat (goodall-al93)."""
    result = workspace.seat("session-start", "--session", "session-one")

    assert result.returncode == 0, result.stderr
    assert "This session is consulting (ADR 0040)" in result.stdout
    assert "makes no commits" in result.stdout
    assert "**Consulting session:**" in result.stdout
    assert "`seat:<key>`" in result.stdout
    assert "`filed-by-consulting`" in result.stdout
    assert "seat.py read <key>" in result.stdout
    assert "`factory.py` or `seat.py` for the owner" in result.stdout
    assert "Take a seat only when" not in result.stdout


def test_the_consulting_text_says_how_the_owner_opens_an_implementing_session(workspace: Workspace) -> None:
    result = workspace.seat("session-start", "--session", "session-one")

    assert "GOODALL_SEAT=<key>" in result.stdout
    assert "seat.py wake <key> --session session-one" in result.stdout
    assert "the owner" in result.stdout


def test_a_session_does_not_get_back_a_seat_the_owner_released_by_hand(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("release", "capture")

    result = workspace.seat("session-start", "--session", "session-one")

    assert "# The capture seat" not in result.stdout


# --- Reading a seat without holding it ------------------------------------------


def test_reading_a_free_seat_leaves_it_free_and_its_record_unchanged(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.handoff("capture", "session-one", "Note.\n")
    before = workspace.state()

    result = workspace.seat("read", "capture")

    assert result.returncode == 0, result.stderr
    assert "## Your charter" in result.stdout
    assert "Note." in result.stdout
    assert workspace.state() == before
    roster_line = next(line for line in workspace.seat("roster").stdout.splitlines() if line.startswith("- capture"))
    assert "free" in roster_line


def test_reading_says_it_is_read_only_and_leaves_out_the_holders_instructions(workspace: Workspace) -> None:
    workspace.wake("analysis", "session-one")

    result = workspace.seat("read", "capture")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0].startswith("This is a read-only view")
    assert "You hold the" not in result.stdout
    assert "Seat:" not in result.stdout
    assert "--note-file" not in result.stdout
    assert "## Working from this seat" not in result.stdout


def test_reading_a_seat_nobody_has_woken_does_not_make_its_issue(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    before = workspace.state()["issues"].keys()

    result = workspace.seat("read", "analysis")

    assert result.returncode == 0, result.stderr
    assert workspace.state()["issues"].keys() == before


def test_reading_a_held_seat_does_not_change_its_holder(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    before = workspace.state()

    result = workspace.seat("read", "capture")

    assert result.returncode == 0, result.stderr
    assert workspace.state() == before
    assert workspace.wake("capture", "session-two").returncode == 1


def test_reading_an_unknown_seat_is_a_usage_error_that_lists_the_seats(workspace: Workspace) -> None:
    result = workspace.seat("read", "reviewer")

    assert result.returncode == 2
    assert "setup-and-surfaces" in result.stderr


# --- The roster -----------------------------------------------------------------


def test_the_roster_lists_every_seat_with_who_holds_it(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")
    workspace.seat("name", "capture", "Lark")

    result = workspace.seat("roster")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    capture_line = next(line for line in lines if line.startswith("- capture"))
    analysis_line = next(line for line in lines if line.startswith("- analysis"))
    assert "Lark" in capture_line
    assert "held" in capture_line
    assert "free" in analysis_line
    assert "not yet named" in analysis_line


def test_the_roster_has_a_seat_for_every_charter_and_no_other(workspace: Workspace) -> None:
    """The seat command lists the seats itself, so a new charter needs its key added there."""
    charter_keys = sorted(path.stem for path in (REPOSITORY_ROOT / "docs" / "seats").glob("*.md"))

    result = workspace.seat("roster")

    assert result.returncode == 0, result.stderr
    roster_keys = sorted(line[2:].split(" ")[0] for line in result.stdout.splitlines() if line.startswith("- "))
    assert roster_keys == charter_keys


# --- The start of an agent session ---------------------------------------------


def test_a_session_that_names_no_seat_gets_the_roster_and_is_told_to_take_one(workspace: Workspace) -> None:
    result = workspace.seat("session-start", "--session", "session-one")

    assert result.returncode == 0, result.stderr
    assert "- capture" in result.stdout
    assert "seat.py wake <key> --session session-one" in result.stdout
    assert "# The capture seat" not in result.stdout


def test_a_session_launched_as_a_seat_wakes_it(workspace: Workspace) -> None:
    result = workspace.seat("session-start", "--session", "session-one", "--seat", "capture")

    assert result.returncode == 0, result.stderr
    assert "# The capture seat" in result.stdout


def test_a_session_that_already_holds_a_seat_gets_it_back(workspace: Workspace) -> None:
    """Claude Code starts a session again after a compaction or a resume."""
    workspace.wake("analysis", "session-one")

    result = workspace.seat("session-start", "--session", "session-one")

    assert result.returncode == 0, result.stderr
    assert "# The analysis seat" in result.stdout


# --- The Python it runs under -----------------------------------------------------


@pytest.mark.skipif(not SYSTEM_PYTHON.exists(), reason="this machine has no /usr/bin/python3")
def test_the_seat_command_runs_under_the_macs_own_python(workspace: Workspace) -> None:
    """A hook runs `python3` as it finds it, and on a Mac that can be Python 3.9.

    The command once imported a name that only newer Pythons have, and every
    session start failed where the old one came first on PATH.
    """
    result = subprocess.run(
        [str(SYSTEM_PYTHON), str(SEAT_COMMAND), "session-start", "--session", "session-one", "--seat", "capture"],
        capture_output=True,
        text=True,
        cwd=workspace.worktree,
        env=workspace.environment(),
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "# The capture seat" in result.stdout


# --- When Beads cannot answer ---------------------------------------------------


def test_a_beads_failure_is_an_error_that_says_what_to_do(workspace: Workspace) -> None:
    workspace.make_bd_fail()

    result = workspace.wake("capture", "session-one")

    assert result.returncode == 1
    assert "bd doctor" in result.stderr


# --- A handoff says what is left uncommitted and unpushed ---------------------------


class GitWorkspace(Workspace):
    """A workspace whose worktree is a real git checkout, with an `origin` its branch is pushed to."""

    def __init__(self, base_directory: Path) -> None:
        super().__init__(base_directory)
        origin = base_directory / "origin.git"
        self.git("init", "--quiet", "--bare", "--initial-branch=main", str(origin))
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Test Person")
        self.git("config", "user.email", "test@example.test")
        self.git("config", "commit.gpgsign", "false")
        (self.worktree / "README.md").write_text("A repository for a test.\n")
        self.git("add", "README.md")
        self.git("commit", "--quiet", "--no-verify", "-m", "The first commit")
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "--quiet", "-u", "origin", "main")
        self.git("switch", "--quiet", "-c", "work-branch")
        self.git("push", "--quiet", "-u", "origin", "work-branch")
        # The note is written outside the checkout, as the handoff skill says, so it is not a loose end itself.
        self.notes = base_directory / "notes"
        self.notes.mkdir()

    def git(self, *arguments: str, folder: Path | None = None) -> None:
        subprocess.run(["git", *arguments], cwd=folder or self.worktree, check=True, capture_output=True)

    def commit(self, file_name: str, folder: Path | None = None) -> None:
        folder = folder or self.worktree
        (folder / file_name).write_text("Some work.\n")
        self.git("add", file_name, folder=folder)
        self.git("commit", "--quiet", "--no-verify", "-m", f"Add {file_name}", folder=folder)

    def handoff(self, seat_key: str, session: str, note: str, *options: str) -> subprocess.CompletedProcess[str]:
        note_file = self.notes / "handoff-note.md"
        note_file.write_text(note)
        return self.seat("handoff", seat_key, "--session", session, "--note-file", str(note_file), *options)


@pytest.fixture
def git_workspace(tmp_path: Path) -> GitWorkspace:
    return GitWorkspace(tmp_path)


def test_a_handoff_with_everything_committed_and_pushed_goes_ahead(git_workspace: GitWorkspace) -> None:
    git_workspace.wake("capture", "session-one")
    git_workspace.commit("receipts.py")
    git_workspace.git("push", "--quiet")

    result = git_workspace.handoff("capture", "session-one", "Receipts are pushed.")

    assert result.returncode == 0, result.stderr
    assert git_workspace.comment_texts("capture") == ["Receipts are pushed."]


def test_a_handoff_is_refused_while_changes_are_uncommitted(git_workspace: GitWorkspace) -> None:
    git_workspace.wake("capture", "session-one")
    (git_workspace.worktree / "receipts.py").write_text("Half a fix.\n")

    result = git_workspace.handoff("capture", "session-one", "Receipts are done.")

    assert result.returncode == 1
    assert f"{git_workspace.worktree.resolve()}: 1 file changed and not committed" in result.stderr
    assert "--loose-ends-noted" in result.stderr
    assert git_workspace.is_held("capture")
    assert git_workspace.comment_texts("capture") == []


def test_a_handoff_is_refused_while_commits_are_not_pushed(git_workspace: GitWorkspace) -> None:
    git_workspace.wake("capture", "session-one")
    git_workspace.commit("receipts.py")
    git_workspace.commit("more-receipts.py")

    result = git_workspace.handoff("capture", "session-one", "Receipts are done.")

    assert result.returncode == 1
    assert "2 commits on work-branch not pushed" in result.stderr
    assert git_workspace.is_held("capture")


def test_a_branch_that_was_never_pushed_counts_as_not_pushed(git_workspace: GitWorkspace) -> None:
    git_workspace.wake("capture", "session-one")
    git_workspace.git("switch", "--quiet", "-c", "never-pushed")
    git_workspace.commit("receipts.py")

    result = git_workspace.handoff("capture", "session-one", "Receipts are done.")

    assert result.returncode == 1
    assert "1 commit on never-pushed not pushed" in result.stderr


def test_the_worktree_of_an_issue_the_seat_has_in_progress_is_looked_at_too(git_workspace: GitWorkspace) -> None:
    """A factory session works in one worktree for each issue, beside the one it woke in."""
    git_workspace.wake("capture", "session-one")
    issue_worktree = git_workspace.worktree / ".claude" / "worktrees" / "factory-goodall-aaa.43"
    git_workspace.git("worktree", "add", "--quiet", "-b", "factory/goodall-aaa.43", str(issue_worktree), "main")
    other_seats_worktree = git_workspace.worktree / ".claude" / "worktrees" / "factory-goodall-bbb"
    git_workspace.git("worktree", "add", "--quiet", "-b", "factory/goodall-bbb", str(other_seats_worktree), "main")
    git_workspace.add_issue(
        {"id": "goodall-aaa.43", "title": "Parse the list", "status": "in_progress", "assignee": "capture"}
    )
    git_workspace.add_issue(
        {"id": "goodall-bbb", "title": "Another seat's", "status": "in_progress", "assignee": "foundations"}
    )
    (issue_worktree / "parser.py").write_text("A whole fix.\n")
    (other_seats_worktree / "theirs.py").write_text("Not this seat's.\n")
    # The worktrees live inside the checkout the seat woke in, so git shows their folder there as untracked.
    (git_workspace.worktree / ".gitignore").write_text(".claude/\n.gitignore\n")

    result = git_workspace.handoff("capture", "session-one", "The list is parsed.")

    assert result.returncode == 1
    assert f"{issue_worktree.resolve()}: 1 file changed and not committed" in result.stderr
    assert "factory-goodall-bbb" not in result.stderr


def test_loose_ends_the_note_covers_are_kept_with_the_note(git_workspace: GitWorkspace) -> None:
    """Whoever holds the seat next reads what git said, beside what the session said."""
    git_workspace.wake("capture", "session-one")
    (git_workspace.worktree / "receipts.py").write_text("Half a fix.\n")

    result = git_workspace.handoff(
        "capture", "session-one", "Receipts are half done: receipts.py is not committed.", "--loose-ends-noted"
    )

    assert result.returncode == 0, result.stderr
    assert not git_workspace.is_held("capture")
    (note,) = git_workspace.comment_texts("capture")
    assert note.startswith("Receipts are half done: receipts.py is not committed.")
    assert f"{git_workspace.worktree.resolve()}: 1 file changed and not committed" in note


def test_a_seat_woken_outside_any_git_checkout_hands_off_as_before(workspace: Workspace) -> None:
    workspace.wake("capture", "session-one")

    result = workspace.handoff("capture", "session-one", "Nothing to commit here.")

    assert result.returncode == 0, result.stderr

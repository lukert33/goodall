"""Tests for `tools/seat_trailer.py` and the git hook that runs it: every
AI-authored commit names the seat that made it (ADR 0032).

These are outside-in tests. The first group runs the check on one commit
message, the way the commit-message hook does. The second makes real commits
in a throwaway repository with the real hook switched on. The third runs the
check over a range of commits, the way the pull request check does. Git is
real, because what git hands a hook and reports for a range is what is being
checked.

The check is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

# This file sits in tests/repository/, with the other tests of repository
# tooling (ADR 0033), so the repository root is three levels up.
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
TRAILER_CHECK = REPOSITORY_ROOT / "tools" / "seat_trailer.py"
HOOKS_DIRECTORY = REPOSITORY_ROOT / ".beads" / "hooks"

AI_TRAILER = "Co-Authored-By: Some Model <noreply@example.test>"

# Seats began on 2026-12-04. A commit authored before that needs no trailer.
BEFORE_SEATS = "2026-12-01T12:00:00+00:00"
AFTER_SEATS = "2027-01-15T12:00:00+00:00"


def check_message(tmp_path: Path, message: str) -> subprocess.CompletedProcess[str]:
    message_file = tmp_path / "COMMIT_EDITMSG"
    message_file.write_text(message)
    return subprocess.run(
        [sys.executable, str(TRAILER_CHECK), "check-message", str(message_file)],
        capture_output=True,
        text=True,
        check=False,
    )


# --- One commit message ---------------------------------------------------------


def test_an_ai_commit_that_names_its_seat_is_accepted(tmp_path: Path) -> None:
    result = check_message(tmp_path, f"Copy Antigravity transcripts\n\nSeat: Lark (capture)\n{AI_TRAILER}\n")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_the_coordinators_commit_is_accepted_though_coordinator_is_not_a_seat(tmp_path: Path) -> None:
    result = check_message(
        tmp_path, f"Resolve the conflict in the branch\n\nSeat: Coordinator (coordinator)\n{AI_TRAILER}\n"
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_a_refusal_for_a_missing_seat_names_the_coordinator_key_too(tmp_path: Path) -> None:
    result = check_message(tmp_path, f"Fix a typo\n\nSeat: Lark (nonesuch)\n{AI_TRAILER}\n")

    assert result.returncode == 1
    assert "coordinator" in result.stderr


def test_an_ai_commit_with_no_seat_is_refused_and_told_what_to_add(tmp_path: Path) -> None:
    result = check_message(tmp_path, f"Copy Antigravity transcripts\n\n{AI_TRAILER}\n")

    assert result.returncode == 1
    assert "Seat: <your name> (<key>)" in result.stderr
    assert "capture" in result.stderr
    assert "seat.py roster" in result.stderr


def test_a_refusal_for_no_seat_tells_a_consulting_session_to_file_an_issue_instead(tmp_path: Path) -> None:
    result = check_message(tmp_path, f"Copy Antigravity transcripts\n\n{AI_TRAILER}\n")

    assert result.returncode == 1
    assert "consulting session" in result.stderr
    assert "bd create" in result.stderr
    assert "filed-by-consulting" in result.stderr
    assert "seat:<key>" in result.stderr


def test_a_refusal_for_a_seat_that_does_not_exist_does_not_mention_consulting(tmp_path: Path) -> None:
    result = check_message(tmp_path, f"Tidy\n\nSeat: Lark (reviewer)\n{AI_TRAILER}\n")

    assert result.returncode == 1
    assert "consulting" not in result.stderr


def test_a_seat_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    result = check_message(tmp_path, f"Tidy\n\nSeat: Lark (reviewer)\n{AI_TRAILER}\n")

    assert result.returncode == 1
    assert "reviewer" in result.stderr


@pytest.mark.parametrize("trailer", ["Seat: capture", "Seat: (capture)", "Seat: Lark capture"])
def test_a_trailer_without_both_a_name_and_a_key_is_refused(tmp_path: Path, trailer: str) -> None:
    result = check_message(tmp_path, f"Tidy\n\n{trailer}\n{AI_TRAILER}\n")

    assert result.returncode == 1


def test_the_owners_own_commit_needs_no_seat(tmp_path: Path) -> None:
    result = check_message(tmp_path, "Sharpen the brief\n")

    assert result.returncode == 0, result.stderr


def test_a_seat_named_only_in_a_comment_line_does_not_count(tmp_path: Path) -> None:
    """Git drops lines that start with # when the message came from an editor."""
    result = check_message(tmp_path, f"Tidy\n\n# Seat: Lark (capture)\n{AI_TRAILER}\n")

    assert result.returncode == 1


def test_a_message_file_that_cannot_be_read_does_not_stop_the_commit(tmp_path: Path) -> None:
    """A broken check must not stop all work; the pull request check still runs."""
    result = subprocess.run(
        [sys.executable, str(TRAILER_CHECK), "check-message", str(tmp_path / "no-such-file")],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "could not be read" in result.stderr


# --- Real commits ---------------------------------------------------------------


class Repository:
    """A throwaway git repository on a work branch cut from `main`."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Test Person")
        self.git("config", "user.email", "test@example.test")
        self.commit("first commit", BEFORE_SEATS)
        self.git("switch", "--quiet", "-c", "work-branch")

    def git(self, *arguments: str, date: str = "") -> subprocess.CompletedProcess[str]:
        environment = dict(os.environ)
        if date:
            environment["GIT_AUTHOR_DATE"] = date
            environment["GIT_COMMITTER_DATE"] = date
        return subprocess.run(
            ["git", *arguments], cwd=self.directory, capture_output=True, text=True, env=environment, check=False
        )

    def commit(self, message: str, date: str) -> subprocess.CompletedProcess[str]:
        return self.git("commit", "--quiet", "--allow-empty", "-m", message, date=date)

    def switch_on_the_hooks(self) -> None:
        self.git("config", "core.hooksPath", str(HOOKS_DIRECTORY))

    def commit_count(self) -> int:
        return int(self.git("rev-list", "--count", "HEAD").stdout.strip())

    def check_range(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(TRAILER_CHECK), "check-range", "main", "work-branch"],
            cwd=self.directory,
            capture_output=True,
            text=True,
            check=False,
        )


def environment_without_bd() -> dict[str, str]:
    """Beads's own hooks live in the same directory and do nothing when `bd` is not found."""
    environment = dict(os.environ)
    environment["PATH"] = "/usr/bin:/bin"
    return environment


def commit_through_the_hook(repository: Repository, message: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "commit", "--quiet", "--allow-empty", "-m", message],
        cwd=repository.directory,
        capture_output=True,
        text=True,
        env=environment_without_bd(),
        check=False,
    )


def test_git_refuses_an_ai_commit_with_no_seat(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.switch_on_the_hooks()
    commits_before = repository.commit_count()

    result = commit_through_the_hook(repository, f"Tidy\n\n{AI_TRAILER}")

    assert result.returncode != 0
    assert "Seat: <your name> (<key>)" in result.stderr
    assert repository.commit_count() == commits_before


def test_git_accepts_an_ai_commit_that_names_its_seat(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.switch_on_the_hooks()
    commits_before = repository.commit_count()

    result = commit_through_the_hook(repository, f"Tidy\n\nSeat: Lark (capture)\n{AI_TRAILER}")

    assert result.returncode == 0, result.stderr
    assert repository.commit_count() == commits_before + 1


# --- A range of commits ---------------------------------------------------------


def test_a_pull_request_with_an_unseated_ai_commit_fails_and_names_it(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit(f"Tidy the hooks\n\n{AI_TRAILER}", AFTER_SEATS)
    commit_id = repository.git("rev-parse", "HEAD").stdout.strip()

    result = repository.check_range()

    assert result.returncode == 1
    assert commit_id[:12] in result.stderr
    assert "Tidy the hooks" in result.stderr
    assert "git rebase" in result.stderr


def test_a_pull_request_whose_ai_commits_all_name_a_seat_passes(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit(f"Tidy the hooks\n\nSeat: Lark (capture)\n{AI_TRAILER}", AFTER_SEATS)
    repository.commit("The owner's own commit", AFTER_SEATS)

    result = repository.check_range()

    assert result.returncode == 0, result.stderr


def test_an_ai_commit_from_before_seats_began_passes(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit(f"An older change\n\n{AI_TRAILER}", BEFORE_SEATS)

    result = repository.check_range()

    assert result.returncode == 0, result.stderr


def test_commits_already_on_the_base_branch_are_not_judged(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.git("switch", "--quiet", "main")
    repository.commit(f"Merged before the check existed\n\n{AI_TRAILER}", AFTER_SEATS)
    repository.git("switch", "--quiet", "work-branch")
    repository.git("merge", "--quiet", "--no-edit", "main", date=AFTER_SEATS)

    result = repository.check_range()

    assert result.returncode == 0, result.stderr


def test_a_range_git_cannot_read_is_an_error_that_says_what_to_do(tmp_path: Path) -> None:
    repository = Repository(tmp_path)

    result = subprocess.run(
        [sys.executable, str(TRAILER_CHECK), "check-range", "no-such-branch", "work-branch"],
        cwd=repository.directory,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "fetch-depth: 0" in result.stderr

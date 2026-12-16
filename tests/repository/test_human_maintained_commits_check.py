"""Tests for `.github/scripts/human_maintained_commits.py`, the pull request
check that fails when an AI-authored commit changes
`docs/strategy-briefs/human-maintained/`.

These are outside-in tests: each one builds a real git repository with a
`main` branch and a work branch, then runs the script as a separate process
with the two ends of the range, the way the workflow does. Git is real,
because which commits git reports for a path is what is being checked.

The script is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import subprocess
import sys
from pathlib import Path

CHECK_SCRIPT = Path(__file__).resolve().parent.parent.parent / ".github" / "scripts" / "human_maintained_commits.py"

BRIEF = "docs/strategy-briefs/human-maintained/mvp-interfaces.md"
AI_TRAILER = "Co-Authored-By: Some Model <noreply@example.test>"


class Repository:
    """A throwaway git repository on a work branch cut from `main`."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Test Person")
        self.git("config", "user.email", "test@example.test")
        self.commit_file(BRIEF, "first version\n", "Add the brief")
        self.git("switch", "--quiet", "-c", "work-branch")

    def git(self, *arguments: str) -> str:
        completed = subprocess.run(["git", *arguments], cwd=self.directory, check=True, capture_output=True, text=True)
        return completed.stdout.strip()

    def commit_file(self, relative_path: str, content: str, message: str) -> str:
        """Write a file, commit it, and return the new commit's id."""
        path = self.directory / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        self.git("add", relative_path)
        self.git("commit", "--quiet", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run_check(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CHECK_SCRIPT), "main", "work-branch"],
            cwd=self.directory,
            capture_output=True,
            text=True,
            check=False,
        )


def test_an_ai_commit_that_changes_a_brief_fails(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    commit_id = repository.commit_file(BRIEF, "rewritten\n", f"Tidy the brief\n\n{AI_TRAILER}")

    result = repository.run_check()

    assert result.returncode == 1
    assert commit_id[:12] in result.stderr
    assert "Tidy the brief" in result.stderr
    assert "Only the owner edits" in result.stderr
    assert "git rebase" in result.stderr


def test_the_owners_own_commit_passes(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit_file(BRIEF, "the owner's new version\n", "Sharpen the brief")

    result = repository.run_check()

    assert result.returncode == 0, result.stderr


def test_an_ai_commit_elsewhere_passes(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit_file("docs/surfaces/setup-page.md", "text\n", f"Describe the setup page\n\n{AI_TRAILER}")

    result = repository.run_check()

    assert result.returncode == 0, result.stderr


def test_the_trailer_is_found_however_it_is_capitalized(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit_file(BRIEF, "rewritten\n", "Tidy\n\nco-authored-by: Some Model <noreply@example.test>")

    result = repository.run_check()

    assert result.returncode == 1


def test_an_ai_commit_that_adds_a_file_to_the_folder_fails(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit_file(
        "docs/strategy-briefs/human-maintained/new-brief.md", "text\n", f"Add a brief\n\n{AI_TRAILER}"
    )

    result = repository.run_check()

    assert result.returncode == 1


def test_commits_already_on_the_base_branch_are_not_judged(tmp_path: Path) -> None:
    """Only the pull request's own commits count; history is left alone."""
    repository = Repository(tmp_path)
    repository.git("switch", "--quiet", "main")
    repository.commit_file(BRIEF, "older agent edit\n", f"An old edit\n\n{AI_TRAILER}")
    repository.git("switch", "--quiet", "work-branch")
    repository.git("merge", "--quiet", "--no-edit", "main")

    result = repository.run_check()

    assert result.returncode == 0, result.stderr


def test_a_range_git_cannot_read_is_an_error_that_says_what_to_do(tmp_path: Path) -> None:
    repository = Repository(tmp_path)

    result = subprocess.run(
        [sys.executable, str(CHECK_SCRIPT), "no-such-branch", "work-branch"],
        cwd=repository.directory,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "fetch-depth: 0" in result.stderr


def test_missing_arguments_is_a_usage_error(tmp_path: Path) -> None:
    result = subprocess.run([sys.executable, str(CHECK_SCRIPT)], capture_output=True, text=True, check=False)

    assert result.returncode == 2
    assert "Usage" in result.stderr


def owner_edits_main(repository: Repository, content: str) -> None:
    """Commit an owner edit of the brief to `main`, then return to the work branch."""
    repository.git("switch", "--quiet", "main")
    repository.commit_file(BRIEF, content, "Owner sharpens the brief")
    repository.git("switch", "--quiet", "work-branch")


def test_a_branch_that_merged_main_twice_after_an_owner_edit_passes(tmp_path: Path) -> None:
    """The first merge brings the owner's edit in, so its copy of the folder
    differs from its first parent but equals its second parent, main's. Once
    main has moved on and been merged again, git lists that first merge."""
    repository = Repository(tmp_path)
    repository.commit_file("docs/surfaces/setup-page.md", "text\n", f"Describe the setup page\n\n{AI_TRAILER}")
    owner_edits_main(repository, "the owner's new version\n")
    repository.git("merge", "--quiet", "-m", f"Merge main\n\n{AI_TRAILER}", "main")
    repository.commit_file("docs/surfaces/other.md", "more\n", f"Describe more\n\n{AI_TRAILER}")
    repository.git("switch", "--quiet", "main")
    repository.commit_file("README.md", "readme\n", "Owner edits the readme")
    repository.git("switch", "--quiet", "work-branch")
    repository.git("merge", "--quiet", "-m", f"Merge main\n\n{AI_TRAILER}", "main")

    result = repository.run_check()

    assert result.returncode == 0, result.stderr


def test_a_brief_edit_made_inside_a_merge_commit_fails(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit_file("docs/surfaces/setup-page.md", "text\n", f"Describe the setup page\n\n{AI_TRAILER}")
    repository.git("switch", "--quiet", "main")
    repository.commit_file("README.md", "readme\n", "Owner edits the readme")
    repository.git("switch", "--quiet", "work-branch")
    repository.git("merge", "--quiet", "--no-commit", "--no-ff", "main")
    (repository.directory / BRIEF).write_text("smuggled in a merge\n")
    repository.git("add", BRIEF)
    repository.git("commit", "--quiet", "-m", f"Merge main\n\n{AI_TRAILER}")
    merge_id = repository.git("rev-parse", "HEAD")

    result = repository.run_check()

    assert result.returncode == 1
    assert merge_id[:12] in result.stderr


def test_a_merge_that_keeps_the_old_text_over_the_owners_edit_fails(tmp_path: Path) -> None:
    """`git merge -s ours` takes main in without taking its edit. The merge's
    copy of the folder equals its first parent's, so no commit is listed, yet
    merging the pull request would put the old text back."""
    repository = Repository(tmp_path)
    repository.commit_file("docs/surfaces/setup-page.md", "text\n", f"Describe the setup page\n\n{AI_TRAILER}")
    owner_edits_main(repository, "the owner's new version\n")
    repository.git("merge", "--quiet", "-s", "ours", "-m", f"Merge main\n\n{AI_TRAILER}", "main")

    result = repository.run_check()

    assert result.returncode == 1
    assert BRIEF in result.stderr


def test_an_owner_edit_made_on_the_branch_in_a_commit_of_their_own_passes(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.commit_file("docs/surfaces/setup-page.md", "text\n", f"Describe the setup page\n\n{AI_TRAILER}")
    repository.commit_file(BRIEF, "the owner's new version\n", "Sharpen the brief")
    owner_edits_main(repository, "another owner edit\n")
    repository.git("merge", "--quiet", "-X", "ours", "-m", "Merge main", "main")

    result = repository.run_check()

    assert result.returncode == 0, result.stderr

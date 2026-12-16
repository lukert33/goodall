"""Tests for `.github/scripts/tag_release.py`, which the release workflow runs
on every push to main to tag a version that has no tag yet.

Each test builds a real git repository with a bare repository as its `origin`,
then runs the script as a separate process, the way the workflow does. Git is
real because whether a tag exists, and what it points at, is what is checked.
These call `subprocess` directly: the script is repository tooling, outside
the `goodall` package's runner gateway.
"""

import subprocess
import sys
from pathlib import Path

TAG_SCRIPT = Path(__file__).resolve().parent.parent.parent / ".github" / "scripts" / "tag_release.py"


class Repository:
    """A git repository on `main` whose `origin` is a bare repository."""

    def __init__(self, root: Path) -> None:
        self.directory = root / "work"
        self.origin = root / "origin.git"
        subprocess.run(["git", "init", "--quiet", "--bare", str(self.origin)], check=True)
        self.directory.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Test Person")
        self.git("config", "user.email", "test@example.test")
        self.git("remote", "add", "origin", str(self.origin))
        self.set_version("0.1.0", "Start the project")

    def git(self, *arguments: str) -> str:
        completed = subprocess.run(["git", *arguments], cwd=self.directory, check=True, capture_output=True, text=True)
        return completed.stdout.strip()

    def set_version(self, version: str, message: str) -> None:
        (self.directory / "pyproject.toml").write_text(f'[project]\nname = "goodall"\nversion = "{version}"\n')
        self.git("add", "pyproject.toml")
        self.git("commit", "--quiet", "-m", message)

    def merge_pull_request(self, title: str) -> None:
        """Make a merge commit whose subject is `title`, as GitHub's merge button does."""
        self.git("switch", "--quiet", "-c", "side")
        self.git("commit", "--quiet", "--allow-empty", "-m", "work")
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "side", "-m", title)
        self.git("branch", "--quiet", "-D", "side")

    def run_script(self, *flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(TAG_SCRIPT), *flags], cwd=self.directory, capture_output=True, text=True, check=False
        )

    def origin_tags(self) -> list[str]:
        completed = subprocess.run(
            ["git", "tag", "--list"], cwd=self.origin, check=True, capture_output=True, text=True
        )
        return completed.stdout.split()


def test_new_version_gets_an_annotated_tag_pushed_to_origin(tmp_path: Path) -> None:
    repository = Repository(tmp_path)

    result = repository.run_script()

    assert result.returncode == 0, result.stderr
    assert repository.origin_tags() == ["v0.1.0"]
    assert repository.git("cat-file", "-t", "v0.1.0") == "tag"
    assert repository.git("rev-parse", "v0.1.0^{commit}") == repository.git("rev-parse", "HEAD")


def test_tag_message_lists_pull_requests_merged_since_the_last_tag(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.merge_pull_request("Merge: before the first release")
    repository.run_script()
    repository.merge_pull_request("Merge: Add a thing")
    repository.set_version("0.2.0", "Raise the version")

    repository.run_script()

    message = repository.git("tag", "--list", "--format=%(contents)", "v0.2.0")
    assert "goodall 0.2.0" in message
    assert "Merge: Add a thing" in message
    assert "before the first release" not in message


def test_existing_tag_is_never_moved(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.run_script()
    tagged_commit = repository.git("rev-parse", "v0.1.0^{commit}")
    repository.merge_pull_request("Merge: later work")

    result = repository.run_script()

    assert result.returncode == 0, result.stderr
    assert repository.git("rev-parse", "v0.1.0^{commit}") == tagged_commit
    assert "already" in result.stdout


def test_tag_that_exists_only_on_origin_is_not_replaced(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    repository.run_script()
    repository.git("tag", "--delete", "v0.1.0")
    repository.merge_pull_request("Merge: later work")

    result = repository.run_script()

    assert result.returncode == 0, result.stderr
    assert repository.origin_tags() == ["v0.1.0"]
    first_commit = repository.git("rev-list", "--max-parents=0", "HEAD")
    assert (
        subprocess.run(
            ["git", "rev-parse", "v0.1.0^{commit}"], cwd=repository.origin, capture_output=True, text=True, check=True
        ).stdout.strip()
        == first_commit
    )


def test_missing_version_fails_with_what_to_do(tmp_path: Path) -> None:
    repository = Repository(tmp_path)
    (repository.directory / "pyproject.toml").write_text("[project]\nname = 'goodall'\n")
    repository.git("commit", "--quiet", "-am", "Break it")

    result = repository.run_script()

    assert result.returncode == 1
    assert "pyproject.toml" in result.stderr
    assert repository.origin_tags() == []


def tagged_at(tmp_path: Path, version: str) -> Repository:
    """A repository whose newest tag is `v<version>`, with HEAD at that version."""
    repository = Repository(tmp_path)
    if version != "0.1.0":
        repository.set_version(version, f"Raise to {version}")
    repository.run_script()
    return repository


def test_patch_step_is_tagged_without_approval(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.set_version("0.1.1", "Patch")

    result = repository.run_script()

    assert result.returncode == 0, result.stderr
    assert "v0.1.1" in repository.origin_tags()


def test_minor_step_resets_patch_and_is_tagged_without_approval(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.4")
    repository.set_version("0.2.0", "Minor")

    result = repository.run_script()

    assert result.returncode == 0, result.stderr
    assert "v0.2.0" in repository.origin_tags()


def test_lower_version_without_a_tag_is_refused(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.set_version("0.0.9", "Go back")

    result = repository.run_script()

    assert result.returncode == 1
    assert "v0.1.0" in result.stderr
    assert repository.origin_tags() == ["v0.1.0"]


def test_skipped_patch_is_refused(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.set_version("0.1.2", "Skip")

    result = repository.run_script()

    assert result.returncode == 1
    assert "0.1.1" in result.stderr
    assert repository.origin_tags() == ["v0.1.0"]


def test_skipped_minor_is_refused(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.set_version("0.3.0", "Skip")

    result = repository.run_script()

    assert result.returncode == 1
    assert repository.origin_tags() == ["v0.1.0"]


def test_minor_step_that_keeps_the_patch_is_refused(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.4")
    repository.set_version("0.2.1", "Minor with a patch")

    result = repository.run_script()

    assert result.returncode == 1
    assert repository.origin_tags() == ["v0.1.4"]


def test_major_step_needs_the_owner_and_is_not_tagged(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.9.0")
    repository.set_version("1.0.0", "Major")

    result = repository.run_script()

    assert result.returncode == 3
    assert "approval" in result.stderr
    assert "v1.0.0" not in repository.origin_tags()


def test_major_step_is_tagged_when_the_approved_flag_is_given(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.9.0")
    repository.set_version("1.0.0", "Major")

    result = repository.run_script("--approved-major")

    assert result.returncode == 0, result.stderr
    assert "v1.0.0" in repository.origin_tags()


def test_major_step_that_skips_a_major_is_refused_even_when_approved(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.9.0")
    repository.set_version("2.0.0", "Skip a major")

    result = repository.run_script("--approved-major")

    assert result.returncode == 1
    assert "v2.0.0" not in repository.origin_tags()


def test_check_reports_a_good_version_and_tags_nothing(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.set_version("0.1.1", "Patch")

    result = repository.run_script("--check")

    assert result.returncode == 0, result.stderr
    assert repository.origin_tags() == ["v0.1.0"]


def test_check_refuses_a_bad_version(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.set_version("0.3.0", "Skip")

    result = repository.run_script("--check")

    assert result.returncode == 1
    assert repository.origin_tags() == ["v0.1.0"]


def test_check_reports_a_major_step_as_needing_approval(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.9.0")
    repository.set_version("1.0.0", "Major")

    result = repository.run_script("--check")

    assert result.returncode == 3


def test_check_passes_an_unchanged_tagged_version(tmp_path: Path) -> None:
    repository = tagged_at(tmp_path, "0.1.0")
    repository.merge_pull_request("Merge: unrelated")

    result = repository.run_script("--check")

    assert result.returncode == 0, result.stderr

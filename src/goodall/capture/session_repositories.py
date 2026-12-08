"""Which repository each Claude session worked in (Beads issue goodall-1wj.2).

Claude Code files a session under the folder it was started in, and one
repository is worked on from many folders: its main checkout, folders
inside it, and a worktree for each task (under `.claude/worktrees/`, or
anywhere else). The backfill shows a person their history by repository, so
it asks here which repository each session's folder belongs to.

Who calls it: the backfill's inventory and report (`goodall backfill
--dry-run`, `goodall report`), with the transcripts they found. Nothing on
the hook path calls it, but it lives in `capture/`, so it imports only the
standard library, and it reaches git only through the runner (AGENTS.md,
invariants 7 and 9). It makes no network call and writes nothing.

How a session is placed:

1. Its folder is the `cwd` of the first of its records that has one
   (`read_session_cwd`). Only that one top-level field is read from a
   record. Nothing a person or a model wrote is read, kept or printed.
2. A folder that still exists is asked of git:
   `git rev-parse --path-format=absolute --git-common-dir` names the
   repository's shared git folder, which is the same for the main checkout
   and every worktree of it, wherever the worktree is. The folder that
   holds that `.git` is the repository.
3. A folder that no longer exists (a worktree removed when its task was
   done, usually) cannot be asked of git. It is placed only when its path
   is inside a repository already known: one git named for another folder,
   or one the person gave. Otherwise it is unattributed. Goodall never
   guesses: a wrong repository in a report is worse than an honest gap.

Decisions a reader would otherwise reverse-engineer:

- Every folder that exists is asked of git before any folder that is gone
  is matched, so the answer does not depend on the order of the sessions.
- Git is asked once for each folder, and a `RepositoryFinder` remembers the
  answers for as long as it lives. One Mac can hold thousands of sessions
  in a hundred or so folders. A folder that is gone is not remembered,
  because a later call may know a repository that an earlier one did not.
- A folder that exists and that git says is in no repository is
  NOT_A_REPOSITORY, which is a fact. A folder git could not be asked about
  (git is missing, timed out, or refused, for example over the folder's
  owner) is UNATTRIBUTED, because goodall does not know.
- Paths are compared by whole folder names, so `/work/app-old` is not
  inside `/work/app`. When two known repositories both contain a folder
  that is gone, the innermost wins.
- Trap: a folder that is gone and was a repository of its own inside
  another (`/work/app/vendor/library`) is placed in the outer one unless
  the person gives the inner one. The path is all that is left to go on.
- A folder the person gave that is itself gone is cut at
  `/.claude/worktrees/`, so a removed worktree stands for its repository.
  One that exists is asked of git like any other.
- A bare repository has no folder holding a `.git`; its shared git folder
  is the repository. A submodule is named by its own git folder for the
  same reason. Neither is expected in a person's history with Claude Code.
- Paths are compared as written. Claude Code and git both record a
  folder's resolved path (`/private/var/...`, not `/var/...`), and a
  folder that is gone cannot be resolved anyway.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from goodall.core.runner import Command, CommandOutcome, Runner

# What marks a worktree that Claude Code made inside a repository.
WORKTREES_FOLDER_MARK = "/.claude/worktrees/"

# What git prints, under LC_ALL=C, for a folder that is in no repository.
NOT_A_REPOSITORY_MESSAGE = "not a git repository"


class HowFound(StrEnum):
    """How goodall knows which repository a folder belongs to, or why it does not."""

    # Git named the repository for the folder itself.
    GIT = "git"
    # The folder is gone; its path is inside a repository already known.
    PATH_PREFIX = "path_prefix"
    # The folder exists and git says it is in no repository.
    NOT_A_REPOSITORY = "not_a_repository"
    # Goodall does not know: the folder is gone and matches no known
    # repository, git could not be asked, or the session's records name no folder.
    UNATTRIBUTED = "unattributed"


@dataclass(frozen=True)
class RepositoryAnswer:
    """Where one session, or one folder, worked.

    - `cwd` is the folder asked about; None when a session's records name none.
    - `repository` is the folder of the repository's main checkout, or None
      when `how_found` is NOT_A_REPOSITORY or UNATTRIBUTED.
    """

    cwd: Path | None
    repository: Path | None
    how_found: HowFound


def read_session_cwd(transcript: Path) -> Path | None:
    """The folder a session worked in: the `cwd` of the first record in `transcript` that has one.

    None when no record has one or the file cannot be read. A line that is
    not JSON, or is not a record, is passed over. Only the record's own
    top-level `cwd` counts: the same word inside a prompt or a tool's input
    is never looked at.
    """
    try:
        # A line may hold bytes that are not UTF-8; replacing them keeps the rest readable.
        with transcript.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                # Most lines of a long transcript are skipped without being parsed.
                if '"cwd"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(record, dict):
                    continue
                cwd = record.get("cwd")
                if isinstance(cwd, str) and cwd != "":
                    return Path(cwd)
    except OSError:
        return None
    return None


def cut_at_worktrees_folder(folder: Path) -> Path:
    """The repository a path under `.claude/worktrees/` was a worktree of, going by the path alone; else `folder`."""
    before, mark, _ = (str(folder) + "/").partition(WORKTREES_FOLDER_MARK)
    if mark == "":
        return folder
    return Path(before)


def innermost_repository_holding(folder: Path, repositories: Sequence[Path]) -> Path | None:
    """The repository in `repositories` that `folder` is, or is inside; the deepest one when several do."""
    innermost: Path | None = None
    for repository in repositories:
        # True also when the two are the same folder.
        if not folder.is_relative_to(repository):
            continue
        if innermost is None or len(repository.parts) > len(innermost.parts):
            innermost = repository
    return innermost


@dataclass
class RepositoryFinder:
    """Says which repository each folder belongs to, asking git once for each folder.

    - `runner` is the gateway git is run through.
    - `given_folders` are repositories the person named, used to place
      folders that are gone.
    - `answers_from_git` holds what git said for each folder already asked about.
    """

    runner: Runner
    given_folders: Sequence[Path] = ()
    answers_from_git: dict[Path, RepositoryAnswer] = field(default_factory=dict)

    def find(self, folders: Sequence[Path]) -> dict[Path, RepositoryAnswer]:
        """The answer for each folder in `folders`, keyed by the folder."""
        answers: dict[Path, RepositoryAnswer] = {}
        gone_folders: list[Path] = []
        # Every folder that exists first, so each repository git names is
        # known before any folder that is gone is matched against them.
        for folder in folders:
            if folder in answers or folder in gone_folders:
                continue
            if folder.is_dir():
                answers[folder] = self.ask_git(folder)
            else:
                gone_folders.append(folder)
        if gone_folders:
            known_repositories = self.known_repositories()
            for folder in gone_folders:
                answers[folder] = place_gone_folder(folder, known_repositories)
        return answers

    def ask_git(self, folder: Path) -> RepositoryAnswer:
        """What git says about a folder that exists, remembered so git is asked only once."""
        if folder in self.answers_from_git:
            return self.answers_from_git[folder]
        command = Command(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            working_directory=folder,
            # Trap: git obeys GIT_DIR and its siblings over the folder it
            # runs in, and they are set while another repository's hook
            # runs; every folder would then answer as that repository.
            removed_environment_prefixes=["GIT_"],
            # So git's "not a git repository" reads the same whatever the person's language.
            extra_environment={"LC_ALL": "C"},
        )
        result = self.runner.run(command)
        git_common_folder = result.standard_output.strip()
        if result.succeeded and git_common_folder != "":
            answer = RepositoryAnswer(folder, repository_of_git_folder(Path(git_common_folder)), HowFound.GIT)
        elif result.outcome == CommandOutcome.COMPLETED and NOT_A_REPOSITORY_MESSAGE in result.standard_error:
            answer = RepositoryAnswer(folder, None, HowFound.NOT_A_REPOSITORY)
        else:
            answer = RepositoryAnswer(folder, None, HowFound.UNATTRIBUTED)
        self.answers_from_git[folder] = answer
        return answer

    def known_repositories(self) -> list[Path]:
        """Every repository git has named so far, and every one the person gave."""
        repositories: list[Path] = []
        for answer in self.answers_from_git.values():
            if answer.repository is not None and answer.repository not in repositories:
                repositories.append(answer.repository)
        for given_folder in self.given_folders:
            if given_folder.is_dir():
                repository = self.ask_git(given_folder).repository
            else:
                repository = cut_at_worktrees_folder(given_folder)
            if repository is not None and repository not in repositories:
                repositories.append(repository)
        return repositories


def repository_of_git_folder(git_common_folder: Path) -> Path:
    """The repository whose shared git folder is `git_common_folder`: the folder that holds its `.git`.

    A bare repository's, or a submodule's, git folder is not named `.git`;
    it stands for the repository itself (see the module docstring).
    """
    if git_common_folder.name == ".git":
        return git_common_folder.parent
    return git_common_folder


def place_gone_folder(folder: Path, known_repositories: Sequence[Path]) -> RepositoryAnswer:
    """Place a folder that no longer exists by its path alone, or say it is unattributed."""
    repository = innermost_repository_holding(folder, known_repositories)
    if repository is None:
        return RepositoryAnswer(folder, None, HowFound.UNATTRIBUTED)
    return RepositoryAnswer(folder, repository, HowFound.PATH_PREFIX)


def repositories_of_sessions(finder: RepositoryFinder, transcripts: Sequence[Path]) -> dict[Path, RepositoryAnswer]:
    """Which repository each session worked in, keyed by its transcript.

    A session whose records name no folder is unattributed. Use one
    `finder` for a whole run, so git is asked once for each folder.
    """
    cwd_of_transcript: dict[Path, Path | None] = {}
    folders: list[Path] = []
    for transcript in transcripts:
        cwd = read_session_cwd(transcript)
        cwd_of_transcript[transcript] = cwd
        if cwd is not None:
            folders.append(cwd)
    answers_by_folder = finder.find(folders)
    answers: dict[Path, RepositoryAnswer] = {}
    for transcript, cwd in cwd_of_transcript.items():
        if cwd is None:
            answers[transcript] = RepositoryAnswer(None, None, HowFound.UNATTRIBUTED)
        else:
            answers[transcript] = answers_by_folder[cwd]
    return answers

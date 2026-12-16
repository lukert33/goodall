#!/usr/bin/env python3
"""Pull request check: no AI-authored commit changes the owner's strategy briefs.

Why this exists. Only the project owner edits
`docs/strategy-briefs/human-maintained/` (AGENTS.md, "Where guidance lives").
A Claude Code hook (`.claude/hooks/human_maintained_docs.py`) refuses most
attempts as they happen, but it sees only Claude Code and only commands that
name the folder. This check looks at what was actually committed, whichever
tool made the commit.

Who calls it. The `human-maintained-docs` job in
`.github/workflows/quality-gates.yml`, with the two ends of the pull request:

    python3 .github/scripts/human_maintained_commits.py <base> <head>

It exits 0 when no AI-authored commit between the two changes the folder, 1
when one does (or git could not answer), and 2 when it was called wrongly.

Design decisions a reader would otherwise have to reverse-engineer:

- A commit counts as AI-authored when its message has a `Co-Authored-By`
  trailer, because AGENTS.md ("Git") requires every AI-authored commit to
  keep one. The owner's own commits have none. If the owner ever shares a
  commit with another person, that commit must leave the folder alone too,
  or this rule needs to learn whose trailer it is reading.
- Only the pull request's own commits are judged. Commits already on the
  base branch were accepted when they merged.
- A merge commit whose copy of the folder is identical to one of its parents
  changed nothing: it only took in what that parent already had. When a
  branch merges main after the owner edited a brief, git lists that merge
  once main moves on, and its trailer would fail a pull request that never
  touched the folder. A merge whose copy differs from every parent is a real
  edit made inside the merge, and is still judged.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling, not part of the `goodall` package, so the package's
  runner gateway (AGENTS.md invariant 9) does not apply to it.
"""

from __future__ import annotations

import re
import subprocess
import sys

PROTECTED_FOLDER = "docs/strategy-briefs/human-maintained"

# Git accepts any capitalization of a trailer's name.
AI_TRAILER = re.compile(r"^co-authored-by:", re.IGNORECASE | re.MULTILINE)

EXIT_USAGE_ERROR = 2


def run_git(arguments: list[str]) -> tuple[bool, str]:
    """Run git here and return (succeeded, its output or its complaint)."""
    completed = subprocess.run(["git", *arguments], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return False, completed.stderr.strip()
    return True, completed.stdout


def folder_id(commit: str) -> str | None:
    """Return the id git gives the folder's contents at a commit, or None if absent."""
    succeeded, output = run_git(["rev-parse", "--verify", "--quiet", f"{commit}:{PROTECTED_FOLDER}"])
    if not succeeded:
        return None
    return output.strip()


def merge_only_took_in_a_parent(commit_id: str) -> bool:
    """True when a merge commit's folder is identical to that of one of its parents."""
    succeeded, output = run_git(["rev-list", "--parents", "-n", "1", commit_id])
    if not succeeded:
        return False
    parents = output.split()[1:]
    if len(parents) < 2:
        return False
    merged_folder = folder_id(commit_id)
    for parent in parents:
        if folder_id(parent) == merged_folder:
            return True
    return False


def main(arguments: list[str]) -> int:
    if len(arguments) != 2:
        print("Usage: human_maintained_commits.py <base> <head>", file=sys.stderr)
        return EXIT_USAGE_ERROR
    base, head = arguments

    succeeded, output = run_git(["log", "--format=%H", f"{base}..{head}", "--", PROTECTED_FOLDER])
    if not succeeded:
        print(
            f"Could not list the commits from {base} to {head}: {output}\n"
            "In a workflow, check out the whole history (`fetch-depth: 0` on actions/checkout). "
            "By hand, run `git fetch origin` and give two commits that exist here.",
            file=sys.stderr,
        )
        return 1

    offending_commits: list[str] = []
    for commit_id in output.split():
        if merge_only_took_in_a_parent(commit_id):
            continue
        succeeded, message = run_git(["show", "--no-patch", "--format=%B", commit_id])
        if not succeeded:
            print(f"Could not read commit {commit_id}: {message}\nRun the check again.", file=sys.stderr)
            return 1
        if AI_TRAILER.search(message):
            subject = message.splitlines()[0] if message.strip() else "(no message)"
            offending_commits.append(f"  {commit_id[:12]}  {subject}")

    if not offending_commits:
        print(f"No AI-authored commit changes {PROTECTED_FOLDER}/.")
        return 0

    print(
        f"Only the owner edits {PROTECTED_FOLDER}/, and these commits change it while carrying a "
        "Co-Authored-By trailer:\n"
        + "\n".join(offending_commits)
        + "\nTake the change to that folder out of each one (`git rebase` onto the base branch, restoring "
        "the folder's files in each commit, then `git push --force-with-lease`). If the change is wanted, "
        "describe it in the pull request and the owner will make it in a commit of their own.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

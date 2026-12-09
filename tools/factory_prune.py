"""Remove the worktrees the factory's runner made, once nothing in them can be lost (goodall-6xc).

Why this exists. The runner makes a worktree and a branch for every session
(`factory-session-<seat>-<id>`) and for every attempt at an issue
(`factory-<issue id>`), under `.claude/worktrees/`, and used to remove none,
so the folder grew without limit.

Who calls it. `factory.py prune`, which lists what it would remove and, with
`--yes`, removes it (the terminal asks no questions, ADR 0030). `factory.py
tick` and `run` call it once a pass in which an agent session ended.

A worktree is removed only when ALL of these hold; each skip names its reason:

1. It is not in use: no seat's in-flight session started in it or took the
   issue it was made for, no seat is held from it, and the issue it was made
   for is not in progress in Beads (goodall-jlnn: a worktree `take` just made
   has no commits, so its commit is already on origin's main and it is clean;
   only this rule stopped a prune from removing it with its branch).
2. Its work is safe elsewhere. Either its commits are already on origin's
   main (the owner merges with merge commits, so a merged branch is an
   ancestor of main), or its pull request merged and everything on its
   branch is pushed (a squash merge leaves the commits off main, so the
   merged pull request is the proof, and the push is what keeps the rest).
   A session's folder has no branch: it is safe when its commit is on main.
3. `git status --porcelain` there is empty.

Never `--force`. The local branch is then deleted with `git branch -d`, never
`-D`, so git itself refuses to lose unmerged commits; when it refuses, the
worktree is gone and the branch stays, and the report says so.

Traps. `origin/main` is as fresh as the last fetch, which the runner makes
whenever it makes a worktree; a stale one only keeps more, never less. The
merged pull requests are read with one `gh` call, not one per worktree.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import factory_runner
import seat

KEEP = "keep"
WOULD_REMOVE = "would_remove"
REMOVED = "removed"
PREFIX = "factory-"
SESSION_PREFIX = "factory-session-"


@dataclass
class Worktree:
    folder: Path
    branch: str  # "" for a worktree on no branch
    commit: str


@dataclass
class Decision:
    folder: Path
    branch: str
    action: str  # KEEP, WOULD_REMOVE or REMOVED
    reason: str


def worktrees_of_the_factory() -> list[Worktree]:
    """Every worktree of the repository whose folder, under `.claude/worktrees/`, is named `factory-*`."""
    checkout = factory_runner.main_checkout()
    succeeded, output, complaint = factory_runner.run_program(
        ["git", "worktree", "list", "--porcelain"], folder=checkout
    )
    if not succeeded:
        raise factory_runner.RunnerProblem(
            f"`git worktree list` failed ({complaint or 'no reason given'}). Run it from goodall's repository."
        )
    parent = factory_runner.worktrees_folder()
    found: list[Worktree] = []
    for block in output.split("\n\n"):
        folder = Path()
        branch = ""
        commit = ""
        for line in block.splitlines():
            if line.startswith("worktree "):
                folder = Path(line[len("worktree ") :])
            elif line.startswith("HEAD "):
                commit = line[len("HEAD ") :]
            elif line.startswith("branch refs/heads/"):
                branch = line[len("branch refs/heads/") :]
        if folder.parent == parent and folder.name.startswith(PREFIX):
            found.append(Worktree(folder, branch, commit))
    return found


def folders_in_use() -> dict[Path, str]:
    """The folders a session is using, each with the reason it is kept."""
    parent = factory_runner.worktrees_folder()
    in_use: dict[Path, str] = {}
    taken_by_session: dict[str, str] = {}
    for seat_key in seat.SEAT_KEYS:
        in_flight = factory_runner.in_flight_for(factory_runner.seat_metadata(seat_key))
        if in_flight is not None:
            in_use[parent / f"{SESSION_PREFIX}{seat_key}-{in_flight.session[:8]}"] = (
                f"the {seat_key} seat's agent session is using it"
            )
            for issue_id in in_flight.taken:
                taken_by_session[issue_id] = seat_key
        held_worktree = seat.read_seat(seat_key).held_worktree
        if held_worktree:
            in_use[Path(held_worktree)] = f"the {seat_key} seat is held from it"
    for issue_id, seat_key in taken_by_session.items():
        # An attempt after the first has a numbered suffix, which the runner does not record.
        for worktree in worktrees_of_the_factory():
            name = worktree.folder.name
            if name == f"{PREFIX}{issue_id}" or name.startswith(f"{PREFIX}{issue_id}-"):
                in_use[worktree.folder] = f"the {seat_key} seat's agent session took {issue_id}"
    # The in-flight record can miss a take (a session it does not name), and a fresh worktree looks
    # finished to every later rule, so an issue still in progress keeps its worktrees too. When
    # Beads cannot say, keep every attempt's worktree: a kept folder costs disk, a removed one work.
    in_progress = issues_in_progress()
    for worktree in worktrees_of_the_factory():
        name = worktree.folder.name
        if name.startswith(SESSION_PREFIX) or worktree.folder in in_use:
            continue
        if in_progress is None:
            in_use[worktree.folder] = "Beads could not say whether its issue is in progress"
            continue
        for issue_id in in_progress:
            if name == f"{PREFIX}{issue_id}" or name.startswith(f"{PREFIX}{issue_id}-"):
                in_use[worktree.folder] = f"its issue {issue_id} is in progress"
    return in_use


def issues_in_progress() -> set[str] | None:
    """The ids of the issues in progress, or None when Beads would not answer."""
    succeeded, output, _complaint = seat.run_bd(["list", "--status", "in_progress", "--json", "--limit", "0"])
    if not succeeded:
        return None
    try:
        issues = json.loads(output or "[]")
    except json.JSONDecodeError:
        return None
    return {str(issue.get("id")) for issue in issues}


def branches_of_merged_pull_requests() -> set[str]:
    succeeded, output, complaint = factory_runner.run_program(
        ["gh", "pr", "list", "--state", "merged", "--json", "headRefName", "--limit", "1000"]
    )
    if not succeeded:
        # Only the squash-merge proof is lost: what reached main is still found without GitHub.
        return set()
    merged: set[str] = set()
    for pull_request in json.loads(output or "[]"):
        merged.add(str(pull_request.get("headRefName") or ""))
    return merged


def is_ancestor(commit: str, other: str, folder: Path) -> bool:
    succeeded, _output, _complaint = factory_runner.run_program(
        ["git", "merge-base", "--is-ancestor", commit, other], folder=folder
    )
    return succeeded


def decide(worktree: Worktree, in_use: dict[Path, str], merged_branches: set[str]) -> tuple[str, str]:
    """Whether to keep one worktree, and why. Returns (KEEP or WOULD_REMOVE, the reason)."""
    if worktree.folder in in_use:
        return KEEP, in_use[worktree.folder]

    succeeded, status, complaint = factory_runner.run_program(["git", "status", "--porcelain"], folder=worktree.folder)
    if not succeeded:
        return KEEP, f"git could not read it ({complaint or 'no reason given'})"
    if status:
        return KEEP, "it has uncommitted changes"

    on_main = is_ancestor(worktree.commit, "origin/main", worktree.folder)
    if on_main:
        return WOULD_REMOVE, "its work is on origin's main"
    if not worktree.branch:
        return KEEP, "its commit is not on origin's main"
    if worktree.branch not in merged_branches:
        return KEEP, "its commits are not on origin's main and no merged pull request has its branch"
    if not is_ancestor(worktree.commit, f"origin/{worktree.branch}", worktree.folder):
        return KEEP, "its pull request merged, but it has commits that were never pushed"
    return WOULD_REMOVE, "its pull request merged and everything on its branch is pushed"


def remove(worktree: Worktree) -> str:
    """Remove one worktree and its branch. Returns a note for the report, or "" when all went well."""
    checkout = factory_runner.main_checkout()
    removed, _output, complaint = factory_runner.run_program(
        ["git", "worktree", "remove", str(worktree.folder)], folder=checkout
    )
    if not removed:
        return f"git would not remove it ({complaint or 'no reason given'})"
    if worktree.branch:
        deleted, _output, complaint = factory_runner.run_program(
            ["git", "branch", "-d", worktree.branch], folder=checkout
        )
        if not deleted:
            return f"removed the folder; kept the branch {worktree.branch} ({complaint or 'no reason given'})"
    return ""


def prune(and_remove: bool) -> list[Decision]:
    """Decide for every factory worktree; with `and_remove`, remove those that may go."""
    in_use = folders_in_use()
    worktrees = worktrees_of_the_factory()
    merged_branches = branches_of_merged_pull_requests() if worktrees else set()
    decisions: list[Decision] = []
    for worktree in worktrees:
        action, reason = decide(worktree, in_use, merged_branches)
        if action == WOULD_REMOVE and and_remove:
            note = remove(worktree)
            if note.startswith("git would not"):
                action, reason = KEEP, note
            else:
                action = REMOVED
                if note:
                    reason = f"{reason}; {note}"
        decisions.append(Decision(worktree.folder, worktree.branch, action, reason))
    return decisions


def as_json(decisions: list[Decision], and_remove: bool) -> str:
    return json.dumps(
        {
            "removed": and_remove,
            "worktrees": [
                {"folder": str(item.folder), "branch": item.branch, "action": item.action, "reason": item.reason}
                for item in decisions
            ],
        },
        indent=2,
    )


def as_text(decisions: list[Decision], and_remove: bool) -> str:
    if not decisions:
        return "There are no factory worktrees."
    lines: list[str] = []
    for item in decisions:
        verb = {KEEP: "keeps", WOULD_REMOVE: "would remove", REMOVED: "removed"}[item.action]
        lines.append(f"{verb} {item.folder.name}: {item.reason}")
    to_remove = [item for item in decisions if item.action == WOULD_REMOVE]
    if to_remove and not and_remove:
        lines.append(f"{len(to_remove)} to remove. Run `{factory_runner.COMMAND} prune --yes` to remove them.")
    return "\n".join(lines)


def prune_after_a_session_ended() -> list[str]:
    """What a pass says when it removed worktrees; nothing when it removed none. A failure is not the pass's."""
    try:
        decisions = prune(and_remove=True)
    except factory_runner.RunnerProblem:
        return []
    removed = [item for item in decisions if item.action == REMOVED]
    if not removed:
        return []
    return [f"Removed {len(removed)} finished worktree(s): {', '.join(item.folder.name for item in removed)}."]
